"""Small real glTF files, made here so no test needs a pack: a box as a pack ships one (JSON, a .bin, a .png)."""

import io
import json
import wave
from collections.abc import Callable
from typing import Any

import numpy as np
from PIL import Image
from strata_python.model3d import gltf

from etch.solid.importer import Entry, Manifest

# Each face's four corners, wound anticlockwise from outside, on a box from (0,0,0) to (1,1,1).
FACES = [
    [(0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)],  # front (+z)
    [(1, 0, 0), (0, 0, 0), (0, 1, 0), (1, 1, 0)],  # back
    [(0, 1, 1), (1, 1, 1), (1, 1, 0), (0, 1, 0)],  # top
    [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)],  # bottom
    [(1, 0, 1), (1, 0, 0), (1, 1, 0), (1, 1, 1)],  # right (+x)
    [(0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)],  # left
]


def png(colour: tuple[int, int, int] = (200, 40, 40)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (2, 2), colour).save(out, "PNG")
    return out.getvalue()


def box(
    name: str = "box", node: dict[str, Any] | None = None, colour: tuple[int, int, int] = (200, 40, 40)
) -> dict[str, bytes]:
    """The files of a box one unit each way, 12 triangles: `<name>.gltf`, `<name>.bin` and the shared `paint.png`."""
    points = np.array([p for face in FACES for p in face], dtype="<f4")
    uv = np.full((24, 2), 0.5, dtype="<f4")
    order = np.array([i * 4 + k for i in range(6) for k in (0, 1, 2, 0, 2, 3)], dtype="<u2")
    parts = [points.tobytes(), uv.tobytes(), order.tobytes()]
    starts = [0, len(parts[0]), len(parts[0]) + len(parts[1])]
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, **(node or {})}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"source": 0}],
        "images": [{"uri": "paint.png"}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 24, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 1]},
            {"bufferView": 1, "componentType": 5126, "count": 24, "type": "VEC2"},
            {"bufferView": 2, "componentType": 5123, "count": 36, "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": s, "byteLength": len(p)} for s, p in zip(starts, parts, strict=True)
        ],
        "buffers": [{"uri": f"{name}.bin", "byteLength": sum(map(len, parts))}],
    }
    return {f"{name}.gltf": json.dumps(doc).encode(), f"{name}.bin": b"".join(parts), "paint.png": png(colour)}


ENTRIES = [
    Entry(name="carrot", file="carrot", category="food", tags="vegetable"),
    Entry(name="carrot", file="carrot_cut", category="food", variant="chopped", tags="vegetable"),
    Entry(
        name="car",
        file="car",
        category="vehicle",
        aliases=["motor car"],
        author="Ada",
        source="https://example.org/car",
    ),
    Entry(name="car", file="wagon", category="vehicle", variant="estate", aliases=["estate car"]),
]


def a_pack(**changes: Any) -> Manifest:
    """A pack of four boxes under two names."""
    given: dict[str, Any] = {
        "title": "Shapes",
        "author": "Grace",
        "licence": "CC0-1.0",
        "home": "https://example.org",
        "repo": "example/shapes",
        "revision": "a" * 40,
        "folder": "models",
        "ext": ".gltf",
        "models": ENTRIES,
    }
    return Manifest(**(given | changes))


def pack_files() -> dict[str, bytes]:
    """The pack's files: boxes of different widths, so no two are the same bytes."""
    files: dict[str, bytes] = {}
    for i, e in enumerate(ENTRIES):
        files |= box(e.file, {"scale": [i + 1, 1, 1]})
    return files


def reader(files: dict[str, bytes] | None = None) -> Callable[[str], bytes]:
    """Reads the pack's files as `importer.from_folder` would; a missing one is the same FileNotFoundError."""
    held = pack_files() if files is None else files

    def read(path: str) -> bytes:
        if path not in held:
            raise FileNotFoundError(f"no file {path}")
        return held[path]

    return read


def a_wav(frames: int = 100) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\1\0" * frames)
    return out.getvalue()


def a_walker() -> bytes:
    """A GLB box that slides along for two seconds, in an action called Walk."""
    files = box("box")
    doc: dict[str, Any] = json.loads(files["box.gltf"])
    times = np.array([0, 2], dtype="<f4").tobytes()
    moves = np.array([[0, 0, 0], [1, 0, 0]], dtype="<f4").tobytes()
    start = len(files["box.bin"])
    files["box.bin"] += times + moves
    doc["buffers"][0]["byteLength"] = len(files["box.bin"])
    doc["bufferViews"] += [
        {"buffer": 0, "byteOffset": start, "byteLength": len(times)},
        {"buffer": 0, "byteOffset": start + len(times), "byteLength": len(moves)},
    ]
    doc["accessors"] += [
        {"bufferView": 3, "componentType": 5126, "count": 2, "type": "SCALAR", "min": [0], "max": [2]},
        {"bufferView": 4, "componentType": 5126, "count": 2, "type": "VEC3"},
    ]
    doc["animations"] = [
        {
            "name": "Walk",
            "samplers": [{"input": 3, "output": 4}],
            "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}],
        }
    ]
    files["box.gltf"] = json.dumps(doc).encode()
    return gltf.pack(files["box.gltf"], files.__getitem__)


def boxed(clips: dict[str, list[tuple[float, tuple[float, ...]]]] | None = None, **more: Any) -> bytes:
    """A 1 m box under a node called `arm`, with moves that shift the arm."""
    files = box()
    doc, binary = gltf.split_glb(gltf.pack(files["box.gltf"], files.__getitem__))
    data = bytearray(binary)
    doc["materials"][0]["name"] = "coat"
    doc["nodes"] = [{"mesh": 0, "name": "arm", **more.pop("node", {})}]
    for name, keys in (clips or {}).items():
        starts = []
        for rows, kind in (([(t,) for t, _ in keys], "SCALAR"), ([v for _, v in keys], "VEC3")):
            block = np.array(rows, "<f4").tobytes()
            doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(block)})
            data += block
            doc["accessors"].append(
                {"bufferView": len(doc["bufferViews"]) - 1, "componentType": 5126, "count": len(rows), "type": kind}
            )
            starts.append(len(doc["accessors"]) - 1)
        doc.setdefault("animations", []).append(
            {
                "name": name,
                "samplers": [{"input": starts[0], "output": starts[1]}],
                "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}],
            }
        )
    doc["buffers"] = [{"byteLength": len(data)}]
    return gltf.join_glb(doc | more, bytes(data))
