"""Turn what the reader typed (a town or a postcode) into a pilot place."""

from __future__ import annotations

import re
from typing import Any, Callable

import httpx

from .kb import KB
from .story import distance_km

POSTCODE = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}$", re.I)
OUTWARD = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?$", re.I)
POSTCODES_IO = "https://api.postcodes.io"


def _clean(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def lookup_point(query: str, timeout: float = 4.0) -> tuple[float, float, str] | None:
    """Ask postcodes.io (open data, no key) for a postcode or a place name."""
    q = query.strip()
    try:
        if POSTCODE.match(q):
            r = httpx.get(f"{POSTCODES_IO}/postcodes/{q}", timeout=timeout)
            if r.status_code == 200:
                res = r.json()["result"]
                return res["latitude"], res["longitude"], res["postcode"]
        elif OUTWARD.match(q):
            r = httpx.get(f"{POSTCODES_IO}/outcodes/{q}", timeout=timeout)
            if r.status_code == 200:
                res = r.json()["result"]
                return res["latitude"], res["longitude"], res["outcode"]
        else:
            r = httpx.get(f"{POSTCODES_IO}/places", params={"q": q, "limit": 1}, timeout=timeout)
            if r.status_code == 200 and r.json().get("result"):
                res = r.json()["result"][0]
                return res["latitude"], res["longitude"], res["name_1"]
    except (httpx.HTTPError, KeyError, ValueError):
        return None
    return None


def resolve(kb: KB, query: str,
            nearest: Callable[[float, float], tuple[str, float]] | None = None,
            lookup: Callable[[str], tuple[float, float, str] | None] = lookup_point,
            ) -> dict[str, Any]:
    """Return {place, note, outside_pilot}. Never fails: falls back to the pilot centre."""
    centre = kb.places[kb.pilot["centre"]]
    q = (query or "").strip()
    if not q:
        return {"place": centre, "note": None, "outside_pilot": False}
    key = _clean(q)
    for place in kb.places.values():
        names = [place["name"], *place.get("aliases", [])]
        if key in (_clean(n) for n in names):
            return {"place": place, "note": None, "outside_pilot": False}

    found = lookup(q)
    if not found:
        return {"place": centre, "outside_pilot": True,
                "note": f"We could not find \"{q}\", so this is the story for {centre['name']}."}
    lat, lon, label = found
    if nearest:
        pid, km = nearest(lat, lon)
    else:
        pid, km = min(((p["id"], distance_km(lat, lon, p["lat"], p["lon"])) for p in kb.places.values()),
                      key=lambda pair: pair[1])
    if km > kb.pilot["radius_km"]:
        return {"place": centre, "outside_pilot": True,
                "note": (f"{label} is outside the pilot area ({kb.pilot['name']}). Other parts of "
                         f"the UK come in a later phase, so for now this is the story for "
                         f"{centre['name']}.")}
    place = kb.places[pid]
    note = None if km < 3 else f"{label} is about {km:.0f} km from {place['name']}, the nearest town we cover."
    return {"place": place, "note": note, "outside_pilot": False}
