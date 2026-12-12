"""The knowledge base: places, chapters, paths, rules, raids, images and sources.

The curated YAML under data/seed is the source of truth. It comes in layers:

  data/seed/national/      facts that cover the whole UK: the gazetteer of towns,
                           counties (with the Army division each one fed), service
                           paths (Army, RAF, Navy, women's services, war work),
                           air raids, workplaces, home-front chapters, rules
  data/seed/areas/<id>/    an area covered in more depth (Newport is the first). Its
                           places, chapters, paths, raids and rules sit on top of the
                           national layer for towns inside the area.

Every layer may hold any of the list files below, as <name>.yaml and/or as a
folder <name>/*.yaml. Ids must be unique across all layers.

The data container loads the merged result into PostGIS, and the web app reads it
back from there. Tests read the YAML directly.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SEED_DIR = Path(__file__).resolve().parent.parent / "data" / "seed"

BATTLE_OUTCOMES = ["survived", "wounded", "prisoner", "killed"]
RAID_OUTCOMES = ["unharmed", "injured", "bombed_out", "killed"]
CAPTIVITY_OUTCOMES = ["survived", "killed"]
OUTCOMES = {"battle": BATTLE_OUTCOMES, "raid": RAID_OUTCOMES, "captivity": CAPTIVITY_OUTCOMES}

NATIONS = {"england": "England", "wales": "Wales", "scotland": "Scotland",
           "northern_ireland": "Northern Ireland"}

# Files that hold a list of records with an "id", merged across layers.
LISTS = ("places", "chapters", "paths", "sources", "images", "homes", "raids",
         "workplaces", "counties")
# Links to the BBC's WW2 People's War archive ("memories" on counties, areas and
# paths) must point here. The stories belong to the people who wrote them, so the
# site links to them and never copies them.
PEOPLES_WAR = "https://www.bbc.co.uk/history/ww2peopleswar/"


def _memories_errors(item: dict[str, Any], where: str) -> list[str]:
    errors = []
    for link in item.get("memories") or []:
        if not isinstance(link, dict) or not link.get("title") or not link.get("url"):
            errors.append(f"{where}: each memories link needs a title and a url")
        elif not str(link["url"]).startswith(PEOPLES_WAR):
            errors.append(f"{where}: memories url must start with {PEOPLES_WAR}")
    return errors


# Path ids that rules may use as stand-ins.
TOKENS = {"local_unit"}
# Chapter-list stand-ins, filled from the reader's home-front record.
END_TOKENS = {"@ve": "ve", "@after": "after"}


@dataclass
class KB:
    places: dict[str, dict[str, Any]]
    chapters: dict[str, dict[str, Any]]
    paths: dict[str, dict[str, Any]]
    rules: dict[str, Any]
    images: dict[str, dict[str, Any]]
    sources: dict[str, dict[str, Any]]
    homes: dict[str, dict[str, Any]] = field(default_factory=dict)
    raids: dict[str, dict[str, Any]] = field(default_factory=dict)
    workplaces: dict[str, dict[str, Any]] = field(default_factory=dict)
    counties: dict[str, dict[str, Any]] = field(default_factory=dict)
    areas: dict[str, dict[str, Any]] = field(default_factory=dict)
    area_rules: dict[str, dict[str, Any]] = field(default_factory=dict)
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


def _read(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return _norm(yaml.safe_load(fh))


def _layer_files(layer: Path, name: str) -> list[Path]:
    files = []
    if (layer / f"{name}.yaml").is_file():
        files.append(layer / f"{name}.yaml")
    if (layer / name).is_dir():
        files.extend(sorted((layer / name).glob("*.yaml")))
    return files


def layers(seed_dir: Path) -> list[tuple[str | None, Path]]:
    """National first, then each area, as (area id or None, folder)."""
    out: list[tuple[str | None, Path]] = [(None, seed_dir / "national")]
    areas = seed_dir / "areas"
    if areas.is_dir():
        out.extend((p.name, p) for p in sorted(areas.iterdir()) if (p / "area.yaml").is_file())
    return out


def load_yaml(seed_dir: Path | str = SEED_DIR) -> KB:
    seed_dir = Path(seed_dir)
    merged: dict[str, dict[str, dict[str, Any]]] = {name: {} for name in LISTS}
    errors: list[str] = []
    rules: dict[str, Any] = {}
    areas: dict[str, dict[str, Any]] = {}
    area_rules: dict[str, dict[str, Any]] = {}
    for area_id, layer in layers(seed_dir):
        where = f"areas/{area_id}" if area_id else "national"
        if area_id:
            area = _read(layer / "area.yaml")
            area["id"] = area_id
            areas[area_id] = area
        for name in LISTS:
            for path in _layer_files(layer, name):
                for row in _read(path) or []:
                    rid = row.get("id")
                    if not rid:
                        errors.append(f"{where}/{path.name}: a {name} record has no id")
                        continue
                    if rid in merged[name]:
                        errors.append(f"{where}/{path.name}: duplicate {name} id {rid}")
                        continue
                    if area_id and name in ("places", "raids"):
                        row.setdefault("area", area_id)
                    merged[name][rid] = row
        if (layer / "rules.yaml").is_file():
            doc = _read(layer / "rules.yaml")
            if area_id:
                area_rules[area_id] = doc
            else:
                rules = doc
    kb = KB(rules=rules, areas=areas, area_rules=area_rules, **merged)
    prepare(kb)
    kb.errors = errors + validate(kb)
    return kb


# ------------------------------------------------------------------ raids
def raid_odds(raid: dict[str, Any]) -> dict[str, float]:
    """Area-wide odds from a raid's losses and the population at risk."""
    pop = raid["population"]
    killed = round(raid.get("killed", 0) / pop, 5)
    injured = round(raid.get("injured", 0) / pop, 5)
    bombed = round(raid.get("bombed_out", 0) / pop, 5)
    return {"unharmed": round(1 - killed - injured - bombed, 5), "injured": injured,
            "bombed_out": bombed, "killed": killed}


def _num(n: int) -> str:
    return f"{n:,}"


def raid_basis(raid: dict[str, Any]) -> str:
    parts = [f"{_num(raid['killed'])} killed"]
    if raid.get("injured"):
        parts.append(f"{_num(raid['injured'])} injured")
    if raid.get("bombed_out"):
        parts.append(f"{_num(raid['bombed_out'])} made homeless")
    text = (f"Area-wide odds: {', '.join(parts[:-1]) + ' and ' + parts[-1] if len(parts) > 1 else parts[0]}"
            f" out of about {_num(raid['population'])} people ({raid['population_note']}).")
    if not raid.get("injured"):
        text += " No count of the injured was found, so fate never picks that outcome here."
    if not raid.get("bombed_out"):
        text += " No count of people bombed out was found, so fate never picks that outcome here."
    text += (" Someone living near where the bombs fell faced far higher odds, and someone on "
             "the edge of town far lower.")
    if raid.get("odds_note"):
        text += " " + raid["odds_note"]
    return text


REMEMBERED_CIVILIANS = (
    "Civilians killed by enemy action are listed in the Civilian War Dead Roll of the "
    "Commonwealth War Graves Commission, which records each person by the town where they died."
)


def prepare(kb: KB) -> None:
    """Build a fork chapter for each raid that does not point at a hand-written one."""
    for rid, raid in kb.raids.items():
        if raid.get("chapter"):
            continue
        if "population" not in raid or "killed" not in raid:
            continue  # validate() reports it
        cid = f"raid_{rid}"
        raid["chapter"] = cid
        kb.chapters[cid] = {
            "id": cid,
            "title": raid["title"],
            "date": raid["date"],
            "date_label": raid["date_label"],
            "place_name": raid["place_name"],
            "lat": raid["lat"],
            "lon": raid["lon"],
            "text": raid["text"],
            "images": raid.get("images", ["img_bomb_damage"]),
            "sources": raid["sources"],
            "fork": {
                "kind": "raid",
                "event": raid["event"],
                "remembered": raid.get("remembered", REMEMBERED_CIVILIANS),
                "deaths": raid["deaths"],
                "odds_basis": raid_basis(raid),
                "odds_source": raid.get("odds_source", raid["sources"]),
                "odds": raid_odds(raid),
            },
            "generated": True,
        }


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat, dlon = rlat2 - rlat1, math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


# --------------------------------------------------------------- validate
def _is_date(value: Any) -> bool:
    try:
        dt.date.fromisoformat(str(value)[:10])
        return True
    except ValueError:
        return False


def _date_ok(value: Any) -> bool:
    v = str(value)
    if v in ("join", "fork"):
        return True
    if v.startswith("join+"):
        return v[5:].isdigit()
    return _is_date(v)


def _rules_errors(kb: KB, doc: dict[str, Any], where: str) -> list[str]:
    errors = []
    for rule in doc.get("rules", []):
        for pid in [rule["default"], *rule.get("alternatives", [])]:
            if pid not in TOKENS and pid not in kb.paths:
                errors.append(f"{where} rule {rule.get('sex')} {rule.get('min_age', 0)}+: unknown path {pid}")
    return errors


def validate(kb: KB) -> list[str]:
    """Return a list of problems: dangling ids, bad odds, missing fields."""
    errors: list[str] = []
    for cid, ch in kb.chapters.items():
        for key in ("title", "date", "date_label", "text"):
            if key not in ch:
                errors.append(f"chapter {cid}: missing {key}")
        if "date" in ch and not _date_ok(ch["date"]):
            errors.append(f"chapter {cid}: bad date {ch['date']}")
        for sid in ch.get("sources", []):
            if sid not in kb.sources:
                errors.append(f"chapter {cid}: unknown source {sid}")
        for iid in ch.get("images", []):
            if iid not in kb.images:
                errors.append(f"chapter {cid}: unknown image {iid}")
        for nid in ch.get("ends_with", []):
            if nid not in kb.chapters and nid not in END_TOKENS:
                errors.append(f"chapter {cid}: unknown ending chapter {nid}")
        if ch.get("instead") and ch["instead"] not in kb.chapters:
            errors.append(f"chapter {cid}: unknown instead chapter {ch['instead']}")
        placed = ch.get("at_home") or ch.get("at_work") or ch.get("date") == "fork"
        if not placed and ("lat" not in ch or "lon" not in ch):
            errors.append(f"chapter {cid}: needs lat/lon, at_home or at_work")
        fork = ch.get("fork")
        if fork:
            kind = fork.get("kind")
            if kind not in OUTCOMES:
                errors.append(f"chapter {cid}: unknown fork kind {kind}")
                continue
            odds = fork.get("odds", {})
            if sorted(odds) != sorted(OUTCOMES[kind]):
                errors.append(f"chapter {cid}: odds must cover {OUTCOMES[kind]}")
            if any(v < 0 for v in odds.values()):
                errors.append(f"chapter {cid}: negative odds")
            total = sum(odds.values())
            if abs(total - 1.0) > 0.002:
                errors.append(f"chapter {cid}: odds add up to {total:.4f}, not 1")
            for sid in fork.get("odds_source", []):
                if sid not in kb.sources:
                    errors.append(f"chapter {cid}: unknown odds source {sid}")
            for outcome, oid in (fork.get("outcome_chapters") or {}).items():
                if outcome not in OUTCOMES[kind]:
                    errors.append(f"chapter {cid}: outcome_chapters has unknown outcome {outcome}")
                if oid not in kb.chapters:
                    errors.append(f"chapter {cid}: unknown outcome chapter {oid}")
    for pid, path in kb.paths.items():
        errors += _memories_errors(path, f"path {pid}")
        for key in ("title", "short", "service", "start", "chapters"):
            if key not in path:
                errors.append(f"path {pid}: missing {key}")
        for cid in path.get("chapters", []) + [path.get("late_join_chapter")]:
            if cid and cid not in kb.chapters and cid not in END_TOKENS:
                errors.append(f"path {pid}: unknown chapter {cid}")
        if path.get("home", "until_join") not in ("all", "until_join"):
            errors.append(f"path {pid}: home must be all or until_join")
        if path.get("late_path") and path["late_path"] not in kb.paths:
            errors.append(f"path {pid}: unknown late_path {path['late_path']}")
        if path.get("late_path") and not path.get("closes"):
            errors.append(f"path {pid}: late_path needs closes")
        for kind in path.get("workplace", []):
            if not any(kind == w.get("kind") for w in kb.workplaces.values()):
                errors.append(f"path {pid}: no workplace of kind {kind}")
    errors += _rules_errors(kb, kb.rules, "national")
    for area_id, doc in kb.area_rules.items():
        errors += _rules_errors(kb, doc, f"areas/{area_id}")
    for hid, home in kb.homes.items():
        for cid in home.get("chapters", []) + [home.get("ve"), home.get("after")]:
            if not cid or cid not in kb.chapters:
                errors.append(f"home {hid}: unknown chapter {cid}")
    if "uk" not in kb.homes:
        errors.append("homes: the national home front 'uk' is missing")
    for rid, raid in kb.raids.items():
        cid = raid.get("chapter")
        if not cid:
            errors.append(f"raid {rid}: needs population and killed, or a chapter")
        elif cid not in kb.chapters or not kb.chapters[cid].get("fork"):
            errors.append(f"raid {rid}: chapter {cid} is missing or has no fork")
        for key in ("lat", "lon", "radius_km"):
            if key not in raid:
                errors.append(f"raid {rid}: missing {key}")
    for wid, work in kb.workplaces.items():
        for key in ("name", "kind", "lat", "lon", "sources"):
            if key not in work:
                errors.append(f"workplace {wid}: missing {key}")
        for sid in work.get("sources", []):
            if sid not in kb.sources:
                errors.append(f"workplace {wid}: unknown source {sid}")
    for cid, county in kb.counties.items():
        errors += _memories_errors(county, f"county {cid}")
        if county.get("nation") not in NATIONS:
            errors.append(f"county {cid}: unknown nation {county.get('nation')}")
        if county.get("army") not in kb.paths:
            errors.append(f"county {cid}: unknown army path {county.get('army')}")
    for aid, area in kb.areas.items():
        errors += _memories_errors(area, f"area {aid}")
        if area.get("centre") not in kb.places:
            errors.append(f"area {aid}: unknown centre {area.get('centre')}")
        if area.get("home") not in kb.homes:
            errors.append(f"area {aid}: unknown home {area.get('home')}")
    for place in kb.places.values():
        if place.get("county") not in kb.counties:
            errors.append(f"place {place['id']}: unknown county {place.get('county')}")
        if place.get("local_unit") and place["local_unit"] not in kb.paths:
            errors.append(f"place {place['id']}: unknown local_unit {place['local_unit']}")
        if place.get("area") and place["area"] not in kb.areas:
            errors.append(f"place {place['id']}: unknown area {place['area']}")
    for iid, img in kb.images.items():
        for key in ("commons_file", "caption", "credit"):
            if key not in img:
                errors.append(f"image {iid}: missing {key}")
    return errors
