"""Sculpts rounded shapes onto a 29-bone skeleton and exports flat-material GLBs with NLA animation clips.

A part is one named flat Principled BSDF material (no textures, no vertex colours), so `strata_python.colours.recolour_glb`
can repaint every part directly.

Axes are Blender's: Z up, front faces -Y, left is +X. `export_yup=True` maps Blender `-Y` to glTF `+Z`.
Heights are in metres. Needs Python with `bpy`, `numpy`, and `scikit-image`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import bpy
import numpy as np
from mathutils import Matrix, Vector
from skimage.measure import marching_cubes

V = np.array


def v(*c):
    return np.array(c, dtype=float)


def srgb_to_linear(hex_rgb: str) -> tuple[float, float, float, float]:
    clean = hex_rgb.lstrip("#")
    rgb = [int(clean[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb], 1.0)


def flat_material(name: str, hex_rgb: str, rough: float = 0.8, metallic: float = 0.0):
    """Creates or reuses a flat Principled BSDF material with no texture and no vertex colours."""
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.use_nodes = True
    shader = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = srgb_to_linear(hex_rgb)
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metallic
    return material


@dataclass
class Shape:
    """A rounded SDF shape, its bounding box, and the bone it moves with."""

    far: object
    low: np.ndarray
    high: np.ndarray
    bone: str


def limb(bone, a, b, ra, rb=None):
    """A capsule/cone with round ends from `a` to `b`."""
    a, b, rb = V(a, float), V(b, float), ra if rb is None else rb
    ab = b - a
    n = max(ab @ ab, 1e-12)

    def far(p):
        t = np.clip((p - a) @ ab / n, 0, 1)
        return np.linalg.norm(p - a - t[..., None] * ab, axis=-1) - (ra + (rb - ra) * t)

    r = max(ra, rb)
    return Shape(far, np.minimum(a, b) - r, np.maximum(a, b) + r, bone)


def egg(bone, at, radii, turn=(0, 0, 0)):
    """An ellipsoid, turned by degrees about X, Y and Z."""
    at, radii = V(at, float), V(radii, float)
    m = np.array(
        Matrix.Rotation(math.radians(turn[2]), 3, "Z")
        @ Matrix.Rotation(math.radians(turn[1]), 3, "Y")
        @ Matrix.Rotation(math.radians(turn[0]), 3, "X")
    )

    def far(p):
        q = (p - at) @ m
        k0, k1 = np.linalg.norm(q / radii, axis=-1), np.linalg.norm(q / radii**2, axis=-1)
        return k0 * (k0 - 1) / np.maximum(k1, 1e-9)

    r = np.abs(m) @ radii
    return Shape(far, at - r, at + r, bone)


def disc(bone, at, radius, half, turn=(0, 0, 0), soft=0.01, top=None):
    """A drum standing on Z, `top` its radius at the top if tapered."""
    at = V(at, float)
    top = radius if top is None else top
    m = np.array(
        Matrix.Rotation(math.radians(turn[2]), 3, "Z")
        @ Matrix.Rotation(math.radians(turn[1]), 3, "Y")
        @ Matrix.Rotation(math.radians(turn[0]), 3, "X")
    )

    def far(p):
        q = (p - at) @ m
        t = np.clip((q[..., 2] + half) / (2 * half), 0, 1)
        dx = np.hypot(q[..., 0], q[..., 1]) - (radius + (top - radius) * t) + soft
        dz = np.abs(q[..., 2]) - half + soft
        return np.minimum(np.maximum(dx, dz), 0) + np.hypot(np.maximum(dx, 0), np.maximum(dz, 0)) - soft

    r = math.hypot(max(radius, top), half)
    return Shape(far, at - r, at + r, bone)


def chain(bones, points, radii):
    """Limbs end to end through `points`; `bones` is one name or one per segment."""
    names = [bones] * (len(points) - 1) if isinstance(bones, str) else bones
    return [limb(n, a, b, ra, rb) for n, a, b, ra, rb in zip(names, points, points[1:], radii, radii[1:], strict=False)]


def curve(start, *bends):
    """Points from `start`, each offset added to the previous."""
    out = [V(start, float)]
    for b in bends:
        out.append(out[-1] + V(b, float))
    return out


@dataclass
class Part:
    """Shapes sharing one flat material."""

    colour: str
    shapes: list
    melt: float = 0.02
    grow: float = 0.0
    cut: list = field(default_factory=list)
    keep: object = None
    detail: float = 1.0
    rough: float = 0.8


def mirrored(shapes):
    """Mirrors shapes across X=0 and swaps `.L` -> `.R` bone names."""
    out = []
    for s in shapes:
        flip = v(-1, 1, 1)
        low, high = np.minimum(s.low * flip, s.high * flip), np.maximum(s.low * flip, s.high * flip)
        name = s.bone.replace(".L", ".R")
        out.append(Shape(lambda p, s=s: s.far(p * v(-1, 1, 1)), low, high, name))
    return out


class Pair(list):
    """Left-side shapes meshed separately from their right-side mirror."""


def both(shapes):
    return Pair(shapes)


def grown(parts, centre, k):
    """Scales `parts` by `k` about `centre`."""
    out = []
    for q in parts:

        def bigger(s):
            return Shape(
                lambda p, s=s: k * s.far((p - centre) / k + centre),
                (s.low - centre) * k + centre,
                (s.high - centre) * k + centre,
                s.bone,
            )

        keep = (lambda p, f=q.keep: k * f((p - centre) / k + centre)) if q.keep else None
        out.append(
            replace(
                q,
                shapes=type(q.shapes)(map(bigger, q.shapes)),
                melt=q.melt * k,
                grow=q.grow * k,
                cut=type(q.cut)(map(bigger, q.cut)),
                keep=keep,
            )
        )
    return out


def surface(part, x, z):
    """How far forward (-Y) the part's front is at `(x, z)`."""
    y = np.linspace(-0.8, 0.1, 361)
    d = field_of(part)(np.stack([np.full_like(y, x), y, np.full_like(y, z)], axis=1))
    return float(y[np.argmax(d < 0)])


def field_of(part):
    k = max(part.melt, 1e-4)
    cut = [*part.cut, *mirrored(part.cut)] if isinstance(part.cut, Pair) else part.cut

    def far(points):
        each = np.stack([s.far(points) for s in part.shapes])
        least = each.min(axis=0)
        d = least - k * np.log(np.exp(-(each - least) / k).sum(axis=0)) - part.grow
        for c in cut:
            d = np.maximum(d, -c.far(points))
        return np.maximum(d, part.keep(points)) if part.keep else d

    return far


def mesh(part, name, palette, steps=64):
    low = np.min([s.low for s in part.shapes], axis=0) - part.grow - part.melt - 0.01
    high = np.max([s.high for s in part.shapes], axis=0) + part.grow + part.melt + 0.01
    step = max((high - low).max() / (steps * part.detail), 0.0025)
    axes = [np.arange(a, b + step, step) for a, b in zip(low, high, strict=True)]
    p = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1)
    k = max(part.melt, 1e-4)
    verts, faces, _, _ = marching_cubes(np.pad(field_of(part)(p), 1, constant_values=1.0), 0.0, spacing=(step,) * 3)
    verts = verts + low - step
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts.tolist(), [], faces[:, ::-1].tolist())
    o = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(o)
    data.materials.append(flat_material(part.colour, palette[part.colour], rough=part.rough))
    bpy.context.view_layer.objects.active = o
    smooth = o.modifiers.new("smooth", "SMOOTH")
    smooth.factor, smooth.iterations = 0.5, 4
    fewer = o.modifiers.new("fewer", "DECIMATE")
    fewer.ratio = min(1.0, max(160, 480 * part.detail * len(part.shapes) ** 0.5) / len(faces))
    for m in (smooth, fewer):
        bpy.ops.object.modifier_apply(modifier=m.name)
    data.validate()
    data.polygons.foreach_set("use_smooth", [True] * len(data.polygons))
    at = np.array([x.co for x in data.vertices])
    each = np.stack([s.far(at) for s in part.shapes], axis=1)
    pull = np.exp(-(each - each.min(axis=1, keepdims=True)) / max(k * 1.3, 0.004))
    bones = sorted({s.bone for s in part.shapes})
    weights = np.stack([pull[:, [i for i, s in enumerate(part.shapes) if s.bone == b]].max(axis=1) for b in bones], axis=1)
    weights[weights < 0.05] = 0
    top = np.sort(weights, axis=1)[:, -4:].min(axis=1, keepdims=True) if len(bones) > 4 else 0
    weights = np.where(weights >= top, weights, 0)
    weights /= weights.sum(axis=1, keepdims=True)
    for j, b in enumerate(bones):
        group = o.vertex_groups.new(name=b)
        for i in np.nonzero(weights[:, j])[0]:
            group.add([int(i)], float(weights[i, j]), "REPLACE")
    return o


def skeleton(bones):
    """Creates an armature from `{name: (parent, head, tail)}`."""
    arm = bpy.data.objects.new("skeleton", bpy.data.armatures.new("skeleton"))
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for name, (parent, head, tail) in bones.items():
        b = arm.data.edit_bones.new(name)
        b.head, b.tail = Vector(head), Vector(tail)
        b.parent = arm.data.edit_bones[parent] if parent else None
    bpy.ops.object.mode_set(mode="OBJECT")
    for b in arm.pose.bones:
        b.rotation_mode = "QUATERNION"
    return arm


def record(arm, name, seconds, pose, loop=True, rate=12):
    """Keys `pose(t)` onto the skeleton as a muted NLA track."""
    action = bpy.data.actions.new(name)
    arm.animation_data_create()
    arm.animation_data.action = action
    count = round(seconds * rate)
    fps = bpy.context.scene.render.fps
    last = {}
    for i in range(count + 1):
        t = i / count
        p = pose(t % 1 if loop else t)
        for b in arm.pose.bones:
            n = [*p.get(b.name, (0, 0, 0)), 0, 0, 0][:6]
            rest = b.bone.matrix_local.to_3x3()
            turn = (
                Matrix.Rotation(math.radians(n[2]), 3, "Z")
                @ Matrix.Rotation(math.radians(n[1]), 3, "Y")
                @ Matrix.Rotation(math.radians(n[0]), 3, "X")
            )
            q = (rest.inverted() @ turn @ rest).to_quaternion()
            if b.name in last and q.dot(last[b.name]) < 0:
                q.negate()
            last[b.name] = b.rotation_quaternion = q
            b.location = rest.inverted() @ Vector((n[3], -n[4], n[5]))
            b.scale = p.get(b.name + "*", (1, 1, 1))
            frame = i / rate * fps
            b.keyframe_insert("rotation_quaternion", frame=frame)
            if b.name in ("root", "hips") or any(n[3:]):
                b.keyframe_insert("location", frame=frame)
            if b.name + "*" in p:
                b.keyframe_insert("scale", frame=frame)
    track = arm.animation_data.nla_tracks.new()
    track.name = name
    track.strips.new(name, 0, action)
    track.mute = True
    arm.animation_data.action = None
    for b in arm.pose.bones:
        b.rotation_quaternion, b.location, b.scale = (1, 0, 0, 0), (0, 0, 0), (1, 1, 1)


def export_glb(out):
    bpy.ops.export_scene.gltf(
        filepath=str(out),
        export_animation_mode="NLA_TRACKS",
        export_force_sampling=False,
        export_optimize_animation_size=True,
        export_yup=True,
    )


def build(bones, parts, palette, moves, out):
    """Builds one rigged animal GLB with flat named materials and NLA animation clips."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    made = []
    for i, part in enumerate(parts):
        pair = isinstance(part.shapes, Pair)
        sides = [replace(part, shapes=list(part.shapes)), replace(part, shapes=mirrored(part.shapes))] if pair else [part]
        made += [mesh(side, f"{i:02d}-{n}-{part.colour}", palette) for n, side in enumerate(sides)]
    arm = skeleton(bones)
    bpy.ops.object.select_all(action="DESELECT")
    for o in made:
        o.select_set(True)
    bpy.context.view_layer.objects.active = made[0]
    bpy.ops.object.join()
    body = bpy.context.object
    body.name = "body"
    body.parent = arm
    body.modifiers.new("skeleton", "ARMATURE").object = arm
    for name, (seconds, pose, loop, *rate) in moves.items():
        record(arm, name, seconds, pose, loop, *rate)
    export_glb(out)
    return len(body.data.polygons)
