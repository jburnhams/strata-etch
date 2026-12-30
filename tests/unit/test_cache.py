"""The drawn-files cache is held to its size."""

import os
import time
from pathlib import Path

import pytest
from strata_python.model3d import detail, still

from etch import cache, settings, textures
from etch.solid import shrink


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
    monkeypatch.setattr(cache, "cap", lambda: 2500)


@pytest.mark.usefixtures("small")
def test_the_longest_unused_go_first_and_a_pair_goes_together() -> None:
    pair = [_file(f"looks/ahead/{'a' * 32}-scene.{end}", 9000) for end in ("bin", "json")]
    older = _file("one.glb", 8000)
    newer = [_file(f"{n}.png", 4000 - n) for n in range(3)]
    kept = [_file("scans/abc", 99999999), _file("swatches/s.png", 99999999), _file("one.glb.lock", 99999)]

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


@pytest.mark.usefixtures("small")
def test_outdated_and_long_unused_files_go_though_there_is_room() -> None:
    sha = "a" * 64
    old = [f"{sha}-baked1-128.glb", f"{sha}-detail{detail.VERSION}-low.glb", f"{sha}-v0.png"]
    gone = [*(_file(n, 0, 10) for n in old), _file("old.png", 40 * 86400, 10)]
    stay = [
        _file(f"{sha}-baked{textures.VERSION}-128.glb", 0, 10),
        _file(f"{sha}-detail{detail.VERSION}.{shrink.VERSION}-low.glb", 0, 10),
        _file(f"{sha}-shrunk{shrink.VERSION}.glb", 0, 10),
        _file(f"{sha}-v{still.VERSION}-detail{detail.VERSION}-low.png", 0, 10),
        _file(f"looks/ahead/{'b' * 32}-scene.bin", 40 * 86400, 10),
    ]

    assert cache.trim() == 50
    assert not any(p.exists() for p in gone)
    assert all(p.exists() for p in stay)


@pytest.mark.usefixtures("small")
def test_replaced_prepared_copies_go_before_older_files() -> None:
    served = _file(f"looks/ahead/{'c' * 32}-scene.bin", 9000, 900)
    replaced = _file(f"looks/ahead/{'d' * 32}-scene.bin", 2000, 900)
    other = _file("one.glb", 5000, 900)
    pointer = _file("looks/ahead/current/scene-shop-medium", 0, 0)
    pointer.write_text("c" * 32)

    assert cache.trim() == 1800
    assert not replaced.exists()
    assert served.exists()
    assert other.exists()
