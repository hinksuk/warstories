"""The web app: one page plus a small JSON API."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import db, geo, writer
from .kb import KB, load_yaml
from .story import StoryError, build_story

log = logging.getLogger("warstories")
ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
# Third-party browser files (Leaflet). Kept outside static/ so that static/ can be
# bind-mounted for live editing without hiding them.
VENDOR = Path(os.environ.get("VENDOR_DIR", ROOT / "vendor"))
IMAGE_DIR = Path(os.environ.get("IMAGE_DIR", ROOT / "data" / "images"))

_state: dict[str, Any] = {}


def _seed_on_start() -> None:
    """Dev mode: reload data/seed into PostGIS each time the server (re)starts.

    With `uvicorn --reload` watching the YAML, an edit to data/seed restarts the
    server, which reloads the seed, so the next page load shows the change.
    """
    if not os.environ.get("SEED_ON_START") or not db.database_url():
        return
    seed = load_yaml()
    if seed.errors:
        log.error("data/seed has errors, PostGIS keeps the last good copy:\n  %s",
                  "\n  ".join(seed.errors))
        return
    with db.connect() as conn:
        db.create_schema(conn)
        db.load_kb(conn, seed)
    log.info("SEED_ON_START: data/seed reloaded into PostGIS")


@asynccontextmanager
async def lifespan(_: FastAPI):
    _seed_on_start()
    yield


app = FastAPI(title="WW2 Story Maker", lifespan=lifespan)


def kb() -> KB:
    if "kb" not in _state:
        if db.database_url():
            with db.connect() as conn:
                _state["kb"] = db.read_kb(conn)
                _state["images"] = db.image_checks(conn)
            log.info("knowledge base loaded from PostGIS")
        else:
            _state["kb"] = load_yaml()
            _state["images"] = {}
            log.info("DATABASE_URL not set: knowledge base loaded from YAML")
    return _state["kb"]


def _image_url(image: dict[str, Any]) -> str:
    return f"/images/{image['id']}"


@app.get("/healthz")
def healthz() -> dict[str, Any]:
    k = kb()
    return {"ok": not k.errors, "errors": k.errors, "chapters": len(k.chapters),
            "writer": writer.enabled()}


@app.get("/api/config")
def config() -> dict[str, Any]:
    return {
        "tiles": os.environ.get("MAP_TILE_URL") or "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "tiles_attribution": os.environ.get("MAP_TILE_ATTRIBUTION")
        or '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        "historic_tiles": os.environ.get("HISTORIC_TILE_URL") or None,
        "historic_attribution": os.environ.get("HISTORIC_TILE_ATTRIBUTION")
        or 'Historic map: <a href="https://maps.nls.uk/">National Library of Scotland</a> (CC BY)',
        "areas": [a["name"] for a in kb().areas.values()],
        "writer": writer.enabled(),
    }


@app.get("/api/places")
def places() -> list[dict[str, Any]]:
    return sorted(({"id": p["id"], "name": p["name"]} for p in kb().places.values()),
                  key=lambda p: p["name"])


@app.get("/api/story")
def story(place: str = Query("", max_length=80), age: int = Query(..., ge=0, le=100),
          sex: str = Query(..., pattern="^[mf]$"), path: str | None = Query(None, max_length=40),
          choices: str = Query("", max_length=200),
          service: str | None = Query(None, max_length=20)) -> dict[str, Any]:
    k = kb()
    nearest = None
    if db.database_url():
        def nearest(lat: float, lon: float) -> tuple[str, float]:
            with db.connect() as conn:
                return db.nearest_place(conn, lat, lon)
    where = geo.resolve(k, place, nearest=nearest)
    chosen = [c for c in choices.split(",") if c]
    try:
        result = build_story(k, where["place"], age, sex, path, chosen, service)
    except StoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    result["place_note"] = where["note"]
    checks = _state.get("images", {})
    for ch in result["chapters"]:
        # Photos that failed the Commons licence check stay out of the page.
        ch["images"] = [dict(img, src=_image_url(img)) for img in ch["images"]
                        if checks.get(img["id"], {}).get("status") != "failed"]
    if writer.enabled() and db.database_url():
        with db.connect() as conn:
            writer.rewrite(result["chapters"],
                           lambda key: db.cache_get(conn, key),
                           lambda key, cid, text: db.cache_put(conn, key, cid, text, writer.MODEL))
    return result


@app.get("/images/{image_id}")
def image(image_id: str) -> Any:
    k = kb()
    img = k.images.get(image_id)
    if not img:
        raise HTTPException(status_code=404)
    check = _state.get("images", {}).get(image_id)
    if check and check.get("local_file"):
        local = IMAGE_DIR / check["local_file"]
        if local.is_file():
            return FileResponse(local, headers={"Cache-Control": "public, max-age=86400"})
    # Not downloaded yet: let the browser fetch the standard-size copy from Commons.
    url = ("https://commons.wikimedia.org/wiki/Special:FilePath/"
           + quote(img["commons_file"].replace(" ", "_")) + "?width=960")
    return RedirectResponse(url, status_code=302)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static/vendor", StaticFiles(directory=VENDOR, check_dir=False), name="vendor")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
