import base64
import io
import json
from collections.abc import Sequence
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from shapes import box
from strata_python.db.web import database
from strata_python.model3d import gltf, painted, still

from etch.server import app as server_app
from etch.solid import lamplit


def a_walker() -> bytes:
    """A GLB box that slides along for two seconds, in an action called Walk."""
    files = box("box")
    doc: dict[str, Any] = json.loads(files["box.gltf"])
    times = np.array([0, 2], dtype="<f4").tobytes()
    moves = np.array([[0, 0, 0], [1, 0, 0]], dtype="<f4").tobytes()
    start = len(files["box.bin"])
    files["box.bin"] += times + moves
    doc["buffers"][0]["byteLength"] = len(files["box.bin"])
    doc["bufferViews"] += [
        {"buffer": 0, "byteOffset": start, "byteLength": len(times)},
        {"buffer": 0, "byteOffset": start + len(times), "byteLength": len(moves)},
    ]
    doc["accessors"] += [
        {"bufferView": 3, "componentType": 5126, "count": 2, "type": "SCALAR", "min": [0], "max": [2]},
        {"bufferView": 4, "componentType": 5126, "count": 2, "type": "VEC3"},
    ]
    doc["animations"] = [
        {
            "name": "Walk",
            "samplers": [{"input": 3, "output": 4}],
            "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}],
        }
    ]
    files["box.gltf"] = json.dumps(doc).encode()
    return gltf.pack(files["box.gltf"], files.__getitem__)


@pytest.fixture
def drawn(monkeypatch: pytest.MonkeyPatch) -> list[list[painted.Shot]]:
    """Blender's place is taken by plain squares; what was asked of it is kept."""
    asked: list[list[painted.Shot]] = []

    def draw(glb: str, python: str, size: int, view: Any, shots: Sequence[painted.Shot]) -> list[bytes]:
        asked.append(list(shots))
        out: list[bytes] = []
        for n in range(len(shots)):
            picture = io.BytesIO()
            Image.new("RGBA", (size, size), (n * 10, 0, 0, 255)).save(picture, "PNG")
            out.append(picture.getvalue())
        return out

    monkeypatch.setattr(painted, "draw", draw)
    monkeypatch.setenv("ETCH_BLENDER_PYTHON", "python-with-bpy")
    return asked


@pytest.fixture
def walker(client: TestClient) -> int:
    body = {"name": "walker", "source": "a test", "key": "walker", "glb": base64.b64encode(a_walker()).decode()}
    return client.post("/api/v1/models", json=body).json()["id"]


def work(client: TestClient) -> None:
    """Do the queued jobs here and now, as the worker would."""
    jobs = lamplit.queue(database(client.app).engine())  # type: ignore[arg-type]
    while jobs.step({lamplit.KIND: lamplit.run_job}) is not None:
        pass


def test_a_still_is_queued_once_then_served(client: TestClient, walker: int, drawn: list[list[painted.Shot]]):
    url = f"/api/models/{walker}/still.png?look=lamplit&size=64&yaw=-30&pitch=10&action=Walk&at=1"
    first, second = client.get(url), client.get(url)
    assert (first.status_code, first.json()) == (202, {"state": "queued", "job": second.json()["job"]})
    assert first.headers["cache-control"] == "no-store"
    assert drawn == []  # nothing is drawn inside a request
    work(client)
    done = client.get(url)
    assert (done.status_code, done.headers["content-type"]) == (200, "image/png")
    assert drawn == [[painted.Shot("Walk", 1.0)]]


def test_a_move_comes_as_frames_and_a_sheet_from_one_drawing(
    client: TestClient, walker: int, drawn: list[list[painted.Shot]]
):
    assert client.post(f"/api/models/{walker}/decision", json={"action": "approve"}).status_code == 200
    query = "?action=Walk&frames=5&size=32"
    assert client.get(f"/api/models/{walker}/frames{query}").status_code == 202
    assert client.get(f"/api/v1/models/walker/sheet.png{query}").status_code == 202
    work(client)
    assert [s.at for s in drawn[0]] == pytest.approx([0, 0.4, 0.8, 1.2, 1.6])
    assert len(drawn) == 1
    said = client.get(f"/api/v1/models/walker/frames{query}").json()
    assert said == {"action": "Walk", "seconds": 2.0, "frames": 5, "columns": 3, "rows": 2, "size": 32}
    with Image.open(io.BytesIO(client.get(f"/api/models/{walker}/sheet.png{query}").content)) as sheet:
        assert sheet.size == (96, 64)
        assert sheet.getpixel((32, 32)) == (40, 0, 0, 255)  # the fifth frame: second row, second across
    for url in (f"/api/models/{walker}/frames/4.png", "/api/v1/models/walker/frames/4.png"):
        assert client.get(url + query).headers["content-type"] == "image/png"
    assert client.get(f"/api/models/{walker}/frames/5.png{query}").status_code == 404


@pytest.mark.parametrize(
    ("query", "said"),
    [
        ("size=2000", "pixels"),
        ("pitch=120", "pitch"),
        ("action=Fly", "it has: Walk"),
        ("action=Walk&at=9", "lasts 2.00"),
        ("at=1", "name its action"),
    ],
)
def test_what_cannot_be_drawn_is_refused(
    client: TestClient, walker: int, drawn: list[list[painted.Shot]], query: str, said: str
):
    answer = client.get(f"/api/models/{walker}/still.png?look=lamplit&{query}")
    assert answer.status_code == 400
    assert said in answer.json()["detail"]


def test_frames_need_a_move_and_other_looks_take_no_angle(
    client: TestClient, walker: int, drawn: list[list[painted.Shot]]
):
    for url in ("frames?action=Walk&frames=0", "frames?action=Walk&frames=99", "still.png?yaw=10"):
        assert client.get(f"/api/models/{walker}/{url}").status_code == 400


def test_without_blender_it_says_so(client: TestClient, walker: int, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("ETCH_BLENDER_PYTHON", raising=False)
    answer = client.get(f"/api/models/{walker}/still.png?look=lamplit")
    assert answer.status_code == 400
    assert "Blender" in answer.json()["detail"]


def test_a_failure_is_told_and_not_queued_again_at_once(
    client: TestClient,
    walker: int,
    drawn: list[list[painted.Shot]],
    monkeypatch: pytest.MonkeyPatch,
):
    def broken(*_: Any) -> list[bytes]:
        raise TypeError("the brush broke")  # a programming error is not retried

    monkeypatch.setattr(painted, "draw", broken)
    url = f"/api/models/{walker}/still.png?look=lamplit"
    client.get(url)
    work(client)
    answer = client.get(url)
    assert answer.status_code == 400
    assert "the brush broke" in answer.json()["detail"]


def test_the_key_follows_everything_that_shapes_the_picture():
    a = lamplit.Ask("0" * 64, 64, still.YAW, still.PITCH)
    assert a.key != lamplit.Ask("0" * 64, 65, still.YAW, still.PITCH).key


def test_the_worker_runs_only_with_blender(db_env: str, monkeypatch: pytest.MonkeyPatch):
    ran: list[str] = []

    class Stub:
        def start(self) -> "Stub":
            ran.append("start")
            return self

        def stop(self) -> None:
            ran.append("stop")

    monkeypatch.setattr(lamplit, "worker", lambda _engine: Stub())
    for python, expected in (("", []), ("python-with-bpy", ["start", "stop"])):
        monkeypatch.setenv("ETCH_BLENDER_PYTHON", python)
        ran.clear()
        with TestClient(server_app.run_renders(server_app.create_app())):
            pass
        assert ran == expected
