"""Kits over the real pieces: what may be asked, what goes inside and where, and the one file that comes back."""

import os
from collections.abc import Sequence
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

from etch import db, materials, settings
from etch.models import Model
from etch.solid import kit_layouts, kits
from etch.words import VOCABULARY
from tests.conftest import TestTaxonomy

GLB = "/api/v1/kits/{}/model.glb"
META = "/api/v1/kits/{}/meta"


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return shelf.build(tmp_path_factory.mktemp("pieces"))


@pytest.fixture
def shop(client: TestClient, built: Path) -> TestClient:
    with db.session() as s:
        shelf.fill(s, built)
    return client


def file(shop: TestClient, kit: str, **asked: Any) -> Glb:
    answer = shop.get(GLB.format(kit), params=asked)
    assert answer.status_code == 200, answer.text
    return Glb(answer.content)


def meta(shop: TestClient, kit: str, **asked: Any) -> dict[str, Any]:
    answer = shop.get(META.format(kit), params=asked)
    assert answer.status_code == 200, answer.text
    return answer.json()


def refusal(shop: TestClient, kit: str, params: dict[str, Any] | None = None, status: int = 400) -> str:
    for url in (GLB, META):
        answer = shop.get(url.format(kit), params=params)
        assert answer.status_code == status, answer.text
    return answer.json()["detail"]


def test_the_list_says_what_may_be_asked_of_each(client: TestClient):
    listed = {k["name"]: k for k in client.get("/api/v1/kits").json()}
    assert list(listed) == ["flatbed-lorry", "box-van", "cage", "glass-case"]
    assert [k["holds"] for k in listed.values()] == [False, False, True, True]
    lorry = {p["name"]: p for p in listed["flatbed-lorry"]["parameters"]}
    assert (lorry["length"]["least"], lorry["length"]["most"], lorry["length"]["default"]) == (1, 4, 3)
    assert (lorry["bed_width"]["most"], lorry["bed_width"]["default"]) == (3, None)
    assert (lorry["bed"]["choices"], lorry["bed"]["several"]) == (list(kit_layouts.BEDS), False)
    assert (lorry["cab"]["choices"], lorry["deck"]["choices"]) == (list(kit_layouts.CABS), list(kit_layouts.DECKS))
    assert (lorry["lifted"]["choices"], lorry["lifted"]["several"]) == (["near", "far", "rear"], True)
    # A parameter of one of these names could not be told from the rest of the query.
    names = {p["name"] for k in listed.values() for p in k["parameters"]}
    assert names.isdisjoint(kits.RESERVED)


@pytest.mark.parametrize("name", ["cage", "glass-case"])
def test_a_holder_of_any_size_is_its_squares_and_nothing_is_stretched(shop: TestClient, name: str):
    for size in ((1, 1, 1), (1, 1, 2), (4, 3, 3), (2, 1, 2)):
        made = meta(shop, name, **dict(zip(("length", "width", "height"), size, strict=True)))
        length, width, height = size
        # The feet and caps stand 2 mm outside the squares; the hinges and bolt are inside them.
        assert np.allclose(made["low"], (-length / 2, 0, -width / 2), atol=0.004)
        assert np.allclose(made["high"], (length / 2, height, width / 2), atol=0.004)
    nodes = file(shop, name, length=4, width=3, height=3).doc["nodes"]
    assert not [n for n in nodes if "scale" in n or "matrix" in n]


def test_a_cage_has_one_door_as_tall_as_it_and_no_taller_than_two_metres():
    for length, height in ((1, 1), (2, 2), (3, 3), (4, 1)):
        laid = kit_layouts.cage_layout(length, 2, height)
        doors = [p for p in laid if "door" in p.stem]
        assert [p.stem for p in doors] == (["cage-door-whole"] if height == 1 else ["cage-door-low", "cage-door-top"])
        assert {p.at[2] for p in doors} == {1.0}
        # A door is in place of a wall, so the sides are closed all round.
        assert len(doors) + sum(p.stem == "cage-wall" for p in laid) == 2 * (length + 2) * height


def test_the_door_opens_outwards_as_one(shop: TestClient):
    whole = file(shop, "cage", height=2)
    assert [name for name, _ in whole.clips] == ["open"]
    assert whole.bounds[1][2] < 0.51
    ends = np.concatenate([s.points for s in whole.posed(0, whole.clips[0][1])])
    out = ends[ends[:, 2] > 0.6]
    assert out[:, 1].min() < 0.2  # both storeys
    assert out[:, 1].max() > 1.8
    assert out[:, 2].max() < 1.5
    assert out[:, 0].max() < -0.1  # by its left side


def test_what_is_inside_stands_on_the_floor_in_the_middle_and_goes_on_moving(shop: TestClient):
    made = meta(shop, "cage", inside="horse")
    # As idle has it, 1.7 m with its hop, and not as its file does, up in the air.
    assert made["asked"] == {"length": 1, "width": 1, "height": 2}
    [horse] = made["inside"]
    assert (horse["number"], horse["name"], horse["variant"]) == (1, "horse", "")
    assert horse["size"] == pytest.approx((0.8, 1.7, 0.9), abs=0.01)
    assert horse["at"] == pytest.approx((-0.4, made["room"]["low"][1], -0.45), abs=1e-6)
    assert [m["name"] for m in made["moves"]] == ["open", "idle", "leap"]
    whole = file(shop, "cage", inside="horse")

    def heights(surfaces: Sequence[Any]) -> tuple[float, float]:
        [body] = [s for s in surfaces if len(s.faces) == 12 and np.ptp(s.points[:, 1]) == pytest.approx(1.6, abs=1e-3)]
        return round(float(body.points[:, 1].min()), 3), round(float(body.points[:, 1].max()), 3)

    assert heights(whole.surfaces) == (0.1, 1.7)
    assert heights(whole.posed(1, 1.0)) == (0.2, 1.8)


def test_a_move_the_kit_has_too_gets_a_name_of_its_own(shop: TestClient):
    assert [m["name"] for m in meta(shop, "cage", inside="hen")["moves"]] == ["open", "inside open"]
    assert [m["name"] for m in meta(shop, "glass-case", inside="hen")["moves"]] == ["open"]


def test_several_things_do_not_touch_and_two_alike_are_one_file(shop: TestClient):
    made = meta(shop, "glass-case", length=2, inside=["hen", "hen", "hen"])
    middles = [(t["at"][0] + 0.2, t["at"][2] + 0.2) for t in made["inside"]]
    assert [x for x, _ in middles] == pytest.approx([-0.5825, 0, 0.5825], abs=1e-3)
    assert [z for _, z in middles] == pytest.approx([0, 0, 0], abs=1e-6)
    one, three = (len(file(shop, "glass-case", length=2, inside=["hen"] * n).doc["meshes"]) for n in (1, 3))
    assert one == three
    # With no size given it is the least that will do: two rows in a square metre.
    assert meta(shop, "glass-case", inside=["hen", "hen", "hen"])["asked"] == {"length": 1, "width": 1, "height": 1}


def test_arranging_keeps_to_the_room_and_puts_the_tall_at_the_back():
    room = (2.0, 2.0, 2.0)
    sizes = [(0.9, 0.5, 0.5), (0.9, 1.8, 0.6), (0.9, 0.4, 0.5), (0.9, 0.3, 0.5)]
    at = kits.arrange(sizes, room)
    assert at is not None
    corners = [(x - w / 2, x + w / 2, z - d / 2, z + d / 2) for (x, z), (w, _, d) in zip(at, sizes, strict=True)]
    assert all(min(c) >= -1 and max(c) <= 1 for c in corners)
    for i, a in enumerate(corners):
        for b in corners[i + 1 :]:
            assert a[1] < b[0] or b[1] < a[0] or a[3] < b[2] or b[3] < a[2]
    assert at[1][1] == min(z for _, z in at)
    assert kits.arrange([(0.5, 2.1, 0.5)], room) is None  # too tall
    assert kits.arrange([(2.1, 0.5, 0.5)], room) is None  # too wide
    assert kits.arrange([(1.5, 0.5, 1.2), (1.5, 0.5, 1.2)], room) is None  # one behind another is too deep


def test_what_does_not_go_in_is_refused_and_never_shrunk(shop: TestClient):
    said = refusal(shop, "cage", {"inside": "horse", "height": 1})
    assert said.startswith(
        "horse (0.80 m wide, 0.90 deep, 1.70 high) will not go in a cage of height 1: nothing is shrunk"
    )
    assert said.endswith("The smallest that would do is length 1, width 1, height 2.")
    assert refusal(shop, "cage", {"inside": "crane"}).endswith("It is too much for the largest there is.")
    assert refusal(shop, "cage", {"inside": ["hen"] * 13}) == "At most 12 things go in one cage; not 13."
    assert refusal(shop, "box-van", {"inside": "hen"}).startswith("Nothing can be put inside a box-van")


def test_what_cannot_be_asked_is_refused_with_what_can(shop: TestClient):
    assert "There are: flatbed-lorry, box-van, cage, glass-case." in refusal(shop, "boat", status=404)
    said = refusal(shop, "flatbed-lorry", {"lenght": 2, "bed": "tipper", "length": 9})
    assert "There is no parameter 'lenght'; there are: length, width," in said
    assert "bed: Input should be 'plain', 'drop', 'stake' or 'kerb', not 'tipper'." in said
    assert "length: Input should be less than or equal to 4, not '9'." in said
    assert "at most one square longer" in refusal(shop, "flatbed-lorry", {"length": 1, "bed_length": 3})
    assert "There is no part 'roof' here; its parts are: paint, bars" in refusal(shop, "cage", {"colour.roof": "red"})
    assert "there are 1" in refusal(shop, "cage", {"inside": "hen", "colour.2.coat": "red"})
    assert "in two ways: red and green" in refusal(shop, "cage", {"colour": "red", "colour.paint": "green"})
    assert "id/1234" in refusal(shop, "cage", {"inside": "id/hen"})
    assert refusal(shop, "cage", {"inside": "id/99999"}, 404) == "There is no approved model 99999."
    assert "unicorn" in refusal(shop, "cage", {"inside": "unicorn"}, 404)


def test_a_part_is_coloured_all_through_and_a_thing_inside_by_its_number(shop: TestClient):
    asked = {"inside": ["hen", "hen"], "colour": "#1f6670", "colour.bars": "#d9a441", "colour.2.coat": "#2f7d3b"}
    answer = shop.get(GLB.format("cage"), params=asked)
    assert answer.status_code == 200, answer.text
    said = answer.headers["X-Etch-Colours"].split(";")
    assert sorted(said) == ["2.coat=#2f7d3b", "bars=#d9a441", "paint=#1f6670"]
    parts = {p["id"]: p["main"] for p in meta(shop, "cage", **asked)["parts"]}
    assert parts == {"paint": True, "bars": False, "floor": False, "straw": False, "1.coat": True, "2.coat": True}
    doc, _ = read_glb(answer.content)
    paints = {tuple(m["pbrMetallicRoughness"]["baseColorFactor"]) for m in doc["materials"] if m.get("name") == "cage paint"}  # fmt: skip
    assert len(paints) == 1  # every piece's, the same


def test_parts_are_made_of_other_materials_with_a_surface_where_there_is_one(shop: TestClient, tmp_path: Path):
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
    asked = {"material": "oak", "material.metal": "steel", "texture": 128}
    answer = shop.get(GLB.format("glass-case"), params=asked)
    assert answer.status_code == 200, answer.text
    names = {m["name"] for m in read_glb(answer.content)[0]["materials"]}
    assert {"etch-bake-wood", "steel"} <= names, names  # the oak has a surface baked for the wood
    assert names.isdisjoint({"case wood", "case metal"})
    assert "material.wood=oak" in answer.headers["X-Etch-Colours"]
    assert "None of those materials has a texture" in refusal(shop, "cage", {"material": "steel", "texture": 128})
    assert "'chalk'" in refusal(shop, "cage", {"material": "chalk", "texture": 128})


def test_a_lorry_and_a_van_come_as_one_file_with_their_moves(shop: TestClient):
    lorry = meta(shop, "flatbed-lorry", length=1, bed="drop")
    assert lorry["asked"] == {
        "length": 1, "width": 1, "bed_length": 1, "bed_width": 1, "bed": "drop", "cab": "round", "deck": "ply", "lifted": [],
    }  # fmt: skip
    assert [m["name"] for m in lorry["moves"]] == ["drive", "drop near", "drop far", "drop rear"]
    assert len(lorry["pieces"]) == len(shelf.lorries()["lorry"])
    assert lorry["low"][1] == pytest.approx(kit_layouts.ROAD, abs=0.01)
    whole = file(shop, "flatbed-lorry", length=1, bed="drop")
    # `drop near` lets down the near side alone.
    rest, down = (np.concatenate([s.points for s in pose]) for pose in (whole.surfaces, whole.posed(1, 0.9)))
    shifted = rest[np.abs(rest - down).max(axis=1) > 0.05]
    assert len(shifted) > 0
    assert shifted[:, 2].min() > 0.4
    assert whole.triangles == lorry["triangles"]
    # One side taken off is a plain one, which this shelf has not got.
    assert "lorry-bed-side-plain" in refusal(shop, "flatbed-lorry", {"length": 1, "bed": "drop", "lifted": "near"}, 404)

    van = file(shop, "box-van", length=2, width=1)
    assert "drive" in [name for name, _ in van.clips]
    laid = kit_layouts.van_pieces(kit_layouts.van_layout(2, 1))
    assert [p.backwards for p in laid if p.stem == "van-wheel"] == [(), ("drive",)]


def test_every_size_a_lorry_can_be_is_asked_for_in_the_same_words():
    for length, width, columns, rows in kit_layouts.lorry_sizes():
        sizes = {"length": length, "width": width, "bed_length": columns, "bed_width": rows}
        ask = kits.Lorry.model_validate({**sizes, "lifted": ["near", "rear"]})
        assert kits.KITS["flatbed-lorry"].lay(ask)


def test_nothing_is_served_of_pieces_nobody_has_approved(shop: TestClient):
    with db.session() as s:
        for m in s.scalars(select(Model).where(Model.source_ref.in_(["cage-foot", "cage-cap"]))):
            m.status = "candidate"
        s.commit()
    assert refusal(shop, "cage", status=404).endswith(": cage-cap, cage-foot.")
    assert file(shop, "glass-case").triangles > 0


def test_a_thing_can_be_asked_for_by_its_number(shop: TestClient):
    number = meta(shop, "cage", inside="hen")["inside"][0]["model_id"]
    by_name, by_number = (shop.get(GLB.format("cage"), params={"inside": i}) for i in ("hen", f"id/{number}"))
    assert by_name.headers["ETag"] == by_number.headers["ETag"]


def test_a_file_is_made_once_and_the_longest_unasked_go(shop: TestClient, monkeypatch: pytest.MonkeyPatch):
    url = GLB.format("cage")
    first = shop.get(url)
    folder = Path(settings.cache_dir()) / "kits"
    [kept] = folder.iterdir()
    os.utime(kept, (1, 1))
    again = shop.get(url)
    assert (again.content, again.headers["ETag"]) == (first.content, first.headers["ETag"])
    assert kept.stat().st_mtime > 1  # used again, so it is not the next to go
    unchanged = shop.get(url, headers={"If-None-Match": first.headers["ETag"]})
    assert (unchanged.status_code, unchanged.content) == (304, b"")
    monkeypatch.setattr(kits, "KEPT", 2)
    os.utime(kept, (1, 1))
    for height in (2, 3):
        shop.get(url, params={"height": height})
    left = set(folder.iterdir())
    assert len(left) == 2
    assert kept not in left
