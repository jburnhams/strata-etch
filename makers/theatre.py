"""Procedural 3D theatre models for The Silly Theatre (`theatre-stage`, `theatre-audience`, `theatre-tomato`, `theatre-chair`).

All models use clean flat named Principled BSDF materials (no textures, no vertex colours) so
`strata_python.colours.recolour_glb` repaints every declared part directly.
Axes are Blender's: Z up, front faces `-Y` (glTF `+Z` after `export_yup=True`).
"""

from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from sculpt import export_glb, flat_material, record, skeleton

STAGE_PALETTE = {
    "wood": "6E4326",
    "arch": "8C1F2E",
    "curtains": "A51D33",
    "gold": "D4A24C",
    "backdrop": "241A2E",
}
AUDIENCE_PALETTE = {"silhouette": "120E17", "seats": "3B1C26"}
TOMATO_PALETTE = {"skin": "D32F2F", "stem": "388E3C"}
CHAIR_PALETTE = {"frame": "7C4F2B", "cushion": "8C2433"}


def _box(name: str, at: tuple[float, float, float], size: tuple[float, float, float], mat_name: str, hex_rgb: str):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((*size, 1.0)))
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(at)
    bpy.context.scene.collection.objects.link(obj)
    mesh.materials.append(flat_material(mat_name, hex_rgb, rough=0.78))
    return obj


def _uv_sphere(
    name: str,
    at: tuple[float, float, float],
    scale: tuple[float, float, float],
    mat_name: str,
    hex_rgb: str,
    segs=16,
    rings=10,
):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=rings, radius=0.5, matrix=Matrix.Diagonal((*scale, 1.0)))
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(at)
    bpy.context.scene.collection.objects.link(obj)
    mesh.materials.append(flat_material(mat_name, hex_rgb, rough=0.7))
    for poly in mesh.polygons:
        poly.use_smooth = True
    return obj


def _cylinder(
    name: str,
    at: tuple[float, float, float],
    radius: float,
    depth: float,
    mat_name: str,
    hex_rgb: str,
    segs=14,
    rot=(0.0, 0.0, 0.0),
):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=radius, radius2=radius, depth=depth)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(at)
    obj.rotation_euler = rot
    bpy.context.scene.collection.objects.link(obj)
    mesh.materials.append(flat_material(mat_name, hex_rgb, rough=0.72))
    for poly in mesh.polygons:
        poly.use_smooth = True
    return obj


def _join_with_weights(objects_and_bones: list[tuple[object, str]], arm, name: str):
    """Joins mesh objects, applying transforms first and assigning 100% weight to each object's bone."""
    bpy.ops.object.select_all(action="DESELECT")
    for obj, bone in objects_and_bones:
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        group = obj.vertex_groups.new(name=bone)
        group.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
        obj.select_set(False)
    bpy.ops.object.select_all(action="DESELECT")
    for obj, _ in objects_and_bones:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects_and_bones[0][0]
    bpy.ops.object.join()
    joined = bpy.context.object
    joined.name = name
    joined.parent = arm
    joined.modifiers.new("skeleton", "ARMATURE").object = arm
    return joined


def _pleated_curtain(
    name: str, x_start: float, x_end: float, y: float, height: float, pleats: int, mat_name: str, hex_rgb: str
):
    pieces = []
    width = (x_end - x_start) / pleats
    for i in range(pleats):
        cx = x_start + (i + 0.5) * width
        dy = 0.045 if i % 2 == 0 else -0.045
        pieces.append(
            _cylinder(f"{name}-{i}", (cx, y + dy, height / 2), abs(width) * 0.62, height, mat_name, hex_rgb, segs=12)
        )
    return pieces


def build_stage(out) -> int:
    """Wooden theatre stage, red/gold proscenium arch, dark backdrop, and animated opening curtains (`open` clip)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bones = {
        "root": (None, (0, 0, 0), (0, 0, 0.2)),
        "curtain.L": ("root", (-1.15, -0.65, 1.3), (-1.15, -0.65, 1.5)),
        "curtain.R": ("root", (1.15, -0.65, 1.3), (1.15, -0.65, 1.5)),
    }
    arm = skeleton(bones)
    static = [
        (_box("floor", (0, 0, -0.10), (5.6, 3.0, 0.20), "wood", STAGE_PALETTE["wood"]), "root"),
        (_box("apron", (0, -1.52, -0.11), (5.7, 0.14, 0.22), "gold", STAGE_PALETTE["gold"]), "root"),
        (_box("backdrop", (0, 1.35, 1.45), (5.1, 0.12, 2.9), "backdrop", STAGE_PALETTE["backdrop"]), "root"),
        (_box("pillar-L", (-2.48, -0.65, 1.45), (0.48, 0.45, 2.95), "arch", STAGE_PALETTE["arch"]), "root"),
        (_box("pillar-R", (2.48, -0.65, 1.45), (0.48, 0.45, 2.95), "arch", STAGE_PALETTE["arch"]), "root"),
        (_box("lintel", (0, -0.65, 2.95), (5.5, 0.52, 0.45), "arch", STAGE_PALETTE["arch"]), "root"),
        (_box("valance", (0, -0.78, 2.66), (4.65, 0.18, 0.34), "curtains", STAGE_PALETTE["curtains"]), "root"),
        (_box("trim", (0, -0.92, 2.84), (4.9, 0.08, 0.09), "gold", STAGE_PALETTE["gold"]), "root"),
    ]
    left_pleats = [
        (p, "curtain.L")
        for p in _pleated_curtain("curtainL", -2.30, 0.02, -0.65, 2.62, 8, "curtains", STAGE_PALETTE["curtains"])
    ]
    right_pleats = [
        (p, "curtain.R")
        for p in _pleated_curtain("curtainR", -0.02, 2.30, -0.65, 2.62, 8, "curtains", STAGE_PALETTE["curtains"])
    ]
    joined = _join_with_weights([*static, *left_pleats, *right_pleats], arm, "stage")

    def open_clip(t: float):
        e = t * t * (3 - 2 * t)
        sx = 1.0 - 0.72 * e
        return {
            "curtain.L": (0, 0, 0, -1.02 * e, 0, 0),
            "curtain.R": (0, 0, 0, 1.02 * e, 0, 0),
            "curtain.L*": (sx, 1.0, 1.0),
            "curtain.R*": (sx, 1.0, 1.0),
        }

    record(arm, "open", 1.0, open_clip, loop=False, rate=16)
    export_glb(out)
    return len(joined.data.polygons)


def build_audience(out) -> int:
    """MST3K-style silhouette row of 7 seated viewers with `idle`, `applause`, and `boo` clips."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    count = 7
    xs = [-1.8 + i * 0.6 for i in range(count)]
    heights = [0.68, 0.74, 0.64, 0.78, 0.66, 0.73, 0.69]
    bones: dict[str, tuple[str | None, tuple[float, float, float], tuple[float, float, float]]] = {
        "root": (None, (0, 0, 0), (0, 0, 0.1)),
    }
    for i, (x, h) in enumerate(zip(xs, heights, strict=True)):
        bones[f"viewer.{i}"] = ("root", (x, 0, 0.25), (x, 0, h))
        bones[f"arm.{i}.L"] = (f"viewer.{i}", (x + 0.16, 0, h - 0.26), (x + 0.18, 0, h - 0.04))
        bones[f"arm.{i}.R"] = (f"viewer.{i}", (x - 0.16, 0, h - 0.26), (x - 0.18, 0, h - 0.04))
    arm = skeleton(bones)

    pieces = []
    for i, (x, h) in enumerate(zip(xs, heights, strict=True)):
        # Theatre seat back
        pieces.append(
            (_box(f"seat-{i}", (x, 0.16, 0.26), (0.48, 0.12, 0.56), "seats", AUDIENCE_PALETTE["seats"]), "root")
        )
        # Viewer shoulders, neck, head, and arms in silhouette
        pieces.append(
            (
                _uv_sphere(
                    f"torso-{i}", (x, 0, 0.28), (0.44, 0.26, 0.42), "silhouette", AUDIENCE_PALETTE["silhouette"]
                ),
                f"viewer.{i}",
            )
        )
        pieces.append(
            (
                _uv_sphere(f"head-{i}", (x, 0, h), (0.26, 0.24, 0.29), "silhouette", AUDIENCE_PALETTE["silhouette"]),
                f"viewer.{i}",
            )
        )
        if i % 3 == 0:
            # Cute hair tuft / bow silhouette variety
            pieces.append(
                (
                    _uv_sphere(
                        f"tuft-{i}",
                        (x + 0.06, 0, h + 0.13),
                        (0.12, 0.10, 0.12),
                        "silhouette",
                        AUDIENCE_PALETTE["silhouette"],
                    ),
                    f"viewer.{i}",
                )
            )
        elif i % 3 == 1:
            pieces.append(
                (
                    _uv_sphere(
                        f"earL-{i}",
                        (x + 0.09, 0, h + 0.14),
                        (0.09, 0.07, 0.10),
                        "silhouette",
                        AUDIENCE_PALETTE["silhouette"],
                    ),
                    f"viewer.{i}",
                )
            )
            pieces.append(
                (
                    _uv_sphere(
                        f"earR-{i}",
                        (x - 0.09, 0, h + 0.14),
                        (0.09, 0.07, 0.10),
                        "silhouette",
                        AUDIENCE_PALETTE["silhouette"],
                    ),
                    f"viewer.{i}",
                )
            )
        pieces.append(
            (
                _cylinder(
                    f"armL-{i}",
                    (x + 0.21, 0, h - 0.16),
                    0.055,
                    0.28,
                    "silhouette",
                    AUDIENCE_PALETTE["silhouette"],
                    segs=10,
                ),
                f"arm.{i}.L",
            )
        )
        pieces.append(
            (
                _cylinder(
                    f"armR-{i}",
                    (x - 0.21, 0, h - 0.16),
                    0.055,
                    0.28,
                    "silhouette",
                    AUDIENCE_PALETTE["silhouette"],
                    segs=10,
                ),
                f"arm.{i}.R",
            )
        )

    joined = _join_with_weights(pieces, arm, "audience")

    def idle_clip(t: float):
        out = {}
        for i in range(count):
            phase = 2 * math.pi * (t + i * 0.13)
            out[f"viewer.{i}"] = (2.5 * math.sin(phase), 3.0 * math.cos(2 * phase), 0)
        return out

    def applause_clip(t: float):
        out = {}
        for i in range(count):
            phase = 2 * math.pi * (t * 4 + i * 0.11)
            clap = 0.5 + 0.5 * math.sin(phase)
            out[f"viewer.{i}"] = (-4 * clap, 0, 0, 0, 0, 0.05 * clap)
            out[f"arm.{i}.L"] = (-50, -18 - 22 * clap, 0)
            out[f"arm.{i}.R"] = (-50, 18 + 22 * clap, 0)
        return out

    def boo_clip(t: float):
        out = {}
        for i in range(count):
            phase = 2 * math.pi * (t * 3 + i * 0.17)
            shake = math.sin(phase)
            out[f"viewer.{i}"] = (8, 10 * shake, 6 * shake)
            out[f"arm.{i}.L"] = (-20 + 25 * shake, -25, 0)
            out[f"arm.{i}.R"] = (-20 - 25 * shake, 25, 0)
        return out

    record(arm, "idle", 2.4, idle_clip, loop=True, rate=12)
    record(arm, "applause", 1.2, applause_clip, loop=True, rate=16)
    record(arm, "boo", 1.4, boo_clip, loop=True, rate=16)
    export_glb(out)
    return len(joined.data.polygons)


def build_tomato(out) -> int:
    """Round flat-material red tomato with leafy green stem for wrong-request throws."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    body = _uv_sphere(
        "tomato-body", (0, 0, 0.09), (0.20, 0.20, 0.16), "skin", TOMATO_PALETTE["skin"], segs=18, rings=12
    )
    stem = _cylinder("tomato-stem", (0, 0, 0.18), 0.015, 0.055, "stem", TOMATO_PALETTE["stem"], segs=8)
    leaves = [
        _cylinder(
            f"leaf-{i}",
            (math.cos(a) * 0.036, math.sin(a) * 0.036, 0.165),
            0.022,
            0.010,
            "stem",
            TOMATO_PALETTE["stem"],
            segs=6,
        )
        for i, a in enumerate([k * 2 * math.pi / 5 for k in range(5)])
    ]
    bpy.ops.object.select_all(action="DESELECT")
    for obj in (body, stem, *leaves):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    joined = bpy.context.object
    joined.name = "tomato"
    export_glb(out)
    return len(joined.data.polygons)


def build_chair(out) -> int:
    """Sturdy flat-material theatre chair with recolourable frame and cushion."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    parts = [
        _box("seat", (0, 0, 0.42), (0.48, 0.46, 0.05), "frame", CHAIR_PALETTE["frame"]),
        _box("cushion", (0, -0.01, 0.465), (0.42, 0.40, 0.06), "cushion", CHAIR_PALETTE["cushion"]),
        _box("leg-fl", (-0.19, -0.18, 0.20), (0.055, 0.055, 0.40), "frame", CHAIR_PALETTE["frame"]),
        _box("leg-fr", (0.19, -0.18, 0.20), (0.055, 0.055, 0.40), "frame", CHAIR_PALETTE["frame"]),
        _box("leg-bl", (-0.19, 0.18, 0.44), (0.055, 0.055, 0.88), "frame", CHAIR_PALETTE["frame"]),
        _box("leg-br", (0.19, 0.18, 0.44), (0.055, 0.055, 0.88), "frame", CHAIR_PALETTE["frame"]),
        _box("back-top", (0, 0.18, 0.82), (0.44, 0.045, 0.14), "frame", CHAIR_PALETTE["frame"]),
        _box("back-mid", (0, 0.18, 0.62), (0.40, 0.04, 0.08), "frame", CHAIR_PALETTE["frame"]),
    ]
    bpy.ops.object.select_all(action="DESELECT")
    for obj in parts:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    joined = bpy.context.object
    joined.name = "chair"
    export_glb(out)
    return len(joined.data.polygons)


THEATRE_BUILDERS = {
    "theatre-stage": build_stage,
    "theatre-audience": build_audience,
    "theatre-tomato": build_tomato,
    "theatre-chair": build_chair,
}


def _hex(palette: dict[str, str], key: str) -> str:
    return f"#{palette[key].lower()}"


def theatre_parts(slug: str) -> list[dict]:
    if slug == "theatre-stage":
        return [
            {
                "id": "curtains",
                "default": _hex(STAGE_PALETTE, "curtains"),
                "main": True,
                "any_colour": True,
                "materials": ["curtains"],
            },
            {"id": "arch", "default": _hex(STAGE_PALETTE, "arch"), "any_colour": True, "materials": ["arch"]},
            {"id": "wood", "default": _hex(STAGE_PALETTE, "wood"), "any_colour": True, "materials": ["wood"]},
        ]
    if slug == "theatre-audience":
        return [
            {
                "id": "silhouette",
                "default": _hex(AUDIENCE_PALETTE, "silhouette"),
                "main": True,
                "any_colour": True,
                "materials": ["silhouette"],
            },
            {"id": "seats", "default": _hex(AUDIENCE_PALETTE, "seats"), "any_colour": True, "materials": ["seats"]},
        ]
    if slug == "theatre-tomato":
        return [
            {
                "id": "skin",
                "default": _hex(TOMATO_PALETTE, "skin"),
                "main": True,
                "any_colour": True,
                "materials": ["skin"],
            },
            {"id": "stem", "default": _hex(TOMATO_PALETTE, "stem"), "any_colour": True, "materials": ["stem"]},
        ]
    if slug == "theatre-chair":
        return [
            {
                "id": "frame",
                "default": _hex(CHAIR_PALETTE, "frame"),
                "main": True,
                "any_colour": True,
                "materials": ["frame"],
            },
            {"id": "cushion", "default": _hex(CHAIR_PALETTE, "cushion"), "any_colour": True, "materials": ["cushion"]},
        ]
    raise KeyError(f"Unknown theatre model: {slug}")
