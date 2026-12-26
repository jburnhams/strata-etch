import base64
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient
from strata_python.clients.taxonomy import Near
from strata_python.clients.taxonomy_memory import MemoryTaxonomy
from strata_python.model3d import gltf

from etch import __version__
from etch.server import app as server_app

OPENAPI = Path(__file__).parents[2] / "web" / "openapi.json"


def test_the_library_is_listed_paged_and_filtered(stocked: TestClient):
    page = stocked.get("/api/models", params={"limit": 3}).json()
    assert ([m["name"] for m in page["items"]], page["next"]) == (["carrot", "carrot", "car"], "3")
    assert page["items"][1] == {
        "id": 2,
        "name": "carrot",
        "variant": "chopped",
        "category": "food",
        "status": "approved",
        "pack": "shapes",
    }
    found = stocked.get("/api/models", params={"q": "estate", "category": "vehicle", "pack": "shapes"}).json()
    assert [m["id"] for m in found["items"]] == [4]
    assert stocked.get("/api/models", params={"status": "nonsense"}).status_code == 422
    assert stocked.get("/api/models/facets").json()["categories"] == {"food": 2, "vehicle": 2}


def test_a_models_files_are_kept_for_good(stocked: TestClient):
    glb = stocked.get("/api/models/3/model.glb")
    assert glb.headers["content-type"] == "model/gltf-binary"
    assert "immutable" in glb.headers["cache-control"]
    assert gltf.Glb(glb.content).size == (3, 1, 1)
    still = stocked.get("/api/models/3/still.png")
    assert (still.headers["content-type"], still.content[:4]) == ("image/png", b"\x89PNG")
    missing = stocked.get("/api/models/99/model.glb")
    assert (missing.status_code, missing.json()["detail"]) == (404, "There is no model 99.")


def test_another_app_asks_by_name(stocked: TestClient):
    meta = stocked.get("/api/v1/models/estate car/meta").json()
    assert (meta["id"], meta["name"], meta["variant"], meta["aliases"]) == (
        4,
        "car",
        "estate",
        ["estate car", "motor car"],
    )
    glb = stocked.get("/api/v1/models/carrot/model.glb", params={"variant": "chopped"})
    assert glb.content == stocked.get("/api/models/2/model.glb").content
    assert "immutable" not in glb.headers["cache-control"]  # a name can come to mean another model
    assert stocked.get("/api/v1/models/carrot/still.png").content[:4] == b"\x89PNG"
    gone = stocked.get("/api/v1/models/apple/model.glb")
    assert (gone.status_code, gone.json()["detail"]) == (404, "There is no model of 'apple'.")


def test_a_person_decides(stocked: TestClient):
    def decide(action: str, note: str = ""):
        return stocked.post("/api/models/1/decision", json={"action": action, "note": note})

    refused = decide("reject")
    assert (refused.status_code, refused.json()["detail"]) == (
        400,
        "Only a waiting model can be rejected; this one is approved.",
    )
    assert decide("reopen").json()["status"] == "candidate"
    assert decide("reject", "too dark").json()["decisions"][-1]["note"] == "too dark"
    assert decide("prefer").status_code == 400
    assert decide("reopen").json()["answers"] is False
    assert decide("approve").json()["status"] == "approved"
    assert decide("prefer").json()["preferred"] is True
    assert decide("superseded").status_code == 422


def test_system_settings_and_main(stocked: TestClient, monkeypatch: pytest.MonkeyPatch):
    s = stocked.get("/api/system").json()
    assert (s["version"], s["models"]) == (__version__, 4)
    assert s["home_bytes"] > 4 * 1000
    assert stocked.get("/api/settings").json()["quake2_palette"] == ""

    runs: list[tuple[str, int, str]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port, log_level: runs.append((host, port, log_level)))
    server_app.main(["--host", "127.0.0.1", "--port", "8379"])
    assert runs == [("127.0.0.1", 8379, "warning")]


def test_a_still_has_looks_and_realistic_says_what_it_needs(stocked: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("THREEDEE_BLENDER_PYTHON", raising=False)
    assert stocked.get("/api/models/3/still.png?look=flat").content[:4] == b"\x89PNG"
    assert stocked.get("/api/v1/models/carrot/still.png?look=toon").content[:4] == b"\x89PNG"
    refused = stocked.get("/api/models/3/still.png?look=realistic")
    assert (refused.status_code, "Blender" in refused.json()["detail"]) == (400, True)


def test_match_over_http_answers_and_says_when_meaning_is_away(client: TestClient, taxonomy: MemoryTaxonomy):
    assert client.get("/api/v1/match", params={"name": "anything"}).json() == []
    taxonomy.meaning_down = True
    assert client.get("/api/v1/match", params={"name": "anything"}).status_code == 503


def test_match_over_http_gives_a_hit_and_refuses_what_it_cannot_take(stocked: TestClient, taxonomy: MemoryTaxonomy):
    carrot = stocked.get("/api/v1/models/carrot/meta").json()
    taxonomy.nearby = [Near(carrot["concept_id"], "carrot", 0.2, True)]
    (hit,) = stocked.get("/api/v1/match", params={"name": "orange root", "limit": 1}).json()
    assert (hit["model_id"], hit["distance"], hit["close"]) == (carrot["id"], 0.2, True)
    assert stocked.get("/api/v1/match", params={"name": " "}).status_code == 400
    for bad in ({"name": "x" * 121}, {"name": "x", "limit": 21}, {"name": "x", "limit": 0}):
        assert stocked.get("/api/v1/match", params=bad).status_code == 422


def test_a_run_hands_in_a_model_as_a_candidate_once(stocked: TestClient) -> None:
    approved = stocked.get("/api/models").json()["items"][0]
    glb = stocked.get(f"/api/models/{approved['id']}/model.glb?detail=full").content
    body = {
        "name": "letterbox",
        "category": "home",
        "source": "strata-agent run 7",
        "key": "run-7",
        "glb": base64.b64encode(glb).decode(),
    }
    first = stocked.post("/api/v1/models", json=body)
    assert first.status_code == 200, first.text
    assert stocked.post("/api/v1/models", json=body).json() == first.json()
    made = stocked.get(f"/api/models/{first.json()['id']}").json()
    assert (made["name"], made["status"], made["source"]) == ("letterbox", "candidate", "strata-agent run 7")


def test_a_file_that_is_no_model_is_refused(client: TestClient) -> None:
    body = {"name": "letterbox", "source": "x", "key": "run-8", "glb": base64.b64encode(b"nonsense").decode()}
    assert client.post("/api/v1/models", json=body).status_code == 400
