"""Turn a profile (place, age, sex) and the reader's choices into a story.

The story is a list of chapters from the knowledge base, made of two strands
merged by date:

  home      the home-front chapters for the reader's town (national, or an area's
            own), plus the air raids near it. A reader is at home until they join
            a service, or all war long on a home path such as war work.
  service   the chapters of the path they follow (an Army division, the RAF, the
            Navy, a factory, ...).

It stops at the next fork (a battle or air raid where many died) until the
reader picks an outcome, or lets fate pick one weighted by the real losses.
"""

from __future__ import annotations

import datetime as dt
import string
from typing import Any

from .kb import END_TOKENS, KB, NATIONS, OUTCOMES, PEOPLES_WAR, distance_km

__all__ = ["StoryError", "build_story", "context", "distance_km"]

OUTCOME_LABELS = {
    "survived": "Come through it",
    "wounded": "Wounded",
    "prisoner": "Taken prisoner",
    "killed": "Killed",
    "unharmed": "Unharmed",
    "injured": "Injured",
    "bombed_out": "Bombed out of home",
}
KIND_LABELS = {("captivity", "survived"): "Survive captivity",
               ("captivity", "killed"): "Die in captivity"}
OUTCOME_CHAPTERS = {
    ("battle", "wounded"): "out_battle_wounded",
    ("battle", "prisoner"): "out_battle_pow",
    ("battle", "killed"): "out_battle_killed",
    ("raid", "injured"): "out_raid_injured",
    ("raid", "bombed_out"): "out_raid_bombed_out",
    ("raid", "killed"): "out_raid_killed",
    ("captivity", "killed"): "out_captivity_died",
}
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
FAR_KM = 40


class StoryError(ValueError):
    """The request cannot make a story (bad age, unknown path, ...)."""


def _date(value: str) -> dt.date:
    return dt.date.fromisoformat(str(value)[:10])


def _add_months(day: dt.date, months: int) -> dt.date:
    month = day.month - 1 + months
    return dt.date(day.year + month // 12, month % 12 + 1, 1)


def month_label(day: dt.date) -> str:
    return f"{MONTHS[day.month - 1]} {day.year}"


def label(kind: str, outcome: str) -> str:
    return KIND_LABELS.get((kind, outcome), OUTCOME_LABELS[outcome])


class _Blank(dict):
    def __missing__(self, key: str) -> str:  # leave unknown placeholders visible
        return "{" + key + "}"


def fill(text: str, values: dict[str, Any]) -> str:
    return string.Formatter().vformat(str(text), (), _Blank(values))


OTHER_PATH_WHY = "This is one of the other paths open to someone of your age in 1939."


def is_end(cid: str) -> bool:
    return cid.startswith("end_")


# ---------------------------------------------------------------- context
def context(kb: KB, place: dict[str, Any]) -> dict[str, Any]:
    """Everything about the reader's town that the story needs."""
    county = kb.counties.get(place.get("county"), {})
    nation = place.get("nation") or county.get("nation", "england")
    area = kb.areas.get(place.get("area") or "")
    home = kb.homes[area["home"]] if area else kb.homes["uk"]
    rules = kb.area_rules.get(area["id"]) if area else None
    return {"place": place, "county": county, "nation": nation, "area": area,
            "home": home, "rules": rules or kb.rules}


def _fits(kb: KB, ctx: dict[str, Any], item: dict[str, Any]) -> bool:
    """Chapter or path filters: nations, not_nations, requires (county flags)."""
    if item.get("nations") and ctx["nation"] not in item["nations"]:
        return False
    if ctx["nation"] in item.get("not_nations", []):
        return False
    for flag in item.get("requires", []):
        if not ctx["county"].get(flag):
            return False
    return True


def pick_rule(ctx: dict[str, Any], sex: str, age: int) -> dict[str, Any]:
    for rule in ctx["rules"]["rules"]:
        if rule["sex"] != sex:
            continue
        if age < rule.get("min_age", 0) or age > rule.get("max_age", 200):
            continue
        if rule.get("nations") and ctx["nation"] not in rule["nations"]:
            continue
        return rule
    raise StoryError("No path fits that age and sex.")


def _resolve(ctx: dict[str, Any], pid: str) -> str:
    if pid == "local_unit":
        return ctx["place"].get("local_unit") or ctx["county"].get("army") or "home_civilian"
    return pid


def path_options(kb: KB, ctx: dict[str, Any], rule: dict[str, Any], age: int) -> list[str]:
    options: list[str] = []
    for pid in [rule["default"], *rule.get("alternatives", [])]:
        pid = _resolve(ctx, pid)
        path = kb.paths.get(pid)
        if not path or pid in options or not _fits(kb, ctx, path):
            continue
        lo, hi = path.get("ages", [0, 200])
        if not lo <= age <= hi:
            continue
        options.append(pid)
    if not options:
        raise StoryError("No path fits that age and sex here.")
    return options


def _effective(ch: dict[str, Any], join: dt.date) -> dt.date:
    d = str(ch["date"])
    if d == "join":
        return join
    if d.startswith("join+"):
        return _add_months(join, int(d[5:]))
    return _date(d)


def nearest_workplace(kb: KB, ctx: dict[str, Any], kinds: list[str]) -> tuple[dict[str, Any], float]:
    place = ctx["place"]
    ni = ctx["nation"] == "northern_ireland"
    best = None
    for work in kb.workplaces.values():
        if work["kind"] not in kinds:
            continue
        if (work.get("nation") == "northern_ireland") != ni:
            continue  # the sea is in the way
        km = distance_km(place["lat"], place["lon"], work["lat"], work["lon"])
        if best is None or km < best[1]:
            best = (work, km)
    if best is None:
        raise StoryError("No workplace fits this path here.")
    return best


def plan(kb: KB, ctx: dict[str, Any], path: dict[str, Any], rule: dict[str, Any],
         age: int, sex: str) -> dict[str, Any]:
    """Choose the chapter ids for this person, with join and arrival dates."""
    facts = kb.rules["facts"]
    war_start = _date(facts["war_start"])
    start = _date(path["start"])
    join, late = start, False
    join_at = rule.get("join_at_age")
    if join_at and age < join_at:
        turn = dt.date(war_start.year + (join_at - age), war_start.month, 1)
        if turn > start:
            join, late = turn, True
    arrive = join
    if late and path["service"].startswith("Army"):
        arrive = _add_months(join, path.get("training_months", facts["training_months"]))
    switched = None
    if late and path.get("late_path") and arrive > _date(path["closes"]):
        switched = path
        path = kb.paths[path["late_path"]]
        if late and path["service"].startswith("Army"):
            arrive = _add_months(join, path.get("training_months", facts["training_months"]))

    home = ctx["home"]
    ends = {tok: home[key] for tok, key in END_TOKENS.items()}

    # service strand
    service: list[str] = []
    dropped_for_latest: list[str] = []
    for cid in path["chapters"]:
        cid = ends.get(cid, cid)
        ch = kb.chapters[cid]
        if late and not is_end(cid) and not str(ch["date"]).startswith("join"):
            last = _date(ch.get("until", ch["date"]))
            if last < arrive:
                continue
        if ch.get("latest") and _effective(ch, join) > _date(ch["latest"]):
            if ch.get("instead"):
                dropped_for_latest.append(ch["instead"])
            continue
        service.append(cid)
    service += dropped_for_latest
    if late:
        lj = (switched or path).get("late_join_chapter") or path.get("late_join_chapter")
        if lj and lj not in service:
            service.insert(0, lj)

    # home strand: at home until they leave, or all war on a home path
    until = None if path.get("home") == "all" else join
    home_ids = []
    for i, cid in enumerate(home["chapters"]):
        if i == 0 or until is None or _date(kb.chapters[cid]["date"]) < until:
            home_ids.append(cid)
    place = ctx["place"]
    for raid in kb.raids.values():
        if raid.get("area") and raid["area"] != place.get("area"):
            continue
        if distance_km(place["lat"], place["lon"], raid["lat"], raid["lon"]) > raid["radius_km"]:
            continue
        cid = raid["chapter"]
        if until is None or _date(kb.chapters[cid]["date"]) < until:
            home_ids.append(cid)

    ids: list[str] = []
    for cid in home_ids + service:
        ch = kb.chapters[cid]
        if cid in ids or ch.get("only_sex", sex) != sex or not _fits(kb, ctx, ch):
            continue
        ids.append(cid)
    home_set = set(home_ids)
    lj_id = (switched or path).get("late_join_chapter")

    def when(cid: str) -> dt.date:
        day = _effective(kb.chapters[cid], join)
        if late and cid not in home_set and cid != lj_id and not str(kb.chapters[cid]["date"]).startswith("join"):
            day = max(day, arrive)
        return day

    ids.sort(key=lambda c: (is_end(c), c == ends["@after"], when(c)))
    return {"ids": ids, "join": join, "arrive": arrive, "late": late, "path": path,
            "switched": switched, "when": when}


def age_on(age_1939: int, war_start: dt.date, day: dt.date) -> int:
    return age_1939 + max(0, int((day - war_start).days // 365.25))


def memories(ctx: dict[str, Any], paths: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Links to People's War pages for this story: its paths, area and county.

    Only links, so the stories stay with the people who wrote them.
    The archive's own front page always comes last.
    """
    links: list[dict[str, str]] = []
    for item in [*paths, ctx["area"] or {}, ctx["county"]]:
        for link in item.get("memories") or []:
            if link["url"] not in (l["url"] for l in links):
                links.append({"title": link["title"], "url": link["url"]})
    links.append({"title": "BBC WW2 People's War: browse the whole archive",
                  "url": PEOPLES_WAR + "categories/"})
    return links


def coverage(ctx: dict[str, Any]) -> dict[str, Any]:
    if ctx["area"]:
        return {"level": "area", "name": ctx["area"]["name"]}
    return {"level": "national", "name": NATIONS[ctx["nation"]]}


# Branches of service a reader can ask for on the form, matched on a path's
# "service" field. "Army" also matches "Army (Royal Artillery from 1940)".
SERVICES = {
    "army": ("Army", "Army"), "raf": ("RAF", "RAF"), "navy": ("Royal Navy", "Royal Navy"),
    "ats": ("ATS", "ATS"), "waaf": ("WAAF", "WAAF"), "wrns": ("WRNS", "WRNS"),
    "land_army": ("Women's Land Army", "Women's Land Army"),
    "war_work": ("War work", "War work"), "mining": ("Coal mining", "Coal mining"),
    "home": ("Civilian", "The home front"),
}


def branch_of(path: dict[str, Any]) -> str | None:
    for key, (prefix, _label) in SERVICES.items():
        if path["service"].startswith(prefix):
            return key
    return None


def build_story(kb: KB, place: dict[str, Any], age: int, sex: str,
                path_id: str | None = None, choices: list[str] | None = None,
                service: str | None = None) -> dict[str, Any]:
    if sex not in ("m", "f"):
        raise StoryError("Choose male or female.")
    if not 0 <= age <= 100:
        raise StoryError("Age in 1939 must be between 0 and 100.")
    choices = list(choices or [])
    ctx = context(kb, place)
    rule = pick_rule(ctx, sex, age)
    options = path_options(kb, ctx, rule, age)
    service_note = None
    if path_id not in options and service in SERVICES:
        matches = [pid for pid in options if branch_of(kb.paths[pid]) == service]
        if matches:
            path_id = matches[0]
        else:
            service_note = (f"The {SERVICES[service][1]} was not a likely path for someone like "
                            "you, so this is the most likely one instead.")
    path_id = path_id if path_id in options else options[0]
    chosen = kb.paths[path_id]
    p = plan(kb, ctx, chosen, rule, age, sex)
    path, join, late, when = p["path"], p["join"], p["late"], p["when"]
    war_start = _date(kb.rules["facts"]["war_start"])
    county = ctx["county"]

    base = {"town": place["name"], "county": county.get("name", ""),
            "nation": NATIONS[ctx["nation"]], "join_month": month_label(join),
            **(chosen.get("vars") or {}), **(path.get("vars") or {})}
    work = None
    if path.get("workplace"):
        work, km = nearest_workplace(kb, ctx, path["workplace"])
        far = km > FAR_KM
        base.update({
            "workplace": work["name"], "workplace_place": work.get("place_name", work["name"]),
            "workplace_what": work.get("what", ""),
            "workplace_far": (f" It was about {km:.0f} km from home, so you lived in lodgings or a "
                              f"hostel near the work." if far else ""),
        })
    out: list[dict[str, Any]] = []
    taken: list[dict[str, Any]] = []
    pending = None
    ended = None
    used_sources: list[str] = []

    def use(sids: list[str]) -> None:
        for sid in sids:
            if sid not in used_sources:
                used_sources.append(sid)

    def render(cid: str, day: dt.date, extra: dict[str, Any] | None = None,
               where: dict[str, Any] | None = None) -> dict[str, Any]:
        ch = kb.chapters[cid]
        years = age_on(age, war_start, day)
        values = {**base, "age": years, **(extra or {})}
        text = ch.get("text_child") if years < 14 and ch.get("text_child") else ch["text"]
        if ch.get("at_home"):
            lat, lon = place["lat"], place["lon"]
        elif ch.get("at_work") and work:
            lat, lon = work["lat"], work["lon"]
        elif where:
            lat, lon = where["lat"], where["lon"]
        else:
            lat, lon = ch["lat"], ch["lon"]
        sources = list(ch.get("sources", []))
        if ch.get("at_work") and work:
            sources += [s for s in work["sources"] if s not in sources]
        use(sources)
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
            "sources": [kb.sources[s] for s in sources],
        }

    ends = {tok: ctx["home"][key] for tok, key in END_TOKENS.items()}
    fork_index = 0
    for cid in p["ids"]:
        ch = kb.chapters[cid]
        day = when(cid)
        rendered = render(cid, day)
        out.append(rendered)
        fork = ch.get("fork")
        if not fork:
            continue
        kind = fork["kind"]
        kinds = OUTCOMES[kind]
        if fork_index >= len(choices):
            pending = {
                "chapter": cid,
                "index": fork_index,
                "kind": kind,
                "event": fork["event"],
                "deaths": fork.get("deaths"),
                "odds_basis": " ".join(fork["odds_basis"].split()),
                "odds_sources": [kb.sources[s] for s in fork.get("odds_source", [])],
                "outcomes": [{"id": k, "label": label(kind, k), "odds": fork["odds"][k]}
                             for k in kinds if fork["odds"][k] > 0],
            }
            use(fork.get("odds_source", []))
            break
        choice = choices[fork_index]
        if choice not in kinds or fork["odds"][choice] <= 0:
            raise StoryError(f"'{choice}' is not an outcome of {fork['event']}.")
        taken.append({"chapter": cid, "index": fork_index, "event": fork["event"],
                      "title": rendered["title"], "date_label": rendered["date_label"],
                      "outcome": choice, "label": label(kind, choice)})
        fork_index += 1
        rendered["outcome"] = label(kind, choice)
        out_id = (fork.get("outcome_chapters") or {}).get(choice) or OUTCOME_CHAPTERS.get((kind, choice))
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
            end_id = ends.get(end_id, end_id)
            end_day = _effective(kb.chapters[end_id], join) if kb.chapters[end_id]["date"] != "fork" else day
            out.append(render(end_id, max(end_day, day)))
        ended = choice
        break

    def alt_title(pid: str) -> str:
        alt = kb.paths[pid]
        names = dict(base)
        if alt.get("workplace"):
            names["workplace"] = nearest_workplace(kb, ctx, alt["workplace"])[0]["name"]
        return fill(alt["title"], names)

    alternatives = [{"id": pid, "title": alt_title(pid), "short": kb.paths[pid]["short"],
                     "branch": branch_of(kb.paths[pid])} for pid in options]
    if path_id == options[0]:
        why = " ".join(fill(rule["why"], base).split())
        if chosen.get("why"):
            why += " " + " ".join(fill(chosen["why"], base).split())
    else:
        why = " ".join(fill(chosen.get("why") or OTHER_PATH_WHY, base).split())
    if p["switched"]:
        why += " " + " ".join(fill(p["switched"].get("late_note", ""), base).split())
    facts = kb.rules["facts"]
    assumptions = list(facts["assumptions"])
    if ctx["area"]:
        assumptions += (ctx["rules"].get("facts") or {}).get("assumptions", [])
    return {
        "profile": {"place": place["name"], "place_id": place["id"], "age": age, "sex": sex,
                    "county": county.get("name"), "nation": NATIONS[ctx["nation"]],
                    "coverage": coverage(ctx)},
        "path": {"id": path_id, "title": fill(path["title"], base) if not p["switched"]
                 else fill(chosen["title"], base) + ", then " + fill(path["title"], base),
                 "short": path["short"], "service": path["service"], "why": why,
                 "branch": branch_of(chosen), "service_note": service_note,
                 "late_join": month_label(join) if late else None,
                 "records_hint": path.get("records_hint") or chosen.get("records_hint")},
        "alternatives": alternatives,
        "chapters": out,
        "pending_fork": pending,
        "taken": taken,
        "ended": ended,
        "complete": pending is None,
        "assumptions": assumptions,
        "memories": memories(ctx, [chosen, path]),
        "sources": [kb.sources[s] for s in used_sources],
    }
