"""The living hedge's parts: built for real, held to what the library will ask of them."""

import tomllib
from pathlib import Path

import pytest
from strata_python import colours
from strata_python.model3d import detail, gltf

from etch.cli import main
from etch.generators import foliage
from etch.solid import importer


def _doc(glb: bytes):
    return gltf.split_glb(glb)[0]


@pytest.fixture(scope="module")
def built() -> dict[str, bytes]:
    return {part.file: glb for part, glb in foliage.build_hedge_pack()}


def test_every_part_has_clips_and_the_library_can_make_lighter_copies_of_it(built: dict[str, bytes]) -> None:
    assert len(built) == len(foliage.HEDGE_PARTS)
    for name, glb in built.items():
        assert detail.plain(_doc(glb)), name
        # The painted shading holds the medium and low levels close to full; the far copy is the one that pays.
        low = detail.lighten(glb, "low")
        assert gltf.Glb(low).triangles < gltf.Glb(glb).triangles, name
        assert gltf.Glb(detail.lighten(glb, "tiny")).triangles < gltf.Glb(glb).triangles * 0.4, name
        clips = [a["name"] for a in _doc(glb)["animations"]]
        assert clips
        assert [a["name"] for a in _doc(low)["animations"]] == clips
    assert [a["name"] for a in _doc(built["robin"])["animations"]] == ["hop", "peck", "flap", "look"]


def test_a_clip_loops_and_the_bytes_are_the_same_each_time(built: dict[str, bytes]) -> None:
    doc, binary = gltf.split_glb(built["hedge-blossom"])
    for clip in doc["animations"]:
        for sampler in clip["samplers"]:
            accessor = doc["accessors"][sampler["output"]]
            view = doc["bufferViews"][accessor["bufferView"]]
            data = binary[view["byteOffset"] : view["byteOffset"] + view["byteLength"]]
            step = len(data) // accessor["count"]
            assert data[:step] == pytest.approx(data[-step:]) or accessor["type"] == "VEC4"
    again = foliage.generate_hedge_part(next(p for p in foliage.HEDGE_PARTS if p.file == "hedge-blossom"))[0]
    assert again == built["hedge-blossom"]


def test_the_written_pack_is_the_committed_one_and_waits_for_a_person(tmp_path: Path) -> None:
    manifest = tmp_path / "hedge.toml"
    foliage.build_hedge_pack(tmp_path / "glb", write_pack=True, manifest_path=manifest)
    assert manifest.read_text("utf-8") == foliage.HEDGE_PACK_MANIFEST.read_text("utf-8")
    pack = importer.Manifest.model_validate(tomllib.loads(manifest.read_text("utf-8")))
    assert pack.review
    for e in pack.models:
        glb = (tmp_path / "glb" / f"{e.file}.glb").read_bytes()
        assert glb
        assert bool(e.parts) == (e.category == "plant"), e.file


def test_the_command_writes_the_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["generate", "hedge-pack", "-o", str(tmp_path)]) == 0
    assert "8 hedge part(s) generated" in capsys.readouterr().out
    assert (tmp_path / "robin.glb").exists()


def test_foliage_moves_leaf_by_leaf_and_not_only_as_one_block(built: dict[str, bytes]) -> None:
    for name, clip_name in (("hedge-leaves", "rustle"), ("hedge-leaves-willow", "sway"), ("hedge-clump", "rustle"),
                            ("hedge-berries", "bob"), ("hedge-blossom", "sway")):  # fmt: skip
        doc = _doc(built[name])
        clip = next(a for a in doc["animations"] if a["name"] == clip_name)
        assert len({channel["target"]["node"] for channel in clip["channels"]}) >= 4, (name, clip_name)
        low = _doc(detail.lighten(built[name], "low"))
        assert len(next(a for a in low["animations"] if a["name"] == clip_name)["channels"]) == len(clip["channels"])


def test_the_robins_faces_point_the_way_their_normals_do(built: dict[str, bytes]) -> None:
    """A face wound backwards is culled, and the body looks inside out on the review page."""
    model = gltf.Glb(built["robin"])
    backwards = faces = 0
    for mesh in model.doc["meshes"]:
        for part in mesh["primitives"]:
            at, out = (model.numbers(part["attributes"][k]) for k in ("POSITION", "NORMAL"))
            for a, b, c in model.numbers(part["indices"]).astype(int)[:, 0].reshape(-1, 3):
                u, v = at[b] - at[a], at[c] - at[a]
                face = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
                backwards += sum(face[k] * (out[a][k] + out[b][k] + out[c][k]) for k in range(3)) < -1e-9
                faces += 1
    assert backwards < faces * 0.002  # a few slivers at a crease lean past their smoothed normal


def test_each_leaf_has_its_own_shade(built: dict[str, bytes]) -> None:
    model = gltf.Glb(built["hedge-leaves"])
    means: set[float] = set()
    for node in model.doc["nodes"]:
        if "-leaf" not in node.get("name", ""):
            continue
        for part in model.doc["meshes"][node["mesh"]]["primitives"]:
            if model.doc["materials"][part["material"]]["name"].startswith("leaves"):
                means.add(round(float(model.numbers(part["attributes"]["COLOR_0"]).mean()), 2))
    assert len(means) >= 5


def test_leaf_groups_can_be_painted_each_their_own_colour() -> None:
    part = next(p for p in foliage.HEDGE_PARTS if p.file == "hedge-leaves")
    glb, raw = foliage.generate_hedge_part(part)
    parts = [colours.Part.model_validate(p) for p in raw]
    assert [p.id for p in parts] == ["leaves", "leaves-2", "leaves-3"]
    assert not any(p.main for p in parts)  # so `material=` still means the whole model
    painted = gltf.split_glb(colours.recolour_glb(glb, parts, {"leaves-2": "#c62828"}))[0]
    before, after = ({m["name"]: m["pbrMetallicRoughness"] for m in d["materials"]} for d in (_doc(glb), painted))
    assert {n for n in before if before[n] != after[n]} == {"leaves 2"}
