import io
import json
import os
import struct
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageChops, ImageStat
from strata_python.colours import read_glb
from strata_python.model3d.gltf import Glb

from etch import cli, db, materials, textures
from etch.models import Model
from tests.conftest import TestTaxonomy
from tests.unit.test_colours import BODY, _flat_cars
from tests.unit.test_materials import _known

LEATHER = "base_materials.leather:leather_animal_preset"
# Stands in for Infinigen, a 2 GB program this project's Python cannot load: a real process that copies the file and
# notes what it was asked, so the arguments, the cache and the failures are tested for real.
STAND_IN = """import shutil, sys
src, out, size, *wanted = sys.argv[1:]
with open(__file__ + ".log", "a") as log:
    log.write(" ".join([size, *wanted]) + "\\n")
if size == "1024":
    sys.exit("out of memory")
shutil.copy(src, out)
"""


@pytest.fixture
def baker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    script = tmp_path / "stand_in.py"
    script.write_text(STAND_IN)
    monkeypatch.setattr(textures, "WORKER", script)
    monkeypatch.setenv("ETCH_INFINIGEN_PYTHON", sys.executable)
    return Path(f"{script}.log")


def _car(client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path) -> None:
    file = _known(taxonomy, tmp_path)
    looks = json.loads(file.read_text())
    looks[0]["recipe"] = LEATHER  # oak has a surface, steel has none
    file.write_text(json.dumps(looks))
    with db.session() as s:
        for look_id in materials.load(s, file):
            materials.set_status(s, look_id, "approved")
    _flat_cars(client)
    assert client.put("/api/models/3/parts", json=BODY).status_code == 200


def test_a_texture_is_baked_once_and_then_served(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path, baker: Path
) -> None:
    _car(client, taxonomy, tmp_path)
    assert [o["textured"] for o in client.get("/api/v1/materials").json()] == [False, True]

    url = "/api/models/3/model.glb?material=oak&texture=256"
    got = client.get(url)
    assert got.headers["X-Etch-Colours"] == "material.body=oak;texture=256"
    assert "etch-bake-body" in [m["name"] for m in read_glb(got.content)[0]["materials"]]
    assert client.get(url).content == got.content
    assert baker.read_text().splitlines() == [f"256 etch-bake-body={LEATHER}"]

    by_name = client.get("/api/v1/models/car/model.glb", params={"material": "oak", "texture": 128})
    assert by_name.headers["X-Etch-Colours"] == "material.body=oak;texture=128"


@pytest.mark.parametrize(
    ("query", "why"),
    [
        ("material=oak&texture=200", "not 200"),
        ("material=steel&texture=256", "None of those"),
        ("texture=256", "None of those"),
        ("material=oak&texture=0", "not 0"),
        ("texture=0", "None of those"),
        ("material=oak&texture=256&colour=red", "not both"),
        ("material=oak&texture=1024", "out of memory"),
    ],
)
def test_what_cannot_be_baked_is_said(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path, baker: Path, query: str, why: str
) -> None:
    _car(client, taxonomy, tmp_path)
    refused = client.get(f"/api/models/3/model.glb?{query}")
    assert refused.status_code == 400
    assert why in refused.json()["detail"]


def test_without_infinigen_a_texture_is_refused(client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path) -> None:
    _car(client, taxonomy, tmp_path)
    refused = client.get("/api/models/3/model.glb?material=oak&texture=512")
    assert "ETCH_INFINIGEN_PYTHON" in refused.json()["detail"]


def test_only_a_shader_preset_is_a_recipe() -> None:
    with pytest.raises(ValueError, match="not a shader preset"):
        textures.check_recipe("os:system")
    assert all(textures.check_recipe(r["recipe"]) for r in json.loads(materials.SEED.read_text()) if "recipe" in r)
    assert textures.check_recipe(f"{LEATHER}?colour=%237a4a2b&scale=2")
    for bad in ("colour=red-ish", "scale=0", "scale=nan", "wear=1", "scale=2&os"):
        with pytest.raises(ValueError, match="not a shader preset"):
            textures.check_recipe(f"{LEATHER}?{bad}")
    assert textures.is_procedural_recipe("procedural:brick?colour=%23a4503a&scale=1.5&wear=0.3&seed=2")
    assert textures.is_procedural_recipe("procedural:brick?colour=%23A4503A&scale=1.5")
    assert not textures.is_procedural_recipe(LEATHER)
    name, kwargs = textures.parse_procedural_recipe("procedural:brick?colour=%23A4503A&scale=1.5&wear=0.3&seed=2")
    assert name == "brick"
    assert kwargs == {"colour": "#a4503a", "scale": 1.5, "wear": 0.3, "seed": 2}
    for bad in (
        "os:system",
        "procedural:not_real",
        "procedural:brick?badparam=1",
        "procedural:brick?colour=nothex",
        "procedural:brick?wear=abc",
        "procedural:brick?scale=nan",
        "procedural:brick?scale=inf",
        "procedural:brick?seed=1.5",
        "procedural:brick?bad=",
    ):
        with pytest.raises(ValueError, match="not a shader preset"):
            textures.parse_procedural_recipe(bad)


def test_procedural_recipe_bakes_without_infinigen_and_mixes_with_infinigen(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ETCH_INFINIGEN_PYTHON", raising=False)
    baked_path = textures.bake(_box(), {"top": "procedural:brick?colour=%23a4503a&seed=4"}, 128)
    doc, _ = read_glb(Path(baked_path).read_bytes())
    top = doc["materials"][0]
    pbr = top["pbrMetallicRoughness"]
    assert "baseColorTexture" in pbr
    assert "metallicRoughnessTexture" in pbr
    assert "normalTexture" in top
    # Cached hit returns identical file.
    assert textures.bake(_box(), {"top": "procedural:brick?colour=%23a4503a&seed=4"}, 128) == baked_path

    # Mixed procedural + Infinigen still requires ETCH_INFINIGEN_PYTHON when unset.
    with pytest.raises(ValueError, match="ETCH_INFINIGEN_PYTHON"):
        textures.bake(_box(), {"top": "procedural:brick", "side": LEATHER}, 128)


def test_small_sizes_are_baked_ahead(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path, baker: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _car(client, taxonomy, tmp_path)
    assert cli.main(["materials", "bake", "3"]) == 0
    assert [line.split()[0] for line in baker.read_text().splitlines()] == ["128", "256", "512"]
    assert cli.main(["materials", "bake", "3", "--size", "1024"]) == 1
    assert "out of memory" in capsys.readouterr().out


def test_no_transaction_is_open_while_a_texture_bakes(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path, baker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _car(client, taxonomy, tmp_path)
    bake = textures.bake
    open_during: list[bool] = []
    heard: list[str] = []
    with db.session() as s:
        m = s.get_one(Model, 3)
        glb = client.get("/api/models/3/model.glb").content

        def watched(body: bytes, recipes: Mapping[str, str], size: int) -> str:
            open_during.append(s.in_transaction())
            return bake(body, recipes, size)

        monkeypatch.setattr(textures, "bake", watched)
        failed = materials.bake_ahead(s, [(m, glb)], (128, 256, 1024), heard.append)
    assert open_during == [False, False, False]
    assert heard == failed
    assert len(failed) == 1
    assert "out of memory" in failed[0]


@pytest.mark.skipif(
    not os.environ.get("RUN_INFINIGEN"), reason="needs Infinigen (2 GB); set RUN_INFINIGEN=<its Python>"
)
def test_the_real_baker_puts_images_on_only_the_named_part(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ETCH_INFINIGEN_PYTHON", os.environ["RUN_INFINIGEN"])

    def drawn(recipes: dict[str, str]) -> list[dict[str, Any]]:
        """The material of each triangle in the baked file."""
        document, _ = read_glb(Path(textures.bake(_box(), recipes, 128)).read_bytes())
        return [document["materials"][p["material"]] for m in document["meshes"] for p in m["primitives"]]

    top, side = drawn({"top": LEATHER})
    assert "baseColorTexture" in top["pbrMetallicRoughness"]
    assert "baseColorTexture" not in side.get("pbrMetallicRoughness", {})

    # Both parts of one mesh: each is read with its own unwrap.
    both = drawn({"top": LEATHER, "side": "base_materials.marble:marble_black_preset"})
    unwraps = {m["pbrMetallicRoughness"]["baseColorTexture"].get("texCoord", 0) for m in both}
    assert len(unwraps) == 2

    # A granite preset is shaped differently from the others, and is baked on the part asked for too.
    top, side = drawn({"top": "base_materials.granite:granite_sandy_preset"})
    assert top["name"] == "granite_sandy_preset"
    assert "baseColorTexture" in top["pbrMetallicRoughness"]
    assert "baseColorTexture" not in side.get("pbrMetallicRoughness", {})

    # A colour repaints the preset, keeping its light and dark; a scale is taken too.
    blue = Glb(Path(textures.bake(_box(), {"top": f"{LEATHER}?colour=%232040c0&scale=2"}, 128)).read_bytes())
    painted = blue.doc["materials"][blue.doc["meshes"][0]["primitives"][0]["material"]]
    source = blue.doc["textures"][painted["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]
    pixels = Image.open(io.BytesIO(blue.image(source))).convert("RGB")
    lit = pixels.convert("L").point(lambda v: 255 if v > 10 else 0)  # not the margins nothing was baked onto
    red, _, blueness = ImageStat.Stat(pixels, lit).mean
    assert blueness > red * 3
    # Scaling moves the grain: the same colour unscaled is a different picture.
    plain = Glb(Path(textures.bake(_box(), {"top": f"{LEATHER}?colour=%232040c0"}, 128)).read_bytes())
    with Image.open(io.BytesIO(plain.image(source))) as unscaled:
        assert ImageChops.difference(pixels, unscaled.convert("RGB")).getbbox() is not None
    # A metal of glossy shaders has its colour and its metalness, not a black diffuse one.
    metal = "composites.scratches_overlay:metal_scratched_brushed_preset"
    top, side = drawn({"top": metal})
    assert top["pbrMetallicRoughness"].get("metallicFactor", 1.0) == 1.0  # glTF's default is metal
    assert "baseColorTexture" not in side.get("pbrMetallicRoughness", {})
    model = Glb(Path(textures.bake(_box(), {"top": metal}, 128)).read_bytes())
    surface = next(s for s in model.surfaces if s.texture is not None)
    with Image.open(io.BytesIO(model.image(surface.texture or 0))) as image:
        assert max(ImageStat.Stat(image.convert("L")).extrema[0]) > 60

    # A wall preset is turned to face each side; the baker's nodes for that are Blender's, so it is only asked to bake.
    top, _ = drawn({"top": "composites.bricks:bricks_masonry_brown_preset"})
    assert "baseColorTexture" in top["pbrMetallicRoughness"]


def _box() -> bytes:
    """A square with two materials, one per triangle."""
    points = struct.pack("<12f", 0, 0, 0, 1, 0, 0, 1, 0, 1, 0, 0, 1)
    indices = struct.pack("<6H", 0, 1, 2, 0, 2, 3)
    data = points + indices
    document = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "materials": [{"name": "top"}, {"name": "side"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": i + 1, "material": i} for i in (0, 1)]}],
        "buffers": [{"byteLength": len(data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": 48},
            {"buffer": 0, "byteOffset": 48, "byteLength": 12},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3", "min": [0, 0, 0], "max": [1, 0, 1]},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
            {"bufferView": 1, "byteOffset": 6, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
    }
    said = json.dumps(document).encode()
    said += b" " * (-len(said) % 4)
    body = struct.pack("<I4s", len(said), b"JSON") + said + struct.pack("<I4s", len(data), b"BIN\0") + data
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body
