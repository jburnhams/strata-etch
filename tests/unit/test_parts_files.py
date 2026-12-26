"""The parts files kept for assets: each must still be a list the library accepts."""

from pathlib import Path

import pytest
from pydantic import TypeAdapter
from strata_python import colours

FILES = sorted((Path(__file__).parents[2] / "docs" / "parts").glob("*.json"))


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_a_parts_file_is_a_sound_list(path: Path) -> None:
    colours.check_parts(TypeAdapter(list[colours.Part]).validate_json(path.read_bytes()))


def test_the_sofas_have_parts_files() -> None:
    assert sorted(p.stem for p in FILES) == ["kaykit-couch", "kaykit-couch-pillows"]
