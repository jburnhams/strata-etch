"""What viewers read is prepared ahead, named by what it is made from, and kept by the browser (`solid/ahead.py`)."""

import base64
import os
from typing import Any

import pytest
from fastapi.testclient import TestClient
from shapes import a_walker
from sqlalchemy.engine import Engine
from strata_python.db.web import database
from strata_python.model3d.looks import light

from etch import cache
from etch.solid import ahead, looks


@pytest.fixture
def walker(client: TestClient) -> int:
    """A model with one move."""
    glb = base64.b64encode(a_walker()).decode()
    body = {"name": "walker", "source": "a test", "key": "walker", "glb": glb}
    return client.post("/api/v1/models", json=body).json()["id"]


def engine_of(client: TestClient) -> Engine:
    return database(client.app).engine()  # type: ignore[arg-type]


def work(client: TestClient) -> int:
    """Do the queued preparing here and now, as the worker would."""
    jobs, done = ahead.queue(engine_of(client)), 0
    while jobs.step({ahead.KIND: ahead.run_job}) is not None:
        done += 1
    return done


def viewed(client: TestClient, model: int) -> dict[str, str]:
    return client.get(f"/api/v1/models/{model}/viewed").json()


def test_a_model_is_made_on_request_until_it_is_prepared_then_served_to_keep(client: TestClient, walker: int):
    first = viewed(client, walker)
    assert first["scene"] == f"/api/v1/models/{walker}/scene.json"
    assert first["light_data"] == f"/api/v1/models/{walker}/scene.bin?detail=light"
    assert work(client) == 2  # medium and light
    said = viewed(client, walker)
    assert said["scene"].startswith("/api/v1/looks/ahead/")
    assert "moves" in client.get(said["scene"]).json()
    assert "moves" not in client.get(said["light_scene"]).json()
    data = client.get(said["data"], headers={"Accept-Encoding": "gzip"})
    assert data.headers["content-encoding"] == "gzip"
    assert data.headers["cache-control"] == "private, max-age=31536000, immutable"
    plain = client.get(said["data"], headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
    assert plain.content == data.content  # the client has unzipped the first
    assert work(client) == 0


def test_the_addresses_are_asked_about_again_and_sent_only_when_they_changed(client: TestClient, walker: int):
    url = f"/api/v1/models/{walker}/viewed"
    first = client.get(url)
    assert first.headers["cache-control"] == "private, no-cache"
    again = client.get(url, headers={"If-None-Match": first.headers["etag"]})
    assert (again.status_code, again.content) == (304, b"")
    work(client)
    assert client.get(url, headers={"If-None-Match": first.headers["etag"]}).status_code == 200


def test_the_by_name_addresses_give_the_light_copy_when_asked(client: TestClient, walker: int):
    assert "moves" in client.get(f"/api/v1/models/{walker}/scene.json").json()
    assert "moves" not in client.get(f"/api/v1/models/{walker}/scene.json?detail=light").json()


def test_a_sweep_queues_what_is_missing_once_and_it_is_not_among_the_jobs(client: TestClient, walker: int):
    stale = ahead.sweep(engine_of(client))
    assert stale == 10  # the model and the four scenes, medium and light
    ahead.sweep(engine_of(client))
    assert client.get("/api/jobs?state=queued").json()["items"] == []
    assert work(client) == stale
    assert ahead.sweep(engine_of(client)) == 0
    for scene in client.get("/api/v1/scenes").json()["scenes"]:
        assert scene["viewed"]["light_data"].startswith("/api/v1/looks/ahead/")


def test_the_old_one_serves_while_a_new_one_is_made_and_then_goes(
    client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch
):
    viewed(client, walker)
    work(client)
    old = viewed(client, walker)
    monkeypatch.setattr(looks, "LIBRARY", "a later release")
    assert viewed(client, walker) == old
    assert work(client) == 2
    new = viewed(client, walker)
    assert new["data"] != old["data"]
    ahead.sweep(engine_of(client))
    assert client.get(old["data"]).status_code == 200  # a page may still hold the address
    monkeypatch.setattr(ahead, "KEEP_S", -1.0)
    ahead.sweep(engine_of(client))
    assert client.get(old["data"]).status_code == 404
    assert client.get(new["data"]).status_code == 200


def test_tidying_forgets_a_thing_that_is_gone(client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch):
    viewed(client, walker)
    work(client)
    gone = viewed(client, walker)
    monkeypatch.setattr(ahead, "KEEP_S", -1.0)
    ahead.tidy(set(), set())
    assert client.get(gone["data"]).status_code == 404
    assert not os.listdir(os.path.join(ahead.folder(), "current"))


def test_one_that_cannot_be_made_is_not_queued_again_at_once(
    client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch
):
    def fail(job: Any) -> None:
        raise ValueError("nothing to draw")

    viewed(client, walker)
    jobs = ahead.queue(engine_of(client))
    jobs.retries = 0
    while jobs.step({ahead.KIND: fail}) is not None:
        pass
    viewed(client, walker)
    assert jobs.counts() == {"failed": 2}


@pytest.mark.parametrize("path", ["0" * 32 + "/scene.json", "nope/scene.json", "0" * 32 + "/other"])
def test_only_prepared_files_are_served(client: TestClient, path: str):
    assert client.get(f"/api/v1/looks/ahead/{path}").status_code == 404


def test_a_newer_lightening_is_a_new_name_and_full_detail_is_not_offered(
    client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch
):
    viewed(client, walker)
    work(client)
    old = viewed(client, walker)
    monkeypatch.setattr(light, "VERSION", light.VERSION + 1)
    viewed(client, walker)
    assert work(client) == 2
    assert viewed(client, walker)["data"] != old["data"]
    assert client.get(f"/api/v1/models/{walker}/scene.json?detail=full").status_code == 422


def test_what_was_removed_for_room_waits_to_be_looked_at_and_a_new_model_does_not(
    client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch
):
    ahead.sweep(engine_of(client))
    work(client)
    with monkeypatch.context() as full:
        full.setattr(cache, "cap", lambda: 1)
        full.setattr(cache, "RECENT_S", -60.0)
        assert ahead.sweep(engine_of(client)) == 8  # the four scenes, not the model
    assert viewed(client, walker)["scene"] == f"/api/v1/models/{walker}/scene.json"
    assert client.get(viewed(client, walker)["scene"]).status_code == 200


def test_a_full_cache_still_prepares_a_new_or_changed_model(
    client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(cache, "cap", lambda: 1)
    monkeypatch.setattr(cache, "RECENT_S", -60.0)
    assert ahead.sweep(engine_of(client)) == 10  # never made: the model too
    work(client)
    assert ahead.sweep(engine_of(client)) == 8  # removed for room
    monkeypatch.setattr(ahead, "MADE", ahead.MADE + 1)
    assert ahead.sweep(engine_of(client)) == 10  # what it would be made from has changed
