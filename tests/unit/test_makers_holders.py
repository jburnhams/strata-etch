"""The holders' pack holds what its maker makes, and its pieces meet without showing their ends."""

from pathlib import Path

import holders
import numpy as np
import pytest
from strata_python.model3d.gltf import Glb

from etch.solid import importer, kit_layouts

ENTRIES = holders.entries()


def test_every_piece_builds_with_the_parts_it_declares(tmp_path: Path):
    for entry in ENTRIES:
        target = tmp_path / f"{entry['file']}.glb"
        assert holders.build(entry["file"], target) > 0
        importer.validate_glb_parts(target.read_bytes(), entry.get("parts", []))


def test_the_manifest_lists_every_model_once():
    listed = {m.file: [p["id"] for p in m.parts] for m in importer.packs()["holders"].models}
    assert listed == {e["file"]: [p["id"] for p in e.get("parts", [])] for e in ENTRIES}


def test_the_layouts_use_every_piece_and_no_other():
    laid = {p.stem for h in (1, 2, 3) for p in (*kit_layouts.cage_layout(2, 1, h), *kit_layouts.case_layout(2, 1, h))}
    assert laid == set(holders.PIECES)


@pytest.mark.parametrize("stem", [s for s in holders.PIECES if s.endswith(("-edge", "-rim", "-wall", "-post"))])
def test_a_piece_that_runs_on_has_no_ends_and_stays_inside(stem: str, tmp_path: Path):
    """An end would lie in the plane of the side round the corner and show through it as a black patch."""
    path = tmp_path / "piece.glb"
    holders.build(stem, path)
    along = 1 if stem.endswith("-post") else 0
    for s in Glb(path.read_bytes()).surfaces:
        p = s.points[s.faces]
        assert p[..., 2].max() <= 1e-6
        ends = np.ptp(p[..., along], axis=1) < 1e-6  # a triangle square to the way it runs
        assert not ends.any() or stem.endswith("-wall")  # a wall's upright bars are open too, below
        if ends.any():
            assert np.abs(p[ends][..., along]).max() < 0.5
