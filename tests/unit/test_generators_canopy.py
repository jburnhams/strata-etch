import argparse
import base64
import io
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from strata_python.model3d import gltf

from etch.generators import canopy
from etch.generators.cli import add_commands
from etch.generators.foliage import HEDGE_PARTS, generate_hedge_part


@pytest.fixture(scope="module")
def leaf() -> bytes:
    return generate_hedge_part(HEDGE_PARTS[0])[0]


def _pixels(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)), dtype=np.float64) / 255


def test_leaves_cover_the_tile_in_their_own_colour(leaf):
    colour, normals = canopy.render([leaf], canopy.Settings(size=64, across=2, layers=3))
    seen, lit = _pixels(colour), _pixels(normals)
    assert seen.shape == lit.shape == (64, 64, 3)
    red, green, blue = seen.mean(axis=(0, 1))
    assert green > max(red, blue)
    assert red > 0
    assert lit[..., 2].mean() > 0.6  # the leaves mostly face whoever looks
    # One side runs on into the other: no step at the join greater than inside the picture.
    join = np.abs(seen[:, 0] - seen[:, -1]).mean()
    inside = np.abs(np.diff(seen, axis=1)).mean()
    assert join < inside * 1.6
    join = np.abs(seen[0] - seen[-1]).mean()
    assert join < np.abs(np.diff(seen, axis=0)).mean() * 1.6


def test_the_same_leaves_make_the_same_picture_and_light_brightens_it(leaf):
    cfg = canopy.Settings(size=64, across=2, layers=1)
    assert canopy.render([leaf], cfg) == canopy.render([leaf], cfg)
    bright = canopy.render([leaf], canopy.Settings(size=64, across=2, layers=1, light=2))
    assert _pixels(bright[0]).mean() > _pixels(canopy.render([leaf], cfg)[0]).mean()


@pytest.mark.parametrize("wrong", [{"size": 8}, {"across": 1.0}, {"layers": 0}, {"light": 9.0}, {"seed": -1}])
def test_settings_out_of_range_are_refused(wrong):
    with pytest.raises(ValueError, match=next(iter(wrong))):
        canopy.Settings(**wrong).check()


def test_no_models_is_refused():
    with pytest.raises(ValueError, match="which leaf"):
        canopy.render([])


def test_the_command_writes_both_maps(leaf, tmp_path, capsys):
    source = tmp_path / "leaf.glb"
    source.write_bytes(leaf)
    parser = argparse.ArgumentParser()
    add_commands(parser.add_subparsers())
    out, normals = tmp_path / "c.png", tmp_path / "n.png"
    args = parser.parse_args(
        ["generate", "canopy", str(source), "--size", "64", "--layers", "1", "-o", str(out), "--normals", str(normals)]
    )
    assert args.fn(args) == 0
    assert _pixels(out.read_bytes()).shape == _pixels(normals.read_bytes()).shape == (64, 64, 3)
    assert "from 1 model" in capsys.readouterr().out


def test_an_app_asks_for_it_by_the_leaves_names(client: TestClient, leaf: bytes, monkeypatch: pytest.MonkeyPatch):
    for name, key in (("hedge leaves", "a"), ("broad leaves", "b")):
        body = {"name": name, "source": "a test", "key": key, "glb": base64.b64encode(leaf).decode()}
        made = client.post("/api/v1/models", json=body).json()["id"]
        client.post(f"/api/models/{made}/decision", json={"action": "approve"})
    asked = "/api/v1/canopy.png?leaf=hedge%20leaves&leaf=broad%20leaves&size=64&across=2&layers=1"
    colour = client.get(asked)
    assert (colour.status_code, colour.headers["content-type"]) == (200, "image/png")
    # Both maps came from one heap: the other is a file by now.
    with monkeypatch.context() as patch:  # undone alone: `undo` would drop the test's own home and database too
        patch.setattr(canopy, "render", None)
        normals = client.get(asked + "&normals=true")
        assert normals.status_code == 200
        assert normals.content != colour.content
    # A variant is asked for after a colon.
    body = {
        "name": "hedge leaves",
        "variant": "willow",
        "source": "a test",
        "key": "w",
        "glb": base64.b64encode(leaf).decode(),
    }
    made = client.post("/api/v1/models", json=body).json()["id"]
    client.post(f"/api/models/{made}/decision", json={"action": "approve"})
    assert client.get(asked.replace("broad%20leaves", "hedge%20leaves:willow")).status_code == 200
    assert client.get("/api/v1/canopy.png?leaf=nothing").status_code == 404
    assert client.get("/api/v1/canopy.png?leaf=hedge%20leaves&size=8").status_code == 400


@pytest.mark.parametrize(("flat", "said"), [(True, "no surface"), (False, "picture on it")])
def test_models_that_cannot_be_heaped_are_refused(flat, said, monkeypatch: pytest.MonkeyPatch):
    points = np.zeros((3, 3)) if flat else np.eye(3)
    surface = gltf.Surface(points, np.array([[0, 1, 2]]), None, None, (1, 1, 1, 1), None if flat else 0, False)
    monkeypatch.setattr(gltf, "Glb", lambda _: SimpleNamespace(surfaces=[surface]))
    with pytest.raises(ValueError, match=said):
        canopy.render([b""])
