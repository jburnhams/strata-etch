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


def _box_glb(*, omit_minus_x: bool = False, flip_normals: bool = False) -> bytes:
    """Unit cube made of 6 quads (12 triangles), optionally dropping the -X face or flipping normals inward."""
    pts = [
        (-0.5, -0.5, -0.5),
        (0.5, -0.5, -0.5),
        (0.5, 0.5, -0.5),
        (-0.5, 0.5, -0.5),
        (-0.5, -0.5, 0.5),
        (0.5, -0.5, 0.5),
        (0.5, 0.5, 0.5),
        (-0.5, 0.5, 0.5),
    ]
    sides = [
        ((0, 3, 2, 1), (0.0, 0.0, -1.0)),  # -Z
        ((4, 5, 6, 7), (0.0, 0.0, 1.0)),  # +Z
        ((0, 1, 5, 4), (0.0, -1.0, 0.0)),  # -Y
        ((2, 3, 7, 6), (0.0, 1.0, 0.0)),  # +Y
        ((1, 2, 6, 5), (1.0, 0.0, 0.0)),  # +X
        ((0, 4, 7, 3), (-1.0, 0.0, 0.0)),  # -X
    ]
    pos_b = bytearray()
    nrm_b = bytearray()
    idx_b = bytearray()
    v = 0
    for (a, b, c, d), n in sides:
        if omit_minus_x and n == (-1.0, 0.0, 0.0):
            continue
        out_n = (-n[0], -n[1], -n[2]) if flip_normals else n
        for idx in (a, b, c, d):
            pos_b.extend(struct.pack("<3f", *pts[idx]))
            nrm_b.extend(struct.pack("<3f", *out_n))
        idx_b.extend(struct.pack("<6H", v, v + 1, v + 2, v, v + 2, v + 3))
        v += 4
    binary = bytes(pos_b + nrm_b + idx_b)
    doc: dict[str, object] = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "box", "mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2}]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": v, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5126, "count": v, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5123, "count": len(idx_b) // 2, "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_b)},
            {"buffer": 0, "byteOffset": len(pos_b), "byteLength": len(nrm_b)},
            {"buffer": 0, "byteOffset": len(pos_b) + len(nrm_b), "byteLength": len(idx_b)},
        ],
        "buffers": [{"byteLength": len(binary)}],
    }
    return gltf.join_glb(doc, binary)


def test_bloat_flags_heavy_counts_and_micro_detail(monkeypatch: pytest.MonkeyPatch) -> None:
    box = _box_glb()
    assert found(box) == []

    # Micro-detail bloat: mock _surface_stats to mirror a 280k-tri screw part on 0.04% area.
    monkeypatch.setattr(
        health,
        "_surface_stats",
        lambda doc, binary: (12_000, 10.0, {"+X": 10.0}, [(1000, 9.996), (11_000, 0.004)]),
    )
    assert [(f.check, f.severity) for f in health.check(box)] == [("micro-detail bloat", "fail")]

    monkeypatch.setattr(
        health,
        "_surface_stats",
        lambda doc, binary: (120_000, 10.0, {"+X": 10.0}, [(120_000, 10.0)]),
    )
    assert [(f.check, f.severity) for f in health.check(box)] == [("many triangles", "warn")]

    monkeypatch.setattr(
        health,
        "_surface_stats",
        lambda doc, binary: (250_000, 10.0, {"+X": 10.0}, [(250_000, 10.0)]),
    )
    assert [(f.check, f.severity) for f in health.check(box)] == [("too many triangles", "fail")]


def test_coplanar_sheets_warns_on_back_to_back_triangles() -> None:
    # 30 opposing pairs = 60 opposing triangles (>= COPLANAR_MIN=50) warns; same-winding duplicates do not.
    def build_pairs(*, opposing: bool, pairs: int) -> bytes:
        pos_b = bytearray()
        idx_b = bytearray()
        for i in range(pairs):
            x = float(i)
            pos_b.extend(struct.pack("<3f3f3f", x, 0.0, 0.0, x + 0.5, 0.0, 0.0, x, 1.0, 0.0))
            b = i * 3
            second = (b, b + 2, b + 1) if opposing else (b, b + 1, b + 2)
            idx_b.extend(struct.pack("<6H", b, b + 1, b + 2, *second))
        binary = bytes(pos_b + idx_b)
        doc: dict[str, object] = {
            "asset": {"version": "2.0"},
            "scenes": [{"nodes": [0]}],
            "nodes": [{"name": "sheet", "mesh": 0}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
            "accessors": [
                {"bufferView": 0, "componentType": 5126, "count": pairs * 3, "type": "VEC3"},
                {"bufferView": 1, "componentType": 5123, "count": pairs * 6, "type": "SCALAR"},
            ],
            "bufferViews": [
                {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_b)},
                {"buffer": 0, "byteOffset": len(pos_b), "byteLength": len(idx_b)},
            ],
            "buffers": [{"byteLength": len(binary)}],
        }
        return gltf.join_glb(doc, binary)

    assert found(build_pairs(opposing=True, pairs=30)) == [("pinched sheets", "warn")]
    assert found(build_pairs(opposing=False, pairs=55)) == []
    assert found(_box_glb()) == []

    # Inactive scene with a sparse accessor omitting bufferView must not crash health.check.
    doc, binary = gltf.split_glb(_box_glb())
    assert isinstance(doc["meshes"], list)
    assert isinstance(doc["nodes"], list)
    assert isinstance(doc["accessors"], list)
    doc["accessors"].append({"componentType": 5126, "count": 3, "type": "VEC3", "sparse": {"count": 0}})
    doc["meshes"].append({"primitives": [{"attributes": {"POSITION": len(doc["accessors"]) - 1}}]})
    doc["nodes"].append({"mesh": len(doc["meshes"]) - 1})
    doc["scenes"].append({"nodes": [len(doc["nodes"]) - 1]})  # type: ignore[union-attr]
    assert found(gltf.join_glb(doc, binary)) == []


def test_check_level_catches_missing_side_and_flipped_normals(monkeypatch: pytest.MonkeyPatch) -> None:
    full = _box_glb()
    assert health.check_level(full, full) == []
    # Global area loss (<85%) when -X vanishes from a unit cube (83.3% kept).
    missing_back = _box_glb(omit_minus_x=True)
    res_back = health.check_level(full, missing_back)
    assert [(f.check, f.severity) for f in res_back] == [("broken medium level", "fail")]
    # Flipped normals in medium fail.
    flipped = _box_glb(flip_normals=True)
    assert [(f.check, f.severity) for f in health.check_level(full, flipped)] == [("medium inside out", "fail")]
    # Per-side loss when global area stays >= 85% (90% total, -X lost 80%).
    calls = iter(
        [
            (100, 10.0, {"+X": 1.0, "-X": 1.0, "+Y": 2.0, "-Y": 2.0, "+Z": 2.0, "-Z": 2.0}, []),
            (80, 9.2, {"+X": 1.0, "-X": 0.2, "+Y": 2.0, "-Y": 2.0, "+Z": 2.0, "-Z": 2.0}, []),
        ]
    )
    monkeypatch.setattr(health, "_surface_stats", lambda doc, binary: next(calls))
    res_side = health.check_level(full, full)
    assert [(f.check, f.severity) for f in res_side] == [("broken medium level", "fail")]
    assert "-X side" in res_side[0].message

    # Tiny scale (1e-7) must still normalize nonzero cross products into cardinal buckets.
    monkeypatch.undo()
    tiny_full_doc, tiny_full_bin = gltf.split_glb(full)
    tiny_miss_doc, tiny_miss_bin = gltf.split_glb(missing_back)
    for d in (tiny_full_doc, tiny_miss_doc):
        assert isinstance(d["nodes"], list)
        d["nodes"][0]["scale"] = [4e-7, 1e-7, 1e-7]
    tiny_res = health.check_level(
        gltf.join_glb(tiny_full_doc, tiny_full_bin), gltf.join_glb(tiny_miss_doc, tiny_miss_bin)
    )
    assert [(f.check, f.severity) for f in tiny_res] == [("broken medium level", "fail")]
    assert "-X side" in tiny_res[0].message


def test_check_looks_warns_when_light_preview_is_heavier_than_medium(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from strata_python.model3d.looks import light as looks_light

    box = _box_glb()
    assert health.check_looks(box) == []

    def fake_detailed(_scene: object, detail: str) -> object:
        if detail == "light":
            return SimpleNamespace(facts={"corners": 300}, data=b"x" * 200)
        return SimpleNamespace(facts={"corners": 90}, data=b"x" * 80)

    monkeypatch.setattr(looks_light, "detailed", fake_detailed)
    assert [(f.check, f.severity) for f in health.check_looks(box)] == [("bloated light preview", "warn")]
