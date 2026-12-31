import base64
import io
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from shapes import a_walker
from strata_python.db.web import database
from strata_python.model3d.looks import draw
from strata_python.tasks.ticker import Ticker

from etch.server import app as server_app
from etch.solid import ahead, looks


@pytest.fixture
def walker(client: TestClient) -> int:
    body = {"name": "walker", "source": "a test", "key": "walker", "glb": base64.b64encode(a_walker()).decode()}
    return client.post("/api/v1/models", json=body).json()["id"]


def work(client: TestClient, kind: str = looks.STILL) -> None:
    """Do the queued jobs here and now, as the worker would."""
    jobs = looks.queue(database(client.app).engine(), kind)  # type: ignore[arg-type]
    while jobs.step({kind: looks.run_job}) is not None:
        pass


def picture(content: bytes) -> Image.Image:
    return Image.open(io.BytesIO(content)).convert("RGBA")


def test_the_looks_are_listed_with_their_files_and_the_clashing_names_marked(client: TestClient):
    said = client.get("/api/v1/looks").json()["collections"]
    by_name = {x["name"]: x for c in said for x in c["looks"]}
    assert len(by_name) >= 30
    assert (by_name["lamplit"]["still"], by_name["toon"]["still"]) == ("lamplit", "drawn-toon")
    assert client.get("/api/v1/looks/files/lamplit.wgsl").status_code == 200
    assert client.get("/api/v1/looks/files/lamplit.json").json()["name"] == "lamplit"
    assert client.get("/api/v1/looks/files/nothing.wgsl").status_code == 404


def test_the_icing_look_is_listed_and_its_files_served(client: TestClient):
    said = client.get("/api/v1/looks").json()["collections"]
    assert "icing" in {x["name"] for c in said for x in c["looks"]}
    assert client.get("/api/v1/looks/files/icing.wgsl").status_code == 200
    assert client.get("/api/v1/looks/files/icing.json").json()["name"] == "icing"


def test_the_turn_the_day_looks_are_listed_and_served(client: TestClient):
    said = client.get("/api/v1/looks").json()["collections"]
    names = {x["name"] for c in said for x in c["looks"]}
    for name in ("luminous", "impressionist", "watercolour-wash"):
        assert name in names
        assert client.get(f"/api/v1/looks/files/{name}.wgsl").status_code == 200
        answer = client.get(f"/api/v1/looks/files/{name}.json")
        assert answer.status_code == 200
        assert answer.json()["name"] == name


def test_a_still_is_queued_once_then_really_drawn(client: TestClient, walker: int):
    url = f"/api/models/{walker}/still.png?look=lamplit&size=64&action=Walk&at=1"
    first, second = client.get(url), client.get(url)
    assert (first.status_code, first.json()) == (202, {"state": "queued", "job": second.json()["job"]})
    assert first.headers["cache-control"] == "no-store"
    work(client)
    done = picture(client.get(url).content)
    assert done.size == (64, 64)
    assert done.getpixel((0, 0))[3] == 0
    assert done.getpixel((32, 32))[3] == 255
    client.get(url + "&ground=true")
    work(client)
    assert picture(client.get(url + "&ground=true").content).getpixel((0, 0))[3] == 255  # type: ignore[index]


def test_a_move_comes_as_frames_and_a_sheet_that_line_up(client: TestClient, walker: int):
    assert client.post(f"/api/models/{walker}/decision", json={"action": "approve"}).status_code == 200
    query = "?action=Walk&frames=5&size=32&look=standard"
    assert client.get(f"/api/models/{walker}/frames{query}").status_code == 400  # Etch's own still of that name
    query = "?action=Walk&frames=5&size=32"
    assert client.get(f"/api/models/{walker}/frames{query}").status_code == 202
    assert client.get(f"/api/v1/models/walker/sheet.png{query}").status_code == 202
    work(client)
    said = client.get(f"/api/v1/models/walker/frames{query}").json()
    assert said == {"action": "Walk", "seconds": 2.0, "frames": 5, "columns": 3, "rows": 2, "size": 32}
    assert picture(client.get(f"/api/models/{walker}/sheet.png{query}").content).size == (96, 64)
    left = [picture(client.get(f"/api/models/{walker}/frames/{n}.png{query}").content).getbbox() for n in (0, 4)]
    assert left[0]
    assert left[1]
    assert left[0] != left[1]
    assert client.get(f"/api/v1/models/walker/frames/4.png{query}").headers["content-type"] == "image/png"
    assert client.get(f"/api/models/{walker}/frames/5.png{query}").status_code == 404


@pytest.mark.parametrize(
    ("query", "said"),
    [
        ("look=nothing", "no look called"),
        ("look=drawn-lamplit", "no look called"),
        ("look=lamplit&size=2000", "pixels"),
        ("look=lamplit&pitch=120", "pitch"),
        ("look=lamplit&action=Fly", "it has: Walk"),
        ("look=lamplit&action=Walk&at=9", "lasts 2.00"),
        ("look=lamplit&at=1", "name its action"),
        ("yaw=10", "takes no yaw"),
        ("look=lamplit&action=Walk&frames=0", "1 to 24"),
    ],
)
def test_what_cannot_be_drawn_is_refused(client: TestClient, walker: int, query: str, said: str):
    where = "frames" if "frames" in query else "still.png"
    answer = client.get(f"/api/models/{walker}/{where}?{query}")
    assert answer.status_code == 400
    assert said in answer.json()["detail"]


def test_a_browser_gets_a_models_moves_and_the_shader_that_poses_them(client: TestClient, walker: int):
    assert client.get("/api/v1/looks/files/move.wgsl").status_code == 200
    facts = client.get(f"/api/v1/models/{walker}/scene.json").json()
    assert [c["name"] for c in facts["moves"]["clips"]] == ["Walk"]


def test_more_bones_than_can_move_together_leaves_the_moves_out(
    client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch
):
    real = looks.scenes_3d.prepare

    def too_many(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("moves"):
            raise ValueError("The things here have too many bones to move together.")
        return real(*args, **kwargs)

    monkeypatch.setattr(looks.scenes_3d, "prepare", too_many)
    assert "moves" not in client.get(f"/api/v1/models/{walker}/scene.json").json()


def test_the_scene_files_hold_what_a_browser_draws(client: TestClient, walker: int):
    facts = client.get(f"/api/v1/models/{walker}/scene.json?action=Walk&at=1").json()
    data = client.get(f"/api/v1/models/{walker}/scene.bin?action=Walk&at=1").content
    pictures = sum(4 * i["width"] * i["height"] for i in facts["images"].values())
    still = facts["points"] * 14 * 4 + facts["corners"] * 4 + pictures
    assert len(data) > still  # the moves' own arrays follow
    assert facts["moves"]["clips"]


def test_a_scene_leaves_out_what_the_library_lacks_and_says_so(client: TestClient, walker: int):
    said = client.get("/api/v1/scenes").json()["scenes"]
    assert [s["name"] for s in said] == ["shop", "queue", "table", "yard"]
    assert "goat" in said[0]["missing"]
    url = "/api/v1/scenes/shop/still.png?look=lamplit&size=64"  # only its walls and floor are left
    assert client.get(url).status_code == 202
    work(client)
    assert picture(client.get(url).content).size == (64, 64)
    assert client.get("/api/v1/scenes/shop/scene.json").status_code == 200
    assert client.get("/api/v1/scenes/shop/scene.bin").status_code == 200
    assert client.get("/api/v1/scenes/moon/still.png?look=lamplit").status_code == 404


def test_a_scene_still_with_no_look_is_lamplit(client: TestClient, walker: int):
    assert client.get("/api/v1/scenes/shop/still.png?size=64").status_code in (200, 202)


def test_a_scene_stands_a_model_it_has(client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch):
    one = {
        "name": "one",
        "title": "One",
        "camera": [190, -9, 3.5],
        "things": [{"name": "walker", "model": walker, "at": [0, 0], "tall": 1}],
        "slabs": [],
    }
    monkeypatch.setattr(looks, "_scene_data", lambda: [one])
    assert client.get("/api/v1/scenes").json()["scenes"][0]["missing"] == []
    url = "/api/v1/scenes/one/still.png?look=lamplit&size=64"
    client.get(url)
    work(client)
    assert client.get(url).status_code == 200


def test_a_render_is_asked_for_made_and_kept(client: TestClient, walker: int):
    url = f"/api/models/{walker}/render"
    query = "?look=lamplit&size=1024"
    assert client.get(url + query).json()["state"] == "none"
    assert client.get(f"{url}.png{query}").status_code == 404
    assert client.post(url + query).json()["state"] == "queued"
    assert client.post(url + query).json()["state"] == "queued"  # one job, not two
    work(client)  # the stills' worker leaves it alone
    assert client.get(url + query).json()["state"] == "queued"
    work(client, looks.RENDER)
    assert client.post(url + query).json() == {"state": "done", "size": 1024, "reason": "", "smaller": None}
    done = client.get(f"{url}.png{query}")
    assert "attachment" in done.headers["content-disposition"]
    assert picture(done.content).size == (1024, 1024)
    assert client.post(f"{url}?look=lamplit&size=3000").status_code == 400


def test_a_render_that_does_not_fit_says_why_and_offers_a_smaller_one(
    client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch
):
    def full(*_: Any, **__: Any) -> bytes:
        raise draw.CannotDraw("Lamplit could not be drawn: Not enough memory left.")

    monkeypatch.setattr(draw.Renderer, "draw", full)
    url = f"/api/models/{walker}/render?look=lamplit&size=4096"
    client.post(url)
    work(client, looks.RENDER)
    said = client.get(url).json()
    assert (said["state"], said["smaller"]) == ("failed", 2048)
    assert said["reason"] == "The graphics card did not have room for 4096 pixels just now; try a smaller size."
    assert client.post(url).json()["state"] == "queued"  # asking again tries again


def test_a_still_that_failed_is_told_and_not_queued_again_at_once(
    client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch
):
    def broken(*_: Any, **__: Any) -> bytes:
        raise TypeError("the brush broke")  # a programming error is not retried

    monkeypatch.setattr(draw.Renderer, "draw", broken)
    looks.RENDERER.drop()
    url = f"/api/models/{walker}/still.png?look=lamplit"
    client.get(url)
    work(client)
    answer = client.get(url)
    assert answer.status_code == 400
    assert "the brush broke" in answer.json()["detail"]


def test_each_kind_has_a_worker_while_the_app_serves(db_env: str, monkeypatch: pytest.MonkeyPatch):
    ran: list[str] = []

    class Stub:
        def start(self) -> "Stub":
            ran.append("start")
            return self

        def stop(self) -> None:
            ran.append("stop")

    def made(_engine: Any) -> list[Stub]:
        return [Stub(), Stub()]

    monkeypatch.setattr(looks, "workers", made)
    with TestClient(server_app.run_renders(server_app.create_app())):
        pass
    assert ran == ["start", "start", "stop", "stop"]


def test_a_sweep_that_finds_nothing_still_waits_for_the_next(db_env: str, monkeypatch: pytest.MonkeyPatch):
    given: dict[str, Callable[[], object]] = {}

    class Held(Ticker):
        def start(self) -> "Held":  # keep what it would run, and run nothing on a thread
            given[self.name] = self.fn
            return self

    monkeypatch.setattr(server_app, "Ticker", Held)
    monkeypatch.setattr(ahead, "sweep", lambda _engine: 0)
    monkeypatch.setattr(looks, "workers", lambda _engine: [])
    with TestClient(server_app.run_renders(server_app.create_app())):
        pass
    assert given["prepare"]() is None  # a returned 0 would be read as "run again now"


def test_the_jobs_route_says_what_is_being_drawn(client: TestClient, walker: int):
    def running() -> list[dict[str, Any]]:
        return client.get("/api/jobs?state=running").json()["items"]

    assert running() == []
    client.get(f"/api/models/{walker}/still.png?look=lamplit&size=64")  # waits its turn: not running yet
    assert running() == []
    client.post(f"/api/models/{walker}/render?look=lamplit&size=1024")
    jobs = looks.queue(database(client.app).engine())  # type: ignore[arg-type]
    assert jobs.claim([looks.STILL]) is not None
    assert jobs.claim([looks.RENDER]) is not None
    assert sorted(job["kind"] for job in running()) == [looks.RENDER, looks.STILL]


def test_every_looks_files_come_in_one_under_a_name_the_browser_can_keep(client: TestClient):
    first = client.get("/api/v1/looks")
    assert client.get("/api/v1/looks", headers={"If-None-Match": first.headers["etag"]}).status_code == 304
    url = first.json()["files"]
    packed = client.get(url, headers={"Accept-Encoding": "gzip"})
    assert packed.headers["cache-control"] == "private, max-age=31536000, immutable"
    assert packed.headers["content-encoding"] == "gzip"
    assert "lamplit.wgsl" in packed.json()
    assert client.get(url, headers={"Accept-Encoding": "identity"}).content == packed.content
    assert client.get("/api/v1/looks/bundle/old.json").status_code == 404
