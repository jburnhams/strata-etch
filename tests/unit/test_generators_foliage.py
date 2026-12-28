"""The living hedge's parts: built for real, held to what the library will ask of them."""

import tomllib
from pathlib import Path

import pytest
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
        assert not e.parts


def test_the_command_writes_the_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["generate", "hedge-pack", "-o", str(tmp_path)]) == 0
    assert "8 hedge part(s) generated" in capsys.readouterr().out
    assert (tmp_path / "robin.glb").exists()
