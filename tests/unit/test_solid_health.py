"""The model checks, on the smallest files that show each fault."""

import struct

import pytest
from strata_python.model3d import gltf, waste

from etch.solid import health


def a_model(*, wound_in: bool = False, two_sided: bool = False, moved: int | None = None, mode: int = 4) -> bytes:
    """Two triangles facing up under named nodes, and a clip that turns node `moved` (0 is the whole model)."""
    corners = [(0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)]
    order = (0, 2, 1) if wound_in else (0, 1, 2)
    binary = bytearray()
    views: list[dict[str, int]] = []
    accessors: list[dict[str, object]] = []

    def add(data: bytes, kind: str, component: int, count: int) -> int:
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)})
        binary.extend(data + b"\0" * (-len(data) % 4))
        accessors.append({"bufferView": len(views) - 1, "componentType": component, "count": count, "type": kind})
        return len(accessors) - 1

    position = add(b"".join(struct.pack("<3f", *c) for c in corners), "VEC3", 5126, 3)
    normal = add(struct.pack("<3f", 0.0, 1.0, 0.0) * 3, "VEC3", 5126, 3)
    indices = add(struct.pack("<3H", *order), "SCALAR", 5123, 3)
    primitive = {
        "attributes": {"POSITION": position, "NORMAL": normal},
        "indices": indices,
        "material": 0,
        "mode": mode,
    }
    doc: dict[str, object] = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "root", "children": [1, 2]}, {"name": "a", "mesh": 0}, {"name": "b", "mesh": 0}],
        "meshes": [{"primitives": [primitive]}],
        "materials": [{"doubleSided": two_sided}],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(binary)}],
    }
    if moved is not None:
        # -1: a clip that targets no node at all.
        target = {"path": "rotation"} | ({"node": moved} if moved >= 0 else {})
        doc["animations"] = [{"name": "sway", "channels": [{"target": target}]}]
    return gltf.join_glb(doc, bytes(binary))


def found(data: bytes) -> list[tuple[str, str]]:
    return [(f.check, f.severity) for f in health.check(data)]


def test_faces_wound_against_their_normals_fail_unless_two_sided() -> None:
    assert found(a_model()) == []
    assert found(a_model(wound_in=True)) == [("inside out", "fail")]
    assert found(a_model(wound_in=True, two_sided=True)) == []


def test_a_clip_that_only_moves_everything_is_pointed_out() -> None:
    assert found(a_model(moved=0)) == [("moves as one block", "warn")]
    assert found(a_model(moved=1)) == []


def test_what_is_not_a_triangle_list_or_moves_no_node_is_left_alone() -> None:
    assert found(a_model(wound_in=True, mode=1)) == []
    assert found(a_model(moved=-1)) == []


def test_wasted_triangles_are_warned_of_past_their_share(monkeypatch: pytest.MonkeyPatch) -> None:
    class Total:
        triangles, spare, empty, doubled, hidden = 100, 60, 3, 0, 10

    monkeypatch.setattr(waste, "audit", lambda _: None)
    monkeypatch.setattr(waste, "total", lambda _: Total())
    assert [f.check for f in health.wasted(b"")] == ["spare triangles", "flat or doubled"]
