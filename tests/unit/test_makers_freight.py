"""Freight Shift's pack holds what its makers make. Cargo and depot need no Blender, so they are built here."""

import sys
from pathlib import Path

from etch.solid import importer

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "makers"))

import freight
import freight_cargo
import freight_depot


def test_cargo_and_depot_build_with_the_parts_they_declare(tmp_path: Path):
    for entry in (*freight_cargo.ENTRIES, *freight_depot.ENTRIES):
        target = tmp_path / f"{entry['file']}.glb"
        assert freight.build_freight(entry["file"], target) > 0
        importer.validate_glb_parts(target.read_bytes(), entry.get("parts", []))


def test_the_manifest_lists_every_model_once():
    listed = {m.file for m in importer.packs()["freight"].models}
    made = {e["file"] for e in (*freight_cargo.ENTRIES, *freight_depot.ENTRIES)}
    assert listed == made | set(freight.MARLOW_FILES)
