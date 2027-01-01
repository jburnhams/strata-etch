from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient
from sample import Sample
from strata_python.testing import assert_openapi_current

from etch import __version__, db, specs
from etch.importer import import_flashtap
from etch.server import app as server_app
from etch.server.app import create_app

OPENAPI = Path(__file__).parents[2] / "web" / "openapi.json"


def test_the_committed_schema_is_what_the_server_answers():
    # The web app's types are generated from this file (web/src/api.generated.ts); a route change without
    # `./etch openapi` (then `npm run api-types` in web/) fails here, before the types drift from the server.
    assert_openapi_current(create_app, OPENAPI)


def test_review_decision_routes_reject_promote_and_read_history(client: TestClient, sample: Sample):
    with db.session() as session:
        import_flashtap(session, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
        spec_record = specs.save_spec(session, "map:uk-countries", specs.PictureSpec(kind="map", labels=["Wales"]))
        pic = specs.put_picture(
            session,
            "map:uk-countries",
            "noto",
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>',
            spec_version=spec_record.version,
            origin="imported",
        )
        pic_id = pic.id
    # No generated art is approved merely through creation; an unknown ID has no history.
    assert client.get(f"/api/pictures/{pic_id}/decisions").json() == []
    assert client.get("/api/pictures/999/decisions").status_code == 404
    blocked = client.post("/api/pictures/1/reject", json={"note": "Approved artwork is not a candidate"})
    assert blocked.status_code == 400
    rejected = client.post(f"/api/pictures/{pic_id}/reject", json={"note": "Labels overlap", "actor": "ignored"})
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    reopened = client.post(f"/api/pictures/{pic_id}/unapprove")
    assert (reopened.status_code, reopened.json()["status"]) == (200, "candidate")
    accepted = client.post(f"/api/pictures/{pic_id}/approve")
    assert (accepted.status_code, accepted.json()["status"]) == (200, "approved")
    history = client.get(f"/api/pictures/{pic_id}/decisions")
    assert history.status_code == 200
    assert [event["status"] for event in history.json()] == ["rejected", "candidate", "approved"]
    assert history.json()[0] == {
        "picture_id": pic_id,
        "status": "rejected",
        "note": "Labels overlap",
        "actor": "operator",
        "created": history.json()[0]["created"],
        "reason": "",
        "told": None,
        "answer": "",
    }
    assert client.get("/api/pictures/1/decisions").json() == []
    long_note = client.post(f"/api/pictures/{pic_id}/reject", json={"note": "x" * 501})
    assert long_note.status_code == 422
    assert client.post(f"/api/pictures/{pic_id}/reject", json={"note": "Already decided"}).status_code == 400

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
        "concept_id": 1,
        "picture_tags": [],
        "preferred": False,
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

    assert loaded.get("/api/settings").json() == {
        "default_look": "noto",
        "cache_gb": "5",
        "texture_size": "2048",
        "texture_mb": "8",
        "agent_url": "",
        "agent_runs_url": "",
        "author_model": "",
        "judge_model": "",
        "quake2_palette": "",
    }
    assert loaded.put("/api/settings", json={"default_look": "  "}).status_code == 400
    assert loaded.put("/api/settings", json={"default_look": "lucide"}).json() == {
        "default_look": "lucide",
        "cache_gb": "5",
        "texture_size": "2048",
        "texture_mb": "8",
        "agent_url": "",
        "agent_runs_url": "",
        "author_model": "",
        "judge_model": "",
        "quake2_palette": "",
    }


def test_server_main_runs_uvicorn_on_the_apps_port(monkeypatch: pytest.MonkeyPatch):
    runs: list[tuple[str, int, str]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port, log_level: runs.append((host, port, log_level)))
    server_app.main([])
    assert runs == [("127.0.0.1", 8376, "warning")]


def test_concept_routes_list_show_prefer_tag_and_answer_by_tag(loaded: TestClient):
    page = loaded.get("/api/concepts", params={"q": "cat"}).json()
    concept = loaded.get(f"/api/concepts/{page['items'][0]['id']}").json()
    assert (concept["name"], [p["id"] for p in concept["pictures"]]) == ("cat", [concept["answer_id"]])
    picture = concept["answer_id"]
    assert loaded.post(f"/api/pictures/{picture}/prefer").json()["pictures"][0]["preferred"] is True
    tagged = loaded.put(f"/api/pictures/{picture}/tags", json={"tags": ["sitting"]}).json()
    assert tagged["pictures"][0]["picture_tags"] == ["sitting"]
    assert loaded.get("/api/v1/pictures/cat/meta", params={"tag": "sitting"}).json()["tags"] == ["sitting"]
    shown = loaded.put(f"/api/pictures/{picture}/shows", json={"colour": "yellow", "doing": "sitting"}).json()
    assert shown["pictures"][0]["shows"] == {
        "colour": "yellow",
        "state": None,
        "part": None,
        "doing": "sitting",
        "things": None,
    }
    assert loaded.get("/api/v1/pictures/cat/meta").json()["shows"]["colour"] == "yellow"
    # a material cannot be seen, and a part needs something broken
    for wrong in ({"material": "wood"}, {"part": "leg"}):
        assert loaded.put(f"/api/pictures/{picture}/shows", json=wrong).status_code == 422
    assert loaded.get("/api/v1/pictures/cat", params={"tag": ["sitting", "asleep"]}).status_code == 404
    assert loaded.get("/api/v1/picture", params={"name": "cat", "tag": "sitting"}).status_code == 200
    assert loaded.get("/api/concepts/9999").status_code == 404


def test_picture_background_transparent_and_white_across_all_routes(loaded: TestClient):
    import io

    from PIL import Image

    from etch import library as lib

    marked_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<rect data-bg="1" width="100" height="100" fill="#ffffff"/>'
        '<circle cx="50" cy="50" r="20" fill="#ff0000"/>'
        "</svg>"
    )
    unmarked_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<rect width="100" height="100" fill="#f1f8ff"/>'
        '<circle cx="50" cy="50" r="20" fill="#0088ff"/>'
        "</svg>"
    )
    with db.session() as s:
        marked = specs.put_picture(
            s, "cat", "noto", marked_svg, source_ref="test:marked-bg", status="approved", origin="imported"
        )
        unmarked = specs.put_picture(
            s, "dog", "noto", unmarked_svg, source_ref="test:unmarked-bg", status="approved", origin="imported"
        )
        marked_id, marked_concept = marked.id, marked.concept_id
        unmarked_id = unmarked.id
        lib.set_status(s, marked_id, "approved")
        lib.set_status(s, unmarked_id, "approved")
        # Confirm direct library helpers preserve white defaults and strip on transparent.
        assert "data-bg" in lib.svg_by_name(s, "cat", "noto")[0]
        assert "data-bg" not in lib.svg_by_name(s, "cat", "noto", background="transparent")[0]
        default_png = Image.open(io.BytesIO(lib.png_by_name(s, "cat", "noto", size=32)[0]))
        trans_png = Image.open(io.BytesIO(lib.png_by_name(s, "cat", "noto", size=32, background="transparent")[0]))
        assert default_png.mode == "RGB"
        assert trans_png.mode == "RGBA"
        assert trans_png.getpixel((0, 0))[3] == 0

    # Default white SVG retains backdrop rect and unchanged ETag; transparent strips it and differentiates ETag.
    white_name = loaded.get("/api/v1/pictures/cat", params={"look": "noto"})
    trans_name = loaded.get("/api/v1/pictures/cat", params={"look": "noto", "background": "transparent"})
    assert white_name.status_code == 200
    assert 'data-bg="1"' in white_name.text
    assert trans_name.status_code == 200
    assert 'data-bg="1"' not in trans_name.text
    assert trans_name.headers["etag"] != white_name.headers["etag"]
    assert trans_name.headers["etag"].endswith(':transparent"')

    # Unmarked full-canvas background rect is also stripped on both SVG and RGBA PNG.
    unmarked_svg_resp = loaded.get(f"/api/pictures/{unmarked_id}/svg", params={"background": "transparent"})
    assert unmarked_svg_resp.status_code == 200
    assert "<rect" not in unmarked_svg_resp.text
    unmarked_png_resp = loaded.get(f"/api/pictures/{unmarked_id}/png", params={"size": 32, "background": "transparent"})
    assert unmarked_png_resp.status_code == 200
    unmarked_img = Image.open(io.BytesIO(unmarked_png_resp.content))
    assert unmarked_img.mode == "RGBA"
    assert unmarked_img.getpixel((0, 0))[3] == 0

    # All 6 routes accept background=transparent/white and reject invalid values with 422.
    routes = [
        (f"/api/pictures/{marked_id}/svg", {}),
        (f"/api/pictures/{marked_id}/png", {"size": 32}),
        ("/api/v1/picture", {"name": "cat", "look": "noto", "format": "png", "size": 32}),
        ("/api/v1/pictures/cat", {"look": "noto", "format": "png", "size": 32}),
        (f"/api/v1/concepts/{marked_concept}/picture", {"look": "noto", "format": "png", "size": 32}),
        (f"/api/v1/instances/{marked_id}/picture", {"format": "png", "size": 32}),
    ]
    for path, params in routes:
        ok_white = loaded.get(path, params={**params, "background": "white"})
        ok_trans = loaded.get(path, params={**params, "background": "transparent"})
        bad = loaded.get(path, params={**params, "background": "checkerboard"})
        assert ok_white.status_code == 200, path
        assert ok_trans.status_code == 200, path
        assert bad.status_code == 422, path
        if path.endswith("/svg"):
            assert 'data-bg="1"' in ok_white.text
            assert 'data-bg="1"' not in ok_trans.text
        else:
            assert Image.open(io.BytesIO(ok_white.content)).mode == "RGB"
            img_t = Image.open(io.BytesIO(ok_trans.content))
            assert img_t.mode == "RGBA"
            assert img_t.getpixel((0, 0))[3] == 0
