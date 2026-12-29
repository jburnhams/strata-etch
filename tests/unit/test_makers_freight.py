"""Freight Shift's pack holds what its makers make. Cargo, depot and lorry need no Blender, so they are built here."""

from pathlib import Path

import freight
import freight_cargo
import freight_depot
import freight_lorry
import numpy as np
import pytest
from fastapi.testclient import TestClient
from strata_python.clients.taxonomy import Material
from strata_python.colours import read_glb
from strata_python.model3d.gltf import Glb

from etch import db, materials
from etch.solid import importer
from etch.words import VOCABULARY
from tests.conftest import TestTaxonomy

HERE = (*freight_cargo.ENTRIES, *freight_depot.ENTRIES, *freight_lorry.ENTRIES)


def test_cargo_depot_and_lorry_build_with_the_parts_they_declare(tmp_path: Path):
    for entry in HERE:
        target = tmp_path / f"{entry['file']}.glb"
        assert freight.build_freight(entry["file"], target) > 0
        importer.validate_glb_parts(target.read_bytes(), entry.get("parts", []))


def test_the_manifest_lists_every_model_once():
    listed = {m.file: [p["id"] for p in m.parts] for m in importer.packs()["freight"].models}
    assert set(listed) == {e["file"] for e in HERE} | set(freight.MARLOW_FILES)
    # The parts are what a game may ask to change, so a maker that gains one must have its manifest written again.
    assert all(listed[e["file"]] == [p["id"] for p in e.get("parts", [])] for e in HERE)


def test_every_size_of_lorry_is_laid_out_from_pieces_that_exist():
    sizes = freight_lorry.sizes()
    assert {(length, width) for length, width, _, _ in sizes} == {(n, w) for n in range(1, 5) for w in (1, 2)}
    assert {(columns, rows) for _, _, columns, rows in sizes} == {(c, r) for c in range(1, 5) for r in range(1, 4)}
    used: set[str] = set()
    for length, width, columns, rows in sizes:
        for style in freight_lorry.BEDS:
            for cab in freight_lorry.CABS:
                laid = freight_lorry.lorry_layout(length, width, columns, rows, style=style, cab=cab)
                stems = [stem for stem, _, _ in laid]
                used |= set(stems)
                assert len(set(laid)) == len(laid)  # no piece twice in one place
                assert stems.count(f"lorry-cab-{cab}-{width}") == 1
                assert stems.count(f"lorry-chassis-frame-{width}") == length
                squares = sorted((x, z) for stem, (x, _, z), _ in laid if "-deck-" in stem)
                # The van's own squares, so that cargo goes to the same places in either.
                assert squares == sorted(
                    (c - (columns - 1) / 2, r - (rows - 1) / 2) for c in range(columns) for r in range(rows)
                )
                around = [stem for stem in stems if "-side-" in stem or "-head-" in stem]
                assert len(around) == 2 * (columns + rows)
    assert used == set(freight_lorry.LORRY)


def test_a_wide_bed_is_held_up_clear_of_the_wheels():
    for length, width, columns, rows in freight_lorry.sizes():
        laid = freight_lorry.lorry_layout(length, width, columns, rows)
        axles = [x for stem, (x, _, _), _ in laid if "-axle-" in stem]
        arms = [x for stem, (x, _, _), _ in laid if stem.endswith("outrigger")]
        assert (len(arms) >= 2 * 2) == (rows > width)  # two a side at least, and none where nothing hangs over
        assert all(abs(x - a) > freight_depot.TYRE for x in arms for a in axles)
        hung = [x for stem, (x, _, _), _ in laid if stem.endswith(("-tank", "-box"))]
        assert all(abs(x - a) > 0.27 + freight_depot.TYRE for x in hung for a in axles)


def test_a_lorry_that_could_not_stand_is_refused():
    lay = freight_lorry.lorry_layout
    for size, why in (
        ((5, 1, 1, 1), "1 to 4 units"),
        ((3, 3, 3, 3), "1 or 2 wide"),
        ((4, 2, 5, 2), "1 to 4 squares"),
        ((3, 2, 3, 1), "1 on 2"),
        ((3, 1, 3, 3), "3 on 1"),
        ((1, 2, 3, 2), "one square longer"),
    ):
        with pytest.raises(ValueError, match=why):
            lay(*size)
    with pytest.raises(ValueError, match="plain, drop, stake, kerb"):
        lay(2, 1, 2, 1, style="tipper")
    with pytest.raises(ValueError, match="near, far or rear"):
        lay(2, 1, 2, 1, lifted=("front",))


def test_a_lifted_side_is_down_to_its_rim_and_any_deck_goes_with_any_sides():
    laid = freight_lorry.lorry_layout(2, 1, 2, 2, style="stake", deck="chequer", lifted=("near",))
    near = [stem for stem, (_, _, z), turn in laid if "-side-" in stem and z == 1 and turn == 0]
    assert near == ["lorry-bed-side-plain"] * 2
    assert [stem for stem, _, _ in laid].count("lorry-bed-side-stake") == 4
    assert [stem for stem, _, _ in laid].count("lorry-bed-deck-chequer") == 4


def _made(stem: str, tmp_path: Path) -> bytes:
    path = tmp_path / f"{stem}.glb"
    freight_lorry.build(f"freight-{stem}", path)
    return path.read_bytes()


def _points(glb: bytes, attribute: str = "POSITION") -> dict[str, np.ndarray]:
    """Every corner of a model that has no turned nodes, by its material."""
    model = Glb(glb)
    found: dict[str, list[np.ndarray]] = {}
    for node in model.doc["nodes"]:
        if "mesh" in node:
            shift = np.array(node.get("translation", (0, 0, 0))) if attribute == "POSITION" else 0
            for p in model.doc["meshes"][node["mesh"]]["primitives"]:
                name = model.doc["materials"][p["material"]]["name"]
                found.setdefault(name, []).append(model.numbers(p["attributes"][attribute]) + shift)
    return {name: np.concatenate(rows) for name, rows in found.items()}


def test_tiles_fill_their_square_and_stay_out_of_the_cargo(tmp_path: Path):
    for deck in ("timber", "timber-b", "timber-c", "ply", "chequer"):
        points = np.concatenate(list(_points(_made(f"lorry-bed-deck-{deck}", tmp_path)).values()))
        assert np.allclose(points[:, (0, 2)].min(axis=0), -0.5, atol=1e-4)
        assert np.allclose(points[:, (0, 2)].max(axis=0), 0.5, atol=1e-4)
        assert points[:, 1].max() < 0.002
        assert points[:, 1].min() == pytest.approx(freight_lorry.UNDER, abs=1e-4)
    for style in freight_lorry.BEDS:
        points = np.concatenate(list(_points(_made(f"lorry-bed-side-{style}", tmp_path)).values()))
        assert points[:, 2].min() > -0.001
        assert (points[:, 0].min(), points[:, 0].max()) == pytest.approx((-0.5, 0.5), abs=1e-3)


def test_a_cabs_skin_faces_outwards(tmp_path: Path):
    """Wound the wrong way it looks right in Blender, which draws both sides, and has no roof in a game."""
    for name in freight_lorry.CABS:
        glb = _made(f"lorry-cab-{name}-2", tmp_path)
        at, facing = _points(glb)["cream"], _points(glb, "NORMAL")["cream"]
        roof = (at[:, 1] > at[:, 1].max() - 0.03) & (abs(facing[:, 1]) > 0.8) & (abs(at[:, 2]) > 0.4)  # past the badge
        assert roof.any()
        assert (facing[roof, 1] > 0).all()
        glass, out = _points(glb)["glass"], _points(glb, "NORMAL")["glass"]
        screen = (glass[:, 0] < -0.9) & (abs(glass[:, 2]) < 0.95)  # and not the windows at its sides
        assert screen.any()
        assert (out[screen, 0] < 0).all()


def test_the_vans_cab_faces_outwards_too(tmp_path: Path):
    path = tmp_path / "van-cab-2.glb"
    freight_depot.build("freight-van-cab-2", path)
    at, facing = _points(path.read_bytes())["cream"], _points(path.read_bytes(), "NORMAL")["cream"]
    roof = (at[:, 1] > at[:, 1].max() - 0.03) & (abs(facing[:, 1]) > 0.8) & (abs(at[:, 2]) > 0.4)  # past the badge
    assert roof.any()
    assert (facing[roof, 1] > 0).all()


def test_what_is_wanted_of_a_lorry_is_asked_only_of_the_pieces_that_have_it():
    wanted = {"colour.paint": "red", "material.deck": "oak", "material.frame": "aluminium"}
    assert freight_lorry.finish("lorry-cab-nose-1", wanted) == {"colour.paint": "red"}
    assert freight_lorry.finish("lorry-bed-deck-ply", wanted) == {"material.deck": "oak", "material.frame": "aluminium"}
    assert freight_lorry.finish("lorry-chassis-axle-2", wanted) == {}


def test_etch_serves_a_bed_in_other_materials_and_a_cab_in_another_colour(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path
) -> None:
    taxonomy.made_of = tuple(
        Material(900 + i, name, family)
        for i, (name, family) in enumerate((("oak", "wood"), ("aluminium", "metal"), ("steel", "metal")))
    )
    VOCABULARY.client = taxonomy
    looks = tmp_path / "looks.json"
    looks.write_text(
        '[{"name": "oak", "colour": "#b58a55", "metallic": 0, "roughness": 0.6, "recipe": "procedural:wood_grain"},'
        ' {"name": "aluminium", "colour": "#cfd2d6", "metallic": 1, "roughness": 0.4},'
        ' {"name": "steel", "colour": "#b4b8bc", "metallic": 1, "roughness": 0.35}]'
    )
    stems = ("lorry-bed-deck-chequer", "lorry-bed-side-stake", "lorry-cab-nose-1")
    for stem in stems:
        freight_lorry.build(f"freight-{stem}", tmp_path / f"freight-{stem}.glb")
    pack = importer.packs()["freight"]
    pack = pack.model_copy(
        update={"models": [m for m in pack.models if m.file.removeprefix("freight-") in stems], "review": False}
    )
    with db.session() as s:
        got = importer.load(s, "freight", pack, lambda name: (tmp_path / name).read_bytes())
        assert (got.added, got.skipped) == (3, [])
        for look in materials.load(s, looks):
            materials.set_status(s, look, "approved")

    def ask(stem: str, **wanted: str) -> tuple[str, dict[str, str]]:
        """What Etch says it did, and what each kind of thing in the file is now made of."""
        params = {k.replace("_", "."): v for k, v in wanted.items()} | {"variant": stem}
        answer = client.get("/api/v1/models/freight shift/model.glb", params=params)
        assert answer.status_code == 200, answer.text
        document, _ = read_glb(answer.content)
        names = [m["name"] for m in document["materials"]]
        drawn = {names[p["material"]] for mesh in document["meshes"] for p in mesh["primitives"]}
        return answer.headers["X-Etch-Colours"], dict.fromkeys(drawn, "")

    said, drawn = ask(stems[0], material_deck="oak", material_frame="aluminium")
    assert said == "material.deck=oak;material.frame=aluminium"
    assert set(drawn) == {"oak", "aluminium", "gridline"}
    said, drawn = ask(stems[1], material_sides="steel")  # a part that was painted from a picture
    assert "steel" in drawn
    assert "side wood" not in drawn
    said, _ = ask(stems[0], material_deck="oak", texture="128")
    assert said == "material.deck=oak;texture=128"
    said, _ = ask(stems[2], colour_paint="#b3262e")
    assert said == "paint=#b3262e"
    refused = client.get("/api/v1/models/freight shift/model.glb", params={"variant": stems[2], "material.deck": "oak"})
    assert refused.status_code == 400
