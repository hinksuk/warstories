import pytest
from fastapi.testclient import TestClient

from warstories import geo, writer
from warstories.kb import load_yaml
from warstories.story import StoryError, build_story


@pytest.fixture(scope="module")
def kb():
    return load_yaml()


def ids(story):
    return [c["id"] for c in story["chapters"]]


def test_knowledge_base_is_valid(kb):
    assert kb.errors == []


def test_every_chapter_cites_a_source(kb):
    for cid, ch in kb.chapters.items():
        if cid.startswith("out_"):
            continue
        assert ch.get("sources"), f"{cid} has no sources"


def test_young_man_follows_local_battalion_and_stops_at_first_battle(kb):
    s = build_story(kb, kb.places["newport"], 19, "m")
    assert s["path"]["id"] == "mons2"
    assert s["pending_fork"]["chapter"] == "m2_odon_falaise"
    assert [o["id"] for o in s["pending_fork"]["outcomes"]] == ["survived", "wounded", "prisoner", "killed"]


def test_abergavenny_man_gets_3rd_battalion(kb):
    s = build_story(kb, kb.places["abergavenny"], 20, "m")
    assert s["path"]["id"] == "mons3"


def test_killed_ends_the_story(kb):
    s = build_story(kb, kb.places["newport"], 19, "m", "mons2", ["killed"])
    assert ids(s)[-1] == "out_battle_killed"
    assert s["ended"] == "killed" and s["complete"]
    assert "killed in the fighting in Normandy, aged 23" in s["chapters"][-1]["text"]


def test_surviving_every_battle_reaches_hamburg(kb):
    s = build_story(kb, kb.places["newport"], 19, "m", "mons2", ["survived"] * 3)
    assert "m2_hamburg" in ids(s) and s["complete"] and s["ended"] is None
    assert [t["outcome"] for t in s["taken"]] == ["survived"] * 3


def test_wounded_goes_home(kb):
    s = build_story(kb, kb.places["newport"], 19, "m", "mons2", ["survived", "wounded"])
    assert ids(s)[-3:] == ["out_battle_wounded", "end_ve_newport", "end_after"]


def test_raid_injury_continues_the_story(kb):
    s = build_story(kb, kb.places["newport"], 22, "f", None, ["injured", "unharmed"])
    assert s["path"]["id"] == "rof_glascoed"
    assert "out_raid_injured" in ids(s) and ids(s)[-1] == "end_after"


def test_teenager_gets_home_front_then_call_up(kb):
    s = build_story(kb, kb.places["newport"], 15, "m", None, ["unharmed", "unharmed"])
    order = ids(s)
    assert s["path"]["late_join"] == "September 1942"
    assert order.index("raid_1941_07_01") < order.index("callup_army_mons2") < order.index("m2_normandy")
    assert "m2_mobilise" not in order


def test_child_gets_child_text(kb):
    s = build_story(kb, kb.places["newport"], 8, "f")
    assert s["path"]["id"] == "home_civilian"
    assert "your classes" in s["chapters"][1]["text"]


def test_older_man_gets_home_guard_and_factory(kb):
    s = build_story(kb, kb.places["newport"], 45, "m", None, ["unharmed", "unharmed"])
    assert s["path"]["id"] == "rof_newport"
    assert "hg_1940" in ids(s)
    women = build_story(kb, kb.places["newport"], 45, "f", None, ["unharmed", "unharmed"])
    assert "hg_1940" not in ids(women)


def test_raids_are_forks_only_near_newport(kb):
    s = build_story(kb, kb.places["monmouth"], 8, "m")
    assert "raid_1941_07_01" not in ids(s) and s["complete"]


def test_bad_choice_is_rejected(kb):
    with pytest.raises(StoryError):
        build_story(kb, kb.places["newport"], 19, "m", "mons2", ["unharmed"])


def test_unknown_path_falls_back_to_default(kb):
    s = build_story(kb, kb.places["newport"], 19, "m", "not-a-path")
    assert s["path"]["id"] == "mons2"


def test_resolve_gazetteer_and_outside_pilot(kb):
    assert geo.resolve(kb, "pontypool")["place"]["id"] == "pontypool"
    far = geo.resolve(kb, "SW1A 1AA", lookup=lambda q: (51.501, -0.142, "SW1A 1AA"))
    assert far["outside_pilot"] and far["place"]["id"] == "newport"
    near = geo.resolve(kb, "NP4 5XX", lookup=lambda q: (51.70, -3.04, "NP4 5XX"))
    assert near["place"]["id"] == "pontypool"
    missing = geo.resolve(kb, "Nowhere", lookup=lambda q: None)
    assert missing["place"]["id"] == "newport" and missing["note"]


def test_writer_checker_rejects_new_facts():
    facts = "On 31 May 1941 a single German bomber attacked Newport. It killed 23 people."
    good = ("You remember 31 May 1941. A single German bomber came over Newport that day, and "
            "when it had gone, 23 people were dead. The town counted its losses.")
    bad = ("On 31 May 1941 a German bomber attacked Newport and Cardiff, killing 40 people "
           "in the streets near the docks, and the town mourned for weeks afterwards.")
    assert writer.check(facts, good) == []
    problems = writer.check(facts, bad)
    assert "number 40" in problems and "name cardiff" in problems


def test_api_story_and_images(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    from warstories import web

    web._state.clear()
    client = TestClient(web.app)
    assert client.get("/healthz").json()["ok"]
    r = client.get("/api/story", params={"place": "Newport", "age": 22, "sex": "f"})
    assert r.status_code == 200
    body = r.json()
    assert body["path"]["id"] == "rof_glascoed"
    src = body["chapters"][0]["images"][0]["src"]
    redirect = client.get(src, follow_redirects=False)
    assert redirect.status_code == 302 and "commons.wikimedia.org" in redirect.headers["location"]
    assert client.get("/api/story", params={"age": 300, "sex": "m"}).status_code == 422
    assert client.get("/").status_code == 200
