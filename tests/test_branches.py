"""Walk every branch of every story, so a YAML edit that breaks one shows up here."""

import pytest

from warstories.kb import distance_km, load_yaml
from warstories.story import build_story

AGES = [8, 15, 19, 22, 30, 45, 60]


@pytest.fixture(scope="module")
def kb():
    return load_yaml()


def sample_places(kb):
    """One town for each mix of county, area and nearby air raids.

    Towns that share all three get the same chapters, so walking one of them
    covers the rest and keeps the test quick with hundreds of towns.
    """
    seen = {}
    for place in kb.places.values():
        raids = tuple(sorted(
            rid for rid, r in kb.raids.items()
            if (not r.get("area") or r["area"] == place.get("area"))
            and distance_km(place["lat"], place["lon"], r["lat"], r["lon"]) <= r["radius_km"]))
        seen.setdefault((place.get("county"), place.get("area"), raids), place)
    return list(seen.values())


def walk(kb, place, age, sex, path, choices=()):
    """Yield every finished story reachable from these choices."""
    s = build_story(kb, place, age, sex, path, list(choices))
    fork = s.get("pending_fork")
    if not fork:
        yield s
        return
    for outcome in fork["outcomes"]:
        yield from walk(kb, place, age, sex, path, (*choices, outcome["id"]))


def test_every_branch_reaches_an_end(kb):
    endings = 0
    for place in sample_places(kb):
        for age in AGES:
            for sex in ("m", "f"):
                first = build_story(kb, place, age, sex)
                for path in [a["id"] for a in first["alternatives"]]:
                    for s in walk(kb, place, age, sex, path):
                        where = f"{place['id']} age {age} {sex} {path} {[t['outcome'] for t in s['taken']]}"
                        assert s["complete"], where
                        assert s["chapters"], where
                        assert all(c.get("text") for c in s["chapters"]), where
                        endings += 1
    assert endings > 0
