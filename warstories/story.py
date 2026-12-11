"""Turn a profile (place, age, sex) and the reader's choices into a story.

The story is a list of chapters from the knowledge base. It stops at the next
fork (a battle or air raid where many died) until the reader picks an outcome,
or lets fate pick one weighted by the real losses.
"""

from __future__ import annotations

import datetime as dt
import math
import string
from typing import Any

from .kb import KB, OUTCOMES

OUTCOME_LABELS = {
    "survived": "Come through it",
    "wounded": "Wounded",
    "prisoner": "Taken prisoner",
    "killed": "Killed",
    "unharmed": "Unharmed",
    "injured": "Injured",
    "bombed_out": "Bombed out of home",
}
OUTCOME_CHAPTERS = {
    ("battle", "wounded"): "out_battle_wounded",
    ("battle", "prisoner"): "out_battle_pow",
    ("battle", "killed"): "out_battle_killed",
    ("raid", "injured"): "out_raid_injured",
    ("raid", "bombed_out"): "out_raid_bombed_out",
    ("raid", "killed"): "out_raid_killed",
}
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
WAR_END_EUROPE = dt.date(1945, 5, 8)


class StoryError(ValueError):
    """The request cannot make a story (bad age, unknown path, ...)."""


def _date(value: str) -> dt.date:
    return dt.date.fromisoformat(value[:10])


def _add_months(day: dt.date, months: int) -> dt.date:
    month = day.month - 1 + months
    return dt.date(day.year + month // 12, month % 12 + 1, 1)


def month_label(day: dt.date) -> str:
    return f"{MONTHS[day.month - 1]} {day.year}"


class _Blank(dict):
    def __missing__(self, key: str) -> str:  # leave unknown placeholders visible
        return "{" + key + "}"


def fill(text: str, values: dict[str, Any]) -> str:
    return string.Formatter().vformat(str(text), (), _Blank(values))


def pick_rule(kb: KB, sex: str, age: int) -> dict[str, Any]:
    for rule in kb.rules["rules"]:
        if rule["sex"] != sex:
            continue
        if age < rule.get("min_age", 0) or age > rule.get("max_age", 200):
            continue
        return rule
    raise StoryError("No path fits that age and sex.")


def path_options(kb: KB, rule: dict[str, Any], place: dict[str, Any]) -> list[str]:
    default = place["local_unit"] if rule["default"] == "local_unit" else rule["default"]
    options = [default] + [p for p in rule.get("alternatives", []) if p != default]
    return options


def _effective_date(ch: dict[str, Any], join: dt.date) -> dt.date:
    return join if ch["date"] == "join" else _date(ch["date"])


def near_centre(kb: KB, place: dict[str, Any]) -> bool:
    centre = kb.places[kb.pilot["centre"]]
    return distance_km(place["lat"], place["lon"], centre["lat"], centre["lon"]) <= kb.pilot.get("local_km", 10)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat, dlon = rlat2 - rlat1, math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def chapter_ids(kb: KB, path: dict[str, Any], rule: dict[str, Any], age: int, sex: str,
                local: bool = True) -> tuple[list[str], dt.date, dt.date, bool]:
    """Pick the chapters for this person: whole path, or home front then a late start."""
    war_start = _date(kb.rules["facts"]["war_start"])
    start = _date(path["start"])
    join = start
    late = False
    join_at = rule.get("join_at_age")
    if join_at and age < join_at:
        turn = dt.date(war_start.year + (join_at - age), war_start.month, 1)
        if turn > start:
            join, late = turn, True

    arrive = join
    if not late:
        ids = list(path["chapters"])
    else:
        if path["service"].startswith("Army"):
            arrive = _add_months(join, kb.rules["facts"]["training_months"])
        home = [c for c in kb.paths["home_civilian"]["chapters"]
                if c not in ("end_ve_newport", "end_after")
                and _date(kb.chapters[c]["date"]) < join]
        later = []
        for cid in path["chapters"]:
            if cid in home or cid == "home_1939" or cid == path["late_join_chapter"]:
                continue
            ch = kb.chapters[cid]
            last = _date(ch.get("until", ch["date"]))
            if cid.startswith("end_") or last >= arrive:
                later.append(cid)
        ids = home + [path["late_join_chapter"]] + later

    ids = [c for c in ids if kb.chapters[c].get("only_sex", sex) == sex]
    if not local:
        ids = [c for c in ids if not kb.chapters[c].get("local_only")]
    home_ids = set(kb.paths["home_civilian"]["chapters"])

    def when(cid: str) -> dt.date:
        day = _effective_date(kb.chapters[cid], join)
        if late and cid not in home_ids and cid != path["late_join_chapter"]:
            day = max(day, arrive)
        return day

    ids.sort(key=lambda c: (c.startswith("end_"), when(c)))
    return ids, join, arrive, late


def age_on(age_1939: int, war_start: dt.date, day: dt.date) -> int:
    return age_1939 + max(0, int((day - war_start).days // 365.25))


def build_story(kb: KB, place: dict[str, Any], age: int, sex: str,
                path_id: str | None = None, choices: list[str] | None = None) -> dict[str, Any]:
    if sex not in ("m", "f"):
        raise StoryError("Choose male or female.")
    if not 0 <= age <= 100:
        raise StoryError("Age in 1939 must be between 0 and 100.")
    choices = list(choices or [])
    rule = pick_rule(kb, sex, age)
    options = path_options(kb, rule, place)
    path_id = path_id if path_id in options else options[0]
    path = kb.paths[path_id]
    war_start = _date(kb.rules["facts"]["war_start"])
    local = near_centre(kb, place)
    ids, join, arrive, late = chapter_ids(kb, path, rule, age, sex, local)
    home_ids = set(kb.paths["home_civilian"]["chapters"])

    base = {"town": place["name"], "join_month": month_label(join)}
    out: list[dict[str, Any]] = []
    taken: list[dict[str, Any]] = []
    pending = None
    ended = None
    used_sources: list[str] = []

    def render(cid: str, day: dt.date, extra: dict[str, Any] | None = None,
               where: dict[str, Any] | None = None) -> dict[str, Any]:
        ch = kb.chapters[cid]
        years = age_on(age, war_start, day)
        values = {**base, "age": years, **(extra or {})}
        text = ch.get("text_child") if years < 14 and ch.get("text_child") else ch["text"]
        if ch.get("at_home"):
            lat, lon = place["lat"], place["lon"]
        elif where:
            lat, lon = where["lat"], where["lon"]
        else:
            lat, lon = ch["lat"], ch["lon"]
        for sid in ch.get("sources", []):
            if sid not in used_sources:
                used_sources.append(sid)
        return {
            "id": cid,
            "title": fill(ch["title"], values),
            "date": day.isoformat(),
            "date_label": fill(ch["date_label"], values),
            "place_name": fill(ch.get("place_name", ""), values),
            "lat": lat,
            "lon": lon,
            "age": years,
            "text": " ".join(fill(text, values).split()),
            "images": [kb.images[i] for i in ch.get("images", [])],
            "sources": [kb.sources[s] for s in ch.get("sources", [])],
        }

    fork_index = 0
    for cid in ids:
        ch = kb.chapters[cid]
        day = _effective_date(ch, join)
        if late and cid not in home_ids and cid != path["late_join_chapter"]:
            day = max(day, arrive)
        rendered = render(cid, day)
        out.append(rendered)
        fork = ch.get("fork")
        if not fork:
            continue
        kinds = OUTCOMES[fork["kind"]]
        if fork_index >= len(choices):
            pending = {
                "chapter": cid,
                "index": fork_index,
                "kind": fork["kind"],
                "event": fork["event"],
                "deaths": fork.get("deaths"),
                "odds_basis": " ".join(fork["odds_basis"].split()),
                "odds_sources": [kb.sources[s] for s in fork.get("odds_source", [])],
                "outcomes": [{"id": k, "label": OUTCOME_LABELS[k], "odds": fork["odds"][k]}
                             for k in kinds],
            }
            for sid in fork.get("odds_source", []):
                if sid not in used_sources:
                    used_sources.append(sid)
            break
        choice = choices[fork_index]
        if choice not in kinds:
            raise StoryError(f"'{choice}' is not an outcome of {fork['event']}.")
        taken.append({"chapter": cid, "index": fork_index, "event": fork["event"],
                      "title": rendered["title"], "date_label": rendered["date_label"],
                      "outcome": choice, "label": OUTCOME_LABELS[choice]})
        fork_index += 1
        rendered["outcome"] = OUTCOME_LABELS[choice]
        out_id = OUTCOME_CHAPTERS.get((fork["kind"], choice))
        if not out_id:
            continue
        extra = {"event": fork["event"],
                 "remembered": " ".join(fork.get("remembered", "").split()),
                 "fork_date": rendered["date_label"], "fork_place": rendered["place_name"]}
        out.append(render(out_id, day, extra, where={"lat": rendered["lat"], "lon": rendered["lon"]}))
        out_ch = kb.chapters[out_id]
        if out_ch.get("continues"):
            continue
        for end_id in out_ch.get("ends_with", []):
            end_day = _date(kb.chapters[end_id]["date"])
            out.append(render(end_id, max(end_day, day)))
        ended = choice
        break

    if len(choices) > fork_index and pending is None and ended is None:
        # extra choices after the last fork are ignored
        choices = choices[:fork_index]

    alternatives = [{"id": p, "title": kb.paths[p]["title"], "short": kb.paths[p]["short"]}
                    for p in options]
    return {
        "profile": {"place": place["name"], "place_id": place["id"], "age": age, "sex": sex,
                    "local": local},
        "path": {"id": path_id, "title": path["title"], "short": path["short"],
                 "service": path["service"], "why": " ".join(rule["why"].split()),
                 "late_join": month_label(join) if late else None},
        "alternatives": alternatives,
        "chapters": out,
        "pending_fork": pending,
        "taken": taken,
        "ended": ended,
        "complete": pending is None,
        "assumptions": kb.rules["facts"]["assumptions"],
        "sources": [kb.sources[s] for s in used_sources],
    }
