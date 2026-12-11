"""The knowledge base: places, chapters, paths, rules, images and sources.

The curated YAML files under data/seed are the source of truth. The data
container loads them into PostGIS, and the web app reads them back from there.
Tests read the YAML directly.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SEED_DIR = Path(__file__).resolve().parent.parent / "data" / "seed" / "newport"

BATTLE_OUTCOMES = ["survived", "wounded", "prisoner", "killed"]
RAID_OUTCOMES = ["unharmed", "injured", "bombed_out", "killed"]
OUTCOMES = {"battle": BATTLE_OUTCOMES, "raid": RAID_OUTCOMES}


@dataclass
class KB:
    pilot: dict[str, Any]
    places: dict[str, dict[str, Any]]
    chapters: dict[str, dict[str, Any]]
    paths: dict[str, dict[str, Any]]
    rules: dict[str, Any]
    images: dict[str, dict[str, Any]]
    sources: dict[str, dict[str, Any]]
    errors: list[str] = field(default_factory=list)


def _norm(value: Any) -> Any:
    """YAML turns ISO dates into date objects; keep everything as plain strings."""
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_norm(v) for v in value]
    return value


def _read(seed_dir: Path, name: str) -> Any:
    with open(seed_dir / name, encoding="utf-8") as fh:
        return _norm(yaml.safe_load(fh))


def load_yaml(seed_dir: Path | str = SEED_DIR) -> KB:
    seed_dir = Path(seed_dir)
    places_doc = _read(seed_dir, "places.yaml")
    kb = KB(
        pilot=places_doc["pilot"],
        places={p["id"]: p for p in places_doc["places"]},
        chapters={c["id"]: c for c in _read(seed_dir, "chapters.yaml")},
        paths={p["id"]: p for p in _read(seed_dir, "paths.yaml")},
        rules=_read(seed_dir, "rules.yaml"),
        images={i["id"]: i for i in _read(seed_dir, "images.yaml")},
        sources={s["id"]: s for s in _read(seed_dir, "sources.yaml")},
    )
    kb.errors = validate(kb)
    return kb


def validate(kb: KB) -> list[str]:
    """Return a list of problems: dangling ids, bad odds, missing fields."""
    errors: list[str] = []
    for cid, ch in kb.chapters.items():
        for key in ("title", "date", "date_label", "text"):
            if key not in ch:
                errors.append(f"chapter {cid}: missing {key}")
        for sid in ch.get("sources", []):
            if sid not in kb.sources:
                errors.append(f"chapter {cid}: unknown source {sid}")
        for iid in ch.get("images", []):
            if iid not in kb.images:
                errors.append(f"chapter {cid}: unknown image {iid}")
        for nid in ch.get("ends_with", []):
            if nid not in kb.chapters:
                errors.append(f"chapter {cid}: unknown ending chapter {nid}")
        needs_coords = not ch.get("at_home") and ch.get("date") not in ("fork",)
        if needs_coords and ("lat" not in ch or "lon" not in ch):
            errors.append(f"chapter {cid}: needs lat/lon or at_home")
        fork = ch.get("fork")
        if fork:
            kind = fork.get("kind")
            if kind not in OUTCOMES:
                errors.append(f"chapter {cid}: unknown fork kind {kind}")
                continue
            odds = fork.get("odds", {})
            if sorted(odds) != sorted(OUTCOMES[kind]):
                errors.append(f"chapter {cid}: odds must cover {OUTCOMES[kind]}")
            total = sum(odds.values())
            if abs(total - 1.0) > 0.002:
                errors.append(f"chapter {cid}: odds add up to {total:.4f}, not 1")
            for sid in fork.get("odds_source", []):
                if sid not in kb.sources:
                    errors.append(f"chapter {cid}: unknown odds source {sid}")
    for pid, path in kb.paths.items():
        for cid in path["chapters"] + [path.get("late_join_chapter")]:
            if cid and cid not in kb.chapters:
                errors.append(f"path {pid}: unknown chapter {cid}")
    for rule in kb.rules["rules"]:
        for pid in [rule["default"], *rule.get("alternatives", [])]:
            if pid != "local_unit" and pid not in kb.paths:
                errors.append(f"rule {rule}: unknown path {pid}")
    for place in kb.places.values():
        if place.get("local_unit") not in kb.paths:
            errors.append(f"place {place['id']}: unknown local_unit")
    return errors
