"""The drawn-files cache is held to its size."""

import os
import time
from pathlib import Path

import pytest

from etch import cache, settings


def _file(name: str, age: float, size: int = 400) -> Path:
    path = Path(settings.cache_dir()) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    then = time.time() - age
    os.utime(path, (then, then))
    return path


@pytest.fixture
def small(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ETCH_HOME", str(tmp_path))
    monkeypatch.setattr(cache, "cap", lambda: 2000)


@pytest.mark.usefixtures("small")
def test_the_longest_unused_go_first_and_a_pair_goes_together() -> None:
    pair = [_file(f"looks/ahead/{'a' * 32}-scene.{end}", 9000) for end in ("bin", "json")]
    older = _file("one.glb", 8000)
    newer = [_file(f"{n}.png", 4000 - n) for n in range(3)]
    kept = [_file("scans/abc", 99999), _file("swatches/s.png", 99999), _file("one.glb.lock", 99999)]

    assert cache.trim() == 1600
    assert not any(p.exists() for p in pair)
    assert older.exists()
    assert all(p.exists() for p in [*newer, *kept])


@pytest.mark.usefixtures("small")
def test_the_maps_of_a_canopy_go_together() -> None:
    maps = [_file("canopy-ab-colour.png", 9000, 900), _file("canopy-ab-normals.png", 2000, 900)]
    older = _file("one.glb", 8000, 900)

    assert cache.trim() == 1800
    assert not older.exists()
    assert all(p.exists() for p in maps)


@pytest.mark.usefixtures("small")
def test_a_use_saves_a_file_and_new_ones_are_left() -> None:
    first, second = _file("first.png", 9000, 900), _file("second.png", 8000, 900)
    assert cache.used(str(first)) == str(first)
    _file("new.png", 0, 900)

    assert cache.trim() == 1800
    assert first.exists()
    assert not second.exists()


def test_the_size_is_a_setting() -> None:
    assert cache.cap() == 5_000_000_000
    with pytest.raises(ValueError, match="above 0"):
        settings.SETTINGS.save({"cache_gb": "0"})


def test_only_files_in_the_cache_are_touched(tmp_path: Path) -> None:
    model = tmp_path / "model.glb"
    model.write_bytes(b"x")
    os.utime(model, (1000, 1000))
    cache.used(str(model))
    assert model.stat().st_mtime == 1000
