"""Marlow, Freight Shift's dispatch clerk, and the wooden folding rule Marlow measures the gap with.

Marlow is a pangolin on the shared 30-bone standing rig (`rig.py`) with the shared 26 moves (`moves.py`), so a game can
treat Marlow as any other standing animal, and has six moves more: `rule_hold`, `rule_unfold`, `rule_fold`, `measure`,
`point` and `lower`. The scales are laid one by one over the sculpted body, each pressed onto its surface and lifted at
the tip, so a low sun catches every edge; they and the jacket are nodes of their own.

The rule (`freight-folding-rule`) is five links of 20 cm, so open it is one grid square, 1.0 m, end to end. Its middle
link never moves, so it stays centred open or shut. Attach it to Marlow's `carry.two` with no offset and the quaternion
(x, y, z, w) = (0, 0.7071, 0.7071, 0), which undoes the turn every animal's socket rests with (its local +Y is forward and
its +Z is up), and start its `unfold`/`fold` with Marlow's `rule_unfold`/`rule_fold`: they share the times in `CLICKS`.

Blender's axes for Marlow (Z up, front -Y); glTF's for the rule (Y up, front +Z).
"""

from __future__ import annotations

import io
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import bpy
import numpy as np
from animals import EYES, arm, at, eyes, feet, frame, leg, mitten, ring, torso
from moves import Manner, blink, bump, moves, pose, s
from sculpt import Pair, Part, both, chain, disc, egg, field_of, limb, mesh, mirrored, record, skeleton, surface, v
from strata_python.model3d.builder import MaterialSpec, SceneBuilder
from strata_python.model3d.gltf import join_glb, split_glb
from strata_python.model3d.slim import slim
from strata_python.model3d.textures import (
    PBRMaps,
    apply_pbr_textures,
    generate_pbr,
    height_to_ao,
    height_to_normal,
    tileable_fbm,
)

Pose = dict[str, tuple[float, ...]]
Mover = Callable[[float], Pose]

PALETTE = {
    **EYES,
    "skin": "C0A07A",
    "scale": "A0683A",
    "scale edge": "DCA868",
    "nose": "4A2B25",
    "claw": "E4D2AE",
    "jacket": "3D4379",
    "jacket trim": "656EA6",
    "shirt": "F0E3C8",
    "brass": "D2A24C",
    "pencil": "E0A02E",
    "pencil tip": "2B2320",
}
MANNER = Manner(stride=26, bounce=0.022, sway=5, arms=0.95, head=0.9, tail=0.75, hang=16)

# Seconds into the rule's `unfold` and `fold` at which it clicks. Folding is the double click before dispatch.
RULE_SECONDS = 1.5
CLICKS = {"unfold": (0.75, 1.05, 1.29), "fold": (0.57, 1.14)}
LOWER_SECONDS, LOWER_RELEASE = 2.4, 1.35  # when `lower` has set its load on the floor, and lets go
LOAD_WIDE = 0.34  # how wide a load `lower` has its hands apart for


# --- the scales ---


@dataclass
class Scales:
    """Where each scale goes: its root, the way it points, how wide and long it is, and the bones it moves with."""

    root: list[np.ndarray]
    way: list[np.ndarray]
    wide: list[float]
    long: list[float]


def _cast(
    far: Callable[[np.ndarray], np.ndarray], start: np.ndarray, way: np.ndarray, reach: float = 0.34
) -> np.ndarray | None:
    """Where a ray from inside a shape comes out of it."""
    t = np.linspace(0, reach, 341)
    inside = far(start + t[:, None] * way) < 0
    if not inside[0]:
        return None
    out = np.nonzero(~inside)[0]
    return start + way * (t[out[0]] if len(out) else reach)


def _slope(far: Callable[[np.ndarray], np.ndarray], p: np.ndarray, e: float = 0.002) -> np.ndarray:
    """The way out of a shape at each of the points `p`."""
    n = np.stack([far(p + e * a) - far(p - e * a) for a in np.eye(3)], axis=-1)
    return n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-9)


# One scale, seen from above: across (-1..1), along (0 its root, 1 its tip) and how far it stands off the body.
_SHIELD = np.array(
    [
        *[(-0.70, 0.0, -0.10), (0, 0.0, 0.0), (0.70, 0.0, -0.10)],
        *[(-1.0, 0.42, 0.02), (0, 0.42, 0.34), (1.0, 0.42, 0.02)],
        *[(-0.74, 0.80, 0.18), (0, 0.78, 0.52), (0.74, 0.80, 0.18)],
        (0, 1.05, 0.42),
    ]
)
_SHIELD_FACES = [
    (0, 1, 4),
    (0, 4, 3),
    (1, 2, 5),
    (1, 5, 4),
    (3, 4, 7),
    (3, 7, 6),
    (4, 5, 8),
    (4, 8, 7),
    (6, 7, 9),
    (7, 8, 9),
]
_RIM = (3, 6, 9, 8, 5)  # the edges that show: the rest is under the row before


def scale_mesh(
    scales: Scales, body: Part, name: str, palette: Mapping[str, str], rng: np.random.Generator
) -> bpy.types.Object:
    """Every scale as one skinned object: a ridged shield with a bevelled pale rim, shaded towards its root in vertex
    colours (a `shaded` part, so it can still be recoloured) and as stiff as armour: a whole scale follows one place."""
    far = field_of(body)
    points: list[np.ndarray] = []
    faces: list[tuple[int, ...]] = []
    kinds: list[int] = []
    shades: list[float] = []
    uvs: list[tuple[float, float]] = []
    held: list[np.ndarray] = []
    for root, way, wide, long in zip(scales.root, scales.way, scales.wide, scales.long, strict=True):
        n = _slope(far, root[None])[0]
        t = way - n * (way @ n)
        t /= np.linalg.norm(t)
        u = np.cross(t, n)
        flat = root + _SHIELD[:, :1] * wide * u + _SHIELD[:, 1:2] * long * t
        for _ in range(3):  # press it onto the body
            flat = flat - _slope(far, flat) * far(flat)[:, None]
        out = _slope(far, flat)
        top = flat + out * (_SHIELD[:, 2:] * 0.030 + 0.002)
        rim = flat + (flat - flat.mean(axis=0)) * 0.10 + out * np.maximum(_SHIELD[:, 2:] * 0.030 - 0.007, -0.004)
        base = len(points)
        tone = rng.uniform(0.80, 1.0)
        points += [*top, *top[list(_RIM)], *rim[list(_RIM)]]
        shades += [*(tone * (0.42 + 0.58 * min(y / 0.55, 1)) for y in _SHIELD[:, 1])] + [1.0] * (2 * len(_RIM))
        uvs += [(0.5 + 0.5 * x, y / 1.05) for x, y, _ in _SHIELD] + [(0.0, 0.0)] * (2 * len(_RIM))
        faces += [tuple(base + i for i in f) for f in _SHIELD_FACES]
        kinds += [0] * len(_SHIELD_FACES)
        a, b = base + len(_SHIELD), base + len(_SHIELD) + len(_RIM)
        for i in range(len(_RIM) - 1):
            faces += [(a + i, a + i + 1, b + i + 1), (a + i, b + i + 1, b + i)]
            kinds += [1, 1]
        held += [root] * (len(_SHIELD) + 2 * len(_RIM))
    data = bpy.data.meshes.new(name)
    data.from_pydata([p.tolist() for p in points], [], faces)
    # Wind every face outwards, whichever way its row ran.
    data.update()
    outward = _slope(far, np.array([f.center[:] for f in data.polygons]))
    if np.mean([np.dot(f.normal[:], o) for f, o in zip(data.polygons, outward, strict=True)][: len(_SHIELD_FACES)]) < 0:
        data.flip_normals()
    o = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(o)
    for colour, rough in (("scale", 0.42), ("scale edge", 0.38)):
        data.materials.append(_material(colour, palette, rough))
    data.polygons.foreach_set("material_index", kinds)
    data.polygons.foreach_set("use_smooth", [True] * len(faces))
    shade = data.color_attributes.new("shade", "FLOAT_COLOR", "POINT")
    shade.data.foreach_set("color", np.array([(x, x, x, 1.0) for x in shades], dtype=np.float32).ravel())
    layer = data.uv_layers.new(name="UVMap")
    for loop in data.loops:
        layer.data[loop.index].uv = uvs[loop.vertex_index]
    _hold(o, body, np.array(held))
    return o


def _material(colour: str, palette: Mapping[str, str], rough: float) -> bpy.types.Material:
    from sculpt import flat_material

    return flat_material(colour, palette[colour], rough=rough)


def _hold(o: bpy.types.Object, body: Part, where: np.ndarray) -> None:
    """Weigh each vertex as `sculpt.mesh` would have weighed the body at `where`."""
    each = np.stack([q.far(where) for q in body.shapes], axis=1)
    pull = np.exp(-(each - each.min(axis=1, keepdims=True)) / max(body.melt * 1.3, 0.004))
    bones = sorted({q.bone for q in body.shapes})
    weights = np.stack(
        [pull[:, [i for i, q in enumerate(body.shapes) if q.bone == b]].max(axis=1) for b in bones], axis=1
    )
    weights[weights < 0.05] = 0
    least = np.sort(weights, axis=1)[:, -4:].min(axis=1, keepdims=True) if len(bones) > 4 else 0
    weights = np.where(weights >= least, weights, 0)
    weights /= weights.sum(axis=1, keepdims=True)
    for j, b in enumerate(bones):
        group = o.vertex_groups.new(name=b)
        for i in np.nonzero(weights[:, j])[0]:
            group.add([int(i)], float(weights[i, j]), "REPLACE")


def rows_round(
    out: Scales,
    body: Part,
    line: Sequence[np.ndarray],
    up: np.ndarray,
    arc: tuple[float, float],
    size: tuple[float, float],
    wide: float,
    keep: Callable[[np.ndarray, str], bool] | None = None,
    beside: Sequence[np.ndarray] = (),
) -> None:
    """Rows of overlapping scales round a shape, each row half a scale along from the last. `line` is the middle of the
    shape, the way its scales point; `arc` is how far round from `up` they go, in degrees; `size` is the gap from row to
    row at each end. A scale is `wide` times as wide as the gap. None goes on top of one of those `beside`."""
    far = field_of(body)
    line = [np.asarray(p, float) for p in line]
    steps = np.array([np.linalg.norm(b - a) for a, b in pairwise(line)])
    along = np.concatenate([[0], np.cumsum(steps)])
    d, row, there = 0.0, 0, [*out.root, *beside]
    while d <= along[-1]:
        gap = size[0] + (size[1] - size[0]) * d / along[-1]
        middle = np.array([np.interp(d, along, [p[i] for p in line]) for i in range(3)])
        ahead = np.array([np.interp(min(d + 0.03, along[-1]), along, [p[i] for p in line]) for i in range(3)])
        back = np.array([np.interp(max(d - 0.03, 0), along, [p[i] for p in line]) for i in range(3)])
        way = (ahead - back) / np.linalg.norm(ahead - back)
        top = up - way * (up @ way)
        top /= np.linalg.norm(top)
        side = np.cross(way, top)
        angles = np.radians(np.arange(arc[0], arc[1] + 0.1, 3.0))
        ring_at = [_cast(far, middle, top * math.cos(a) + side * math.sin(a)) for a in angles]
        hits = np.array([p if p is not None else np.full(3, np.nan) for p in ring_at])
        if not np.isnan(hits).any():
            round_it = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(hits, axis=0), axis=1))])
            half = np.interp(0, np.degrees(angles), round_it) if arc[0] < 0 < arc[1] else round_it[-1] / 2
            step = gap * wide * 0.80
            for k in range(-40, 41):
                x = half + (k + 0.5 * (row % 2)) * step
                if not 0 <= x <= round_it[-1]:
                    continue
                p = np.array([np.interp(x, round_it, hits[:, i]) for i in range(3)])
                near = body.shapes[int(np.argmin([q.far(p[None])[0] for q in body.shapes]))].bone
                if keep and not keep(p, near):
                    continue
                if any(np.linalg.norm(p - q) < gap * 0.45 for q in there):  # another run has been here
                    continue
                out.root.append(p)
                out.way.append(way)
                out.wide.append(gap * wide * 0.5)
                out.long.append(gap * 1.95)
        d += gap
        row += 1


def cap_rows(
    out: Scales,
    body: Part,
    centre: np.ndarray,
    start: float,
    end: float,
    side: float,
    gap: tuple[float, float],
    wide: float,
    clear: Sequence[np.ndarray] = (),
) -> None:
    """Scales over a head, from a peak between the brows over the crown to the nape, in arcs about an axis from ear to
    ear, reaching further round behind the ears. `gap` grows from row to row; `clear` are places to leave bare."""
    far = field_of(body)
    angle, row = start, 0
    small, big = gap
    while angle <= end:
        gap_now = small + (big - small) * min((angle - start) / 70, 1)
        th = math.radians(angle)
        ahead = v(0, -math.cos(th), math.sin(th))
        way = v(0, math.sin(th), math.cos(th))
        hits = [
            (a, _cast(far, centre, ahead * math.cos(a) + v(math.sin(a), 0, 0)))
            for a in np.radians(np.arange(-side, side + 0.1, 3))
            if abs(math.degrees(a)) <= (angle - start) * 1.15 + 14
        ]
        good = [(a, p) for a, p in hits if p is not None]
        pts = np.array([p for _, p in good])
        round_it = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
        step = gap_now * wide * 0.80
        for k in range(-12, 13):
            x = round_it[-1] / 2 + (k + 0.5 * (row % 2)) * step
            if not 0 <= x <= round_it[-1]:
                continue
            p = np.array([np.interp(x, round_it, pts[:, i]) for i in range(3)])
            # Its tip must not reach an eye or an ear, nor its root sit in one.
            if any(np.linalg.norm(p + way * gap_now * k - c) < 0.053 for c in clear for k in (0, 1, 1.9)):
                continue
            out.root.append(p)
            out.way.append(way)
            out.wide.append(gap_now * wide * 0.5)
            out.long.append(gap_now * 1.95)
        angle += math.degrees(gap_now / 0.135)
        row += 1


# --- Marlow ---

TAIL = [
    (0, 0.055, 0.490),
    (0, 0.200, 0.415),
    (0, 0.345, 0.290),
    (0, 0.490, 0.180),
    (0, 0.630, 0.120),
    (0, 0.770, 0.100),
    (0, 0.900, 0.112),
]
TAIL_THICK = [0.104, 0.086, 0.070, 0.057, 0.045, 0.033, 0.019]
TAIL_FLAT = [0.040, 0.050, 0.057, 0.055, 0.045, 0.030, 0.014]


def _claws(b: Mapping[str, Any], r: float) -> Pair:
    """Three digging claws on the ends of `mitten`'s fingers."""
    d = v(0.55, 0, -0.83)
    palm = at(b, "hand.L") + d * r
    shapes = []
    for i in (-1, 0, 1):
        tip = palm + d * r * 1.95 + v(-0.012, i * r * 0.73, -0.004)
        mid = tip + d * r * 0.55 + v(-0.004, -r * 0.10, 0)
        shapes += [
            limb("hand.L", tip - d * r * 0.2, mid, r * 0.30, r * 0.20),
            limb("hand.L", mid, mid + d * r * 0.40 + v(-0.010, -r * 0.08, 0), r * 0.20, r * 0.05),
        ]
    return both(shapes)


def pangolin(
    headgear: bool = False,
) -> tuple[dict[str, Any], list[tuple[str, Part]], dict[str, str], Manner, list[tuple[Part, Scales]]]:
    """Marlow's bones, parts by node, colours, manner and scales. `headgear` is taken for the other animals' sake."""
    del headgear
    b = frame(
        hip=0.42,
        hip_w=0.100,
        chest=0.80,
        shoulder_w=0.165,
        neck=0.93,
        head=0.98,
        arm=0.37,
        tail=(0, 0.80, -0.38),
        ear=(0.118, 0.035, 0.135),
        eye=(0.078, -0.108, 0.142),
        jaw=(0, -0.09, 0.035),
        drop=0.76,
        carry_depth=0.30,
    )
    h = at(b, "head")
    trunk = torso(b, (0.158, 0.140, 0.145), (0.140, 0.118, 0.140))
    neck = limb("neck", at(b, "neck") - v(0, 0, 0.08), h + v(0, 0.015, 0.06), 0.084, 0.086)
    curve_at = [v(*p) for p in TAIL]
    bones = ["hips", "tail1", "tail1", "tail2", "tail2", "tail2"]
    # Broad and flat, as a pangolin's is: two chains side by side.
    tail_shapes = [
        q
        for x in (1, -1)
        for q in chain(bones, [p + v(x * f, 0, 0) for p, f in zip(curve_at, TAIL_FLAT, strict=True)], TAIL_THICK)
    ]
    hide = Part("skin", [*trunk, neck, *tail_shapes], 0.045, detail=1.5)
    legs = Part("skin", leg(b, 0.098, 0.070, 0.056), 0.022, detail=0.8)
    left_leg = Part("skin", [*legs.shapes, trunk[0]], 0.030)  # with the hips, so scales lie flat where they meet
    forearm = Part("skin", both(arm(b, 0.058, 0.050)), 0.02, detail=0.7)
    left_arm = Part("skin", list(forearm.shapes), 0.02)

    # Only what shows from under the jacket is made.
    bare = Part("skin", hide.shapes, hide.melt, keep=lambda p: p[..., 2] - 0.60, detail=1.0)
    nape = Part("skin", [neck], 0.02, keep=lambda p: 0.90 - p[..., 2], detail=0.7)

    # The head: a round cranium and a long snout that droops a little.
    skull = [
        egg("head", h + v(0, 0.015, 0.125), (0.132, 0.138, 0.122)),
        egg("head", h + v(0.060, -0.070, 0.080), (0.062, 0.062, 0.055)),
        egg("head", h + v(-0.060, -0.070, 0.080), (0.062, 0.062, 0.055)),
        limb("head", h + v(0, -0.080, 0.092), h + v(0, -0.210, 0.062), 0.076, 0.046),
        limb("head", h + v(0, -0.210, 0.062), h + v(0, -0.292, 0.040), 0.046, 0.032),
    ]
    face = Part("skin", skull, 0.030, detail=1.1)

    # The jacket: short, square and buttoned, open at the neck, with room under it.
    sh, el, wr = at(b, "upperarm.L"), at(b, "forearm.L"), at(b, "hand.L")
    yoke = [
        limb("chest", at(b, "chest") + v(0, 0, 0.05), sh * v(x, 1, 1) + v(-0.012 * x, 0, 0.002), 0.106, 0.068)
        for x in (1, -1)
    ]
    under = [*trunk, *yoke, neck]
    hem, top = 0.482, 0.935

    def coat(p: np.ndarray) -> np.ndarray:
        x, y, z = np.abs(p[..., 0]), p[..., 1], p[..., 2]
        front = np.clip(-y / 0.10, 0, 1)
        vee = np.minimum((z - 0.755) * 0.42 - x, -y)  # open at the throat
        skirt = np.minimum(0.030 - z + hem, 0.016 - x) * front + (1 - front) * -1  # and a notch at the hem
        return np.max([hem - z, z - top, vee, skirt], axis=0)

    cloth = Part("jacket", under, 0.05, 0.026, keep=coat, detail=1.3, rough=0.9)
    solid = Part("jacket", under, 0.05, 0.026)

    def on(p: np.ndarray, far: float = 0.0) -> np.ndarray:
        return v(p[0], surface(solid, p[0], p[2]) - far, p[2])

    def patch(x: float, z: float, w: float, tall: float, flap: bool = False) -> Callable[[np.ndarray], np.ndarray]:
        def keep(p: np.ndarray) -> np.ndarray:
            dx, dz = np.abs(p[..., 0] - x) - w, np.abs(p[..., 2] - z) - tall
            point = np.zeros_like(dx) if not flap else 0.25 * np.abs(p[..., 0] - x)
            corner = np.hypot(np.maximum(dx + 0.010, 0), np.maximum(dz + 0.010, 0)) - 0.010
            return np.max([dx, dz + point, corner, p[..., 1] + 0.02], axis=0)

        return keep

    down = (wr - el) / np.linalg.norm(wr - el)
    lean = -float(np.degrees(np.arctan2(down[0], -down[2])))
    cuff = el + (wr - el) * 0.36
    sleeve = [limb("upperarm.L", sh, el, 0.071, 0.064), limb("forearm.L", el, cuff, 0.064, 0.063)]
    lapels = both(
        [
            limb("chest", on(v(0.086, 0, 0.905), 0.000), on(v(0.052, 0, 0.850), 0.004), 0.020, 0.030),
            limb("chest", on(v(0.052, 0, 0.850), 0.004), on(v(0.014, 0, 0.772), 0.003), 0.030, 0.009),
        ]
    )
    collar = [
        (math.sin(a) * 0.118, 0.010 - math.cos(a) * 0.113, 0.944 - 0.020 * math.cos(a))
        for a in np.linspace(0.62, 2 * math.pi - 0.62, 11)
    ]
    band = 0.013

    def trim(p: np.ndarray) -> np.ndarray:
        return np.maximum(coat(p), np.abs(p[..., 2] - hem - 0.020) - band)

    buttons = [
        disc("spine" if z < 0.66 else "chest", on(v(0, 0, z), 0.002), 0.0135, 0.007, (90, 0, 0), 0.003)
        for z in (0.725, 0.635, 0.545)
    ]
    pocket_z = 0.775
    pen = on(v(-0.092, 0, pocket_z), 0.007)

    brow = at(b, "brow.L")
    body_parts: list[tuple[str, Part]] = [
        ("body", bare),
        ("body", nape),
        ("body", legs),
        ("body", Part("skin", feet(b, 0.082, 3, 0.55, 0.62), 0.014, keep=lambda p: -p[..., 2], detail=0.65)),
        ("body", Part("claw", _toe_claws(b, 0.082), 0.002, detail=0.35, rough=0.45)),
        ("body", forearm),
        ("body", Part("skin", mitten(b, 0.046), 0.007, detail=0.85)),
        ("body", Part("claw", _claws(b, 0.046), 0.002, detail=0.4, rough=0.45)),
        ("body", face),
        (
            "body",
            Part(
                "skin", [limb("jaw", h + v(0, -0.085, 0.030), h + v(0, -0.245, 0.018), 0.054, 0.021)], 0.008, detail=0.9
            ),
        ),
        (
            "body",
            Part(
                "mouth",
                [limb("head", h + v(0, -0.09, 0.043), h + v(0, -0.250, 0.025), 0.050, 0.021)],
                0.004,
                detail=0.6,
            ),
        ),
        (
            "body",
            Part("nose", [egg("head", h + v(0, -0.316, 0.046), (0.026, 0.020, 0.021))], 0.002, detail=0.6, rough=0.25),
        ),
        (
            "body",
            Part(
                "skin",
                both([egg("ear.L", h + v(0.132, 0.030, 0.128), (0.026, 0.016, 0.034), (0, 22, -20))]),
                0.004,
                detail=0.6,
            ),
        ),
        *(("body", q) for q in eyes(b, 0.037, "skin", (0.05, 0.0), None, 60)),
        (
            "body",
            Part(
                "skin",
                both(
                    [
                        limb("brow.L", brow + v(-0.026, 0.002, 0.010), brow + v(0.002, 0.000, 0.019), 0.0065, 0.0085),
                        limb("brow.L", brow + v(0.002, 0.000, 0.019), brow + v(0.026, 0.006, 0.014), 0.0085, 0.005),
                    ]
                ),
                0.006,
                detail=0.4,
            ),
        ),
        (
            "body",
            Part(
                "shirt",
                [*trunk, neck],
                0.05,
                0.012,
                keep=lambda p: np.max([0.72 - p[..., 2], p[..., 2] - 0.930, p[..., 1] - 0.060], axis=0),
                detail=0.5,
            ),
        ),
        ("body", Part("shirt", ring("chest", v(0, -0.004, 0.940), 0.096, 0.097, 0.019, tilt=0.018), 0.006, detail=0.9)),
        ("jacket", cloth),
        ("jacket", Part("jacket", both(sleeve), 0.02, 0.004, detail=0.9, rough=0.9)),
        (
            "jacket",
            Part(
                "jacket trim",
                both([disc("forearm.L", cuff - down * 0.004, 0.075, 0.021, (0, lean, 0), 0.010)]),
                0.004,
                detail=0.7,
                rough=0.9,
            ),
        ),
        ("jacket", Part("jacket trim", under, 0.05, 0.029, keep=trim, detail=0.7, rough=0.9)),
        (
            "jacket",
            Part("jacket trim", [*chain("chest", [v(*p) for p in collar], [0.027] * 11)], 0.008, detail=1.0, rough=0.9),
        ),
        ("jacket", Part("jacket trim", lapels, 0.010, detail=0.6, rough=0.9)),
        *(
            ("jacket", Part("jacket", under, 0.05, 0.034, keep=patch(x, 0.572, 0.042, 0.040), detail=0.30, rough=0.9))
            for x in (0.092, -0.092)
        ),
        *(
            (
                "jacket",
                Part(
                    "jacket trim", under, 0.05, 0.038, keep=patch(x, 0.610, 0.045, 0.014, True), detail=0.22, rough=0.9
                ),
            )
            for x in (0.092, -0.092)
        ),
        (
            "jacket",
            Part(
                "jacket", under, 0.05, 0.034, keep=patch(-0.092, pocket_z - 0.030, 0.034, 0.034), detail=0.30, rough=0.9
            ),
        ),
        ("jacket", Part("brass", buttons, 0.001, detail=1.0, rough=0.32)),
        (
            "jacket",
            Part(
                "pencil",
                [limb("chest", pen + v(0, 0, -0.03), pen + v(-0.004, -0.004, 0.050), 0.0085, 0.0085)],
                0.001,
                detail=0.35,
                rough=0.5,
            ),
        ),
        (
            "jacket",
            Part(
                "pencil tip",
                [limb("chest", pen + v(-0.004, -0.004, 0.056), pen + v(-0.005, -0.005, 0.074), 0.0075, 0.0015)],
                0.001,
                detail=0.3,
                rough=0.6,
            ),
        ),
    ]

    back, front_of = Scales([], [], [], []), Scales([], [], [], [])
    rows_round(
        back,
        hide,
        [v(0, 0.02, 0.555), v(0, 0.02, 0.40)],
        v(0, 1, 0),
        (-114, 114),
        (0.050, 0.050),
        1.45,
        lambda p, near: near != "tail2" and (abs(p[0]) > 0.05 or p[2] < 0.36),
    )
    rows_round(
        back,
        hide,
        [*curve_at, curve_at[-1] + v(0, 0.022, 0.004)],
        v(0, 0, 1),
        (-128, 128),
        (0.056, 0.036),
        1.45,
        lambda p, near: p[1] > 0.075,
    )
    limbs = Scales([], [], [], [])
    h_l, k_l, a_l = at(b, "thigh.L"), at(b, "shin.L"), at(b, "foot.L")
    rows_round(
        limbs,
        left_leg,
        [h_l + v(0, 0, 0.01), k_l, a_l + v(0, 0, 0.045)],
        v(1, 0.05, 0),
        (-122, 112),
        (0.048, 0.040),
        1.45,
        lambda p, near: p[0] > 0.035,
        back.root,
    )
    sleeves = Scales([], [], [], [])
    rows_round(
        sleeves,
        left_arm,
        [cuff + down * 0.004, wr + down * 0.004],
        v(0.76, 0.30, 0.65),
        (-110, 110),
        (0.039, 0.036),
        1.45,
    )
    cap_rows(
        front_of, face, h + v(0, 0.010, 0.115), 12, 208, 84, (0.030, 0.045), 1.45, [at(b, f"lid.{x}") for x in "LR"]
    )
    pairs = [(hide, back), (face, front_of)]
    for part, one in ((left_leg, limbs), (left_arm, sleeves)):
        flip = v(-1, 1, 1)
        other = Scales([p * flip for p in one.root], [w * flip for w in one.way], one.wide, one.long)
        pairs += [(part, one), (Part("skin", mirrored(part.shapes), part.melt), other)]
    return b, body_parts, dict(PALETTE), MANNER, pairs


def _toe_claws(b: Mapping[str, Any], size: float) -> Pair:
    a = at(b, "foot.L")
    heel = v(a[0], a[1], size * 0.45)
    out = []
    for i in range(3):
        x = (i - 1) * 0.62 * size
        tip = heel + v(x * 1.3, -size * 1.78, -size * 0.16)
        out.append(limb("foot.L", tip, tip + v(0, -size * 0.30, -size * 0.03), size * 0.17, size * 0.05))
    return both(out)


# --- moves ---


def _turn(n: Sequence[float]) -> np.ndarray:
    x, y, z = (math.radians(a) for a in n[:3])
    rx = np.array([[1, 0, 0], [0, math.cos(x), -math.sin(x)], [0, math.sin(x), math.cos(x)]])
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rz = np.array([[math.cos(z), -math.sin(z), 0], [math.sin(z), math.cos(z), 0], [0, 0, 1]])
    return rz @ ry @ rx


def moved(
    bones: Mapping[str, Any], p: Mapping[str, Sequence[float]], bone: str, point: np.ndarray, below: str | None = None
) -> np.ndarray:
    """Where `point`, held by `bone`, goes in the pose `p`, as `sculpt.record` keys it. Only bones under `below` count."""
    while bone and bone != below:
        parent, head, _ = bones[bone]
        n = [*p.get(bone, (0, 0, 0)), 0, 0, 0][:6]
        point = head + _turn(n) @ (point - head) + v(n[3], -n[4], n[5])
        bone = parent
    return point


def tail_clear(
    bones: Mapping[str, Any], move: Mover, tail: Sequence[tuple[str, np.ndarray, float]], floor: float = 0.008
) -> Mover:
    """`move` with the tail lifted wherever it would have gone through the floor: the shared moves know only short tails."""

    def lowest(p: Pose) -> float:
        return min(moved(bones, p, bone, at_point)[2] - r for bone, at_point, r in tail)

    def clear(t: float) -> Pose:
        p = dict(move(t))
        first = [*p.get("tail1", (0, 0, 0)), 0, 0, 0][:3]
        if lowest(p) >= floor:
            return p
        low, high = 0.0, 90.0
        for _ in range(12):
            middle = (low + high) / 2
            p["tail1"] = (first[0] + middle, first[1], first[2])
            low, high = (low, middle) if lowest(p) >= floor else (middle, high)
        p["tail1"] = (first[0] + high, first[1], first[2])
        return p

    return clear


def reach(
    bones: Mapping[str, Any],
    m: Manner,
    side: str,
    target: np.ndarray,
    seed: Sequence[float] = (40, 5, 20, 70),
    curl: float | None = None,
) -> np.ndarray:
    """`pose`'s forward, out, twist and elbow that bring a palm to `target`, both measured with the chest at rest, so it
    holds whatever the body does. Stays near `seed`, since many arms reach one place. `curl` bends the wrist up."""
    x = 1.0 if side == "L" else -1.0
    palm = at(bones, f"hand.{side}") + v(0.55 * x, 0, -0.83) * 0.062
    start = np.array(seed, float)

    def miss(q: np.ndarray) -> np.ndarray:
        p = pose(m, ((q[0], q[1], q[2]), (q[0], q[1], q[2])), (q[3], q[3]))
        if curl is not None:
            p[f"hand.{side}"] = (-curl, 0, 0)
        gone = moved(bones, p, f"hand.{side}", palm, below="chest") - target
        return np.concatenate([gone * 1000, (q - start) * 0.02])

    q, r, damp = start.copy(), miss(start), 1.0
    for _ in range(80):  # Levenberg-Marquardt: bolder after a good step, warier after a bad one
        slope = np.stack([(miss(q + d) - r) / 0.2 for d in np.eye(4) * 0.2], axis=1)
        step = np.linalg.solve(slope.T @ slope + np.eye(4) * damp, slope.T @ r)
        tried = np.clip(q - step, (-40, -40, -80, 4), (130, 80, 110, 130))
        new = miss(tried)
        if new @ new < r @ r:
            q, r, damp = tried, new, damp * 0.4
        else:
            damp *= 4
        if np.abs(step).max() < 0.01:
            break
    return q


def crouch(bones: Mapping[str, Any], drop: float) -> Pose:
    """Hips `drop` metres lower, the feet flat where they stood."""
    out: Pose = {"hips": (0, 0, 0, 0, 0, -drop)}
    for side in "LR":
        hip, knee, ankle = (at(bones, f"{n}.{side}") for n in ("thigh", "shin", "foot"))
        a, b, c = math.dist(hip, knee), math.dist(knee, ankle), math.dist(hip, ankle)
        want = max(c - drop, abs(a - b) + 0.01)

        def bend(d: float, a: float = a, b: float = b) -> tuple[float, float]:
            at_hip = math.degrees(math.acos(min((a * a + d * d - b * b) / (2 * a * d), 1)))
            at_knee = 180 - math.degrees(math.acos(max((a * a + b * b - d * d) / (2 * a * b), -1)))
            return at_hip, at_knee

        (h0, k0), (h1, k1) = bend(c), bend(want)
        thigh, shin = -(h1 - h0), k1 - k0
        out |= {f"thigh.{side}": (thigh, 0, 0), f"shin.{side}": (shin, 0, 0), f"foot.{side}": (-thigh - shin, 0, 0)}
    return out


def _smooth(t: float, a: float, b: float) -> float:
    x = min(max((t - a) / (b - a), 0), 1)
    return x * x * (3 - 2 * x)


SHUT, OPEN = 0.128, 0.300  # how far from the middle each hand holds the rule
CURL = 52.0


def marlow_moves(bones: Mapping[str, Any], m: Manner, hide: Part) -> dict[str, tuple[object, ...]]:
    """The 26 shared moves, the tail kept off the floor, and Marlow's six."""
    socket = at(bones, "carry.two")
    spots = np.linspace(SHUT, OPEN, 6)
    held = {
        side: np.stack([reach(bones, m, side, socket + v(x * sign, 0.010, -0.042), curl=CURL) for x in spots])
        for side, sign in (("L", 1), ("R", -1))
    }

    def hands(left: float, right: float, **more: Any) -> Pose:
        """Hands on the rule, each this far from its middle."""
        angles = {
            side: [float(np.interp(x, spots, held[side][:, i])) for i in range(4)]
            for side, x in (("L", left), ("R", right))
        }
        (lf, lo, lt, le), (rf, ro, rt, re) = angles["L"], angles["R"]
        p = pose(m, ((lf, lo, lt), (rf, ro, rt)), (le, re), **more)
        p |= {"hand.L": (-CURL, 0, 0), "hand.R": (-CURL, 0, 0)}  # palms up under the rule
        return p

    def wag(a: float) -> Pose:
        return {"tail1": (0, 0, a * m.tail), "tail2": (0, 0, a * 0.7 * m.tail)}

    def rule_hold(t: float) -> Pose:
        b = s(t, 2)
        return hands(
            SHUT, SHUT, lids=blink(t, 0.3, 0.8), chest=(1.0 * b, 0, 0), head=(9 - b, 0, 5 * s(t)), **wag(9 * s(t))
        )

    def rule_unfold(t: float) -> Pose:
        now = t * RULE_SECONDS
        wide = SHUT + (OPEN - SHUT) * _smooth(now, 0.15, CLICKS["unfold"][0])
        kick = sum(bump(now, c - 0.06, c, c + 0.02, c + 0.14) for c in CLICKS["unfold"])
        done = _smooth(now, 1.2, 1.45)
        return hands(
            wide,
            wide,
            lids=16 * (1 - done) * _smooth(t, 0, 0.15),
            brows=-9 * kick,
            chest=(-3 * kick, 0, 0),
            head=(9 + 3 * kick, 0, 8 * bump(now, 0.8, 1.0, 1.05, 1.15) - 8 * bump(now, 1.1, 1.24, 1.3, 1.45)),
            **wag(14 * s(t, 2) * (1 - t)),
        )

    def rule_fold(t: float) -> Pose:
        now = t * RULE_SECONDS
        first, second = CLICKS["fold"]
        wide = OPEN - (OPEN - SHUT) * _smooth(now, first + 0.10, second)
        kick = bump(now, first - 0.06, first, first + 0.03, first + 0.16) + bump(
            now, second - 0.06, second, second + 0.03, second + 0.18
        )
        return hands(
            wide,
            wide,
            lids=blink(t, 0.94),
            brows=-10 * kick,
            jaw=4 * _smooth(now, second, second + 0.1) * (1 - _smooth(now, 1.36, 1.5)),
            chest=(5 * kick, 0, 0),
            head=(9 + 7 * kick, 0, 0),
            hips=(0, 0, 0, 0, 0, -0.008 * kick),
            **wag(18 * kick),
        )

    def measure(t: float) -> Pose:
        """Over the open rule: along it one way and back the other, the right hand reading off the mark, and a nod."""
        lean = bump(t, 0.0, 0.16, 0.84, 1.0)
        look = bump(t, 0.14, 0.26, 0.34, 0.46) - bump(t, 0.38, 0.52, 0.66, 0.80)
        nod = bump(t, 0.72, 0.77, 0.78, 0.84)
        slide = bump(t, 0.40, 0.56, 0.66, 0.80)
        return hands(
            OPEN,
            OPEN - 0.17 * slide,
            lids=20 * lean + blink(t, 0.36),
            brows=9 * lean,
            hips=(4 * lean, 0, 0, 0, 0, -0.012 * lean),
            spine=(13 * lean, 0, 0),
            chest=(13 * lean, 0, 5 * look),
            neck=(4 * lean, 0, 9 * look),
            head=(9 + 5 * lean + 10 * nod, 5 * look, 22 * look),
            **{f"thigh.{x}": (-4 * lean - 4 * lean, 0, 0) for x in "LR"},
            **{f"shin.{x}": (8 * lean, 0, 0) for x in "LR"},
            **{f"foot.{x}": (-4 * lean, 0, 0) for x in "LR"},
            **wag(-14 * look),
        )

    hip_hand = reach(bones, m, "L", v(0.215, -0.060, 0.560), (-10, 30, 40, 85))

    def point(t: float) -> Pose:
        """The right arm out to the gap, held there with two small jabs."""
        up = bump(t, 0.05, 0.26, 0.78, 0.97)
        jab = (bump(t, 0.32, 0.36, 0.37, 0.43) + bump(t, 0.46, 0.50, 0.51, 0.57)) * 7
        rest = np.array([0.0, 0.0, 0.0, 8.0])
        q = rest + (hip_hand - rest) * up
        p = pose(
            m,
            ((q[0], q[1], q[2]), (0, 0, 0)),
            (q[3], 8 - 4 * up),
            blink(t, 0.62),
            -10 * up,
            9 * bump(t, 0.3, 0.36, 0.52, 0.58),
            spine=(5 * up, 0, 5 * up),
            chest=(5 * up, 0, 9 * up),
            neck=(3 * up, 0, -4 * up),
            head=((9 * up + jab * 0.5) * m.head, -4 * up, -14 * up),
            **wag(16 * up + 6 * s(t, 3)),
        )
        # Straight ahead and a little down: turned in as well as raised, which `pose` has no word for.
        nod, lean, turn = p["upperarm.R"][:3]
        p["upperarm.R"] = (nod + (-82 - jab - nod) * up, lean * (1 - up), turn + 26 * up)
        return p

    def lower(t: float) -> Pose:
        """A load standing on `carry.two` from the chest to the floor by bending the knees, then the hands off and up
        again. The socket is keyed too: it stays level and meets the floor, whatever the back does."""
        freed = LOWER_RELEASE / LOWER_SECONDS
        down = bump(t, 0.08, freed - 0.05, freed + 0.09, 0.95)
        off, gone = _smooth(t, freed, freed + 0.10), _smooth(t, freed + 0.10, 0.93)
        low = crouch(bones, 0.160 * down)
        low |= {
            "spine": (34 * down, 0, 0),
            "chest": (32 * down, 0, 0),
            "neck": (-16 * down, 0, 0),
            "head": (2 - 5 * gone, 0, 0),
        }
        # Where the load is, first in the room and then as the chest carries it.
        held_at = moved(bones, low, "chest", socket)
        to = v(0, -0.355, 0.0)
        rise = _smooth(t, freed + 0.10, 0.93)
        at_now = held_at + (to - held_at) * down if t <= freed else to + (held_at - to) * rise
        lean = 66 * down if t <= freed else 66 * down * (1 - rise)
        turn = _turn((66 * down, 0, 0))
        head_now = moved(bones, low, "chest", at(bones, "chest"))
        local = at(bones, "chest") + turn.T @ (at_now - head_now)
        # Never quite nothing: `record` keys a bone's place only when it has one, and a sample left unkeyed is filled in
        # from its neighbours, which would drift the load before it is let down.
        shift = local - socket + 1e-9
        low["carry.two"] = (-lean, 0, 0, shift[0], -shift[1], shift[2])
        arms = {}
        for side, sign in (("L", 1), ("R", -1)):
            grip = at(bones, "chest") + turn.T @ (
                at_now + v(sign * (LOAD_WIDE / 2 + 0.028 + 0.07 * off), 0.030, 0.215 + 0.03 * off) - head_now
            )
            q = reach(bones, m, side, grip, seed=(45, 10, 10, 45))
            arms[side] = q + (np.array([0.0, 0.0, 0.0, 8.0]) - q) * gone
        a, c = arms["L"], arms["R"]
        return pose(
            m,
            ((a[0], a[1], a[2]), (c[0], c[1], c[2])),
            (a[3], c[3]),
            14 * down + blink(t, 0.9),
            6 * down,
            0,
            **low,
            **wag(8 * s(t, 2)),
        )

    far = field_of(hide)
    trail = []
    for bone, spots_on in (("tail1", (2, 3)), ("tail2", (3, 4, 5, 6))):
        for i in spots_on:
            under = _cast(far, v(*TAIL[i]), v(0, 0, -1))
            if under is not None:
                trail.append((bone, under, 0.012))  # 12 mm for the scales
    clips: dict[str, tuple[object, ...]] = {}
    own = {
        "rule_hold": (3.0, rule_hold, True),
        "rule_unfold": (RULE_SECONDS, rule_unfold, False, 20),
        "rule_fold": (RULE_SECONDS, rule_fold, False, 20),
        "measure": (4.0, measure, True),
        "point": (2.2, point, False, 16),
        "lower": (LOWER_SECONDS, lower, False, 16),
    }
    for name, (seconds, move, *how) in {**moves(m), **own}.items():
        clips[name] = (seconds, tail_clear(bones, move, trail), *how)  # type: ignore[arg-type]
    return clips


# --- surfaces: relief and roughness over a flat, recolourable colour ---


def horn_maps(size: int = 128, seed: int = 3) -> PBRMaps:
    """One scale from root (bottom of the picture) to tip: growth ridges down its length and faint rings across it."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size
    along = 1 - y
    fan = (x - 0.5) / (0.55 + 0.45 * along)
    wander = tileable_fbm(size, 5, octaves=3, rng=rng) - 0.5
    ridges = 0.5 + 0.5 * np.sin(2 * math.pi * (fan * 9 + wander * 0.5))
    rings = 0.5 + 0.5 * np.sin(2 * math.pi * (along * 6 + (x - 0.5) ** 2 * 5 + wander * 0.8))
    height = (ridges * 0.55 + rings**4 * 0.25 + wander * 0.4).astype(np.float32)
    rough = np.clip(0.52 - ridges * 0.14 + wander * 0.25, 0, 1)
    grey = np.full((size, size, 3), 255, dtype=np.uint8)
    return PBRMaps(
        size,
        grey,
        (rough * 255).astype(np.uint8),
        np.zeros((size, size), np.uint8),
        height_to_normal(height, strength=0.9),
        height_to_ao(height),
    )


def add_relief(glb: bytes, surfaces: Mapping[str, PBRMaps]) -> bytes:
    """Give named materials the relief and roughness of `surfaces` but keep their flat colour, so they can still be
    recoloured (`recolour_glb` refuses a material painted from a picture)."""
    doc, binary = split_glb(glb)
    data = bytearray(binary)
    images, textures = doc.setdefault("images", []), doc.setdefault("textures", [])
    doc.setdefault("samplers", []).append({"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497})
    made: dict[int, tuple[int, int]] = {}
    for material in doc["materials"]:
        maps = surfaces.get(material["name"])
        if maps is None:
            continue
        if id(maps) not in made:
            both_of = []
            for picture in (maps.normal_image(), maps.metallic_roughness_image()):
                png = io.BytesIO()
                picture.save(png, "PNG", optimize=True)
                data.extend(b"\0" * (-len(data) % 4))
                doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(png.getvalue())})
                data.extend(png.getvalue())
                images.append({"bufferView": len(doc["bufferViews"]) - 1, "mimeType": "image/png"})
                textures.append({"sampler": len(doc["samplers"]) - 1, "source": len(images) - 1})
                both_of.append(len(textures) - 1)
            made[id(maps)] = (both_of[0], both_of[1])
        relief, orm = made[id(maps)]
        material["normalTexture"] = {"index": relief}
        material["occlusionTexture"] = {"index": orm, "strength": 0.85}
        material["pbrMetallicRoughness"] |= {
            "metallicRoughnessTexture": {"index": orm},
            "roughnessFactor": 1.0,
            "metallicFactor": 1.0,
        }
    for primitive in (q for m in doc["meshes"] for q in m["primitives"]):
        attributes = primitive["attributes"]
        if (
            doc["materials"][primitive["material"]]["name"] not in surfaces
        ):  # a plain colour needs no place in a picture
            attributes.pop("TEXCOORD_0", None)
            attributes.pop("COLOR_0", None)
        if "COLOR_0" in attributes:  # shades in bytes, a quarter of the size
            a = doc["accessors"][attributes["COLOR_0"]]
            kind, full = {5126: ("<f4", 1.0), 5123: ("<u2", 65535.0)}[a["componentType"]]
            start = doc["bufferViews"][a["bufferView"]].get("byteOffset", 0) + a.get("byteOffset", 0)
            shades = np.frombuffer(bytes(data), kind, a["count"] * 4, start).astype(float) / full
            doc["bufferViews"].append(
                {"buffer": 0, "byteOffset": len(data), "byteLength": len(shades), "target": 34962}
            )
            data.extend(np.round(np.clip(shades, 0, 1) * 255).astype(np.uint8).tobytes())
            doc["accessors"].append(
                {
                    "bufferView": len(doc["bufferViews"]) - 1,
                    "componentType": 5121,
                    "normalized": True,
                    "count": a["count"],
                    "type": "VEC4",
                }
            )
            attributes["COLOR_0"] = len(doc["accessors"]) - 1
    data.extend(b"\0" * (-len(data) % 4))
    doc["buffers"][0]["byteLength"] = len(data)
    return join_glb(doc, bytes(data))


def _box_uv(o: bpy.types.Object, tile: float) -> None:
    """Cloth laid on from the side each face looks to, `tile` metres to a repeat."""
    layer = o.data.uv_layers.new(name="UVMap")
    for f in o.data.polygons:
        n = np.abs(f.normal[:])
        a, b = ((1, 2), (0, 2), (0, 1))[int(np.argmax(n))]
        for i in f.loop_indices:
            p = o.data.vertices[o.data.loops[i].vertex_index].co
            layer.data[i].uv = (p[a] / tile, p[b] / tile)


def _join(objects: list[bpy.types.Object], name: str) -> bpy.types.Object:
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    if len(objects) > 1:
        bpy.ops.object.join()
    objects[0].name = name
    return objects[0]


def build_marlow(path: Path) -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bones, parts, palette, manner, scales = pangolin()
    made: dict[str, list[bpy.types.Object]] = {"body": [], "jacket": [], "scales": []}
    for i, (node, part) in enumerate(parts):
        sides = [part]
        if isinstance(part.shapes, Pair):
            sides = [replace(part, shapes=list(part.shapes)), replace(part, shapes=mirrored(part.shapes))]
        # A thin or cut part is sampled finely, whatever few triangles it is then allowed.
        steps = round(64 * max(1.0, 2.0 / part.detail)) if part.keep else 64
        made[node] += [mesh(side, f"{i:02d}-{n}-{part.colour}", palette, steps) for n, side in enumerate(sides)]
    rng = np.random.default_rng(7)
    made["scales"] = [scale_mesh(where, on, f"scales-{i}", palette, rng) for i, (on, where) in enumerate(scales)]
    for o in made["jacket"]:
        _box_uv(o, 0.11)
    metal = next(n for n in bpy.data.materials["brass"].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    metal.inputs["Metallic"].default_value = 1.0
    rig = skeleton(bones)
    count = 0
    for name, objects in made.items():
        o = _join(objects, name)
        o.parent = rig
        o.modifiers.new("skeleton", "ARMATURE").object = rig
        count += len(o.data.polygons)
    for name, (seconds, move, loop, *rate) in marlow_moves(bones, manner, scales[0][0]).items():
        record(rig, name, seconds, move, loop, *rate)
    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_animation_mode="NLA_TRACKS",
        export_force_sampling=False,
        export_optimize_animation_size=True,
        export_yup=True,
        export_vertex_color="ACTIVE",  # the scales' shading; no material here uses it as a node
        export_all_vertex_colors=False,
    )
    cloth = generate_pbr("fabric_weave", 128, roughness=0.9, normal_strength=0.8, seed=5)
    glb = add_relief(path.read_bytes(), {"scale": horn_maps(), "jacket": cloth, "jacket trim": cloth})
    path.write_bytes(slim(glb))
    return count


# --- the folding rule ---

LINK, WIDE, THICK, LAP = 0.200, 0.044, 0.009, 0.017  # joint to joint, across, through, and past the joint
_STROKES = {  # each figure as strokes on a 2 by 4 grid: (x0, y0, x1, y1)
    "0": [(0, 0, 0, 4), (2, 0, 2, 4), (0, 0, 2, 0), (0, 4, 2, 4)],
    "1": [(1, 0, 1, 4)],
    "2": [(0, 4, 2, 4), (2, 2, 2, 4), (0, 2, 2, 2), (0, 0, 0, 2), (0, 0, 2, 0)],
    "3": [(0, 4, 2, 4), (2, 0, 2, 4), (0, 2, 2, 2), (0, 0, 2, 0)],
    "4": [(0, 2, 0, 4), (0, 2, 2, 2), (2, 0, 2, 4)],
    "5": [(0, 4, 2, 4), (0, 2, 0, 4), (0, 2, 2, 2), (2, 0, 2, 2), (0, 0, 2, 0)],
    "6": [(0, 4, 2, 4), (0, 0, 0, 4), (0, 2, 2, 2), (2, 0, 2, 2), (0, 0, 2, 0)],
    "7": [(0, 4, 2, 4), (2, 0, 2, 4)],
    "8": [(0, 0, 0, 4), (2, 0, 2, 4), (0, 0, 2, 0), (0, 2, 2, 2), (0, 4, 2, 4)],
    "9": [(0, 2, 0, 4), (2, 0, 2, 4), (0, 4, 2, 4), (0, 2, 2, 2), (0, 0, 2, 0)],
}
# Each link: the one it is hinged to, which end (-1 left, 1 right) and its layer in the folded stack.
_LINKS = {
    "link-3": (None, 0, 2),
    "link-2": ("link-3", -1, 1),
    "link-1": ("link-2", 1, 0),
    "link-4": ("link-3", 1, 3),
    "link-5": ("link-4", -1, 4),
}


def _swing(name: str, now: float, opening: bool) -> float:
    """How far a link has swung from shut (0) to open (1), with a small knock back as it clicks home."""

    def snap(start: float, click: float) -> float:
        x = min(max((now - start) / (click - start), 0), 1)
        knock = 0.035 * math.sin(min(max((now - click) / 0.12, 0), 1) * math.pi)
        return x * x * (1.6 - 0.6 * x) - knock  # quickest as it shuts

    if opening:
        inner, right, left = CLICKS["unfold"]
        spans = {"link-2": (0.15, inner), "link-4": (0.15, inner), "link-5": (0.72, right), "link-1": (0.96, left)}
        return snap(*spans[name])
    outer, last = CLICKS["fold"]
    return 1 - (snap(0.15, outer) if name in ("link-1", "link-5") else snap(outer + 0.12, last))


def build_rule(path: Path) -> int:
    scene = SceneBuilder()
    for spec in (
        MaterialSpec("wood", "#ead6b2", roughness=0.6),
        MaterialSpec("ends", "#3d4379", roughness=0.5),
        MaterialSpec("ink", "#2b2320", roughness=0.8),
        MaterialSpec("mark", "#b23a2a", roughness=0.8),
        MaterialSpec("brass", "#c9a94f", metallic=1.0, roughness=0.3),
    ):
        scene.define_material(spec)
    # Folded: every link lies over the middle one, so a link's own +X runs from its left joint to its right when shut.
    for name, (parent, end, layer) in _LINKS.items():
        up = layer * THICK
        if parent is None:
            scene.add_node(name, translation=(0.0, up, 0.0))
        else:
            hinge = end * LINK / 2 if parent == "link-3" else end * LINK
            scene.add_node(name, parent=parent, translation=(hinge, (layer - _LINKS[parent][2]) * THICK, 0.0))
    for name, (parent, end, _) in _LINKS.items():
        # A link hinged at its right end lies to the left of its hinge when shut.
        x0, x1 = (-LINK / 2, LINK / 2) if parent is None else ((-LINK, 0.0) if end > 0 else (0.0, LINK))
        outer = name in ("link-1", "link-5")
        tip = (x0 if end > 0 else x1) if outer else None  # the rule's very end
        a, b = x0 - (0 if tip == x0 else LAP), x1 + (0 if tip == x1 else LAP)
        wood = scene.mesh(name, "wood")
        if tip is not None:  # the last 2 cm are a painted ferrule, a hair proud of the wood
            inward = 1 if tip == x0 else -1
            scene.mesh(name, "ends").add_beveled_box(
                (tip + inward * 0.010, THICK / 2, 0), (0.020, THICK * 1.02, WIDE + 0.002), 0.0015
            )
            a, b = (a + 0.018, b) if inward > 0 else (a, b - 0.018)
        wood.add_beveled_box(((a + b) / 2, THICK / 2, 0), (b - a, THICK * 0.94, WIDE), 0.0018, uv_scale=5.0)
        # Open, a swung link is turned half round, so its print is laid out turned too and reads the same way as the rest.
        turned = name in ("link-2", "link-4")
        first = {"link-1": 0, "link-2": 20, "link-3": 40, "link-4": 60, "link-5": 80}[name]
        top = THICK * 0.97 + 0.0006

        def put(
            material: str,
            u0: float,
            u1: float,
            w0: float,
            w1: float,
            name: str = name,
            x0: float = x0,
            x1: float = x1,
            turned: bool = turned,
            top: float = top,
        ) -> None:
            """A printed bar: `u` metres along the link as read, `w` metres up from its middle."""
            ax, bx, az, bz = (x1 - u1, x1 - u0, w0, w1) if turned else (x0 + u0, x0 + u1, -w1, -w0)
            scene.mesh(name, material).add_quad((ax, top, bz), (bx, top, bz), (bx, top, az), (ax, top, az))

        for cm in range(21):
            whole = first + cm
            if cm in (0, 20) or whole in (1, 2, 98, 99):  # the joints and the ferrules
                continue
            tall = 0.017 if whole % 10 == 0 else 0.013 if whole % 5 == 0 else 0.008
            half = 0.0011 if whole % 10 == 0 else 0.0007
            put(
                "mark" if whole == 50 else "ink",
                cm / 100 - half,
                cm / 100 + half,
                -WIDE / 2 + 0.002,
                -WIDE / 2 + 0.002 + tall,
            )
        whole = first + 10
        cell, pen = 0.0040, 0.0011
        text = str(whole)
        width = len(text) * 2 * cell + (len(text) - 1) * 1.3 * cell
        for i, figure in enumerate(text):
            left = 0.10 - width / 2 + i * 3.3 * cell
            for sx, sy, ex, ey in _STROKES[figure]:
                put(
                    "mark" if whole == 50 else "ink",
                    left + sx * cell - pen,
                    left + ex * cell + pen,
                    0.0005 + sy * cell - pen,
                    0.0005 + ey * cell + pen,
                )
        if parent is not None:  # the joint: a brass plate and its rivet
            brass = scene.mesh(name, "brass")
            brass.add_cylinder((0, THICK * 0.97 + 0.0004, 0), 0.0125, 0.0115, 0.0012, segments=18, cap_bottom=False)
            brass.add_cylinder((0, THICK * 0.97 + 0.0015, 0), 0.0052, 0.0036, 0.0014, segments=12, cap_bottom=False)
            other = scene.mesh(parent, "brass")
            spot = end * LINK / 2 if parent == "link-3" else end * LINK
            other.add_cylinder((spot, THICK * 0.97 + 0.0004, 0), 0.0125, 0.0115, 0.0012, segments=18, cap_bottom=False)
            other.add_cylinder((spot, THICK * 0.97 + 0.0015, 0), 0.0052, 0.0036, 0.0014, segments=12, cap_bottom=False)
    glb = apply_pbr_textures(
        scene.to_glb(),
        {
            "wood": generate_pbr(
                "wood_grain", 256, colour="#ead6b2", secondary_colour="#c3a478", normal_strength=0.3, seed=11
            )
        },
        jpeg_quality=85,
    )
    path.write_bytes(slim(_rule_clips(glb)))
    return scene.triangle_count()


def _rule_clips(glb: bytes) -> bytes:
    """`folded` and `unfolded` hold still; `unfold` and `fold` go between them, 60 keys a second round the clicks."""
    doc, binary = split_glb(glb)
    data = bytearray(binary)
    node = {n["name"]: i for i, n in enumerate(doc["nodes"])}

    def accessor(rows: np.ndarray, kind: str) -> int:
        flat = rows.astype("<f4")
        data.extend(b"\0" * (-len(data) % 4))
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": flat.nbytes})
        data.extend(flat.tobytes())
        entry = {"bufferView": len(doc["bufferViews"]) - 1, "componentType": 5126, "count": len(flat), "type": kind}
        if kind == "SCALAR":
            entry |= {"min": [float(flat.min())], "max": [float(flat.max())]}
        doc["accessors"].append(entry)
        return len(doc["accessors"]) - 1

    doc["animations"] = []
    for clip, seconds in (("folded", 0.5), ("unfolded", 0.5), ("unfold", RULE_SECONDS), ("fold", RULE_SECONDS)):
        times = np.array([0, seconds]) if seconds < 1 else np.linspace(0, seconds, round(seconds * 40) + 1)
        clock = accessor(times, "SCALAR")
        channels, samplers = [], []
        for name in ("link-2", "link-4", "link-1", "link-5"):
            if seconds < 1:
                swung = np.full(2, float(clip == "unfolded"))
            else:
                swung = np.array([_swing(name, t, clip == "unfold") for t in times])
            # Links 4 and 5 are on the right: they swing out by the front (+Z), and links 1 and 2 mirror them.
            way = {"link-4": 1, "link-5": -1, "link-2": -1, "link-1": 1}[name]
            half = swung * math.pi / 2 * way
            turn = np.stack([np.zeros_like(half), np.sin(half), np.zeros_like(half), np.cos(half)], axis=1)
            samplers.append({"input": clock, "output": accessor(turn, "VEC4"), "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node[name], "path": "rotation"}})
        doc["animations"].append({"name": clip, "channels": channels, "samplers": samplers})
    data.extend(b"\0" * (-len(data) % 4))
    doc["buffers"][0]["byteLength"] = len(data)
    return join_glb(json.loads(json.dumps(doc)), bytes(data))


# --- what the library files ---


def _part(name: str, colour: str, *, main: bool = False, shaded: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": name.replace(" ", "-"),
        "default": f"#{colour.lower()}",
        "any_colour": True,
        "materials": [name],
    }
    return out | ({"main": True} if main else {}) | ({"shaded": True} if shaded else {})


ENTRIES: list[dict[str, Any]] = [
    {
        "name": "pangolin shopper",
        "variant": "standing",
        "file": "pangolin-standing",
        "category": "animal",
        "tags": "freight standing rigged marlow clerk",
        "parts": [
            _part("scale", PALETTE["scale"], main=True, shaded=True),
            _part("jacket", PALETTE["jacket"]),
            _part("jacket trim", PALETTE["jacket trim"]),
        ],
    },
    {
        "name": "freight shift",
        "variant": "folding-rule",
        "file": "freight-folding-rule",
        "category": "tool",
        "tags": "freight animated prop measure",
        "parts": [_part("ends", PALETTE["jacket"], main=True)],
    },
]

_BUILDERS: dict[str, Callable[[Path], int]] = {"pangolin-standing": build_marlow, "freight-folding-rule": build_rule}


def build(file_stem: str, path: Path) -> int:
    """Write one of this module's GLBs and return its triangles."""
    return _BUILDERS[file_stem](path)
