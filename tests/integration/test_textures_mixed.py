from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import pytest

from etch import settings, textures

LEATHER = "base_materials.leather:leather_animal_preset"
STAND_IN = """import shutil, sys
src, out, size, *wanted = sys.argv[1:]
with open(__file__ + ".log", "a") as log:
    log.write(" ".join([size, *wanted]) + "\\n")
shutil.copy(src, out)
"""


def _box() -> bytes:
    points = struct.pack("<12f", 0, 0, 0, 1, 0, 0, 1, 0, 1, 0, 0, 1)
    indices = struct.pack("<6H", 0, 1, 2, 0, 2, 3)
    data = points + indices
    document = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "materials": [{"name": "top"}, {"name": "side"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": i + 1, "material": i} for i in (0, 1)]}],
        "buffers": [{"byteLength": len(data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": 48},
            {"buffer": 0, "byteOffset": 48, "byteLength": 12},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3", "min": [0, 0, 0], "max": [1, 0, 1]},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
            {"bufferView": 1, "byteOffset": 6, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
    }
    said = json.dumps(document).encode()
    said += b" " * (-len(said) % 4)
    body = struct.pack("<I4s", len(said), b"JSON") + said + struct.pack("<I4s", len(data), b"BIN\0") + data
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


def test_mixed_procedural_and_infinigen_worker_bake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = tmp_path / "stand_in_mix.py"
    script.write_text(STAND_IN)
    monkeypatch.setattr(textures, "WORKER", script)
    monkeypatch.setenv("ETCH_INFINIGEN_PYTHON", sys.executable)
    monkeypatch.setattr(settings, "cache_dir", lambda: str(tmp_path / "cache"))
    mixed_path = textures.bake(_box(), {"top": "procedural:brick", "side": LEATHER}, 128)
    assert Path(mixed_path).is_file()
    assert Path(f"{script}.log").read_text().splitlines() == [f"128 side={LEATHER}"]
