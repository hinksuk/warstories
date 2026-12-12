from fastapi.testclient import TestClient

from warstories import web


def test_vendor_files_are_served_from_vendor_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    (tmp_path / "leaflet").mkdir()
    (tmp_path / "leaflet" / "leaflet.js").write_text("/* leaflet */")
    mount = next(r for r in web.app.routes if getattr(r, "name", None) == "vendor")
    monkeypatch.setattr(mount.app, "directory", str(tmp_path))
    monkeypatch.setattr(mount.app, "all_directories", [str(tmp_path)])
    client = TestClient(web.app)
    assert client.get("/static/vendor/leaflet/leaflet.js").text == "/* leaflet */"
    assert client.get("/static/style.css").status_code == 200


def test_seed_on_start_does_nothing_without_a_database(monkeypatch):
    monkeypatch.setenv("SEED_ON_START", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(web.app) as client:  # runs the lifespan
        assert client.get("/healthz").json()["ok"]
