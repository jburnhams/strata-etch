from __future__ import annotations

import json
from pathlib import Path

import pytest

from etch import cli
from etch.generators.curated import CURATED_BUILDINGS, build_curated_pack


def test_cli_generate_building_and_town(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    b_out = tmp_path / "bakery.glb"
    meta_out = tmp_path / "bakery.json"
    assert (
        cli.main(
            [
                "generate",
                "building",
                "bakery",
                "--seed",
                "12",
                "--complexity",
                "3",
                "--animate",
                "--meta",
                str(meta_out),
                "--json",
                "-o",
                str(b_out),
            ]
        )
        == 0
    )
    assert b_out.exists()
    assert b_out.stat().st_size > 1000
    summary = json.loads(capsys.readouterr().out)
    assert summary["building_type"] == "bakery"
    assert summary["physics_parts"] >= 10
    meta = json.loads(meta_out.read_text(encoding="utf-8"))
    assert meta["params"]["building_type"] == "bakery"

    t_out = tmp_path / "town.glb"
    l_out = tmp_path / "town.json"
    assert (
        cli.main(
            [
                "generate",
                "town",
                "--preset",
                "village_green",
                "--count",
                "4",
                "--complexity",
                "2",
                "--layout-out",
                str(l_out),
                "-o",
                str(t_out),
            ]
        )
        == 0
    )
    assert t_out.exists()
    assert t_out.stat().st_size > 1000
    layout = json.loads(l_out.read_text(encoding="utf-8"))
    assert len(layout["placements"]) == 4


def test_cli_generate_pack_writes_selected_glbs_and_manifest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack_dir = tmp_path / "glbs"
    assert cli.main(["generate", "pack", "--out", str(pack_dir), "--only", "shed", "market-stall"]) == 0
    out = capsys.readouterr().out
    assert "2 curated building(s) generated" in out
    assert (pack_dir / "shed.glb").exists()
    assert (pack_dir / "market-stall.glb").exists()
    assert not (pack_dir / "castle-town.glb").exists()

    manifest = tmp_path / "buildings.toml"
    built = build_curated_pack(tmp_path / "all", write_pack=True, only=("shed",), manifest_path=manifest)
    assert len(built) == 1
    text = manifest.read_text(encoding="utf-8")
    assert "review = true" in text
    assert "real_size = true" in text
    assert "own_physics = true" in text
    assert len(CURATED_BUILDINGS) == 26


def test_cli_generate_prop_material_street_pack_and_from_doc(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p_out = tmp_path / "postbox.glb"
    assert (
        cli.main(["generate", "prop", "postbox", "--seed", "3", "--texture-size", "128", "--json", "-o", str(p_out)])
        == 0
    )
    assert p_out.exists()
    assert json.loads(capsys.readouterr().out)["prop_type"] == "postbox"

    assert cli.main(["generate", "material", "--list"]) == 0
    assert "brick" in capsys.readouterr().out
    with pytest.raises(ValueError, match="Specify a procedural material"):
        cli.main(["generate", "material"])
    maps_dir = tmp_path / "maps"
    sw_out = tmp_path / "brick.glb"
    assert (
        cli.main(["generate", "material", "brick", "--size", "64", "--maps-dir", str(maps_dir), "-o", str(sw_out)]) == 0
    )
    assert (maps_dir / "brick_albedo.png").exists()
    assert (maps_dir / "brick_orm.png").exists()
    assert sw_out.exists()

    sp_dir = tmp_path / "street_glbs"
    assert cli.main(["generate", "street-pack", "--out", str(sp_dir), "--only", "bollard", "duck-pond"]) == 0
    assert "3 curated streetscape prop(s) generated" in capsys.readouterr().out
    assert (sp_dir / "bollard.glb").exists()
    assert (sp_dir / "bollard-row.glb").exists()
    assert (sp_dir / "duck-pond.glb").exists()

    doc_out = tmp_path / "town_doc.json"
    t1_out = tmp_path / "t1.glb"
    assert (
        cli.main(
            [
                "generate",
                "town",
                "--preset",
                "village_green",
                "--count",
                "4",
                "--complexity",
                "2",
                "--doc-out",
                str(doc_out),
                "-o",
                str(t1_out),
            ]
        )
        == 0
    )
    assert doc_out.exists()
    t2_out = tmp_path / "t2.glb"
    assert cli.main(["generate", "town", "--from", str(doc_out), "-o", str(t2_out)]) == 0
    assert t2_out.exists()
