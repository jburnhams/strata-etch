"""Mending a shop's model: the faults `health.check` finds go, and nothing else changes."""

import numpy as np
import pytest
from strata_python.model3d import gltf

from etch.solid import health, mend
from tests.unit.test_solid_health import _box_glb  # pyright: ignore[reportPrivateUsage]


def rewound(glb: bytes, faces: slice = slice(None)) -> bytes:
    """The box with the corners of these faces the other way round."""
    doc, binary = gltf.split_glb(glb)
    at = doc["bufferViews"][2]["byteOffset"]
    order = np.frombuffer(binary, "<u2", 36, at).reshape(-1, 3).copy()
    order[faces] = order[faces][:, ::-1]
    return gltf.join_glb(doc, binary[:at] + order.tobytes())


def test_a_sound_model_keeps_its_bytes() -> None:
    assert not mend.needed(_box_glb())
    assert mend.mended(_box_glb()) == _box_glb()


def test_a_closed_piece_wound_backward_is_turned() -> None:
    bad = rewound(_box_glb())
    assert mend.needed(bad)
    good = gltf.Glb(mend.mended(bad))
    assert (good.triangles, good.size) == (12, (1.0, 1.0, 1.0))
    assert health.check(mend.mended(bad)) == []
    [box] = good.surfaces
    a, b, c = (box.points[box.faces[:, i]] for i in range(3))
    assert np.einsum("ij,ij->i", a, np.cross(b, c)).sum() > 0  # encloses its volume from outside


def test_normals_that_point_inwards_are_replaced_and_the_winding_kept() -> None:
    bad = _box_glb(flip_normals=True)
    good = gltf.Glb(mend.mended(bad))
    assert health.check(mend.mended(bad)) == []
    [was], [now] = gltf.Glb(bad).surfaces, good.surfaces
    np.testing.assert_allclose(now.points[now.faces], was.points[was.faces])


def test_only_the_wrong_faces_of_a_piece_change() -> None:
    doc, binary = gltf.split_glb(_box_glb())
    normals = doc["bufferViews"][1]["byteOffset"]
    turned = np.frombuffer(binary, "<f4", 72, normals).copy()
    turned[:12] *= -1  # one side of the six
    bad = gltf.join_glb(doc, binary[:normals] + turned.tobytes() + binary[normals + 288 :])
    good = mend.mended(bad)
    assert health.check(good) == []
    assert gltf.split_glb(good)[0]["accessors"][0]["count"] == 24 + 6  # its two faces have corners of their own
    assert mend.mended(good) == good


def test_a_heavy_model_is_trimmed_to_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    n = 40
    across = np.linspace(0, 1, n + 1, dtype="<f4")
    x, z = np.meshgrid(across, across)
    points = np.stack([x, np.zeros_like(x), z], axis=2).reshape(-1, 3)
    corner = (np.arange(n)[:, None] * (n + 1) + np.arange(n)).reshape(-1)
    order = np.stack([corner, corner + n + 1, corner + 1, corner + 1, corner + n + 1, corner + n + 2], axis=1)
    parts = [points.tobytes(), order.astype("<u4").tobytes()]
    doc = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(points), "type": "VEC3"},
            {"bufferView": 1, "componentType": 5125, "count": order.size, "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(parts[0])},
            {"buffer": 0, "byteOffset": len(parts[0]), "byteLength": len(parts[1])},
        ],
        "buffers": [{"byteLength": sum(map(len, parts))}],
    }
    heavy = gltf.join_glb(doc, b"".join(parts))
    monkeypatch.setattr(health, "HEAVY_WARN", 1000)
    assert gltf.Glb(heavy).triangles == 3200
    light = gltf.Glb(mend.mended(heavy))
    assert light.triangles <= 1000
    assert light.size == pytest.approx((1, 0, 1), abs=0.001)
