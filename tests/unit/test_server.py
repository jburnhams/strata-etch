from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient
from sample import Sample
from strata_python.testing import assert_openapi_current

from etch import __version__, db
from etch.importer import import_flashtap
from etch.server import app as server_app
from etch.server.app import create_app

OPENAPI = Path(__file__).parents[2] / "web" / "openapi.json"


def test_the_committed_schema_is_what_the_server_answers():
    # The web app's types are generated from this file (web/src/api.generated.ts); a route change without
    # `./etch openapi` (then `npm run api-types` in web/) fails here, before the types drift from the server.
    assert_openapi_current(create_app, OPENAPI)


def test_landing_page_and_built_static_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, db_env: str):
    monkeypatch.setattr(server_app, "STATIC", str(tmp_path / "no_static"))
    with TestClient(create_app()) as c:
        assert "Etch" in c.get("/").text
        assert c.get("/api/health").json()["ok"] is True

    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<h1>built react app</h1>", encoding="utf8")
    (static / "assets" / "main.js").write_text("console.log(1)", encoding="utf8")
    monkeypatch.setattr(server_app, "STATIC", str(static))
    with TestClient(create_app()) as c:
        assert c.get("/").text == '<base href="./"><h1>built react app</h1>'
        assert "console.log(1)" in c.get("/assets/main.js").text
        assert '<base href="../">' in c.get("/requests/2026").text  # one level down: one step back up
        assert c.get("/api/nope").json() == {"detail": "no such endpoint"}


@pytest.fixture
def loaded(client: TestClient, sample: Sample) -> TestClient:
    """The API over the database the server opens (`db_env`'s), holding the sample import."""
    with db.session() as s:
        import_flashtap(s, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
    return client


def test_the_library_is_searched_paged_and_filtered(loaded: TestClient):
    page = loaded.get("/api/pictures", params={"q": "pet", "limit": 1}).json()
    assert ([p["name"] for p in page["items"]], page["next"]) == (["cat"], "1")
    assert page["items"][0] == {
        "id": 1,
        "name": "cat",
        "category": "animals-nature",
        "heading": "",
        "subject_group": "",
        "look": "noto",
        "status": "approved",
        "origin": "imported",
    }
    rest = loaded.get("/api/pictures", params={"q": "pet", "after": page["next"]}).json()
    assert [p["name"] for p in rest["items"]] == ["dog"]
    assert [p["name"] for p in loaded.get("/api/pictures", params={"look": "lucide"}).json()["items"]] == ["pine tree"]
    assert loaded.get("/api/pictures", params={"status": "bad"}).status_code == 400
    assert loaded.get("/api/pictures", params={"limit": 0}).status_code == 422
    facets = loaded.get("/api/pictures/facets").json()
    assert (facets["total"], [c["name"] for c in facets["looks"]]) == (5, ["lucide", "noto"])


def test_a_picture_is_read_approved_unapproved_and_served_as_svg_and_png(loaded: TestClient):
    d = loaded.get("/api/pictures/1").json()
    assert (d["name"], d["look_title"], d["licence"], d["status"]) == (
        "cat",
        "Noto colour emoji",
        "Apache-2.0",
        "approved",
    )
    assert loaded.post("/api/pictures/1/unapprove").json()["status"] == "candidate"
    assert loaded.get("/api/pictures", params={"status": "candidate"}).json()["items"][0]["id"] == 1
    assert loaded.post("/api/pictures/1/approve").json()["status"] == "approved"

    svg = loaded.get("/api/pictures/1/svg")
    assert (svg.headers["content-type"], svg.text.startswith("<svg")) == ("image/svg+xml", True)
    assert "immutable" in svg.headers["cache-control"]
    png = loaded.get("/api/pictures/1/png", params={"size": 48})
    assert (png.headers["content-type"], png.content[:4]) == ("image/png", b"\x89PNG")
    assert loaded.get("/api/pictures/1/png", params={"size": 9}).status_code == 400
    missing = loaded.get("/api/pictures/99")
    assert (missing.status_code, missing.json()["detail"]) == (404, "There is no picture 99.")
    assert loaded.post("/api/pictures/99/approve").status_code == 404
    assert loaded.get("/api/pictures/99/svg").status_code == 404


def test_requests_are_made_listed_answered_and_removed(loaded: TestClient):
    r = loaded.post("/api/requests", json={"name": "cat", "note": "farm"}).json()
    assert (r["state"], r["picture_id"], r["note"]) == ("answered", 1, "farm")
    assert loaded.post("/api/requests", json={"name": "unicorn"}).json()["state"] == "open"
    refused = loaded.post("/api/requests", json={"name": " "})
    assert (refused.status_code, refused.json()["detail"]) == (400, "Say what the picture should show.")
    page = loaded.get("/api/requests", params={"limit": 1}).json()
    assert ([x["name"] for x in page["items"]], page["next"]) == (["unicorn"], "2")
    assert loaded.delete("/api/requests/2").json()["name"] == "unicorn"
    assert loaded.delete("/api/requests/2").status_code == 404


def test_the_system_page_counts_pictures_and_requests_and_settings_roundtrip(loaded: TestClient):
    loaded.post("/api/requests", json={"name": "cat"})
    loaded.post("/api/pictures/1/unapprove")
    s = loaded.get("/api/system").json()
    assert (s["version"], s["pictures"], s["approved"], s["requests"]) == (__version__, 5, 4, 1)
    (home,) = s["folders"]
    assert home["name"] == "home"
    assert home["total_bytes"] >= home["free_bytes"] > 0
    assert s["home_bytes"] >= 0

    assert loaded.get("/api/settings").json() == {"default_look": "noto", "close_distance": "0.3"}
    assert loaded.put("/api/settings", json={"default_look": "  "}).status_code == 400
    assert loaded.put("/api/settings", json={"default_look": "lucide"}).json() == {
        "default_look": "lucide",
        "close_distance": "0.3",
    }


def test_server_main_runs_uvicorn_on_the_apps_port(monkeypatch: pytest.MonkeyPatch):
    runs: list[tuple[str, int, str]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port, log_level: runs.append((host, port, log_level)))
    server_app.main([])
    assert runs == [("127.0.0.1", 8375, "warning")]
