"""The town's buildings made to a measured size: walls exactly where asked, and only for looks a person has approved."""

from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shelf
from fastapi.testclient import TestClient
from sqlalchemy import select
from strata_python.clients.taxonomy import Material
from strata_python.colours import read_glb
from strata_python.model3d.gltf import Glb

from etch import db, materials
from etch.generators.building import generate_building
from etch.generators.curated import CURATED_BUILDINGS, build_curated_pack
from etch.models import Model
from etch.solid import importer, measured
from etch.words import VOCABULARY
from tests.conftest import TestTaxonomy

URL = "/api/v1/buildings/{}/model.glb"
# Sizes a town asks for: two floors under a shop window, one low floor, and four floors.
TOWN = [
    ("townhouse", "", 6.4, 7.6, 7.2),
    ("bakery", "", 7.2, 6.8, 5.8),
    ("potion shop", "", 7.0, 6.0, 6.0),
    ("boathouse", "", 6.2, 6.6, 5.0),
    ("school", "town", 11.0, 7.4, 6.8),
    ("library", "town", 7.4, 7.2, 12.0),
]


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("buildings")
    build_curated_pack(folder, only=("townhouse", "market-stall"))
    return folder


@pytest.fixture
def town(client: TestClient, built: Path) -> TestClient:
    with db.session() as s:
        pack = shelf.manifest("buildings", built)
        got = importer.load(s, "buildings", pack, lambda name: (built / name).read_bytes())
        assert not got.skipped, got.skipped
    return client


def walls(glb: bytes) -> tuple[Any, Any]:
    """The corners of the walls. Their tops are found below a gable, which is a wall too, so only the sides are certain."""
    held = Glb(glb)
    points = np.concatenate(
        [s.points[s.faces].reshape(-1, 3) for s in held.surfaces if s.material["name"] in ("wall", "upper_wall")]
    )
    return points.min(axis=0), points.max(axis=0)


def test_the_walls_are_the_size_asked_with_0_in_their_middle(town: TestClient):
    answer = town.get(URL.format("townhouse"), params={"width": 6.4, "depth": 7.6, "height": 7.2})
    assert answer.status_code == 200, answer.text
    low, high = walls(answer.content)
    assert [low[0], high[0]] == pytest.approx([-3.2, 3.2], abs=0.02)
    assert [low[2], high[2]] == pytest.approx([-3.8, 3.8], abs=0.02)
    assert Glb(answer.content).bounds[0][1] == pytest.approx(0, abs=0.001)


@pytest.mark.parametrize(("name", "variant", "width", "depth", "height"), TOWN)
def test_the_walls_end_at_the_height_asked(name: str, variant: str, width: float, depth: float, height: float):
    params = measured._params(measured._preset(name, variant), width, depth, height)
    made = generate_building(params, centre_on_walls=True)
    tops = [p.bounds_max[1] for p in made.physics_parts if p.role == "wall" and "_wall_" in p.name]
    assert max(tops) == pytest.approx(height, abs=0.011)
    assert (params.massing.width_m, params.massing.depth_m, params.massing.footprint) == (width, depth, "rectangle")
    # A door above the ground has steps up to it.
    assert (params.entrance.steps > 0) == (params.massing.foundation_height_m > 0.1)


def test_it_keeps_the_approved_looks_and_takes_colours_and_materials(town: TestClient):
    size = {"width": 6.4, "depth": 7.6, "height": 7.2}
    plain = town.get(URL.format("townhouse"), params=size).content
    assert town.get(URL.format("townhouse"), params=size).content == plain
    preset = next(p for p in CURATED_BUILDINGS if p.name == "townhouse")
    made = measured._params(preset, 6.4, 7.6, 7.2)
    assert (made.seed, made.style_region) == (preset.seed, preset.style_region)
    red = town.get(URL.format("townhouse"), params=size | {"colour.walls": "#ff0000"})
    assert red.status_code == 200, red.text
    assert "walls" in red.headers["X-Etch-Colours"]
    assert red.content != plain
    assert "chimney" in town.get(URL.format("townhouse"), params=size | {"colour.chimney": "red"}).json()["detail"]


def test_a_part_is_made_of_the_material_asked(town: TestClient, tmp_path: Path):
    taxonomy = TestTaxonomy()
    taxonomy.made_of = (Material(901, "oak", "wood"), Material(902, "steel", "metal"))
    VOCABULARY.client = taxonomy
    looks = tmp_path / "looks.json"
    looks.write_text(
        '[{"name": "oak", "colour": "#b58a55", "metallic": 0, "roughness": 0.6, "recipe": "procedural:wood_grain"},'
        ' {"name": "steel", "colour": "#b4b8bc", "metallic": 1, "roughness": 0.35}]'
    )
    with db.session() as s:
        for look in materials.load(s, looks):
            materials.set_status(s, look, "approved")
    size = {"width": 6.4, "depth": 7.6, "height": 7.2}
    answer = town.get(URL.format("townhouse"), params=size | {"material.roof": "steel"})
    assert answer.status_code == 200, answer.text
    assert "material.roof=steel" in answer.headers["X-Etch-Colours"]
    assert "steel" in {m["name"] for m in read_glb(answer.content)[0]["materials"]}


def test_what_cannot_be_made_says_why(town: TestClient):
    size = {"width": 6.0, "depth": 6.0, "height": 6.0}

    def refused(name: str, status: int, **asked: Any) -> str:
        answer = town.get(URL.format(name), params=size | asked)
        assert answer.status_code == status, answer.text
        return str(answer.json()["detail"])

    assert "no building 'dragon'" in refused("dragon", 404)
    assert "not made to measure" in refused("market stall", 400)
    assert "not approved yet" in refused("bakery", 404)
    assert "cannot have walls 2.4 m high" in refused("townhouse", 400, height=2.4)
    refused("townhouse", 422, width=90)


def test_a_building_nobody_has_approved_is_not_made(town: TestClient):
    with db.session() as s:
        model = s.scalars(select(Model).where(Model.source_ref == "townhouse")).one()
        model.status = "candidate"
        s.commit()
    answer = town.get(URL.format("townhouse"), params={"width": 6.4, "depth": 7.6, "height": 7.2})
    assert answer.status_code == 404


@pytest.mark.parametrize(
    ("name", "width", "height"), [("townhouse", 6.4, 7.2), ("house", 6.4, 7.2), ("terrace house", 5.4, 7.8)]
)
def test_a_house_of_a_row_keeps_between_its_side_walls(name: str, width: float, height: float):
    """Two of them stand wall to wall, so a roof, a gutter or a window past the wall would be inside the next house."""
    preset = measured._preset(name, "town" if name == "house" else "")
    made = Glb(measured._made(preset.file, width, 7.6, height, joined=True))
    low, high = made.bounds
    assert [low[0], high[0]] == pytest.approx([-width / 2, width / 2], abs=0.02)
    eaves = max(s.points[:, 2].max() for s in made.surfaces if s.material.get("name") == "roof")
    assert eaves > 3.8 + 0.2  # they still hang over the street; the gutter would pass without them


def test_a_building_is_joined_when_that_is_asked(town: TestClient):
    asked = {"width": 6.4, "depth": 7.6, "height": 7.2}
    alone = town.get(URL.format("townhouse"), params=asked)
    row = town.get(URL.format("townhouse"), params=asked | {"joined": True})
    assert row.status_code == 200, row.text
    across = [Glb(a.content).size[0] for a in (alone, row)]
    assert across[0] > 6.8
    assert across[1] == pytest.approx(6.4, abs=0.02)
