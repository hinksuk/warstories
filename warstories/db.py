"""PostGIS storage for the knowledge base and the cache of written chapters."""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .kb import KB, validate

# Knowledge-base parts kept whole as JSON in the settings table.
SETTINGS = ("rules", "area_rules", "areas", "homes", "raids", "workplaces", "counties")
SCHEMA = Path(__file__).resolve().parent.parent / "data" / "schema.sql"


def database_url() -> str | None:
    return os.environ.get("DATABASE_URL")


@contextmanager
def connect() -> Iterator[Any]:
    import psycopg

    with psycopg.connect(database_url(), autocommit=True) as conn:
        yield conn


def create_schema(conn: Any) -> None:
    conn.execute(SCHEMA.read_text(encoding="utf-8"))


def load_kb(conn: Any, kb: KB) -> dict[str, int]:
    """Replace the knowledge base tables with the contents of kb."""
    counts = {}
    with conn.transaction():
        for table in ("places", "chapters", "paths", "images", "sources", "settings"):
            conn.execute(f"DELETE FROM {table}")
        for p in kb.places.values():
            conn.execute(
                "INSERT INTO places (id, name, county, local_unit, geom, data) "
                "VALUES (%s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s)",
                (p["id"], p["name"], p.get("county"), p.get("local_unit"), p["lon"], p["lat"],
                 json.dumps(p)),
            )
        for table, rows in (("chapters", kb.chapters), ("paths", kb.paths),
                            ("images", kb.images), ("sources", kb.sources)):
            for key, row in rows.items():
                conn.execute(f"INSERT INTO {table} (id, data) VALUES (%s, %s)", (key, json.dumps(row)))
            counts[table] = len(rows)
        for key in SETTINGS:
            conn.execute("INSERT INTO settings (id, data) VALUES (%s, %s)",
                         (key, json.dumps(getattr(kb, key))))
    counts["places"] = len(kb.places)
    return counts


def read_kb(conn: Any) -> KB:
    def table(name: str) -> dict[str, Any]:
        return {r[0]: r[1] for r in conn.execute(f"SELECT id, data FROM {name}").fetchall()}

    settings = table("settings")
    kb = KB(
        places=table("places"),
        chapters=table("chapters"),
        paths=table("paths"),
        images=table("images"),
        sources=table("sources"),
        **{key: settings.get(key, {}) for key in SETTINGS},
    )
    kb.errors = validate(kb)
    return kb


def nearest_place(conn: Any, lat: float, lon: float) -> tuple[str, float]:
    """The gazetteer town nearest to a point, and its distance in km (PostGIS)."""
    row = conn.execute(
        "SELECT id, ST_Distance(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography) / 1000 "
        "FROM places ORDER BY geom <-> ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography LIMIT 1",
        (lon, lat, lon, lat),
    ).fetchone()
    return row[0], float(row[1])


def cache_get(conn: Any, key: str) -> str | None:
    row = conn.execute("SELECT text FROM written_chapters WHERE key = %s", (key,)).fetchone()
    return row[0] if row else None


def cache_put(conn: Any, key: str, chapter_id: str, text: str, model: str) -> None:
    conn.execute(
        "INSERT INTO written_chapters (key, chapter_id, text, model) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (key) DO NOTHING",
        (key, chapter_id, text, model),
    )


def image_checks(conn: Any) -> dict[str, dict[str, Any]]:
    rows = conn.execute("SELECT id, status, local_file, licence, url FROM image_checks").fetchall()
    return {r[0]: {"status": r[1], "local_file": r[2], "licence": r[3], "url": r[4]} for r in rows}


def save_image_check(conn: Any, image_id: str, status: str, local_file: str | None,
                     licence: str | None, url: str | None, detail: str) -> None:
    conn.execute(
        "INSERT INTO image_checks (id, status, local_file, licence, url, detail, checked_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, now()) ON CONFLICT (id) DO UPDATE SET "
        "status = EXCLUDED.status, local_file = EXCLUDED.local_file, licence = EXCLUDED.licence, "
        "url = EXCLUDED.url, detail = EXCLUDED.detail, checked_at = now()",
        (image_id, status, local_file, licence, url, detail),
    )
