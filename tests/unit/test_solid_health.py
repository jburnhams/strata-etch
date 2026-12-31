"""The model checks: re-exported `strata_python.model3d.health` checks plus Etch's scale and semantic VLM checks."""

import struct
from pathlib import Path
from typing import Any

import pytest
from strata_python.clients import models as sm
from strata_python.clients.taxonomy import Concept as TaxonomyConcept
from strata_python.clients.taxonomy import WorldFacts
from strata_python.model3d import gltf, waste
from strata_python.model3d import health as shared_health

from etch.solid import health, real


def a_model(*, wound_in: bool = False, two_sided: bool = False, moved: int | None = None, mode: int = 4) -> bytes:
    """One centred triangle facing up under named nodes, and a clip that turns node `moved` (0 is the whole model)."""
    corners = [(-0.5, 0.0, 0.5), (0.5, 0.0, 0.5), (-0.5, 0.0, -0.5)]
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
    normal = add(b"".join(struct.pack("<3f", 0.0, 1.0, 0.0) for _ in range(3)), "VEC3", 5126, 3)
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
        target = {"path": "rotation"} | ({"node": moved} if moved >= 0 else {})
        doc["animations"] = [{"name": "sway", "channels": [{"target": target}]}]
    return gltf.join_glb(doc, bytes(binary))


def _box_glb(*, omit_minus_x: bool = False, flip_normals: bool = False, height: float = 1.0) -> bytes:
    """Unit-footprint box resting on y=0 with optional height, omitted -X, or inward normals."""
    pts = [
        (-0.5, 0.0, -0.5),
        (0.5, 0.0, -0.5),
        (0.5, height, -0.5),
        (-0.5, height, -0.5),
        (-0.5, 0.0, 0.5),
        (0.5, 0.0, 0.5),
        (0.5, height, 0.5),
        (-0.5, height, 0.5),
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


def found(data: bytes) -> list[tuple[str, str]]:
    return [(f.check, f.severity) for f in health.check(data)]


def test_reexported_shared_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    assert found(a_model()) == []
    assert found(a_model(wound_in=True)) == [("inside out", "fail")]
    assert found(a_model(wound_in=True, two_sided=True)) == []
    assert found(a_model(moved=0)) == [("moves as one block", "warn")]
    assert found(a_model(moved=1)) == []
    assert health.inside_out(*gltf.split_glb(a_model(wound_in=True, mode=1))) == []
    assert found(a_model(moved=-1)) == []

    class Total:
        triangles, spare, empty, doubled, hidden = 100, 60, 3, 0, 10

    monkeypatch.setattr(waste, "audit", lambda _: None)
    monkeypatch.setattr(waste, "total", lambda _: Total())
    assert [f.check for f in health.wasted(b"")] == ["spare triangles", "flat or doubled"]

    box = _box_glb()
    monkeypatch.setattr(
        shared_health,
        "_surface_stats",
        lambda doc, binary, model=None: (12_000, 10.0, {"+X": 10.0}, [(1000, 9.996), (11_000, 0.004)]),
    )
    assert found(box) == [("micro-detail bloat", "fail")]


def test_check_scale_and_expected_size() -> None:
    chair = TaxonomyConcept(
        id=1,
        name="chair",
        names=(),
        category="furniture",
        meaning="",
        heading="chair",
        world=WorldFacts(measure="h", size_m=0.9, mass_kg=5.0, basis="measured"),
    )
    exp = health.expected_size(chair)
    assert exp is not None
    assert exp.metres == pytest.approx(0.9)
    assert health.check_scale((0.5, 1.0, 0.5), exp) == []
    assert health.check_scale((0.5, 5.0, 0.5), exp, real_size=False) == []

    big = health.check_scale((0.5, 4.0, 0.5), exp)
    assert [(f.check, f.severity) for f in big] == [("unexpected size", "warn")]
    small = health.check_scale((0.5, 0.1, 0.5), exp)
    assert [(f.check, f.severity) for f in small] == [("unexpected size", "warn")]

    # Falls back to bundled sizes.txt when Taxonomy concept has no world facts.
    plain = TaxonomyConcept(id=2, name="toaster", names=(), category="kitchen", meaning="", heading="toaster")
    fallback = health.expected_size(plain)
    assert fallback is None or isinstance(fallback, real.Size)


def test_check_semantic_verdicts_and_disk_cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    monkeypatch.setattr(health.settings, "cache_dir", lambda: str(cache_dir))

    box = _box_glb()
    calls: list[dict[str, Any]] = []
    reply: dict[str, Any] = {
        "matches_name": True,
        "intact": True,
        "resting_naturally": True,
        "reason": "clean box",
    }

    def fake_ask(prompt: str, **kwargs: Any) -> dict[str, Any]:
        calls.append({"prompt": prompt, **kwargs})
        assert Path(kwargs["image"]).is_file()
        return {"json": reply, "text": ""}

    monkeypatch.setattr(sm, "ask", fake_ask)

    # Verify check_semantic uses top-down pitch on upright assets and steeper pitch on flat assets.
    seen_cams: list[tuple[float, float]] = []
    real_camera = health.still.camera

    def spy_camera(yaw: float = health.still.YAW, pitch: float = health.still.PITCH) -> Any:
        seen_cams.append((yaw, pitch))
        return real_camera(yaw, pitch)

    monkeypatch.setattr(health.still, "camera", spy_camera)

    # Dry run (write_cache=False) does not touch disk.
    assert health.check_semantic(box, "crate", sha256="abc", write_cache=False) == []
    assert list(cache_dir.iterdir()) == []
    assert health.cached_semantic("abc", "crate") is None
    assert len(calls) == 1
    assert [p for _, p in seen_cams] == [health.SEMANTIC_PITCH, health.SEMANTIC_PITCH]
    assert all(p < 0 for _, p in seen_cams)

    # Flat asset (h=0.02 vs max(w, d)=1.0) uses steeper top-down pitch.
    seen_cams.clear()
    flat_box = _box_glb(height=0.02)
    assert health.check_semantic(flat_box, "keyboard", sha256="flat", write_cache=False) == []
    assert [p for _, p in seen_cams] == [health.SEMANTIC_FLAT_PITCH, health.SEMANTIC_FLAT_PITCH]
    assert all(p < health.SEMANTIC_PITCH for _, p in seen_cams)

    # Write cache, then second call reads cache without calling VLM again.
    assert health.check_semantic(box, "crate", sha256="abc", write_cache=True) == []
    assert len(calls) == 3
    assert health.check_semantic(box, "crate", sha256="abc", use_cache=True) == []
    assert len(calls) == 3
    assert health.cached_semantic("abc", "crate") == []

    # Verdicts map to fail/fail/warn findings.
    reply = {
        "matches_name": False,
        "intact": False,
        "resting_naturally": False,
        "reason": "upside-down broken banana",
    }
    res = health.check_semantic(box, "locker", sha256="def", use_cache=False, write_cache=True)
    assert [(f.check, f.severity) for f in res] == [
        ("wrong object", "fail"),
        ("damaged mesh", "fail"),
        ("wrong orientation", "warn"),
    ]
    assert [(f.check, f.severity) for f in health.cached_semantic("def", "locker") or []] == [
        ("wrong object", "fail"),
        ("damaged mesh", "fail"),
        ("wrong orientation", "warn"),
    ]

    # Malformed verdict raises ValueError instead of caching garbage.
    monkeypatch.setattr(sm, "ask", lambda *a, **kw: {"json": {"matches_name": "yes"}, "text": ""})
    with pytest.raises(ValueError, match="malformed verdict"):
        health.check_semantic(box, "desk", sha256="ghi", use_cache=False)
