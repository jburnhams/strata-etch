"""Kits through the running program: packs imported by the CLI from a folder, one of them approved over HTTP, then asked
for as a game asks."""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from pathlib import Path

import pytest
import shelf
from fastapi import FastAPI
from strata_python.model3d.gltf import Glb
from strata_python.testing import CliResult

Cli = Callable[..., CliResult]


@pytest.fixture
def server(live_app: Callable[[FastAPI], AbstractContextManager[str]]) -> Iterator[str]:
    from etch.server.app import create_app

    with live_app(create_app()) as base:
        yield base


def ask(base: str, path: str, body: object = None) -> tuple[int, bytes]:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})  # noqa: S310 - loopback
    try:
        with urllib.request.urlopen(request, timeout=30) as r:  # noqa: S310 - loopback
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_an_imported_kit_is_approved_by_a_person_then_served_with_a_model_inside(server: str, cli: Cli, tmp_path: Path):
    shelf.build(tmp_path)
    cli("models", "import", "holders", "--folder", str(tmp_path))
    status, said = ask(server, "/api/v1/kits/glass-case/model.glb")
    assert status == 404
    assert "Not every piece is approved yet" in json.loads(said)["detail"]
    waiting = json.loads(ask(server, "/api/models?status=candidate&limit=100")[1])["items"]
    for model in waiting:
        assert ask(server, f"/api/models/{model['id']}/decision", {"action": "approve"})[0] == 200
    whole = next(m["id"] for m in waiting if m["name"] == "glass case" and not m["variant"])

    # A case a metre each way in a cage with room for it: a kit's own plain model is a model like any other.
    query = f"length=2&width=2&inside=id/{whole}&colour=%231f6670"
    status, made = ask(server, f"/api/v1/kits/cage/meta?{query}")
    assert status == 200, made
    facts = json.loads(made)
    assert facts["asked"] == {"length": 2, "width": 2, "height": 2}
    status, body = ask(server, f"/api/v1/kits/cage/model.glb?{query}")
    assert status == 200
    assert (len(body), Glb(body).triangles) == (facts["size_bytes"], facts["triangles"])
    status, said = ask(server, f"/api/v1/kits/cage/model.glb?length=1&inside=id/{whole}")
    assert status == 400
    assert "nothing is shrunk to fit" in json.loads(said)["detail"]
