"""Freight Shift's cargo: furniture, crates and theatre trunks, each a thing on its own, with bases apart.

One grid square is 1 m of the game's floor. `FOOTPRINTS` lists the squares a piece fills as `(x, z)`, x to the right and z
towards the viewer, the one it is held by first; the origin is the middle of the footprint's bounding box, on the floor.
Several are the shape the real thing is: a grand piano is a corner because its bass strings are long and its treble ones
short. How big and heavy the real ones are is strata-taxonomy's to say (`taxonomy seed-cargo`), not this file's.

What can come loose is a node of its own, and `freight_damage.py` moves it: every piece can be `bumped`, `dropped`,
`squashed` and `broken`. The camera is nearly overhead, so what a thing is has to show from above: the wardrobe travels on
its back, the harp leans on a padded easel, the trunks' plates are on their lids. At rest nothing of a thing comes
within `CLEAR` of the footprint's edge, so the rim always shows all round.

Built with strata-python's `SceneBuilder`, so no Blender is needed:  uv run python makers/freight_cargo.py --out DIR
"""

from __future__ import annotations

import argparse
import io
import itertools
import math
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from freight_damage import (
    REST,
    Clip,
    Pose,
    Vec3,
    Way,
    bumped,
    dropped,
    flung,
    keyed,
    squashed,
    swung,
    with_clips,
)
from PIL import Image
from strata_python.model3d import gltf
from strata_python.model3d.builder import MaterialSpec, MeshBuilder, SceneBuilder
from strata_python.model3d.params import SeededRNG
from strata_python.model3d.slim import slim
from strata_python.model3d.textures import apply_pbr_textures, generate_pbr

Vec2 = tuple[float, float]

ROW2, ROW3 = ((0, 0), (1, 0)), ((0, 0), (1, 0), (2, 0))
CORNER = ((0, 0), (1, 0), (0, 1))
FOOTPRINTS: dict[str, tuple[tuple[int, int], ...]] = {
    "piano": ((0, 1), (0, 0), (1, 1)),  # a corner: keys across the front, the long strings behind their left end
    "chaise-sofa": ((2, 0), (1, 0), (0, 0), (2, 1)),  # an L of four: a long seat with a short arm
    "corner-desk": CORNER,
    "corner-counter": ((0, 0), (1, 0), (2, 0), (0, 1), (0, 2)),  # a corner with arms of three
    "curly-seat": ((1, 0), (0, 0), (1, 1), (2, 1)),  # an S: two seats that face opposite ways
    "stage-plane": ((1, 0), (0, 0), (2, 0), (1, 1)),  # a T: wings, and a tail behind them
    "canoe": ((0, 0), (1, 0), (2, 0), (3, 0)),
    "bench": ROW2,
    "corner-seat": CORNER,
    "corner-seat-b": CORNER,
    "long-bench": ROW3,
    "sofa": ROW2,
    "crate": ((0, 0),),
    "tea-chest": ((0, 0),),
    "harp": ((0, 0),),
    "bread-trolley": ROW2,
    "wardrobe": ROW2,
    "rolled-rug": ROW3,
    "trunk-mask": ((0, 0),),
    "trunk-drum": ((0, 0),),
    "trunk-crown": ((0, 0),),
    "parcel-fragile": ((0, 0),),
}
WEIGHTS = {"trunk-mask": 1, "trunk-drum": 2, "trunk-crown": 1}  # the marks on the brass plate

RIM, DECK = 0.060, 0.045  # how high the base's metal rim and its boards are
CLEAR = 0.045  # the rim's width: the thing carried stays inside it
TEXTURE = 256

# ---- materials -------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Skin:
    """A material: `made` names strata-python's generator for its texture. With `picture` the colour is painted too, as
    wood needs; without, only the relief and sheen are, and the colour is the material's own, so a game can set it."""

    colour: str
    rough: float
    metal: float = 0.0
    made: str = ""
    dark: str | None = None
    scale: float = 1.0  # of the pattern inside one tile
    tile: float = 1.0  # tiles to a metre
    picture: bool = False
    relief: float = 1.0
    alpha: float = 1.0


def _wood(colour: str, dark: str, tile: float = 1.0, rough: float = 0.68) -> Skin:
    return Skin(colour, rough, made="wood_grain", dark=dark, picture=True, tile=tile, scale=0.6, relief=0.6)


def _cloth(colour: str, scale: float = 1.0, relief: float = 1.0) -> Skin:
    return Skin(colour, 0.92, made="fabric_weave", scale=scale, tile=2.0, relief=relief)


SKINS: dict[str, Skin] = {
    "base": Skin("#a59c8e", 0.78, made="wood_planks", dark="#7d7468", picture=True, relief=0.6),
    "base rim": Skin("#4a5a86", 0.42, 0.15),
    "brass": Skin("#d9a94a", 0.34, 0.65),
    "gold": Skin("#e3b04b", 0.36, 0.55),
    "iron": Skin("#3b3d45", 0.5, 0.5),
    "steel": Skin("#b9bfc7", 0.36, 0.55),
    "tin": Skin("#98a1ab", 0.42, 0.5),
    "ink": Skin("#2a2430", 0.6),
    "cream": Skin("#f5ead2", 0.6),
    "warning": Skin("#d8342f", 0.5),
    "oak": _wood("#c08f55", "#94683a"),
    "walnut": _wood("#8a5a3c", "#5f3a26", rough=0.5),
    "foot": Skin("#6b4530", 0.55),
    "pine": _wood("#dcb67c", "#ba8e56"),
    "ply": _wood("#dfc594", "#c4a372", rough=0.62),
}
# What each piece has of its own, or in another colour than SKINS.
OWN: dict[str, dict[str, Skin]] = {
    "piano": {
        "lacquer": Skin("#2b2530", 0.2),
        "ivory": Skin("#f7f1e3", 0.3),
        "ebony": Skin("#1b181e", 0.3),
        "felt": Skin("#a3283a", 0.95),
    },
    "chaise-sofa": {
        "upholstery": _cloth("#b5566a"),
        "pillow": _cloth("#f0c9a4", 0.7),
        "piping": Skin("#8c3b50", 0.9),
        "throw": _cloth("#f3e6cd", 1.4),
    },
    "corner-desk": {
        "paint": Skin("#4b8a7c", 0.45),
        "felt": Skin("#2f6b52", 0.95),
        "shade": Skin("#d8503c", 0.4),
        "sea": Skin("#3f83b5", 0.4),
        "land": Skin("#7ba24a", 0.6),
        "warning": Skin("#e0a32e", 0.5),
    },
    "corner-counter": {
        "paint": Skin("#3f7f86", 0.42),
        "till": Skin("#8f2f3f", 0.35, 0.1),
        "crust": Skin("#c97f35", 0.62),
        "crumb": Skin("#f2d29a", 0.85),
        "icing": Skin("#f6b9c4", 0.45),
        "chocolate": Skin("#5a3322", 0.4),
        "cloth": Skin("#f1ece0", 0.92),
        "glass": Skin("#dff1f5", 0.05, alpha=0.26),
    },
    "curly-seat": {"upholstery": _cloth("#6a5aa8"), "pillow": _cloth("#f0b83e", 0.7), "piping": Skin("#e0b455", 0.6)},
    "stage-plane": {
        "paint": Skin("#c8402f", 0.4),
        "canvas": _cloth("#f0e2c2", 0.5, 0.6),
        "upholstery": Skin("#7a4a2c", 0.5, made="leather", tile=3.0, relief=0.45),
        "rubber": Skin("#2b2b30", 0.85),
    },
    "canoe": {
        "paint": Skin("#2f7d5b", 0.38),
        "blanket": _cloth("#8d8578", 0.5),
        "rope": Skin("#cdb07c", 0.95),
        "grip": Skin("#d9552f", 0.45),
    },
    "bench": {
        "upholstery": Skin("#a8313c", 0.5, made="leather", tile=3.0, relief=0.45),
        "piping": Skin("#7c1f2b", 0.6),
    },
    "corner-seat": {"upholstery": _cloth("#d99a2b"), "pillow": _cloth("#2f7f86", 0.7), "piping": Skin("#b87a1a", 0.9)},
    "corner-seat-b": {
        "upholstery": _cloth("#7f9a4a"),
        "pillow": _cloth("#f3dcc0", 0.7),
        "piping": Skin("#5f7733", 0.9),
    },
    "long-bench": {"paint": Skin("#2f6b52", 0.42, 0.2)},
    "sofa": {"upholstery": _cloth("#2b8a8c"), "pillow": _cloth("#ef9a5a", 0.7), "piping": Skin("#1d686b", 0.9)},
    "crate": {
        "rope": Skin("#cdb07c", 0.95),
        "orange": Skin("#ee8a2a", 0.6),
        "straw": _cloth("#dcc179", 2.0),
    },
    "tea-chest": {"stencil": Skin("#2f5d43", 0.8), "tea": Skin("#4a3324", 0.95)},
    "harp": {"cushion": _cloth("#33407c"), "string": Skin("#fbf4e2", 0.4), "red string": Skin("#d8403f", 0.4)},
    "bread-trolley": {
        "crust": Skin("#c97f35", 0.62),
        "crumb": Skin("#f2d29a", 0.85),
        "cloth": Skin("#f1ece0", 0.92),
        "stripe": Skin("#5b83b8", 0.92),
        "grip": Skin("#c8433d", 0.45),
        "rubber": Skin("#2b2b30", 0.85),
    },
    "wardrobe": {
        "paint": Skin("#6f9fa8", 0.45),
        "mirror": Skin("#dcebf0", 0.08, 0.6),
        "blanket": _cloth("#8d8578", 0.5),
        "coat": _cloth("#b0413e"),
        "dress": _cloth("#e2a53a"),
        "shirt": _cloth("#e9e2d0"),
    },
    "rolled-rug": {
        "rug": _cloth("#b4343c", 0.8),
        "rug border": _cloth("#2f3d6b", 0.8),
        "rug pattern": _cloth("#f0d6a0", 0.8),
        "twine": Skin("#d8bd84", 0.95),
    },
    "trunk-mask": {
        "panel": Skin("#9c2f4a", 0.48, made="leather", tile=2.0, relief=0.5),
        "lining": Skin("#2f2a38", 0.95),
    },
    "trunk-drum": {
        "panel": Skin("#23707c", 0.48, made="leather", tile=2.0, relief=0.5),
        "lining": Skin("#2f2a38", 0.95),
    },
    "trunk-crown": {
        "panel": Skin("#5d4596", 0.48, made="leather", tile=2.0, relief=0.5),
        "lining": Skin("#2f2a38", 0.95),
    },
    "parcel-fragile": {
        "cardboard": Skin("#c99c63", 0.9, made="cardboard", dark="#b58a55", picture=True, scale=4.0, relief=0.6),
        "tape": Skin("#e6c98d", 0.35),
        "label": Skin("#fffaf0", 0.7),
        "china": Skin("#f6f7f4", 0.18),
        "glaze": Skin("#2f5fa8", 0.2),
    },
}
# What a game may recolour, the main one first.
COLOURS: dict[str, tuple[str, ...]] = {
    "piano": ("lacquer", "felt"),
    "chaise-sofa": ("upholstery", "piping", "pillow", "throw", "foot"),
    "corner-desk": ("oak", "paint", "shade", "felt", "walnut", "base rim"),
    "corner-counter": ("paint", "till", "oak", "cloth"),
    "curly-seat": ("upholstery", "piping", "pillow", "walnut"),
    "stage-plane": ("paint", "canvas", "upholstery", "oak", "walnut"),
    "canoe": ("paint", "grip", "oak", "pine", "walnut", "blanket", "rope"),
    "bench": ("upholstery", "piping", "walnut"),
    "corner-seat": ("upholstery", "piping", "pillow", "foot"),
    "corner-seat-b": ("upholstery", "piping", "pillow", "foot"),
    "long-bench": ("paint", "oak"),
    "sofa": ("upholstery", "piping", "pillow", "foot"),
    "crate": ("pine", "rope"),
    "tea-chest": ("ply", "stencil"),
    "harp": ("gold", "cushion", "walnut"),
    "bread-trolley": ("grip", "cloth", "stripe"),
    "wardrobe": ("paint", "blanket", "coat", "dress", "shirt"),
    "rolled-rug": ("rug", "rug border", "rug pattern", "oak"),
    "trunk-mask": ("panel", "lining"),
    "trunk-drum": ("panel", "lining", "oak", "panel red"),
    "trunk-crown": ("panel", "lining"),
    "parcel-fragile": ("cardboard", "tape"),
}


def _skin(stem: str, name: str) -> Skin:
    return OWN.get(stem, {}).get(name) or SKINS[name]


def parts_of(stem: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i, name in enumerate(COLOURS.get(stem, ("base rim", "base"))):
        skin = _skin(stem, name)
        part: dict[str, Any] = {"id": name.replace(" ", "-"), "default": skin.colour}
        if i == 0:
            part["main"] = True
        part |= {"any_colour": True, "materials": [name]}
        if skin.picture:
            part["swatches"] = [[0.0, 0.0, 1.0, 1.0]]  # the whole of its own texture, shading kept
        out.append(part)
    return out


# ---- shapes: each a MeshBuilder about its own middle, to be put somewhere by `Piece.put` -----------------------------


def smooth(mesh: MeshBuilder, crease: float = 50.0) -> MeshBuilder:
    """Normals shared round every edge flatter than `crease` degrees, the larger faces counting for more: a chamfer then
    shades as a round edge, with no more triangles."""
    at = np.array(mesh.positions)[np.array(mesh.indices)].reshape(-1, 3, 3)
    face = np.cross(at[:, 1] - at[:, 0], at[:, 2] - at[:, 0])
    unit = face / np.maximum(np.linalg.norm(face, axis=1, keepdims=True), 1e-12)
    around: dict[tuple[int, ...], list[int]] = {}
    keys = [[tuple(int(c) for c in corner) for corner in tri] for tri in np.round(at * 2e4).astype(int)]
    for i, tri in enumerate(keys):
        for corner in set(tri):
            around.setdefault(corner, []).append(i)
    flat = [mesh.uvs[i] for i in mesh.indices]
    limit, normals = math.cos(math.radians(crease)), []
    for i, tri in enumerate(keys):
        for corner in tri:
            near = np.array(around[corner])
            n = face[near[unit[near] @ unit[i] >= limit]].sum(axis=0)
            n = n / max(float(np.linalg.norm(n)), 1e-12)
            normals.append((float(n[0]), float(n[1]), float(n[2])))
    mesh.positions = [(float(p[0]), float(p[1]), float(p[2])) for p in at.reshape(-1, 3)]
    mesh.normals, mesh.uvs, mesh.indices = normals, flat, list(range(len(normals)))
    return mesh


def box(x: float, y: float, z: float, bevel: float = 0.008) -> MeshBuilder:
    out = MeshBuilder()
    out.add_beveled_box((0, 0, 0), (x, y, z), bevel)
    return smooth(out)


def lathe(profile: Sequence[Vec2], segments: int = 16) -> MeshBuilder:
    """`(radius, y)` from the bottom up, turned about Y."""
    out = MeshBuilder()
    out.add_lathe(profile, segments=segments)
    return smooth(out)


def ball(radius: float, segments: int = 10, rings: int = 6, scale: Vec3 = (1, 1, 1)) -> MeshBuilder:
    out = MeshBuilder()
    out.add_sphere((0, 0, 0), radius, scale=scale, segments=segments, rings=rings)
    return out


def inset(outline: Sequence[Vec2], by: float) -> list[Vec2]:
    """An outline (anticlockwise as `(right, up)`) drawn in by `by`, its corners mitred."""
    out: list[Vec2] = []
    n = len(outline)
    for i in range(n):
        (ax, ay), (bx, by_), (cx, cy) = outline[i - 1], outline[i], outline[(i + 1) % n]
        d0, d1 = np.array([bx - ax, by_ - ay]), np.array([cx - bx, cy - by_])
        d0, d1 = d0 / np.linalg.norm(d0), d1 / np.linalg.norm(d1)
        n0, n1 = np.array([-d0[1], d0[0]]), np.array([-d1[1], d1[0]])
        mitre = (n0 + n1) / max(1.0 + float(n0 @ n1), 0.35)
        out.append((bx + float(mitre[0]) * by, by_ + float(mitre[1]) * by))
    return out


def plate(outline: Sequence[Vec2], thick: float, bevel: float = 0.0, *, crease: float = 40.0) -> MeshBuilder:
    """An outline drawn on the floor as seen from above, `(right, away)`, standing `thick` high from y = 0, its upper
    edge chamfered."""
    turning = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(outline, [*outline[1:], outline[0]], strict=True))
    pts = list(outline) if turning > 0 else list(outline)[::-1]
    rings = [(pts, 0.0), (pts, thick - bevel)]
    if bevel:
        rings.append((inset(pts, bevel), thick))
    out = MeshBuilder()
    n = len(pts)
    for (low, y0), (high, y1) in itertools.pairwise(rings):
        for i in range(n):
            j = (i + 1) % n
            a, b, c, d = low[i], low[j], high[j], high[i]
            out.add_quad((a[0], y0, -a[1]), (b[0], y0, -b[1]), (c[0], y1, -c[1]), (d[0], y1, -d[1]))
    out.add_polygon([(x, thick, -z) for x, z in rings[-1][0]], normal=(0.0, 1.0, 0.0))
    return smooth(out, crease)


def pipe(
    points: Sequence[Vec3], radius: float | Sequence[float], segments: int = 8, *, closed: bool = False
) -> MeshBuilder:
    """One skin along a bent line, its ring carried round each bend without twisting; the ends are capped."""
    at = [np.array(p, dtype=float) for p in points]
    n = len(at)
    radii = [radius] * n if isinstance(radius, (int, float)) else list(radius)
    ways = []
    for i in range(n):
        d = at[(i + 1) % n] - at[i - 1] if closed else at[min(i + 1, n - 1)] - at[max(i - 1, 0)]
        ways.append(d / np.linalg.norm(d))
    side = np.cross(ways[0], (0.0, 1.0, 0.0) if abs(ways[0][1]) < 0.9 else (1.0, 0.0, 0.0))
    rings: list[list[Vec3]] = []
    for p, d, r in zip(at, ways, radii, strict=True):
        side = side - d * (side @ d)
        side = side / np.linalg.norm(side)
        up = np.cross(d, side)
        ring = [
            p + r * (math.cos(a) * side + math.sin(a) * up) for a in (math.tau * k / segments for k in range(segments))
        ]
        rings.append([(float(q[0]), float(q[1]), float(q[2])) for q in ring])
    out = MeshBuilder()
    for i in range(n if closed else n - 1):
        low, high = rings[i], rings[(i + 1) % n]
        for k in range(segments):
            j = (k + 1) % segments
            out.add_quad(low[k], low[j], high[j], high[k])
    if not closed:
        out.add_polygon(rings[0], flip=True)
        out.add_polygon(rings[-1])
    return smooth(out, 60.0)


def cushion(
    x: float,
    y: float,
    z: float,
    soft: float = 0.05,
    puff: float = 0.02,
    *,
    cuts: int = 4,
    buttons: Sequence[Vec2] = (),
    thin: bool = False,
) -> MeshBuilder:
    """A stuffed block: round edges, faces that swell by `puff` in the middle, and a dimple in the top at each button."""
    half = np.array([x, y, z]) / 2
    r = min(soft, *(half * 0.98))
    arc = [math.sin(math.radians(a)) for a in (0, 45)]  # how the round edge is divided
    out = MeshBuilder()

    def steps(h: float) -> list[float]:
        inner, count = h - r, max(1, round(cuts * h / float(half.max())))
        edge = [inner + r * a for a in arc[1:]] + [h]
        return [-e for e in reversed(edge)] + [inner * t for t in np.linspace(-1, 1, count + 1)] + edge

    def place(p: Any) -> Vec3:
        core = np.clip(p, r - half, half - r)
        away = p - core
        q = core + away / max(float(np.linalg.norm(away)), 1e-9) * r
        t = np.clip(p / half, -1, 1) ** 2
        swell = np.array([(1 - t[1]) * (1 - t[2]), (1 - t[0]) * (1 - t[2]), (1 - t[0]) * (1 - t[1])])
        if thin:  # a loose cushion is drawn in along its sides, which leaves it corners
            swell = swell * np.array((-0.7, 1, -0.7))
        q = q + np.sign(p) * (np.abs(p) >= half - 1e-6) * swell * puff
        if p[1] > 0:
            q[1] -= sum(
                0.45 * y * 0.35 * math.exp(-((q[0] - bx) ** 2 + (q[2] - bz) ** 2) / 0.004) for bx, bz in buttons
            )
        return (float(q[0]), float(q[1]), float(q[2]))

    for axis in range(3):
        if axis == 1 and buttons:
            us, vs = np.linspace(-1, 1, 25) * half[2], np.linspace(-1, 1, 49) * half[0]
            us, vs = (
                sorted({*map(float, us), *steps(float(half[2]))}),
                sorted({*map(float, vs), *steps(float(half[0]))}),
            )
        else:
            us, vs = steps(float(half[(axis + 1) % 3])), steps(float(half[(axis + 2) % 3]))
        for sign in (-1, 1):
            if axis == 1 and sign < 0:
                continue  # nobody sees under a cushion

            def corner(u: float, v: float, axis: int = axis, sign: int = sign) -> Vec3:
                p = np.zeros(3)
                p[axis], p[(axis + 1) % 3], p[(axis + 2) % 3] = sign * half[axis], u, v
                return place(p)

            for u0, u1 in itertools.pairwise(us):
                for v0, v1 in itertools.pairwise(vs):
                    ring = (corner(u0, v0), corner(u1, v0), corner(u1, v1), corner(u0, v1))
                    out.add_quad(*(ring if sign > 0 else ring[::-1]))
    return smooth(out, 70.0)


def join(*made: tuple[MeshBuilder, Vec3]) -> MeshBuilder:
    out = MeshBuilder()
    for mesh, at in made:
        out.merge(mesh, offset=at)
    return out


def curve(points: Sequence[Vec2], each: int = 6, *, closed: bool = False) -> list[Vec2]:
    """A smooth line through the points (Catmull-Rom)."""
    n = len(points)
    out: list[Vec2] = []
    for i in range(n if closed else n - 1):
        p = [np.array(points[(i + k) % n] if closed else points[min(max(i + k, 0), n - 1)]) for k in (-1, 0, 1, 2)]
        for t in (k / each for k in range(each)):
            q = 0.5 * (
                2 * p[1]
                + (p[2] - p[0]) * t
                + (2 * p[0] - 5 * p[1] + 4 * p[2] - p[3]) * t**2
                + (3 * p[1] - p[0] - 3 * p[2] + p[3]) * t**3
            )
            out.append((float(q[0]), float(q[1])))
    return out if closed else [*out, points[-1]]


def oval(rx: float, ry: float, n: int = 16, at: Vec2 = (0, 0), start: float = 0, end: float = 360) -> list[Vec2]:
    whole = end - start >= 360
    turns = [math.radians(start + (end - start) * k / (n if whole else n - 1)) for k in range(n)]
    return [(at[0] + rx * math.cos(a), at[1] + ry * math.sin(a)) for a in turns]


def stroke(points: Sequence[Vec2], wide: float) -> list[Vec2]:
    """The outline of a line `wide` across."""
    at = [np.array(p) for p in points]
    left, right = [], []
    for i, p in enumerate(at):
        d = at[min(i + 1, len(at) - 1)] - at[max(i - 1, 0)]
        n = np.array([-d[1], d[0]]) / np.linalg.norm(d) * wide / 2
        left.append((float(p[0] + n[0]), float(p[1] + n[1])))
        right.append((float(p[0] - n[0]), float(p[1] - n[1])))
    return right + left[::-1]


# ---- a piece of cargo ------------------------------------------------------------------------------------------------


def boundary(squares: Sequence[tuple[int, int]]) -> list[Vec2]:
    """The outline of a shape made of squares, anticlockwise as `(right, away)`, with a corner only where it bends."""
    held = set(squares)
    ends: dict[tuple[int, int], tuple[int, int]] = {}
    for x, z in held:
        for near, a, b in (
            ((x, z + 1), (x, z + 1), (x + 1, z + 1)),
            ((x + 1, z), (x + 1, z + 1), (x + 1, z)),
            ((x, z - 1), (x + 1, z), (x, z)),
            ((x - 1, z), (x, z), (x, z + 1)),
        ):
            if near not in held:
                ends[a] = b
    first = at = min(ends)
    line = [first]
    while (at := ends[at]) != first:
        line.append(at)
    if len(line) != len(ends):
        raise ValueError(f"{squares} touch only at a corner, or have a hole")
    bends = [
        b
        for a, b, c in zip([line[-1], *line], line, [*line[1:], first], strict=False)
        if (b[0] - a[0], b[1] - a[1]) != (c[0] - b[0], c[1] - b[1])
    ]
    return [(float(x), float(-z)) for x, z in bends]


class Piece:
    """One model: a root over `whole`, which holds `base` (the footprint) and `cargo` (what stands on it). What can come
    loose from the cargo is a `part` of its own. A `bare` one is the thing alone, for any game: it stands on y = 0 with
    nothing under it (its maker still counts heights from the deck). `squares` makes one that is only a base."""

    def __init__(
        self, stem: str, *, bare: bool = False, lift: float = 0.0, squares: tuple[tuple[int, int], ...] | None = None
    ) -> None:
        self.stem, self.squares = stem, squares or FOOTPRINTS[stem]
        self.scene, self.rng = SceneBuilder(), SeededRNG(sum(map(ord, stem)))
        self.scene.add_node(stem)
        # Not the root: a game puts that where it likes.
        self.scene.add_node("whole", parent=stem)
        self.scene.add_node("base", parent="whole")
        self.pivots: dict[str, Vec3] = {"whole": (0, 0, 0), "base": (0, 0, 0), "cargo": (0, DECK, 0)}
        self.scene.add_node(
            "cargo", parent="whole", translation=(0, lift, 0) if bare else self.pivots["cargo"]
        )  # so that it is squashed downwards
        self.here = "cargo"  # the node that `put` adds to
        self.loose: list[str] = []  # what hops when it is knocked
        self.soft, self.flat = 0.1, 0.8  # how much it gives, and what is left of its height under something heavy
        self.squash: dict[str, Way] = {}  # what else happens to it then
        self.broken: Clip = (1.0, {})

    @contextmanager
    def part(self, name: str, at: Vec3, parent: str = "cargo", *, loose: bool = False) -> Iterator[str]:
        """A node that turns about `at`; what is `put` meanwhile goes on it, its places still counted from the model's
        origin."""
        up = self.pivots[parent]
        self.scene.add_node(name, parent=parent, translation=(at[0] - up[0], at[1] - up[1], at[2] - up[2]))
        self.pivots[name] = at
        if loose:
            self.loose.append(name)
        was, self.here = self.here, name
        yield name
        self.here = was

    def land(self, name: str, x: float, y: float, z: float) -> Vec3:
        """How far that is from where the part rests, for `flung`."""
        at = self.pivots[name]
        return (x - at[0], y - at[1], z - at[2])

    def put(
        self,
        name: str,
        mesh: MeshBuilder,
        at: Vec3 = (0, 0, 0),
        turn: Vec3 = (0, 0, 0),
        *,
        grain: int = 0,
        node: str = "",
        slide: bool = True,
    ) -> None:
        """Adds a shape in the material `name`: turned (degrees about x, y, z), then set `at`. Wood grain runs along the
        shape's own axis `grain`, and each piece of wood is cut from another place."""
        if not self.scene.has_material(name):
            skin = _skin(self.stem, name)
            clear = skin.alpha < 1
            self.scene.define_material(
                MaterialSpec(name, skin.colour, skin.metal, skin.rough, skin.alpha, double_sided=clear)
            )
        skin = _skin(self.stem, name)
        if skin.made:
            shift = (self.rng.uniform(0, 1), self.rng.uniform(0, 1)) if slide and skin.picture else (0.0, 0.0)
            for i in range(0, len(mesh.indices), 3):
                tri = mesh.indices[i : i + 3]
                p = np.array([mesh.positions[k] for k in tri])
                n = np.abs(np.cross(p[1] - p[0], p[2] - p[0]))
                across = [a for a in range(3) if a != int(n.argmax())]
                u, v = across if across[0] == grain or grain not in across else across[::-1]
                for k, q in zip(tri, p, strict=True):
                    mesh.uvs[k] = (float(q[u]) * skin.tile + shift[0], float(q[v]) * skin.tile + shift[1])
        rx, ry, rz = (math.radians(t) for t in turn)
        node = node or self.here
        about = self.pivots[node]
        off = (at[0] - about[0], at[1] - about[1], at[2] - about[2])
        self.scene.mesh(node, name).merge(mesh, offset=off, rotate_x=rx, rotate_y=ry, rotate_z=rz)

    def base(self) -> None:
        """The fitted base: boards in a painted metal rim whose outer face is exactly the footprint, and a strip of the rim
        along each line between two squares, so they can be counted."""
        wide, deep = (max(s[k] for s in self.squares) + 1 for k in (0, 1))
        outline = [(x - wide / 2, y + deep / 2) for x, y in boundary(self.squares)]
        edge, lip, inner = outline, inset(outline, 0.009), inset(outline, CLEAR - 0.006)
        foot = inset(outline, CLEAR)
        rim = MeshBuilder()
        rings = [(edge, 0.0), (edge, RIM - 0.009), (lip, RIM), (inner, RIM), (foot, DECK - 0.002)]
        for (a, y0), (b, y1) in itertools.pairwise(rings):
            for i in range(len(edge)):
                j = (i + 1) % len(edge)
                quad = [
                    (a[i][0], y0, -a[i][1]),
                    (a[j][0], y0, -a[j][1]),
                    (b[j][0], y1, -b[j][1]),
                    (b[i][0], y1, -b[i][1]),
                ]
                rim.add_quad(quad[0], quad[1], quad[2], quad[3])
        rim.add_polygon([(x, 0.0, -z) for x, z in edge], normal=(0.0, -1.0, 0.0))
        self.put("base rim", smooth(rim), node="base")
        deck = MeshBuilder()
        deck.add_polygon([(x, DECK, -z) for x, z in foot], normal=(0.0, 1.0, 0.0))
        self.put("base", deck, node="base", slide=False)
        for x, z in self.squares:
            mid = (x + 0.5 - wide / 2, z + 0.5 - deep / 2)
            if (x + 1, z) in self.squares:
                self.put("base rim", box(0.022, 0.012, 1 - 2 * CLEAR, 0.003), (mid[0] + 0.5, DECK, mid[1]), node="base")
            if (x, z + 1) in self.squares:
                self.put("base rim", box(1 - 2 * CLEAR, 0.012, 0.022, 0.003), (mid[0], DECK, mid[1] + 0.5), node="base")

    def write(self, path: Path) -> int:
        glb = self.scene.to_glb()
        made = {n: _skin(self.stem, n) for n in self.scene.material_names if _skin(self.stem, n).made}
        maps = {
            n: generate_pbr(
                s.made,
                TEXTURE,
                colour=s.colour,
                secondary_colour=s.dark,
                roughness=s.rough,
                scale=s.scale,
                normal_strength=s.relief,
                seed=7,  # the same for all, so that two cloths share one relief
            )
            for n, s in made.items()
        }
        glb = lighter_maps(apply_pbr_textures(glb, maps), {n: s.colour for n, s in made.items() if not s.picture})
        glb = with_clips(
            glb,
            {
                "bumped": bumped(self.loose, self.soft),
                "dropped": dropped(self.loose, self.soft),
                "squashed": squashed(self.flat, self.loose, self.squash),
                "broken": self.broken,
            },
        )
        path.write_bytes(slim(glb))
        return self.scene.triangle_count()


def lighter_maps(glb: bytes, plain: dict[str, str], quality: int = 85) -> bytes:
    """A textured GLB with its relief and sheen maps kept as JPEG, a fifth of the size of the PNGs, and no colour picture
    on the materials in `plain`: those get their colour back as a number, which a game or Etch can change."""
    doc, rest = gltf.split_glb(glb)
    binary = bytearray(rest)
    colours = {m["name"]: m for m in doc["materials"]}
    for name, colour in plain.items():
        pbr = colours[name]["pbrMetallicRoughness"]
        del pbr["baseColorTexture"]
        pbr["baseColorFactor"] = MaterialSpec(name, colour).to_gltf()["pbrMetallicRoughness"]["baseColorFactor"]
    bare = {i for i, m in enumerate(doc["materials"]) if "normalTexture" not in m}
    for mesh in doc["meshes"]:
        for primitive in mesh["primitives"]:
            if primitive["material"] in bare:
                primitive["attributes"].pop("TEXCOORD_0", None)  # places on no picture
    slots = [
        slot
        for m in doc["materials"]
        for slot in (
            m["pbrMetallicRoughness"].get("baseColorTexture"),
            m["pbrMetallicRoughness"].get("metallicRoughnessTexture"),
            m.get("normalTexture"),
            m.get("occlusionTexture"),
        )
        if slot
    ]
    used = sorted({slot["index"] for slot in slots})
    images: list[dict[str, Any]] = []
    seen: dict[bytes, int] = {}
    which: dict[int, int] = {}  # an old texture's place among the new: pictures that are the same are kept once
    for index in used:
        image = doc["images"][doc["textures"][index]["source"]]
        view = doc["bufferViews"][image["bufferView"]]
        data = bytes(binary[view["byteOffset"] : view["byteOffset"] + view["byteLength"]])
        which[index] = seen.setdefault(data, len(images))
        if which[index] < len(images):
            continue
        if image["mimeType"] == "image/png":
            held = io.BytesIO()
            with Image.open(io.BytesIO(data)) as picture:
                picture.convert("RGB").save(held, "JPEG", quality=quality, subsampling=0)
            binary.extend(b"\0" * (-len(binary) % 4))
            doc["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(held.getvalue())})
            binary.extend(held.getvalue())
            image = {"bufferView": len(doc["bufferViews"]) - 1, "mimeType": "image/jpeg"}
        images.append(image)
    if used:
        doc["images"] = images
        doc["textures"] = [{"sampler": 0, "source": i} for i in range(len(images))]
    for slot in {id(s): s for s in slots}.values():
        slot["index"] = which[slot["index"]]
    binary.extend(b"\0" * (-len(binary) % 4))
    doc["buffers"][0]["byteLength"] = len(binary)
    return gltf.join_glb(doc, bytes(binary))


# ---- furniture -------------------------------------------------------------------------------------------------------


def _leg(p: Piece, wood: str, x: float, z: float, tall: float, r: float = 0.035) -> None:
    shape = [(r * 0.55, 0), (r * 0.6, tall * 0.1), (r * 0.7, tall * 0.55), (r, tall * 0.7), (r * 0.8, tall * 0.76)]
    p.put(wood, lathe([*shape, (r * 1.15, tall * 0.82), (r * 1.15, tall)], 10), (x, DECK, z), grain=1)


SHORTER = 0.5  # how much nearer the middle the piano's keyboard is than a concert grand's


def _short(z: float) -> float:
    """A concert grand's depth brought into two squares: the keyboard end as it was, the case behind it half as long."""
    return z - SHORTER if z >= 0.57 else 0.07 - (0.57 - z) * 0.497


def piano(p: Piece) -> None:
    """A grand piano, short enough for a corner. Its front is as wide as the keys; behind them only the bass strings are long, so the case runs
    back on the left alone, and the bent side turns in round the empty squares. The lid is shut and its flap folded
    back: the gold frame, music and keys all show from above."""
    y, left, right, front, keys = DECK, -0.94, 0.94, -1.10, 1.445
    bent = [(0.94, -0.84), (0.77, -0.70), (0.42, -0.615), (0.12, -0.59), (-0.08, -0.515), (-0.125, -0.33), (-0.15, 0)]
    tail = [(-0.20, 0.6), (-0.28, 1.08), (-0.42, 1.34), (-0.61, 1.42), (-0.81, 1.33), (-0.92, 1.08), (-0.94, 0.8)]
    side = curve([*bent, *tail], 5)
    case = [(x, -_short(-b)) for x, b in [(left, front), (right, front), *side]]
    with p.part("case", (-0.5, y, 0.45)):
        p.put("lacquer", plate(case, 0.29, 0.01), (0, y + 0.56, 0))
        p.put("gold", plate(inset(case, 0.05), 0.006), (0, y + 0.85, 0))  # what an open lid shows
        for i in range(16):  # the strings, the long ones to the left
            x = -0.86 + 0.055 * i
            far = max((b for a, b in side if a >= x + 0.03), default=0.0) - 0.12
            near, end = _short(0.74), _short(-far)
            p.put("ink", box(0.005, 0.004, near - end, 0), (x, y + 0.859, (near + end) / 2))
        for x in (left + 0.02, right - 0.02):  # the case's sides beside the frame, and the arms beside the keys
            p.put("lacquer", box(0.04, 0.09, 0.36, 0.008), (x, y + 0.885, 0.425))
            p.put(
                "lacquer",
                box(0.10, 0.27, keys + front + 0.01, 0.016),
                (x * 0.965, y + 0.70, (keys - front) / 2 - SHORTER),
            )
        p.put("gold", box(1.80, 0.02, 0.33, 0.006), (0, y + 0.855, 0.435))
        for row in range(3):
            for i in range(28):
                x = -0.84 + 1.68 * (i + row / 3) / 27.7
                p.put("steel", lathe([(0.0085, 0), (0.0065, 0.026), (0, 0.027)], 5), (x, y + 0.864, 0.5 - row * 0.034))
        for i in range(38):
            p.put("ink", box(0.0045, 0.004, 0.115, 0), (-0.84 + 1.68 * i / 37, y + 0.869, 0.345))
        p.put("lacquer", box(1.84, 0.11, keys + front, 0.012), (0, y + 0.615, (keys - front) / 2 - SHORTER))
        p.put("lacquer", box(1.66, 0.13, 0.026, 0.008), (0, y + 0.80, 0.612), (-14, 0, 0))
        p.put("felt", box(1.62, 0.012, 0.022, 0), (0, y + 0.699, 0.636))
        p.put("gold", box(0.30, 0.018, 0.003, 0), (0, y + 0.815, 0.629), (-14, 0, 0))
        for x in (-0.09, 0.09):
            p.put("lacquer", pipe([(x, 0.58, 0.42), (x * 0.7, 0.1, 0.48)], 0.014, 6), (0, y, 0))
        p.put("lacquer", box(0.22, 0.06, 0.12, 0.012), (0, y + 0.09, 0.48))
        for x in (-0.055, 0, 0.055):
            p.put("brass", box(0.026, 0.010, 0.10, 0.004), (x, y + 0.075, 0.575))
        with p.part("lid", (left, y + 0.92, 0), "case", loose=True):
            wide = [(left, -0.77), (right, -0.77), *[q for q in side if q[1] > -0.77]]
            wide = inset([(x, -_short(-b)) for x, b in wide], -0.010)
            p.put("lacquer", plate(wide, 0.026, 0.008), (0, y + 0.92, 0))
            p.put("lacquer", box(1.88, 0.022, 0.185, 0.008), (0, y + 0.960, 0.167))  # its flap, folded over
            for x in (-0.75, 0, 0.75):
                p.put("brass", box(0.10, 0.010, 0.034, 0.003), (x, y + 0.949, 0.265))
        with p.part("music", (0, y + 0.90, 0.5), "case", loose=True):
            p.put("lacquer", box(0.74, 0.016, 0.24, 0.006), (0, y + 0.945, 0.39), (32, 0, 0))
            p.put("lacquer", box(0.74, 0.022, 0.03, 0.005), (0, y + 0.895, 0.5), (32, 0, 0))
            for s in (-1, 1):
                p.put("cream", box(0.165, 0.004, 0.215, 0), (s * 0.085, y + 0.958, 0.395), (32, 0, s * 2))
                for line in range(5):
                    p.put(
                        "ink",
                        box(0.125, 0.002, 0.007, 0),
                        (s * 0.085, y + 0.9825 - line * 0.0203, 0.327 + line * 0.0325),
                        (32, 0, s * 2),
                    )
        white, some = 1.62 / 38, 9  # wider than a real one's, to be seen as keys from high up
        for g in range(some):
            mine = [i for i in range(38) if i * some // 38 == g]
            middle = -0.81 + white * (mine[0] + mine[-1] + 1) / 2
            with p.part(f"keys-{g + 1}", (middle, y + 0.68, 0.74), "case", loose=True):
                for i in mine:
                    p.put(
                        "ivory", box(white - 0.004, 0.034, 0.20, 0.004), (-0.81 + white * (i + 0.5), y + 0.687, 0.748)
                    )
                    if i % 7 not in (2, 6) and i < 37:
                        p.put(
                            "ebony",
                            box(white * 0.56, 0.026, 0.12, 0.004),
                            (-0.81 + white * (i + 1), y + 0.714, 0.708),
                        )
    for name, x, z in (("leg-left", -0.76, 0.48), ("leg-right", 0.76, 0.48), ("leg-tail", -0.60, -0.74)):
        shape = [(0.035, 0.05), (0.04, 0.10), (0.052, 0.34), (0.075, 0.42), (0.058, 0.45), (0.09, 0.50), (0.09, 0.565)]
        with p.part(name, (x, y, z)):
            p.put("lacquer", lathe(shape, 12), (x, y, z))
            p.put("brass", lathe([(0.03, 0), (0.042, 0.012), (0.042, 0.04), (0.03, 0.055)], 10), (x, y, z))
    p.soft, p.flat = 0.03, 0.62
    p.squash = {"lid": swung(0.2, 0.2, (0, 0, 5)), "music": flung(0.2, 0.25, (0.1, 0.02, 0.1), (20, 40, 0))}
    # The leg under the treble end goes, that corner drops, and the keys leave.
    ways: dict[str, Way] = {
        "leg-right": swung(0.05, 0.28, (0, 0, 84), (0.0, 0.05, 0.0)),
        "case": swung(0.12, 0.30, (9, 0, -13), (0.0, -0.02, 0.0), rattle=0.10),
        "lid": keyed(
            (0.42, REST, "ease"),
            (0.72, Pose(turn=(0, 0, 46)), "out"),
            (1.1, Pose(turn=(0, 0, 17)), "in"),
            (1.3, Pose(turn=(0, 0, 25)), "out"),
            (1.5, Pose(turn=(0, 0, 19)), "in"),
        ),
        "music": flung(0.42, 0.75, (-0.50, 0.20, -0.95), (-8, 60, 366)),
    }
    for g in range(some):
        out = (g * 5 % some) / (some - 1)
        ways[f"keys-{g + 1}"] = flung(
            0.42 + 0.035 * g,
            0.35 + 0.45 * out,
            (0.02 * (4 - g), 0.17 + 0.03 * (g % 3), -0.16 - 0.42 * out if g % 2 else 0.05),
            (360 if g % 2 else 25, 50 * (out - 0.4), 40 * (out - 0.5)),
        )
    p.broken = (2.0, ways)


def bench(p: Piece) -> None:
    """The pianist's: a long buttoned seat for two."""
    y = DECK
    buttons = [(-0.66 + 0.33 * i, z) for i in range(5) for z in (-0.17, 0.17)] + [
        (-0.495 + 0.33 * i, 0.0) for i in range(4)
    ]
    with p.part("seat", (0, y + 0.33, 0)):
        p.put(
            "upholstery",
            cushion(1.76, 0.15, 0.74, 0.045, 0.03, cuts=5, buttons=buttons),
            (0, y + 0.50, 0),
        )
        for i, (x, z) in enumerate(buttons):
            at = (x, y + 0.578 - 0.0236 + 0.03 * (1 - (x / 0.88) ** 2) * (1 - (z / 0.37) ** 2), z)
            if i % 4 == 1:  # a few that will not stay on
                with p.part(f"button-{i // 4 + 1}", at, "seat", loose=True):
                    p.put("brass", ball(0.017, 8, 4, (1, 0.6, 1)), at)
            else:
                p.put("brass", ball(0.017, 8, 4, (1, 0.6, 1)), at)
        corners = [(q[0], y + 0.437, q[1]) for q in _round(1.755, 0.735, 0.05)]
        p.put("piping", pipe(corners, 0.012, 6, closed=True))
        p.put("walnut", box(1.70, 0.10, 0.68, 0.014), (0, y + 0.375, 0))
    p.broken = (1.4, {"seat": swung(0.1, 0.26, (0, 0, -1.5), (0, -0.27, 0))})
    ways: dict[str, Way] = dict(p.broken[1])
    for i, (x, z) in enumerate(((-0.78, -0.27), (-0.78, 0.27), (0.78, -0.27), (0.78, 0.27))):
        with p.part(f"leg-{i + 1}", (x, y, z)):
            _leg(p, "walnut", x, z, 0.33, 0.045)
        # Each folds inwards under the seat that comes down on it.
        ways[f"leg-{i + 1}"] = swung(0.06 + 0.02 * i, 0.26, (0, 0, -83 if x < 0 else 83), (0, 0.045, 0))
    with p.part("rails", (0, y + 0.12, 0)):
        for x in (-0.78, 0.78):
            p.put("walnut", box(0.035, 0.035, 0.5, 0.008), (x, y + 0.12, 0), grain=2)
        p.put("walnut", box(1.56, 0.035, 0.035, 0.008), (0, y + 0.12, 0))
    ways["rails"] = swung(0.08, 0.2, (0, 0, 2), (0, -0.09, 0))
    for i in range(4):
        ways[f"button-{i + 1}"] = flung(0.36 + 0.03 * i, 0.5 + 0.12 * i, (0.12 * (i - 1.5), 0.02, 0.1), (720, 0, 90))
    p.soft, p.flat = 0.35, 0.5
    p.broken = (1.6, ways)


def _round(x: float, z: float, r: float, each: int = 4) -> list[Vec2]:
    """The outline of a rectangle with round corners, anticlockwise as drawn."""
    out: list[Vec2] = []
    for q, (sx, sz) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        out += oval(r, r, each, (sx * (x / 2 - r), sz * (z / 2 - r)), q * 90, q * 90 + 90)
    return out


def _pillow(p: Piece, at: Vec3, turn: Vec3, size: float = 0.36) -> None:
    p.put("pillow", cushion(size, 0.07, size, 0.034, 0.045, cuts=6, thin=True), at, turn)


def _spring(p: Piece, name: str, x: float, y: float, z: float) -> Way:
    """A spring that nobody sees until the cushion over it has gone; gives back how it comes out."""
    with p.part(name, (x, y, z)):
        turns = [(math.tau * 4 * k / 32, k / 32) for k in range(33)]
        coil = [(x + 0.06 * math.cos(a), y + 0.075 * t, z + 0.06 * math.sin(a)) for a, t in turns]
        p.put("steel", pipe(coil, 0.007, 5))
    marks = [(0.55, 6.5, 14), (0.68, 3.6, -12), (0.82, 5.6, 10), (0.96, 4.2, -6), (1.1, 5.0, 5)]
    return keyed(
        (0.45, REST, "ease"), *[(t, Pose(turn=(0, 0, tip), size=(1, tall, 1)), "ease") for t, tall, tip in marks]
    )


def _seat(p: Piece, x0: float, x1: float, z0: float, z1: float, low: float, high: float, puff: float = 0.025) -> None:
    """A seat cushion between two sets of sides, with its seam."""
    x, z, y = (x0 + x1) / 2, (z0 + z1) / 2, (low + high) / 2
    p.put("upholstery", cushion(x1 - x0 - 0.008, high - low, z1 - z0 - 0.008, 0.045, puff), (x, y, z))
    seam = [(x + q[0], high - 0.018, z + q[1]) for q in _round(x1 - x0 - 0.014, z1 - z0 - 0.014, 0.045, 3)]
    p.put("piping", pipe(seam, 0.008, 5, closed=True))


def sofa(p: Piece) -> None:
    y = DECK
    ways: dict[str, Way] = {}
    with p.part("frame", (-0.80, y, 0)):
        p.put("upholstery", cushion(1.72, 0.22, 0.79, 0.03, 0), (0, y + 0.19, 0))
        p.put("upholstery", cushion(1.62, 0.62, 0.20, 0.07, 0.01), (0, y + 0.47, -0.325), (-5, 0, 0))
        for s in (-1, 1):
            p.put("upholstery", cushion(0.15, 0.42, 0.80, 0.03, 0), (s * 0.825, y + 0.30, 0.012))
            p.put(
                "upholstery",
                lathe([(0, -0.415), (0.075, -0.412), (0.092, -0.39), (0.092, 0.39), (0.075, 0.412), (0, 0.415)], 16),
                (s * 0.822, y + 0.53, 0.012),
                (90, 0, 0),
            )
            p.put(
                "piping",
                pipe([(q[0], q[1], 0.42) for q in oval(0.078, 0.078, 16)], 0.008, 5, closed=True),
                (s * 0.822, y + 0.53, 0.004),
            )
        ways["spring"] = _spring(p, "spring", 0.32, y + 0.19, 0.08)
    for i, s in enumerate((-1, 1)):
        with p.part(f"seat-{i + 1}", (s * 0.37, y + 0.27, 0.09), loose=True):
            _seat(p, *sorted((s * 0.74, 0.0)), -0.23, 0.415, y + 0.27, y + 0.44)
        with p.part(f"back-{i + 1}", (s * 0.37, y + 0.44, -0.185), loose=True):
            p.put("upholstery", cushion(0.71, 0.36, 0.15, 0.06, 0.03), (s * 0.37, y + 0.60, -0.185), (-14, 0, 0))
        for z in (-0.33, 0.34):
            with p.part(f"foot-{'left' if s < 0 else 'right'}-{'back' if z < 0 else 'front'}", (s * 0.80, y, z)):
                p.put("foot", lathe([(0.022, 0), (0.035, 0.09)], 8), (s * 0.80, y, z))
    for name, at, turn, size in (
        ("pillow-1", (-0.52, y + 0.60, 0.0), (52, 22, 0), 0.36),
        ("pillow-2", (0.55, y + 0.58, 0.02), (46, -28, 0), 0.33),
    ):
        with p.part(name, at, loose=True):
            _pillow(p, at, turn, size)
    p.soft, p.flat = 0.6, 0.45
    p.squash = {"pillow-1": flung(0.2, 0.35, (0.1, 0.05, 0.22), (60, 40, 0))}
    p.broken = (1.7, ways | _sofa_breaks())


def _sofa_breaks() -> dict[str, Way]:
    """The feet at one end go, and everything on it is thrown up."""
    return {
        "frame": swung(0.1, 0.22, (0, 0, -3.0)),
        "foot-right-front": flung(0.12, 0.22, (0.02, 0.02, 0.06), (0, 0, 95)),
        "foot-right-back": swung(0.12, 0.2, (0, 0, -80), (0, 0.03, 0)),
        "seat-1": flung(0.3, 0.18, turn=(0, 0, -3)),
        "seat-2": flung(0.3, 0.62, (0.05, 0.02, 0.10), (-28, 24, 14)),
        "back-1": flung(0.32, 0.15, (0, -0.02, 0.03), (14, 0, 0)),
        "back-2": flung(0.32, 0.45, (-0.12, 0.0, 0.10), (68, 12, 0)),
        "pillow-1": flung(0.3, 0.85, (-0.05, -0.08, 0.16), (330, 60, 0)),
        "pillow-2": flung(0.34, 0.7, (0.24, 0.10, -0.02), (-300, 90, 0)),
    }


def corner_seat(p: Piece) -> None:
    """Its back runs along the back and the left; the gap in the corner is empty right down to the van's floor."""
    y, out, cut, back = DECK, 0.93, -0.065, 0.19
    outline = [(-out, -out), (cut, -out), (cut, -cut), (out, -cut), (out, out), (-out, out)]
    inner, low, high, arm = -out + back, y + 0.26, y + 0.43, 0.16
    ways: dict[str, Way] = {}
    with p.part("frame", (-0.85, y, -0.85)):
        p.put("upholstery", plate(inset(outline, 0.015), 0.20, 0.02), (0, y + 0.07, 0))
        p.put("upholstery", cushion(2 * out - 0.012, 0.60, back, 0.07, 0.008), (0, y + 0.42, -out + back / 2))
        p.put(
            "upholstery",
            cushion(back - 0.004, 0.60, 2 * out - back * 0.6 - 0.012, 0.07, 0.008),
            (-out + back / 2 + 0.002, y + 0.416, back * 0.3 - 0.006),
        )
        p.put("upholstery", cushion(arm, 0.46, out + cut, 0.055, 0.008), (out - arm / 2, y + 0.33, (cut - out) / 2))
        p.put("upholstery", cushion(out + cut, 0.46, arm, 0.055, 0.008), ((cut - out) / 2, y + 0.33, out - arm / 2))
        ways["spring"] = _spring(p, "spring", 0.32, y + 0.17, -0.40)
    for i, (x0, x1, z0, z1) in enumerate(
        ((inner, cut, inner, cut), (cut, out - arm, inner, cut), (inner, cut, cut, out - arm))
    ):
        with p.part(f"seat-{i + 1}", ((x0 + x1) / 2, low, (z0 + z1) / 2), loose=True):
            _seat(p, x0, x1, z0, z1, low, high)
    lean, mid = 12, (cut + out - arm) / 2
    long, short = out - arm - cut - 0.02, cut - inner - 0.13
    deep, near = inner + 0.07, inner + 0.13 + short / 2
    for name, size, at, turn in (
        ("back-1", (long, 0.34, 0.14), (mid, y + 0.585, deep), (-lean, 0, 0)),
        ("back-2", (0.14, 0.34, long), (deep, y + 0.585, mid), (0, 0, lean)),
        ("back-3", (short, 0.34, 0.14), (near, y + 0.585, deep), (-lean, 0, 0)),
        ("back-4", (0.14, 0.34, short), (deep, y + 0.585, near), (0, 0, lean)),
    ):
        with p.part(name, (at[0], y + 0.43, at[2]), loose=True):
            p.put("upholstery", cushion(*size, 0.055, 0.03), at, turn)
    for name, at, turn, size in (
        ("pillow-1", (inner + 0.27, y + 0.59, inner + 0.27), (50, 45, 0), 0.38),
        ("pillow-2", (out - arm - 0.17, y + 0.58, inner + 0.25), (48, -20, 0), 0.32),
    ):
        with p.part(name, at, loose=True):
            _pillow(p, at, turn, size)
    for i, (x, z) in enumerate(((-0.85, -0.85), (0.85, -0.85), (-0.85, 0.85), (0.85, -0.14), (-0.14, 0.85))):
        with p.part(f"foot-{i + 1}", (x, y, z)):
            p.put("foot", lathe([(0.022, 0), (0.035, 0.08)], 8), (x, y, z))
    p.soft, p.flat = 0.6, 0.45
    p.squash = {"pillow-2": flung(0.2, 0.35, (-0.15, 0.05, 0.1), (60, 40, 0))}
    p.broken = (
        1.7,
        ways
        | {
            "frame": swung(0.1, 0.22, (0, 0, -2.6)),
            "foot-2": swung(0.12, 0.2, (0, 0, -80), (0, 0.03, 0)),
            "foot-4": flung(0.12, 0.2, (0.02, 0.02, 0.02), (0, 0, 95)),
            "seat-1": flung(0.3, 0.12),
            "seat-2": flung(0.3, 0.62, (0.06, 0.05, 0.02), (-20, 30, 18)),
            "seat-3": flung(0.33, 0.25, (0, 0.0, 0.02), (6, -5, 0)),
            "back-1": flung(0.32, 0.45, (-0.10, 0.02, 0.09), (66, 10, 0)),
            "back-2": flung(0.36, 0.2, (0.05, 0, 0.02), (0, 0, -22)),
            "pillow-1": flung(0.3, 0.85, (0.05, -0.06, 0.55), (330, 60, 0)),
            "pillow-2": flung(0.34, 0.7, (0.02, 0.12, -0.02), (-300, 90, 0)),
        },
    )


def chaise_sofa(p: Piece) -> None:
    """A sofa for three whose right end runs on as a chaise longue, to put your feet up. Its empty squares are in front
    of the other two seats."""
    y, back, arm = DECK, 0.19, 0.16
    left, right, far, near, front = -1.43, 1.43, -0.93, -0.065, 0.93
    step = 0.565  # where the chaise begins, inside its own square
    outline = [(left, -near), (step, -near), (step, -front), (right, -front), (right, -far), (left, -far)]
    inner, low, high = far + back, y + 0.26, y + 0.43
    ways: dict[str, Way] = {}
    with p.part("frame", (left, y, far)):
        p.put("upholstery", plate(inset(outline, 0.015), 0.20, 0.02), (0, y + 0.07, 0))
        p.put("upholstery", cushion(right - left - 0.012, 0.60, back, 0.07, 0.008), (0, y + 0.42, far + back / 2))
        p.put("upholstery", cushion(arm, 0.46, near - far, 0.055, 0.008), (left + arm / 2, y + 0.33, (near + far) / 2))
        p.put(
            "upholstery",
            cushion(arm, 0.46, 1.10, 0.055, 0.008),
            (right - arm / 2, y + 0.33, far + 0.55),
        )
        ways["spring"] = _spring(p, "spring", 0.08, y + 0.17, -0.42)
        for x in (left + 0.09, right - 0.09):  # a line of studs down the arms
            for i in range(6 if x < 0 else 8):
                p.put("brass", ball(0.011, 6, 4, (1, 0.5, 1)), (x, y + 0.562, far + 0.12 + 0.125 * i))
    room = (step - (left + arm)) / 2
    spans = (
        (left + arm, left + arm + room, inner, near),
        (left + arm + room, step, inner, near),
        (step, right - arm, inner, front - 0.01),
    )
    for i, (x0, x1, z0, z1) in enumerate(spans):
        with p.part(f"seat-{i + 1}", ((x0 + x1) / 2, low, (z0 + z1) / 2), loose=True):
            _seat(p, x0, x1, z0, z1, low, high)
        with p.part(f"back-{i + 1}", ((x0 + x1) / 2, high, inner + 0.07), loose=True):
            p.put(
                "upholstery",
                cushion(x1 - x0 - 0.02, 0.34, 0.14, 0.055, 0.03),
                ((x0 + x1) / 2, y + 0.585, inner + 0.07),
                (-12, 0, 0),
            )
    for name, at, turn, size in (
        ("pillow-1", (left + arm + 0.2, y + 0.58, inner + 0.26), (48, 24, 0), 0.34),
        ("pillow-2", (right - arm - 0.25, y + 0.59, inner + 0.27), (50, -12, 0), 0.38),
    ):
        with p.part(name, at, loose=True):
            _pillow(p, at, turn, size)
    with p.part("throw", (1.0, high + 0.02, 0.55), loose=True):  # a blanket over its foot
        p.put("throw", cushion(0.66, 0.035, 0.34, 0.017, 0.008), (0.92, high + 0.036, 0.60))
        for z in (0.49, 0.71):
            p.put("piping", box(0.655, 0.004, 0.02, 0), (0.92, high + 0.056, z))
    for i, (x, z) in enumerate(
        ((left + 0.08, -0.85), (right - 0.08, -0.85), (left + 0.08, -0.14), (step + 0.08, 0.85))
    ):
        with p.part(f"foot-{i + 1}", (x, y, z)):
            p.put("foot", lathe([(0.022, 0), (0.035, 0.08)], 8), (x, y, z))
    p.put("foot", lathe([(0.022, 0), (0.035, 0.08)], 8), (right - 0.08, y, 0.85))
    p.soft, p.flat = 0.6, 0.45
    p.squash = {"pillow-1": flung(0.2, 0.35, (0.15, 0.05, 0.12), (60, 40, 0))}
    p.broken = (
        1.7,
        ways
        | {
            "frame": swung(0.1, 0.22, (2.2, 0, 0)),
            "foot-4": flung(0.12, 0.2, (0.02, 0.02, 0.0), (95, 0, 0)),
            "seat-1": flung(0.33, 0.2, (0, 0, 0), (0, 0, 4)),
            "seat-2": flung(0.3, 0.62, (-0.12, 0.06, 0.02), (-18, -26, 16)),
            "seat-3": flung(0.36, 0.25, (0, 0, 0), (4, 0, 0)),
            "back-2": flung(0.32, 0.45, (0.10, 0.02, 0.09), (66, -10, 0)),
            "back-3": flung(0.36, 0.2, (0, 0, 0.04), (20, 0, 0)),
            "pillow-1": flung(0.3, 0.8, (0.06, -0.06, 0.1), (330, 60, 0)),
            "pillow-2": flung(0.34, 0.9, (-0.10, -0.05, 0.66), (-412, 30, 0)),
            "throw": flung(0.3, 0.4, (0.02, 0.03, -0.18), (8, 34, 6)),
        },
    )


def _band(line: Sequence[Vec2], profile: Sequence[Vec2]) -> MeshBuilder:
    """A profile `(out to the left, up)` swept along a line on the floor drawn as `(right, away)`, upright all the way."""
    at = [np.array(q) for q in line]
    rings: list[list[Vec3]] = []
    for i, q in enumerate(at):
        d = at[min(i + 1, len(at) - 1)] - at[max(i - 1, 0)]
        n = np.array([-d[1], d[0]]) / np.linalg.norm(d)
        rings.append([(float(q[0] + n[0] * a), b, -float(q[1] + n[1] * a)) for a, b in profile])
    out = MeshBuilder()
    for low, high in itertools.pairwise(rings):
        for k in range(len(profile)):
            j = (k + 1) % len(profile)
            out.add_quad(low[k], high[k], high[j], low[j])
    out.add_polygon(rings[0])
    out.add_polygon(rings[-1], flip=True)
    return smooth(out, 60.0)


def curly_seat(p: Piece) -> None:
    """A conversation seat: two people sit side by side and face opposite ways, so the back they share is an S."""
    y = DECK
    # One seat and its half of the back; the other is the same turned half round, which is what makes it an S.
    spine = curve(
        [
            (0, 0),
            (-0.21, 0.075),
            (-0.46, 0.16),
            (-0.75, 0.17),
            (-1.08, 0.18),
            (-1.29, 0.29),
            (-1.345, 0.53),
            (-1.31, 0.80),
        ],
        5,
    )
    top = [(-0.07, 0.36), (0.07, 0.36), (0.085, 0.72), (0.06, 0.80), (0, 0.825), (-0.06, 0.80), (-0.085, 0.72)]
    whole = [*[(-a, -b) for a, b in reversed(spine)], *spine[1:]]
    seat = [
        (-1.27, 0.32),
        (-1.20, 0.19),
        (-0.50, 0.17),
        (-0.06, 0.05),
        (0.05, 0.10),
        (0.05, 0.80),
        (-0.05, 0.90),
        (-1.12, 0.90),
    ]
    seat = [*seat, (-1.25, 0.80)]
    ways: dict[str, Way] = {}
    with p.part("back", (0, y + 0.36, 0)):
        p.put("upholstery", _band(whole, top), (0, y, 0))
        for lift, wide in ((0.355, 0.075), (0.74, 0.082)):
            for s in (-1, 1):
                cord = [(s * wide - 0.008, lift - 0.008), (s * wide + 0.008, lift - 0.008), (s * wide, lift + 0.01)]
                p.put("piping", _band(whole, cord), (0, y, 0))
        for i in range(3, len(whole) - 3, 4):  # buttons along the top
            p.put("brass", ball(0.016, 8, 4, (1, 0.6, 1)), (whole[i][0], y + 0.823, -whole[i][1]))
        rail = [(-0.055, 0.27), (0.055, 0.27), (0.055, 0.37), (-0.055, 0.37)]
        p.put("walnut", _band(whole, rail), (0, y, 0))
    for i, s in enumerate((1, -1)):
        shape = [(s * a, s * b) for a, b in seat]
        middle = (s * -0.70, y + 0.36, s * -0.52)
        with p.part(f"seat-{i + 1}", middle, loose=True):
            p.put("upholstery", plate(shape, 0.11, 0.04, crease=80), (0, y + 0.36, 0))
            line = [(a, y + 0.445, -b) for a, b in inset(_wound(shape), 0.012)]
            p.put("piping", pipe(line, 0.009, 5, closed=True))
            for a, b in ((-1.0, 0.42), (-0.70, 0.42), (-0.40, 0.42), (-1.0, 0.68), (-0.70, 0.68), (-0.40, 0.68)):
                p.put("brass", ball(0.014, 8, 4, (1, 0.5, 1)), (s * a, y + 0.472, -s * b))
        with p.part(f"frame-{i + 1}", (middle[0], y + 0.27, middle[2])):
            p.put("walnut", plate(inset(_wound(shape), 0.015), 0.09, 0.0), (0, y + 0.27, 0))
            if s < 0:
                ways["spring"] = _spring(p, "spring", middle[0], y + 0.275, middle[2])
        for k, (a, b) in enumerate(((-1.20, 0.80), (-0.18, 0.80), (-1.18, 0.26))):
            x, z = s * a, -s * b
            with p.part(f"leg-{i + 1}-{k + 1}", (x, y, z)):
                _leg(p, "walnut", x, z, 0.28, 0.042)
        with p.part(f"pillow-{i + 1}", (s * -1.10, y + 0.60, -s * 0.36), loose=True):
            _pillow(p, (s * -1.10, y + 0.60, -s * 0.36), (50, s * 72, 0), 0.30)
    p.soft, p.flat = 0.5, 0.5
    p.broken = (
        1.7,
        ways
        | {
            "seat-2": flung(0.28, 0.6, (0.10, 0.06, 0.03), (-16, 14, -24)),
            "seat-1": flung(0.33, 0.12),
            "frame-2": swung(0.1, 0.22, (0, 0, -7), (0, -0.05, 0)),
            "back": swung(0.14, 0.25, (0, 0, -4), (0, -0.05, 0)),
            "leg-2-1": swung(0.08, 0.24, (0, 0, -80), (-0.02, 0.05, 0)),
            "leg-2-3": swung(0.12, 0.24, (0, 0, 75), (0.0, 0.05, 0)),
            "pillow-1": flung(0.3, 0.7, (0.02, -0.07, -0.20), (340, 0, 47)),
            # Over the back and flat on the other seat.
            "pillow-2": flung(0.3, 0.95, (-1.55, -0.07, -0.96), (-380, 0, -47)),
        },
    )


def _wound(outline: Sequence[Vec2]) -> list[Vec2]:
    """The same outline, anticlockwise."""
    turning = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(outline, [*outline[1:], outline[0]], strict=True))
    return list(outline) if turning > 0 else list(outline)[::-1]


def long_bench(p: Piece) -> None:
    """A station bench: oak slats on painted iron sides that curl at the arms."""
    y = DECK
    ways: dict[str, Way] = {}
    for i in range(5):
        at = (0.0, y + 0.45 - 0.004 * i, 0.31 - 0.112 * i)
        with p.part(f"slat-{i + 1}", at, loose=True):
            p.put("oak", box(2.76, 0.034, 0.086, 0.011), at)
            for x in (-1.30, -0.44, 0.44, 1.30):
                p.put("brass", ball(0.012, 6, 4, (1, 0.5, 1)), (x, at[1] + 0.018, at[2]))
        far = 1 if i % 2 else -1
        ways[f"slat-{i + 1}"] = flung(
            0.16 + 0.05 * i,
            0.30 + 0.14 * (i * 2 % 5),
            (0.08 * far, 0.05 if i != 2 else -0.36, 0.05 - 0.02 * i),
            (0, 6.0 * far + 2, -4.0 * far) if i != 2 else (180, 5, 0),
        )
    for i in range(3):
        at = (0.0, y + 0.565 + 0.125 * i, -0.225 - 0.048 * i)
        with p.part(f"rail-{i + 1}", at, loose=i == 2):
            p.put("oak", box(2.76, 0.092, 0.032, 0.011), at, (-21, 0, 0))
    ways["rail-2"] = swung(0.2, 0.3, (12, 0, 5), (0, 0.0, 0.05))
    ways["rail-3"] = flung(0.18, 0.4, (0.05, -0.27, 0.12), (150, 4, -3))
    for k, x in enumerate((-1.30, -0.44, 0.44, 1.30)):
        with p.part(f"side-{k + 1}", (x, y, 0)):
            leg = [(0.40, 0.0), (0.36, 0.05), (0.315, 0.20), (0.325, 0.36), (0.33, 0.41)]
            rear = [(-0.36, 0.0), (-0.30, 0.10), (-0.235, 0.28), (-0.22, 0.42), (-0.285, 0.66), (-0.365, 0.88)]
            for line in (leg, rear):
                p.put("paint", pipe([(x, y + b, a) for a, b in curve(line, 3)], 0.022, 7))
            p.put("paint", box(0.04, 0.03, 0.62, 0.008), (x, y + 0.415, 0.035))
            brace = curve([(0.33, 0.12), (0.05, 0.22), (-0.27, 0.16)], 4)
            p.put("paint", pipe([(x, y + b, a) for a, b in brace], 0.014, 6))
            arm = [(0.33, 0.41), (0.36, 0.56), (0.33, 0.645), (0.18, 0.665), (-0.05, 0.655), (-0.285, 0.665)]
            p.put("paint", pipe([(x, y + b, a) for a, b in curve(arm, 4)], 0.021, 7))
            curl = [
                (
                    0.315 + 0.05 * (1 - t * 0.7) * math.cos(6.5 * t + 1),
                    0.60 + 0.05 * (1 - t * 0.7) * math.sin(6.5 * t + 1),
                )
                for t in np.linspace(0, 1, 10)
            ]
            p.put("paint", pipe([(x, y + b, a) for a, b in curl], 0.011, 5))
        ways[f"side-{k + 1}"] = swung(0.08 + 0.03 * k, 0.25, (0, 0, (-9, 7, -8, 6)[k]))
    p.soft, p.flat = 0.12, 0.55
    p.broken = (1.6, ways)


def shatter(outline: Sequence[Vec2], at: Vec2, rays: int, share: float = 0.5) -> list[list[Vec2]]:
    """A pane as the pieces it will fall into: cracks from where it was hit out to its edge, and one ring across them.
    They fit each other exactly, so at rest it is one sheet of glass."""
    n = len(outline)
    ends = sorted({round(n * (i + 0.28 * math.sin(2.7 * i)) / rays) % n for i in range(rays)})
    cut = {
        k: (
            at[0] + (outline[k][0] - at[0]) * (share + 0.16 * math.sin(k * 1.9)),
            at[1] + (outline[k][1] - at[1]) * (share + 0.16 * math.sin(k * 1.9)),
        )
        for k in ends
    }
    out: list[list[Vec2]] = []
    for a, b in zip(ends, [*ends[1:], ends[0]], strict=True):
        rim = [outline[k % n] for k in range(a, (b if b > a else b + n) + 1)]
        out += [[at, cut[a], cut[b]], [cut[a], *rim, cut[b]]]
    return out


def _middle(shape: Sequence[Vec2]) -> Vec2:
    return (sum(a for a, _ in shape) / len(shape), sum(b for _, b in shape) / len(shape))


def wardrobe(p: Piece) -> None:
    """On its back, as removers carry one, so its two doors face up. Its top is to the left."""
    y = DECK
    p.put("blanket", cushion(1.80, 0.06, 0.86, 0.028, 0.004), (0, y + 0.03, 0))
    p.put("paint", box(1.62, 0.44, 0.74, 0.012), (0.03, y + 0.28, 0))
    for x, long, over, high in ((-0.80, 0.05, 0.80, 0.50), (-0.845, 0.05, 0.835, 0.53), (0.83, 0.07, 0.79, 0.50)):
        p.put("paint", box(long, high, over, 0.014), (x, y + 0.05 + high / 2, 0))
    crest = curve([(-0.36, 0), (-0.25, 0.012), (-0.12, 0.045), (0, 0.062), (0.12, 0.045), (0.25, 0.012), (0.36, 0)], 4)
    p.put("paint", plate([(-0.866 - b, a) for a, b in crest], 0.05, 0.008), (0, y + 0.44, 0))
    for z in (-0.30, 0.30):
        for high in (0.14, 0.42):
            p.put("brass", ball(0.032, 10, 6), (0.89, y + high, z))
    top = y + 0.50
    # What the doors hide: the dark inside, a rail and the clothes on it.
    p.put("ink", box(1.46, 0.004, 0.66, 0), (0.02, top + 0.001, 0))
    p.put("brass", box(0.02, 0.012, 0.64, 0), (-0.56, top + 0.008, 0))
    for i, (name, z) in enumerate((("coat", -0.21), ("dress", -0.02), ("shirt", 0.19))):
        long = (0.92, 0.80, 0.56)[i]
        cut = [(-0.56, 0.05), (-0.52, 0.09), (-0.30, 0.055), (long - 0.56, 0.10 - 0.02 * (i % 2))]
        cut = [*cut, *[(a, -b) for a, b in reversed(cut)]]
        p.put(name, plate([(a, b - z) for a, b in cut], 0.014, 0.005), (0, top + 0.004, 0))
    ways: dict[str, Way] = {}
    rng = p.rng
    for d, s in enumerate((-1, 1)):
        z = s * 0.182
        with p.part(f"door-{d + 1}", (0.02, top + 0.012, s * 0.358), loose=True) as door:
            p.put("paint", box(1.50, 0.045, 0.352, 0.010), (0.02, top + 0.012, z))
            # A raised frame, the oval glass above and a panel below.
            p.put("ink", plate(oval(0.355, 0.10, 28, (-0.28, -z)), 0.002), (0, top + 0.0345, 0))
            ring = [(q[0], top + 0.038, -q[1]) for q in oval(0.365, 0.11, 32, (-0.28, -z))]
            p.put("brass", pipe(ring, 0.012, 6, closed=True))
            p.put("paint", box(0.50, 0.03, 0.235, 0.014), (0.44, top + 0.036, z))
            p.put("paint", box(0.40, 0.03, 0.135, 0.014), (0.44, top + 0.050, z))
            knob = [(0.012, 0), (0.012, 0.018), (0.024, 0.03), (0.024, 0.042), (0.012, 0.05), (0, 0.051)]
            p.put("brass", lathe(knob, 12), (0.135, top + 0.034, s * 0.045))
            for x in (-0.55, 0.60):
                p.put("brass", box(0.10, 0.02, 0.016, 0.004), (x, top + 0.030, s * 0.364))
            for i, shape in enumerate(shatter(oval(0.36, 0.105, 28, (-0.28, -z)), (-0.33 + 0.1 * d, -z + 0.02), 7)):
                a, b = _middle(shape)
                name = f"glass-{d + 1}-{i + 1}"
                # On the door, to rattle with it, but thrown from it before it opens.
                with p.part(name, (a, top + 0.037, -b), door):
                    p.put("mirror", plate(shape, 0.004), (0, top + 0.037, 0))
                far = (a + 0.28) * 0.7 + rng.uniform(-0.08, 0.08)
                ways[name] = (
                    flung(0.1, rng.uniform(0.12, 0.7), (far, 0.02, rng.uniform(-0.08, 0.08)), (360, 40 * far, 12))
                    if (i + d) % 3
                    else swung(0.1, 0.2, (4, 14, 0))
                )
    ways["door-1"] = keyed(
        (0.45, REST, "ease"),
        (0.85, Pose(turn=(-78, 0, 0)), "out"),
        (1.2, Pose(turn=(-52, 0, 3)), "ease"),
        (1.45, Pose(turn=(-60, 0, 2)), "ease"),
    )
    ways["door-2"] = keyed(
        (0.4, REST, "ease"),
        (0.7, Pose(turn=(50, 0, 0)), "out"),
        (1.0, Pose(turn=(3, 0, -2)), "in"),
        (1.12, Pose(turn=(12, 0, -2)), "out"),
        (1.25, Pose(turn=(5, 0, -3)), "in"),
    )
    p.soft, p.flat = 0.04, 0.55
    p.broken = (1.7, ways)


def harp(p: Piece) -> None:
    """Leaning back on a padded easel, so its whole shape shows from above."""
    lean = 40.0
    c, s = math.cos(math.radians(lean)), math.sin(math.radians(lean))

    def stand(x: float, up: float, out: float) -> Vec3:
        """A place on the easel: across, up its slope and out from it."""
        return (x, DECK + 0.05 + up * c + out * s, 0.345 - up * s + out * c)

    def lay(name: str, mesh: MeshBuilder, x: float, up: float, out: float, turn: float = 0.0) -> None:
        turned = MeshBuilder()
        turned.merge(mesh, rotate_z=math.radians(turn))
        p.put(name, turned, stand(x, up, out), (-lean, 0, 0))

    lay("walnut", box(0.86, 1.06, 0.035, 0.010), 0, 0.53, -0.055)
    lay("cushion", cushion(0.80, 1.00, 0.07, 0.03, 0.010, cuts=8), 0, 0.53, -0.015)
    for x in (-0.36, 0.36):
        p.put("walnut", box(0.05, 0.05, 0.76, 0.01), (x, DECK + 0.025, -0.005), grain=2)
        p.put("walnut", box(0.045, 0.80, 0.045, 0.01), (x, DECK + 0.41, -0.355), grain=1)
    p.put("walnut", box(0.86, 0.07, 0.12, 0.012), stand(0, 0.0, 0.05), (-lean, 0, 0))
    with p.part("frame", stand(0.27, 0.05, 0.06), loose=True):
        ways = _harp(p, stand, lay, lean)
    # It slides off its easel to one side, and every string lets go.
    ways["frame"] = keyed(
        (0.55, REST, "ease"),
        (0.85, Pose((-0.10, -0.01, 0.02), (0, 0, 10)), "in"),
        (1.0, Pose((-0.10, 0.0, 0.02), (0, 0, 7)), "out"),
        (1.15, Pose((-0.10, -0.01, 0.02), (0, 0, 9)), "in"),
    )
    p.soft, p.flat = 0.05, 0.6
    p.broken = (1.6, ways)


def _harp(p: Piece, stand: Callable[..., Vec3], lay: Callable[..., None], lean: float) -> dict[str, Way]:
    ways: dict[str, Way] = {}
    # The column, the sounding box and the neck.
    base = (0.27, 0.07)
    column = [(0.055, 0), (0.055, 0.03), (0.036, 0.05), (0.044, 0.08), (0.028, 0.11), (0.024, 0.45), (0.026, 0.76)]
    column += [(0.044, 0.78), (0.032, 0.80), (0.052, 0.84), (0.050, 0.87), (0.030, 0.90), (0, 0.905)]
    lay("gold", lathe(column, 14), base[0], base[1], 0.075, -2.6)
    lay("gold", cushion(0.60, 0.075, 0.13, 0.03, 0.004, cuts=3), 0.045, 0.068, 0.082)
    foot, head = np.array((0.23, 0.10)), np.array((-0.325, 0.80))
    way = (head - foot) / np.linalg.norm(head - foot)
    across = np.array((-way[1], way[0]))
    long = float(np.linalg.norm(head - foot))
    belly = [
        foot - across * 0.075,
        head - across * 0.036,
        head + way * 0.05,
        head + across * 0.036,
        foot + across * 0.075,
    ]
    sound = MeshBuilder()
    sound.merge(plate([(float(q[0]), float(q[1])) for q in belly], 0.10, 0.022), rotate_x=math.pi / 2)
    p.put("walnut", sound, stand(0, 0, 0.03), (-lean, 0, 0), grain=1)
    for t in (0.22, 0.46, 0.70):
        q = foot + way * long * t + across * 0.03
        hole = MeshBuilder()
        hole.merge(plate(oval(0.034, 0.013, 12), 0.003), rotate_x=math.pi / 2)
        lay("ink", hole, float(q[0]), float(q[1]), 0.130, math.degrees(math.atan2(way[1], way[0])))
    strip = [stand(*(foot + way * long * t - across * 0.012), 0.134) for t in (0.0, 1.0)]
    p.put("gold", pipe(strip, 0.010, 6))
    bow = curve(
        [(-0.345, 0.80), (-0.30, 0.885), (-0.20, 0.90), (-0.08, 0.845), (0.06, 0.82), (0.19, 0.875), (0.30, 0.945)], 4
    )
    thick = [0.030 + 0.012 * math.sin(math.pi * i / (len(bow) - 1)) for i in range(len(bow))]
    p.put("gold", pipe([stand(a, b, 0.085) for a, b in bow], thick, 10))
    p.put("gold", ball(0.045, 12, 8), stand(bow[0][0], bow[0][1], 0.085))
    line = np.array(bow)
    for i in range(16):
        t = 0.06 + 0.88 * i / 15
        q = foot + way * long * t - across * 0.012
        # Each string runs beside the column, up to the neck.
        x_top = float(q[0]) + 0.02
        top = float(np.interp(x_top, line[:, 0], line[:, 1]))
        name = "red string" if i % 7 == 1 else "string"
        foot_at = stand(float(q[0]), float(q[1]), 0.138)
        with p.part(f"string-{i + 1}", foot_at, "frame"):
            p.put(name, pipe([foot_at, stand(x_top, top, 0.125)], 0.0045, 4))
        p.put("brass", ball(0.009, 6, 4), stand(x_top, top + 0.004, 0.126))
        if i % 5 != 3:  # a few hold
            side = 1 if (i * 7) % 3 else -1
            when, tip = 0.05 + 0.03 * ((i * 5) % 16), side * (28 + (i * 37) % 50)
            tall = 0.62 + 0.03 * (i % 5)
            ways[f"string-{i + 1}"] = keyed(
                (when, REST, "ease"),
                (when + 0.09, Pose(turn=(12, 0, tip * 1.25), size=(1, tall, 1)), "out"),
                (when + 0.24, Pose(turn=(30, 0, tip * 0.8), size=(1, tall, 1)), "ease"),
                (when + 0.40, Pose(turn=(24, 0, tip), size=(1, tall, 1)), "ease"),
            )
    return ways


# ---- boxes -----------------------------------------------------------------------------------------------------------


def crate(p: Piece) -> None:
    y, half, tall = DECK, 0.43, 0.76
    p.put("ink", box(0.76, 0.56, 0.76, 0), (0, y + 0.31, 0))
    ways: dict[str, Way] = {}
    # Oranges, on straw, which nobody sees until the lid is off.
    p.put("straw", cushion(0.75, 0.10, 0.75, 0.03, 0.008), (0, y + 0.60, 0))
    for i in range(16):
        x, z = -0.27 + 0.18 * (i % 4), -0.27 + 0.18 * (i // 4)
        with p.part(f"orange-{i + 1}", (x, y + 0.68, z)):
            p.put("orange", ball(0.072, 10, 7), (x, y + 0.68, z))
        if i % 3:
            ways[f"orange-{i + 1}"] = flung(
                0.14 + 0.02 * (i % 4),
                0.25 + 0.13 * (i * 5 % 6),
                (x * 0.22, 0.02 if i % 2 else 0.0, z * 0.22),
                (400, 90, 0),
            )
    for side in range(4):
        with p.part(
            f"side-{side + 1}", (math.sin(math.radians(90 * side)) * 0.42, y, math.cos(math.radians(90 * side)) * 0.42)
        ):
            _crate_side(p, side * 90.0, half, tall)
        by, a = (8.0, 5.0, 3.0, 7.0)[side], math.radians(90 * side)
        ways[f"side-{side + 1}"] = swung(0.12, 0.16, (by * math.cos(a), 0, -by * math.sin(a)), rattle=0.3)
    top = y + tall
    with p.part("lid", (0, top, 0), loose=True):
        _crate_lid(p, top)
    ways["lid"] = flung(0.1, 0.85, (-0.27, 0.13, 0.03), (6, 14, 396))
    p.soft, p.flat = 0.05, 0.55
    p.squash = {"side-1": swung(0.2, 0.2, (5, 0, 0)), "side-2": swung(0.2, 0.2, (0, 0, -5))}
    p.broken = (1.6, ways)


def _crate_side(p: Piece, turn: float, half: float, tall: float) -> None:
    y = DECK

    def on(x: float, up: float, out: float) -> Vec3:
        a = math.radians(turn)
        return (x * math.cos(a) + out * math.sin(a), y + up, -x * math.sin(a) + out * math.cos(a))

    for i in range(5):
        p.put("pine", box(0.80, 0.138, 0.022, 0.006), on(0, 0.075 + i * 0.1475, half - 0.030), (0, turn, 0))
    for x in (-0.375, 0.375):
        p.put("pine", box(0.10, tall, 0.024, 0.007), on(x, tall / 2, half - 0.010), (0, turn, 0), grain=1)
    slope = math.degrees(math.atan2(0.60, 0.64))
    plank = MeshBuilder()
    plank.merge(box(0.84, 0.095, 0.020, 0.006), rotate_z=math.radians(slope if turn % 180 else -slope))
    p.put("pine", plank, on(0, tall / 2, half - 0.012), (0, turn, 0))
    for x in (-0.375, 0.375):
        for up in (0.075, 0.665):
            p.put("iron", ball(0.012, 6, 4, (1, 1, 0.5)), on(x, up, half + 0.002), (0, turn, 0))
    if turn % 180:  # a rope to lift it by at each end
        sx = 1 if turn < 180 else -1
        handle = curve([(-0.12, 0), (-0.09, -0.075), (0, -0.10), (0.09, -0.075), (0.12, 0)], 3)
        p.put(
            "rope",
            pipe(
                [
                    (sx * (0.434 + 0.009 * math.sin(math.pi * i / 12)), y + 0.60 + b, a)
                    for i, (a, b) in enumerate(handle)
                ],
                0.011,
                6,
            ),
        )


def _crate_lid(p: Piece, top: float) -> None:
    for i in range(6):
        p.put("pine", box(0.862, 0.026, 0.138, 0.007), (0, top + 0.011 + 0.002 * (i % 2), -0.3625 + 0.145 * i))
    for x in (-0.355, 0.355):
        p.put("pine", box(0.11, 0.026, 0.862, 0.007), (x, top + 0.038, 0), grain=2)
        for z in (-0.36, -0.12, 0.12, 0.36):
            for dx in (-0.025, 0.025):
                p.put("iron", ball(0.0125, 6, 4, (1, 0.5, 1)), (x + dx, top + 0.051, z))
    for sx in (-1, 1):  # iron straps round the lid's corners
        for sz in (-1, 1):
            p.put("iron", box(0.15, 0.008, 0.05, 0.002), (sx * 0.355, top + 0.054, sz * 0.402))
            p.put("iron", box(0.05, 0.13, 0.008, 0.002), (sx * 0.375, top - 0.02, sz * 0.436))


def tea_chest(p: Piece) -> None:
    """Thin ply, tin along every edge, tacks along the tin and a stencilled cup of tea."""
    y, half, tall = DECK, 0.415, 0.72
    lip = 0.10  # the lid is the top of the box, with the tin that runs round it
    p.put("ply", box(half * 2 - 0.01, tall - lip, half * 2 - 0.01, 0.004), (0, y + (tall - lip) / 2, 0))
    leaves = cushion(half * 2 - 0.10, 0.08, half * 2 - 0.10, 0.03, 0.022, cuts=8)
    p.put("tea", leaves, (0, y + tall - lip + 0.005, 0))
    ways: dict[str, Way] = {}
    for i in range(9):  # little heaps that jump out
        x, z = -0.2 + 0.2 * (i % 3), -0.2 + 0.2 * (i // 3)
        with p.part(f"heap-{i + 1}", (x, y + tall - lip + 0.03, z)):
            p.put("tea", ball(0.055, 6, 4, (1.2, 0.5, 1)), (x, y + tall - lip + 0.03, z))
        ways[f"heap-{i + 1}"] = flung(
            0.12 + 0.02 * i, 0.2 + 0.16 * (i * 4 % 5), (x * 0.5, 0.03, z * 0.5), (90, 200, 30)
        )
    with p.part("lid", (-half, y + tall - lip, 0), loose=True):
        p.put("ply", box(half * 2 - 0.01, lip, half * 2 - 0.01, 0.004), (0, y + tall - lip / 2, 0))
        _tea_lid(p, half, tall)
    ways["lid"] = keyed(
        (0.1, REST, "ease"),
        (0.5, Pose((0, 0.30, 0), (0, 8, 78)), "out"),
        (0.85, Pose((0, 0.03, 0), (0, 5, 34)), "in"),
        (1.0, Pose((0, 0.03, 0), (0, 5, 42)), "out"),
        (1.15, Pose((0, 0.03, 0), (0, 5, 36)), "in"),
    )
    for s in (-1, 1):
        for t in (-1, 1):
            p.put("tin", box(half * 2 + 0.008, 0.062, 0.062, 0.006), (0, y + 0.027, t * (half - 0.027)))
            p.put(
                "tin",
                box(0.0624, tall - lip, 0.0624, 0.006),
                (s * (half - 0.027), y + (tall - lip) / 2, t * (half - 0.027)),
            )
        p.put("tin", box(0.062, 0.062, half * 2 + 0.008, 0.006), (s * (half - 0.027), y + 0.027, 0))
    for mark in _teacup():
        front = MeshBuilder()
        front.merge(plate([(a * 0.8, b * 0.8) for a, b in mark], 0.003), rotate_x=math.pi / 2)
        p.put("stencil", front, (0, y + (tall - lip) / 2, half - 0.0065))
    p.soft, p.flat = 0.05, 0.55
    p.squash = {"lid": swung(0.2, 0.2, (0, 0, 3))}
    p.broken = (1.6, ways)


def _tea_lid(p: Piece, half: float, tall: float) -> None:
    """Tin round the edge, tacks along it, a plate on each corner and the cup."""
    y = DECK
    for s in (-1, 1):
        for t in (-1, 1):
            p.put("tin", box(half * 2 + 0.008, 0.062, 0.062, 0.006), (0, y + tall - 0.027, t * (half - 0.027)))
            p.put("tin", box(0.0624, 0.10, 0.0624, 0.006), (s * (half - 0.027), y + tall - 0.05, t * (half - 0.027)))
            p.put(
                "tin",
                lathe([(0.075, 0), (0.075, 0.005), (0.068, 0.007), (0, 0.0075)], 12),
                (s * (half - 0.071), y + tall + 0.003, t * (half - 0.071)),
            )
        p.put("tin", box(0.062, 0.062, half * 2 + 0.008, 0.006), (s * (half - 0.027), y + tall - 0.027, 0))
        for i in range(7):
            at = -0.30 + 0.10 * i
            p.put("iron", ball(0.009, 6, 4, (1, 0.6, 1)), (at, y + tall + 0.005, s * (half - 0.027)))
            p.put("iron", ball(0.009, 6, 4, (1, 0.6, 1)), (s * (half - 0.027), y + tall + 0.005, at))
            p.put("iron", ball(0.009, 6, 4, (1, 1, 0.6)), (at, y + tall - 0.028, half + 0.005))
    for mark in _teacup():
        p.put("stencil", plate(mark, 0.003), (0, y + tall - 0.0015, 0))


def _teacup() -> list[list[Vec2]]:
    bowl = [
        (-0.17, 0.05),
        *curve([(-0.17, 0.05), (-0.145, -0.06), (-0.07, -0.125), (0.07, -0.125), (0.145, -0.06), (0.17, 0.05)], 4)[1:],
    ]
    handle = stroke(curve([(0.155, 0.02), (0.215, 0.03), (0.225, -0.03), (0.18, -0.075), (0.125, -0.085)], 4), 0.026)
    saucer = [(-0.21, -0.15), (-0.15, -0.185), (0.15, -0.185), (0.21, -0.15)]
    steam = [
        stroke(curve([(x, 0.085), (x + 0.03, 0.125), (x - 0.02, 0.17), (x + 0.012, 0.215)], 4), 0.024)
        for x in (-0.08, 0.0, 0.08)
    ]
    return [bowl, handle, saucer, *steam]


def parcel(p: Piece) -> None:
    """Cardboard, taped, with the mark that says put nothing on top: two boxes in a pile, crossed out."""
    y, half, tall = DECK, 0.42, 0.60
    p.put("cardboard", box(half * 2, tall - 0.06, half * 2, 0.012), (0, y + (tall - 0.06) / 2, 0))
    top = y + tall + 0.007
    ways: dict[str, Way] = {}
    # What was fragile, in its packing: a blue and white vase, in the bits it will be in.
    p.put("ink", box(half * 2 - 0.05, 0.003, half * 2 - 0.05, 0), (0, y + tall - 0.0585, 0))
    for i in range(20):
        x, z = -0.30 + 0.15 * (i % 5), -0.27 + 0.18 * (i // 5)
        name = f"packing-{i + 1}"
        with p.part(name, (x, y + tall - 0.035, z)):
            p.put("cream", ball(0.034, 6, 4, (1.5, 0.7, 0.8)), (x, y + tall - 0.035, z), (0, 47 * i, 0))
        ways[name] = flung(
            0.1 + 0.015 * (i % 7), 0.2 + 0.11 * (i * 7 % 9), (x * 0.3, 0.0, z * 0.3), (300, 120, 40), bounce=0.15
        )
    for i, (x, z) in enumerate(((-0.12, 0.04), (0.10, -0.10), (0.16, 0.14), (-0.05, -0.2), (-0.2, 0.2))):
        with p.part(f"china-{i + 1}", (x, y + tall - 0.045, z)):
            bit = [(-0.09, -0.05), (0.02, -0.08), (0.09, 0.01), (0.03, 0.08), (-0.06, 0.05)]
            p.put("china", plate([(x + a, -z + b) for a, b in bit], 0.012, 0.003), (0, y + tall - 0.05, 0))
            line = stroke([(x - 0.065, -z - 0.02), (x + 0.065, -z + 0.015)], 0.022)
            p.put("glaze", plate(line, 0.002), (0, y + tall - 0.038, 0))
        ways[f"china-{i + 1}"] = flung(
            0.12 + 0.03 * i, 0.55 + 0.12 * i, (x * 0.5, 0.05, z * 0.4), (330 + 12 * i, 60 * i, 20 - 9 * i)
        )
    for s in (-1, 1):
        # The flaps, a finger apart under the tape, each with its half of what is stuck across the two.
        with p.part("flap-back" if s < 0 else "flap-front", (0, y + tall - 0.05, s * (half - 0.004)), loose=True):
            p.put("cardboard", box(half * 2, 0.055, half, 0.008), (0, y + tall - 0.0275, s * half / 2))
            p.put("cardboard", box(half * 2 - 0.006, 0.008, half - 0.006, 0.003), (0, y + tall + 0.003, s * half / 2))
            p.put("tape", box(half * 2 + 0.004, 0.003, 0.042, 0), (0, top + 0.001, s * 0.0212))
            sheet = [(a, b) for a, b in _round(0.66, 0.66, 0.04) if b * s < 0]
            ends = [(-0.33, 0.0), (0.33, 0.0)]
            p.put("label", plate([*sheet, *(ends if s < 0 else ends[::-1])], 0.004), (0, top + 0.002, 0))
            _no_stacking(p, (0, top + 0.006, 0), 1.0, 0.0, half=-s)
            for t in (-1, 1):  # red tape up the corners, and the ends of the clear one
                p.put("tape", box(0.003, 0.04, 0.042, 0), (t * (half + 0.001), top - 0.019, s * 0.0212))
    for s in (-1, 1):
        p.put("tape", box(0.003, 0.10, 0.085, 0), (s * (half + 0.001), y + tall - 0.11, 0))
        for t in (-1, 1):
            up = tall - 0.07
            p.put("warning", box(0.075, up, 0.003, 0), (s * (half - 0.05), y + up / 2, t * (half + 0.001)))
            p.put("warning", box(0.003, up, 0.075, 0), (s * (half + 0.001), y + up / 2, t * (half - 0.05)))
    p.put("label", plate(_round(0.40, 0.40, 0.03), 0.003), (0, y + 0.29, half - 0.001), (90, 0, 0))
    _no_stacking(p, (0, y + 0.29, half + 0.002), 0.6, 90.0)
    ways["flap-back"] = keyed(
        (0.08, REST, "ease"),
        (0.3, Pose(turn=(-118, 0, 0)), "out"),
        (0.7, Pose(turn=(-84, 0, 3)), "ease"),
        (1.0, Pose(turn=(-96, 0, 2)), "ease"),
    )
    ways["flap-front"] = keyed(
        (0.08, REST, "ease"),
        (0.34, Pose(turn=(128, 0, 0)), "out"),
        (0.7, Pose(turn=(104, 0, -4)), "ease"),
        (1.0, Pose(turn=(112, 0, -3)), "ease"),
    )
    ways["cargo"] = keyed(
        (0.08, REST, "ease"), (0.2, Pose(size=(1.03, 0.80, 1.03)), "in"), (0.5, Pose(size=(1.02, 0.88, 1.02)), "out")
    )
    p.soft, p.flat = 0.25, 0.4
    p.squash = {"flap-back": swung(0.2, 0.2, (5, 0, 4)), "flap-front": swung(0.2, 0.2, (-7, 0, 3))}
    p.broken = (1.6, ways)


def _split(outline: Sequence[Vec2], half: int) -> list[Vec2]:
    """The part of an outline that is away from us (1) or towards us (-1); all of it for 0."""
    if not half:
        return list(outline)
    out: list[Vec2] = []
    for (ax, ay), (bx, by) in zip(outline, [*outline[1:], outline[0]], strict=True):
        if ay * half >= 0:
            out.append((ax, ay))
        if ay * by < 0:
            out.append((ax + (bx - ax) * ay / (ay - by), 0.0))
    return out


def _no_stacking(p: Piece, at: Vec3, size: float, tip: float, half: int = 0) -> None:
    def mark(name: str, outline: list[Vec2], thick: float) -> None:
        outline = _split(outline, half)
        if len(outline) < 3:
            return
        p.put(name, plate([(a * size, b * size) for a, b in outline], thick), at, (tip, 0, 0))

    for low, high, wide in ((-0.165, 0.0, 0.10), (0.018, 0.150, 0.075)):  # a box, and one on top of it, each with a lid
        lid = high - 0.042
        mark("ink", [(-wide, low), (wide, low), (wide, lid - 0.011), (-wide, lid - 0.011)], 0.002)
        mark("ink", [(-wide - 0.016, lid), (wide + 0.016, lid), (wide + 0.016, high), (-wide - 0.016, high)], 0.002)
    ring, n = MeshBuilder(), 40
    for i in range(n) if not half else range(0, n // 2) if half > 0 else range(n // 2, n):
        a, b = math.tau * i / n, math.tau * (i + 1) / n
        for r0, r1, y0, y1 in ((0.290, 0.290, 0.0, 0.005), (0.290, 0.235, 0.005, 0.005), (0.235, 0.235, 0.005, 0.0)):
            quad = [
                (r * size * math.cos(t), h, -r * size * math.sin(t))
                for r, h, t in ((r0, y0, a), (r0, y0, b), (r1, y1, b), (r1, y1, a))
            ]
            ring.add_quad(quad[0], quad[1], quad[2], quad[3])
    p.put("warning", ring, at, (tip, 0, 0))
    mark("warning", stroke([(-0.185, 0.185), (0.185, -0.185)], 0.05), 0.0045)


# ---- the theatre's trunks --------------------------------------------------------------------------------------------


def trunk(p: Piece) -> None:
    """A flight case. All three are one size; the lid says which, and its brass plate has one mark for each weight."""
    y, half, tall, lid = DECK, 0.425, 0.64, 0.46
    edge, wall = 0.046, half - 0.008
    for s in (-1, 1):  # four sides, so that there is an inside
        p.put("panel", box(wall * 2, lid - 0.012, 0.024, 0.004), (0, y + lid / 2, s * (wall - 0.012)))
        p.put("panel", box(0.024, lid - 0.012, wall * 2, 0.004), (s * (wall - 0.012), y + lid / 2, 0))
    p.put("lining", cushion(wall * 2 - 0.05, 0.10, wall * 2 - 0.05, 0.03, 0.01), (0, y + 0.29, 0))
    p.put("lining", box(wall * 2 - 0.06, 0.24, wall * 2 - 0.06, 0), (0, y + 0.13, 0))
    _trunk_edges(p, half, edge, 0.0, lid)
    ways: dict[str, Way] = {}
    with p.part("lid", (0, y + lid, -half), loose=True):
        p.put("panel", box(wall * 2, tall - lid - 0.016, wall * 2, 0.004), (0, y + (tall + lid) / 2, 0))
        p.put("ink", box(wall * 2 - 0.05, 0.004, wall * 2 - 0.05, 0), (0, y + lid + 0.006, 0))
        _trunk_edges(p, half, edge, lid, tall)
        top = y + tall - 0.008
        p.put("brass", plate(_round(0.52, 0.185, 0.03), 0.010, 0.004), (0, top, 0.255))
        for x in (-0.228, 0.228):
            p.put("steel", ball(0.011, 8, 4, (1, 0.5, 1)), (x, top + 0.010, 0.255))
        count = WEIGHTS[p.stem]
        for i in range(count):
            _weight(p, ((i - (count - 1) / 2) * 0.17, top + 0.009, 0.255))
        for name, outline, low, thick in {"trunk-mask": _mask, "trunk-drum": _drum, "trunk-crown": _crown}[p.stem]():
            outline = [(a * 1.12, b * 1.12) for a, b in outline]
            p.put(name, plate(outline, thick, min(0.004, thick * 0.4), crease=30), (0, top + low, -0.095))
    for s in (-1, 1):
        # A sprung handle in a dish at each side, and a butterfly catch each side of the front.
        p.put("steel", box(0.008, 0.15, 0.24, 0.004), (s * (half - 0.006), y + 0.27, 0))
        p.put("ink", box(0.004, 0.115, 0.20, 0), (s * (half - 0.0025), y + 0.27, 0))
        grip = [
            (s * half, y + 0.30, -0.075),
            (s * (half + 0.018), y + 0.265, -0.07),
            (s * (half + 0.018), y + 0.265, 0.07),
            (s * half, y + 0.30, 0.075),
        ]
        p.put("ink", pipe(grip, 0.012, 7))
        with p.part(f"catch-{'left' if s < 0 else 'right'}", (s * 0.20, y + lid - 0.05, half), loose=True) as catch:
            p.put("steel", box(0.105, 0.125, 0.010, 0.004), (s * 0.20, y + lid, half + 0.001))
            p.put(
                "brass",
                lathe([(0.032, 0), (0.032, 0.006), (0.022, 0.010), (0, 0.011)], 12),
                (s * 0.20, y + lid, half + 0.006),
                (90, 0, 0),
            )
            p.put("brass", box(0.062, 0.016, 0.014, 0.005), (s * 0.20, y + lid, half + 0.019))
        ways[catch] = swung(0.06 + 0.05 * (s > 0), 0.16, (64 - 10 * s, 0, -18 * s), rattle=0.3)
    # What it carries, which leaps out when it bursts.
    with p.part("prop", (0, y + 0.35, 0)):
        {"trunk-mask": _real_mask, "trunk-drum": _real_drum, "trunk-crown": _real_crown}[p.stem](p, y + 0.35)
    ways["prop"] = flung(0.2, 0.95, (0.03, 0.05, 0.08), (372, 24, -10))
    ways["lid"] = keyed(
        (0.14, REST, "ease"),
        (0.42, Pose(turn=(-96, 0, 0)), "out"),
        (0.75, Pose(turn=(-74, 0, 1.5)), "ease"),
        (1.0, Pose(turn=(-82, 0, 1)), "ease"),
    )
    p.soft, p.flat = 0.03, 0.6
    p.squash = {"lid": swung(0.2, 0.2, (0, 0, 2.5)), "catch-left": swung(0.2, 0.16, (60, 0, 10))}
    p.broken = (1.6, ways)


def _trunk_edges(p: Piece, half: float, edge: float, low: float, high: float) -> None:
    """The metal round one half of the case: its outer edges, its upright corners, and the strip where the halves meet."""
    y, upper = DECK, low > 0
    out = high - edge / 2 if upper else low + edge / 2
    meet = low + 0.013 if upper else high - 0.013
    for s in (-1, 1):
        p.put("steel", box(half * 2 - 0.05, edge, edge, 0.012), (0, y + out, s * (half - edge / 2)))
        p.put("steel", box(edge, edge, half * 2 - 0.05, 0.012), (s * (half - edge / 2), y + out, 0))
        p.put("steel", box(half * 2 - 0.05, 0.024, 0.02, 0.005), (0, y + meet, s * (half - 0.012)))
        p.put("steel", box(0.02, 0.024, half * 2 - 0.05, 0.005), (s * (half - 0.012), y + meet, 0))
        for t in (-1, 1):
            corner = y + (high - 0.034 if upper else low + 0.034)
            p.put("steel", ball(0.043, 10, 6), (s * (half - 0.030), corner, t * (half - 0.030)))
            a, b = (low, high - 0.025) if upper else (low + 0.025, high)
            p.put(
                "steel",
                box(edge, b - a, edge, 0.010),
                (s * (half - edge / 2), y + (a + b) / 2, t * (half - edge / 2)),
            )


def _real_mask(p: Piece, y: float) -> None:
    for name, outline, low, thick in _mask():
        p.put(
            name,
            plate([(a * 1.1, b * 1.1) for a, b in outline], thick * 1.6, min(0.008, thick * 0.5)),
            (0, y + low * 1.6, 0),
        )


def _real_drum(p: Piece, y: float) -> None:
    p.put("panel red", lathe([(0, 0), (0.22, 0), (0.22, 0.19), (0, 0.19)], 24), (0, y, 0))
    p.put("cream", lathe([(0.205, 0.0), (0.205, 0.006), (0, 0.007)], 24), (0, y + 0.19, 0))
    for up in (0.0, 0.165):
        p.put("gold", lathe([(0.205, 0), (0.232, 0), (0.232, 0.03), (0.205, 0.03)], 24), (0, y + up, 0))
    turns = [math.tau * k / 16 for k in range(17)]
    zig = [(0.226 * math.cos(a), y + (0.04 if k % 2 else 0.155), 0.226 * math.sin(a)) for k, a in enumerate(turns)]
    p.put("cream", pipe(zig, 0.006, 5))


def _real_crown(p: Piece, y: float) -> None:
    ring, n = MeshBuilder(), 40
    r0, r1 = 0.21, 0.24

    def at(k: int, r: float, up: float) -> Vec3:
        a = math.tau * k / n
        return ((r * math.cos(a)), up, r * math.sin(a))

    def high(k: int) -> float:
        return 0.21 - 0.022 * abs(k % 8 - 4) if k % 8 else 0.10

    for k in range(n):
        a, b = high(k), high(k + 1)
        ring.add_quad(at(k, r0, 0), at(k, r1, a), at(k + 1, r1, b), at(k + 1, r0, 0))
        ring.add_quad(at(k + 1, r0 - 0.012, 0), at(k + 1, r1 - 0.012, b), at(k, r1 - 0.012, a), at(k, r0 - 0.012, 0))
        ring.add_quad(at(k, r1, a), at(k, r1 - 0.012, a), at(k + 1, r1 - 0.012, b), at(k + 1, r1, b))
    p.put("gold", smooth(ring, 30), (0, y, 0))
    p.put("jewel", ball(0.17, 14, 6, (1, 0.75, 1)), (0, y + 0.03, 0))
    p.put("gold", lathe([(0.20, 0), (0.228, 0), (0.228, 0.045), (0.20, 0.045)], 30), (0, y, 0))
    for k in range(5):
        tip = at(k * 8 + 4, r1, 0.215)
        p.put("cream", ball(0.022, 8, 6), (tip[0], y + tip[1], tip[2]))
        stud = at(k * 8 + 4, r0 + 0.02, 0.06)
        p.put("sea jewel", ball(0.022, 8, 5), (stud[0], y + stud[1], stud[2]))


def _weight(p: Piece, at: Vec3) -> None:
    """A shopkeeper's weight: a block that narrows to a ring."""
    block = [(-0.062, -0.068), (0.062, -0.068), (0.046, 0.022), (0.018, 0.030), (-0.018, 0.030), (-0.046, 0.022)]
    p.put("ink", plate(block, 0.008, 0.003), at)
    ring = [(at[0] + a, at[1] + 0.004, at[2] - 0.046 - b) for a, b in oval(0.021, 0.021, 14)]
    p.put("ink", pipe(ring, 0.0072, 6, closed=True))


Emblem = list[tuple[str, list[Vec2], float, float]]  # material, outline, how far above the lid it starts, how thick


def _mask() -> Emblem:
    face = curve(
        [
            (0, 0.165),
            (0.11, 0.185),
            (0.185, 0.16),
            (0.185, 0.03),
            (0.135, -0.105),
            (0, -0.20),
            (-0.135, -0.105),
            (-0.185, 0.03),
            (-0.185, 0.16),
            (-0.11, 0.185),
        ],
        5,
        closed=True,
    )
    out: Emblem = [("cream", face, 0.0, 0.020)]
    for s in (-1, 1):
        ribbon = stroke(curve([(s * 0.17, 0.12), (s * 0.24, 0.155), (s * 0.27, 0.09), (s * 0.315, 0.12)], 4), 0.034)
        out.append(("gold", ribbon, 0.0, 0.012))
        eye = curve([(s * 0.035, 0.055), (s * 0.085, 0.105), (s * 0.140, 0.075), (s * 0.090, 0.068)], 5, closed=True)
        out.append(("ink", eye, 0.019, 0.003))
        out.append(
            ("ink", stroke(curve([(s * 0.03, 0.115), (s * 0.085, 0.145), (s * 0.145, 0.12)], 4), 0.013), 0.019, 0.003)
        )
    smile = [
        *curve([(-0.115, -0.005), (-0.06, -0.045), (0, -0.055), (0.06, -0.045), (0.115, -0.005)], 4),
        *curve([(0.115, -0.005), (0.075, -0.095), (0, -0.135), (-0.075, -0.095), (-0.115, -0.005)], 4)[1:-1],
    ]
    out.append(("ink", smile, 0.019, 0.003))
    return out


def _drum() -> Emblem:
    side = [*oval(0.20, 0.062, 14, (0, -0.095), 180, 360), *oval(0.20, 0.062, 2, (0, 0.055), 0, 180)]
    out: Emblem = [("panel red", side, 0.0, 0.016)]
    for level in (-0.095, 0.045):
        band = [
            *oval(0.206, 0.064, 14, (0, level - 0.018), 180, 360),
            *oval(0.206, 0.064, 14, (0, level + 0.018), 180, 360)[::-1],
        ]
        out.append(("gold", band, 0.0, 0.020))
    zig = [
        (-0.19 + 0.38 * i / 6, (-0.045 if i % 2 else 0.035) - 0.058 * math.sqrt(max(0, 1 - ((i - 3) / 3.15) ** 2)))
        for i in range(7)
    ]
    out += [("cream", stroke([a, b], 0.013), 0.0, 0.0185) for a, b in itertools.pairwise(zig)]
    out.append(("gold", oval(0.206, 0.068, 24, (0, 0.063)), 0.0, 0.021))
    out.append(("cream", oval(0.186, 0.054, 24, (0, 0.063)), 0.0, 0.024))
    for s in (-1, 1):
        out.append(("oak", stroke([(s * 0.21, 0.195), (s * -0.055, 0.075)], 0.022), 0.0, 0.032 + 0.003 * s))
        out.append(("oak", oval(0.026, 0.020, 12, (s * -0.065, 0.071)), 0.0, 0.036))
    return out


def _crown() -> Emblem:
    points = [
        (-0.17, -0.10),
        (0.17, -0.10),
        (0.225, 0.115),
        (0.115, 0.015),
        (0.0, 0.165),
        (-0.115, 0.015),
        (-0.225, 0.115),
    ]
    out: Emblem = [("gold", points, 0.0, 0.020), ("gold", _shift(_round(0.37, 0.062, 0.02), 0, -0.135), 0.0, 0.026)]
    out += [("cream", oval(0.027, 0.027, 14, at), 0.0, 0.026) for at in ((-0.228, 0.130), (0.0, 0.180), (0.228, 0.130))]
    for x, name in ((-0.11, "jewel"), (0.0, "sea jewel"), (0.11, "jewel")):
        out.append((name, [(x + 0.030, -0.135), (x, -0.113), (x - 0.030, -0.135), (x, -0.157)], 0.0, 0.031))
    out.append(("jewel", oval(0.030, 0.036, 14, (0, 0.010)), 0.0, 0.026))
    return out


def _shift(outline: list[Vec2], x: float, y: float) -> list[Vec2]:
    return [(a + x, b + y) for a, b in outline]


SKINS |= {"panel red": Skin("#d2463c", 0.5), "jewel": Skin("#d8324f", 0.2), "sea jewel": Skin("#2aa6a0", 0.2)}


# ---- bread and rugs --------------------------------------------------------------------------------------------------


def _loaf(p: Piece, at: Vec3, long: float, wide: float, tall: float, turn: float, cuts: int) -> None:
    """A loaf lying along x: a stuffed shape with pale slashes across its top."""
    way = math.radians(turn)
    body = cushion(long, tall * 1.5, wide, min(tall * 0.74, wide * 0.49), tall * 0.12, cuts=2)
    p.put("crust", body, (at[0], at[1] + tall * 0.42, at[2]), (0, turn, 0))
    for i in range(cuts):
        x = (i - (cuts - 1) / 2) * long * 0.8 / max(cuts, 1)
        drop = 0.12 * tall * (2 * x / long) ** 2
        slash = ball(1.0, 8, 4, (wide * 0.35, tall * 0.13, 0.016 + wide * 0.035))
        p.put(
            "crumb",
            slash,
            (at[0] + x * math.cos(way), at[1] + tall * 1.255 - drop, at[2] - x * math.sin(way)),
            (0, turn + 62, 0),
        )


def bread_trolley(p: Piece) -> None:
    """A baker's rack on wheels: three trays, the top one full of bread."""
    ways: dict[str, Way] = {}
    with p.part("rack", (-0.80, DECK, -0.35)):
        _rack(p)
    top = DECK + 0.758
    rng = p.rng

    def bread(name: str, at: Vec3, up: float, to: Vec3, turn: Vec3) -> str:
        ways[name] = flung(0.30 + 0.02 * (len(ways) % 5), up, to, turn)
        return name

    for i in range(4):  # long loaves, side by side
        at = (-0.50, top, -0.24 + 0.16 * i)
        name = bread(
            f"loaf-{i + 1}",
            at,
            0.3 + 0.15 * i,
            (0.06 * i, 0.03 * (i % 2), 0.04),
            (0, 18 - 14 * i, 360 if i == 3 else 0),
        )
        with p.part(name, at, loose=True):
            _loaf(p, at, 0.50, 0.135, 0.075, rng.uniform(-3, 3), 4)
    for i in range(2):
        at = (0.03, top, -0.165 + 0.33 * i)
        name = bread(f"cob-{i + 1}", at, 0.4 + 0.2 * i, (0.12, 0.0, 0.02), (0, 40, -10 * i))
        with p.part(name, at, loose=True):
            _loaf(p, at, 0.40, 0.27, 0.115, rng.uniform(-4, 16), 3)
    for i, (x, z) in enumerate(((0.40, -0.2), (0.62, -0.2), (0.40, 0.03), (0.62, 0.03), (0.40, 0.25), (0.62, 0.25))):
        bun = [(0.0, 0.0), (0.075, 0.0), (0.097, 0.022), (0.092, 0.055), (0.062, 0.084), (0.0, 0.096)]
        to = (0.04, -0.03, 0.05) if i % 2 else (0.16, 0.05, 0.08 - 0.03 * i)
        with p.part(
            bread(f"bun-{i + 1}", (x, top, z), 0.45 + 0.13 * (i * 2 % 5), to, (360, 0, 20)), (x, top, z), loose=True
        ):
            p.put("crust", lathe(bun, 14), (x, top, z))
            for turn in (45, -45):
                p.put("crumb", ball(1.0, 8, 4, (0.055, 0.007, 0.010)), (x, top + 0.090, z), (0, turn + 12 * i, 0))
    ways["rack"] = swung(0.16, 0.16, (3.4, 0, -2.6), rattle=0.25)
    ways["wheel-4"] = flung(0.08, 0.16, (0.05, 0.03, 0.03), (-82, 0, 200))
    p.soft, p.flat = 0.06, 0.5
    p.squash = {f"bun-{i}": flung(0.2, 0.3 + 0.05 * i, (0.03, 0, 0.02 * (i - 3)), (30, 0, 0)) for i in (2, 5)}
    p.broken = (1.7, ways)


def _rack(p: Piece) -> None:
    y = DECK
    for n, (x, z) in enumerate(((-0.80, -0.35), (-0.80, 0.35), (0.80, -0.35), (0.80, 0.35))):
        p.put("steel", pipe([(x, y + 0.13, z), (x, y + 0.80, z)], 0.018, 8))
        # The last wheel is the one that comes off.
        with p.part("wheel-4", (x, y + 0.056, z)) if n == 3 else nullcontext():
            p.put("steel", box(0.05, 0.03, 0.05, 0.006), (x, y + 0.125, z))
            wheel = [(0.012, -0.018), (0.050, -0.018), (0.056, -0.010), (0.056, 0.010), (0.050, 0.018), (0.012, 0.018)]
            p.put("rubber", lathe(wheel, 14), (x, y + 0.056, z), (90, 0, 0))
            p.put("steel", box(0.02, 0.07, 0.052, 0.004), (x, y + 0.085, z))
    push = curve([(0.80, 0.78), (0.845, 0.90), (0.868, 0.93)], 4)
    for z in (-0.35, 0.35):
        p.put("steel", pipe([(a, y + b, z) for a, b in push], 0.018, 8))
    p.put("grip", pipe([(0.868, y + 0.93, -0.375), (0.868, y + 0.93, 0.375)], 0.026, 10))
    for up in (0.20, 0.47, 0.74):
        p.put("steel", box(1.60, 0.016, 0.72, 0.005), (0, y + up, 0))
        for s in (-1, 1):
            p.put("steel", box(1.62, 0.055, 0.016, 0.005), (0, y + up + 0.022, s * 0.362))
            p.put("steel", box(0.016, 0.055, 0.72, 0.005), (s * 0.806, y + up + 0.022, 0))
    top = y + 0.750
    p.put("cloth", box(1.54, 0.010, 0.67, 0.004), (0, top + 0.004, 0))
    for s in (-1, 1):  # a tea towel's stripes
        for at in (0.30, 0.318):
            p.put("stripe", box(1.54, 0.002, 0.009, 0), (0, top + 0.0095, s * at))
        for at in (0.735, 0.753):
            p.put("stripe", box(0.009, 0.002, 0.67, 0), (s * at, top + 0.0095, 0))
    for up in (0.215, 0.485):
        for i in range(3):
            _loaf(p, (-0.50 + 0.50 * i, y + up, 0.20), 0.40, 0.22, 0.10, 0, 3)


def rolled_rug(p: Piece) -> None:
    """A big carpet, its good side out, tied twice; the last turn lies loose towards the front and shows the border."""
    with p.part("roll", (0, DECK, -0.09)):
        _roll(p)
    # The twine snaps, and it goes flat without anything to hold it.
    p.broken = (
        1.5,
        {
            "roll": keyed(
                (0.22, REST, "ease"),
                (0.5, Pose(size=(1, 0.42, 1.12)), "in"),
                (0.7, Pose(size=(1, 0.56, 1.06)), "out"),
                (0.95, Pose(size=(1, 0.46, 1.10)), "ease"),
            ),
            "twine-1": flung(0.08, 0.55, (-0.12, -0.10, 0.12), (62, 30, 0)),
            "twine-2": flung(0.14, 0.75, (0.15, -0.10, 0.10), (70, -35, 0)),
        },
    )
    p.soft, p.flat = 0.45, 0.4
    for x in (-1.0, 0, 1.0):  # chocks behind, so that it cannot roll
        wedge = MeshBuilder()
        wedge.add_extruded_zy([(-0.435, 0), (-0.25, 0), (-0.435, 0.12)], x - 0.05, x + 0.05)
        p.put("oak", smooth(wedge), (0, DECK, 0))


def _roll(p: Piece) -> None:
    r, long, cz = 0.315, 2.60, -0.09
    y, half = DECK + r, long / 2

    def around(x0: float, x1: float, a0: float, a1: float, lift: float, steps: int) -> MeshBuilder:
        """A strip of the roll's skin from one end to the other and between two angles (0 to the front, 90 up)."""
        out = MeshBuilder()
        for i in range(steps):
            a, b = (math.radians(a0 + (a1 - a0) * (i + k) / steps) for k in (0, 1))
            q = [
                (x, (r + lift) * math.sin(t), (r + lift) * math.cos(t)) for x, t in ((x0, a), (x1, a), (x1, b), (x0, b))
            ]
            out.add_quad(q[0], q[1], q[2], q[3])
        return smooth(out, 60)

    at = (0.0, y, cz)
    p.put("rug", around(-half + 0.24, half - 0.24, -90, 270, 0, 28), at)
    for s in (-1, 1):
        p.put("rug border", around(*sorted((s * half, s * (half - 0.24))), -90, 270, 0, 28), at)
        p.put("rug pattern", around(*sorted((s * (half - 0.18), s * (half - 0.215))), -90, 270, 0.003, 28), at)
        p.put("rug pattern", around(*sorted((s * (half - 0.035), s * (half - 0.06))), -90, 270, 0.003, 28), at)
        end = MeshBuilder()
        end.add_polygon([(0.0, a, b) for a, b in oval(r, r, 28)], normal=(1.0, 0.0, 0.0))
        p.put("rug border", end, (s * half, y, cz), (0, 90 - 90 * s, 0))
        turns = [(math.tau * 4.2 * t, 0.03 + (r - 0.045) * t) for t in np.linspace(0, 1, 60)]
        coil = [(s * (half + 0.002), y + q * math.sin(a), cz + q * math.cos(a)) for a, q in turns]
        p.put("rug pattern", pipe(coil, 0.011, 4))
    # Diamonds in three rows round the roll, each laid to its curve.
    rows = 6
    for turn in (18.0, 78.0, 138.0):
        for i in range(5):
            x = -0.86 + 0.43 * i
            for name, wide, high, lift in (
                ("rug pattern", 0.18, 27.0, 0.003),
                ("rug border", 0.115, 17.0, 0.006),
                ("rug pattern", 0.045, 7.0, 0.009),
            ):
                out = MeshBuilder()
                for k in range(rows):
                    t0, t1 = (-1 + 2 * (k + j) / rows for j in (0, 1))
                    w0, w1 = wide * (1 - abs(t0)), wide * (1 - abs(t1))
                    a, b = math.radians(turn + high * t0), math.radians(turn + high * t1)
                    q = [
                        (px, (r + lift) * math.sin(t), (r + lift) * math.cos(t))
                        for px, t in ((-w0, a), (w0, a), (w1, b), (-w1, b))
                    ]
                    if w0 < 1e-6:
                        out.add_triangle(q[0], q[2], q[3])
                    elif w1 < 1e-6:
                        out.add_triangle(q[0], q[1], q[2])
                    else:
                        out.add_quad(q[0], q[1], q[2], q[3])
                p.put(name, smooth(out, 60), (x, y, cz))
    # The loose end, and its fringe.
    z0, z1 = cz + 0.02, 0.385
    p.put("rug border", box(long, 0.016, z1 - z0, 0.005), (0, DECK + 0.009, (z0 + z1) / 2))
    p.put("rug pattern", box(long - 0.10, 0.004, 0.025, 0), (0, DECK + 0.018, z1 - 0.035))
    for i in range(48):
        p.put(
            "rug pattern",
            box(0.020, 0.008, 0.050, 0.003),
            (-half + 0.03 + (long - 0.06) * i / 47, DECK + 0.007, z1 + 0.022),
        )
    for n, x in enumerate((-0.645, 0.645)):
        with p.part(f"twine-{n + 1}", (x, y, cz)):
            p.put("twine", pipe([(x, q[1], q[0]) for q in oval(r + 0.012, r + 0.012, 28)], 0.014, 6, closed=True), at)
            knot = (x, y + r + 0.022, cz)
            p.put("twine", ball(0.028, 8, 6), knot)
            for s in (-1, 1):
                loop = curve([(0, 0), (0.07, 0.05), (0.13, 0.02), (0.09, -0.035)], 4, closed=True)
                p.put(
                    "twine",
                    pipe(
                        [(s * a, 0.012 + 0.012 * math.sin(i * 0.4), -b) for i, (a, b) in enumerate(loop)],
                        0.009,
                        5,
                        closed=True,
                    ),
                    knot,
                )
                p.put("twine", pipe([(0, 0, 0), (s * 0.05, 0.0, 0.07), (s * 0.075, -0.022, 0.13)], 0.009, 5), knot)


# ---- things that are a corner, a T or a long thin line already ------------------------------------------------------


def corner_desk(p: Piece) -> None:
    """Two wings that meet in a mitre, for somebody who sits in the empty square; drawers at one end."""
    y, out, deep, r = DECK, 0.93, 0.20, 0.30
    tall = 0.66
    bend = oval(r, r, 9, (r - deep, deep - r), 180, 90)  # the inside corner is round, and keeps to its own squares
    corner, mitre = bend[4], (-out, out)
    back = [corner, *bend[5:], (out, deep), (out, out), mitre]
    left = [(-out, -out), (-deep, -out), *bend[:4], corner, mitre]
    ways: dict[str, Way] = {}
    with p.part("wing-back", (0.72, y + tall, -0.55)):
        p.put("oak", plate(back, 0.05, 0.010), (0, y + tall, 0))
        p.put("walnut", plate(inset(back, 0.03), 0.03), (0, y + tall - 0.03, 0))
        p.put("oak", box(1.45, 0.42, 0.03, 0.006), (-0.17, y + tall - 0.24, -0.86))  # its back
    with p.part("wing-left", (-0.55, y + tall, 0.86)):
        p.put("oak", plate(left, 0.05, 0.010), (0, y + tall, 0), grain=2)
        p.put("walnut", plate(inset(left, 0.03), 0.03), (0, y + tall - 0.03, 0), grain=2)
        p.put("oak", box(0.03, 0.42, 1.60, 0.006), (-0.86, y + tall - 0.24, 0.0), grain=2)
    # Drawers to the right, a panel to the front, and one leg in the corner that all of it leans on.
    x0, x1, z0, z1 = 0.52, 0.90, -0.90, -0.24
    for x in (x0 + 0.012, x1 - 0.012):
        p.put("oak", box(0.024, tall - 0.03, z1 - z0, 0.005), (x, y + (tall - 0.03) / 2, (z0 + z1) / 2), grain=2)
    p.put("oak", box(x1 - x0, 0.03, z1 - z0, 0.005), ((x0 + x1) / 2, y + 0.06, (z0 + z1) / 2))
    p.put("ink", box(x1 - x0 - 0.03, tall - 0.10, 0.01, 0), ((x0 + x1) / 2, y + tall / 2, z0 + 0.02))
    for i in range(3):
        at = ((x0 + x1) / 2, y + 0.175 + 0.185 * i, z1 - 0.01)
        with p.part(f"drawer-{i + 1}", at, loose=True):
            p.put("paint", box(x1 - x0 - 0.056, 0.17, 0.024, 0.006), at)
            for x in (-0.15, 0.15):
                p.put("oak", box(0.014, 0.11, 0.50, 0), (at[0] + x, at[1] - 0.01, at[2] - 0.26), grain=2)
            p.put("oak", box(0.30, 0.010, 0.50, 0), (at[0], at[1] - 0.065, at[2] - 0.26), grain=2)
            p.put("cream", box(0.22, 0.05, 0.32, 0.004), (at[0], at[1] - 0.03, at[2] - 0.28))
            p.put(
                "brass",
                pipe(
                    [
                        (at[0] + a, at[1] + 0.01, at[2] + b)
                        for a, b in ((-0.05, 0.01), (-0.05, 0.035), (0.05, 0.035), (0.05, 0.01))
                    ],
                    0.007,
                    6,
                ),
            )
        ways[f"drawer-{i + 1}"] = keyed(
            (0.22 + 0.06 * i, REST, "ease"),
            (0.42 + 0.06 * i, Pose((0, 0, 0.16 + 0.07 * (i * 2 % 3)), (0, 0, 0)), "out"),
            (0.60 + 0.06 * i, Pose((0, -0.02, 0.14 + 0.07 * (i * 2 % 3)), (6 - 2 * i, 0, 3 - 3 * i)), "ease"),
        )
    p.put("oak", box(0.62, tall - 0.03, 0.035, 0.008), (-0.565, y + (tall - 0.03) / 2, 0.87), grain=1)
    with p.part("leg", (-0.80, y, -0.80)):
        p.put(
            "walnut",
            lathe([(0.03, 0), (0.05, 0.03), (0.035, 0.09), (0.045, 0.5), (0.055, tall - 0.03)], 12),
            (-0.80, y, -0.80),
        )
    top = y + tall + 0.05
    # What was left on it.
    with p.part("blotter", (0.25, top, -0.42), loose=True):
        p.put("felt", box(0.42, 0.008, 0.30, 0.003), (0.22, top + 0.004, -0.42), (0, 4, 0))
        p.put("cream", box(0.20, 0.004, 0.25, 0), (0.24, top + 0.010, -0.42), (0, -8, 0))
        for i in range(5):
            p.put("ink", box(0.14, 0.002, 0.006, 0), (0.24, top + 0.013, -0.51 + 0.04 * i), (0, -8, 0))
    with p.part("globe", (-0.62, top, -0.62), loose=True):
        p.put(
            "walnut",
            lathe([(0.10, 0), (0.10, 0.012), (0.03, 0.03), (0.014, 0.06), (0.014, 0.10)], 14),
            (-0.62, top, -0.62),
        )
        p.put("sea", ball(0.145, 18, 12), (-0.62, top + 0.235, -0.62))
        for lat, turn, wide, high in (
            (38, 20, 34, 20),
            (8, 60, 20, 26),
            (52, 110, 44, 14),
            (15, 165, 26, 20),
            (30, 250, 40, 22),
            (-10, 300, 22, 22),
        ):
            p.put("land", _patch(0.1465, lat, turn, wide, high), (-0.62, top + 0.235, -0.62))
        ring = [
            (-0.62 + 0.163 * math.cos(a), top + 0.235 + 0.163 * math.sin(a), -0.62)
            for a in np.linspace(-1.75, 1.35, 14)
        ]
        p.put("brass", pipe(ring, 0.008, 6))
    with p.part("lamp", (-0.70, top, 0.55), loose=True):
        p.put(
            "brass",
            lathe([(0.095, 0), (0.095, 0.014), (0.03, 0.03), (0.012, 0.05), (0.012, 0.25)], 16),
            (-0.70, top, 0.55),
        )
        arm = [
            (-0.70, top + 0.24, 0.55),
            (-0.66, top + 0.31, 0.51),
            (-0.58, top + 0.32, 0.46),
            (-0.52, top + 0.29, 0.42),
        ]
        p.put("brass", pipe(arm, 0.011, 7))
        p.put(
            "shade",
            lathe([(0.105, 0), (0.09, 0.05), (0.04, 0.10), (0.018, 0.115), (0, 0.117)], 18),
            (-0.52, top + 0.19, 0.42),
            (14, 0, -14),
        )
    for i, (name, turn, wide) in enumerate((("shade", 6, 0.26), ("felt", -9, 0.24), ("sea", 14, 0.21))):
        at = (0.70, top + 0.022 + 0.045 * i, -0.62)
        with p.part(f"book-{i + 1}", at, loose=True):
            p.put(name, box(wide, 0.044, wide * 0.74, 0.004), at, (0, turn, 0))
            p.put(
                "cream", box(wide - 0.012, 0.032, wide * 0.74 + 0.003, 0), (at[0] + 0.004, at[1], at[2]), (0, turn, 0)
            )
    with p.part("pot", (-0.62, top, 0.10), loose=True):
        p.put(
            "shade", lathe([(0.045, 0), (0.05, 0.10), (0.042, 0.10), (0.036, 0.02), (0, 0.02)], 14), (-0.62, top, 0.10)
        )
        for i in range(5):
            a = math.tau * i / 5
            tip = (-0.62 + 0.055 * math.cos(a), top + 0.19, 0.10 + 0.055 * math.sin(a))
            name = ("base rim", "warning", "land", "brass", "warning")[i]
            p.put(name, pipe([(-0.62 - 0.02 * math.cos(a), top + 0.03, 0.10 - 0.02 * math.sin(a)), tip], 0.0075, 6))
    # The corner leg goes, both wings fall in on it, and what was on them slides after.
    ways |= {
        "leg": swung(0.05, 0.22, (70, 0, 40), (0.05, 0.05, 0.05)),
        "wing-back": swung(0.10, 0.28, (0, 0, 17)),
        "wing-left": swung(0.12, 0.28, (-15.5, 0, 0)),
        "globe": flung(0.30, 0.45, (0.02, -0.32, 0.03), (40, 60, -386)),
        "lamp": flung(0.32, 0.18, (0.12, -0.06, -0.10), (-62, 20, -20)),
        "blotter": flung(0.32, 0.12, (-0.20, -0.19, 0.0), (0, 12, 17)),
        "book-1": flung(0.32, 0.10, (-0.10, -0.02, 0.03), (0, 12, 17)),
        "book-2": flung(0.32, 0.35, (-0.32, -0.10, 0.05), (0, 40, 22)),
        "book-3": flung(0.32, 0.55, (0.02, -0.02, 0.34), (24, -30, 0)),
        "pot": flung(0.32, 0.35, (0.02, -0.14, -0.05), (-96, 30, 0)),
    }
    p.soft, p.flat = 0.05, 0.55
    p.squash = {
        "globe": flung(0.2, 0.3, (0.12, -0.02, 0.10), (60, 0, -60)),
        "lamp": swung(0.2, 0.2, (-70, 0, 0), (0, 0.05, 0)),
    }
    p.broken = (1.7, ways)


def _patch(r: float, lat: float, lon: float, wide: float, high: float) -> MeshBuilder:
    """A rounded piece of a ball's skin: a country, near enough. Angles in degrees."""

    def on(k: int, share: float) -> Vec3:
        a = math.tau * k / 10
        up = math.radians(lat + high * share * math.sin(a) * (1 + 0.25 * math.sin(3 * a + lon)))
        round_ = math.radians(lon + wide * share * math.cos(a) / math.cos(math.radians(lat)))
        return (r * math.cos(up) * math.cos(round_), r * math.sin(up), -r * math.cos(up) * math.sin(round_))

    out = MeshBuilder()
    for k in range(10):
        out.add_triangle(on(k, 0), on(k, 0.5), on(k + 1, 0.5))
        out.add_quad(on(k, 0.5), on(k, 1), on(k + 1, 1), on(k + 1, 0.5))
    return smooth(out, 80)


def _pane(p: Piece, name: str, shape: Sequence[Vec2], y: float) -> list[str]:
    """A sheet of glass lying flat, in the pieces it will break into. Thin as a drawing: walls would show in clear glass."""
    names = []
    for i, bit in enumerate(shatter(shape, _middle(shape), 7, 0.45)):
        a, b = _middle(bit)
        names.append(f"{name}-{i + 1}")
        with p.part(names[-1], (a, y, -b)):
            sheet = MeshBuilder()
            sheet.add_polygon([(u, y, -v) for u, v in bit], normal=(0.0, 1.0, 0.0))
            p.put("glass", sheet)
    return names


def corner_counter(p: Piece) -> None:
    """A baker's counter for the corner of a shop: cakes under glass down both arms, and the till where they meet."""
    y, tall, high = DECK, 0.56, 0.30  # the cupboards, and the glass on top of them
    far, near, end = -1.43, -0.57, 1.43
    shape = [(far, -end), (near, -end), (near, -near), (end, -near), (end, -far), (far, -far)]
    p.put("ink", plate(inset(shape, 0.05), 0.07), (0, y, 0))
    p.put("paint", plate(inset(shape, 0.012), tall - 0.10, 0.006), (0, y + 0.06, 0))
    p.put("oak", plate(shape, 0.04, 0.010), (0, y + tall - 0.04, 0))
    for i in range(3):  # panels on the side the shopkeeper sees, with a knob to each
        at = -0.24 + 0.60 * i
        p.put("cream", box(0.50, 0.32, 0.012, 0.005), (at, y + 0.28, near - 0.010))
        p.put("cream", box(0.012, 0.32, 0.50, 0.005), (near - 0.010, y + 0.28, at))
        p.put("brass", ball(0.017, 8, 5), (at + 0.19, y + 0.30, near + 0.004))
        p.put("brass", ball(0.017, 8, 5), (near + 0.004, y + 0.30, at + 0.19))
        p.put(
            "cream", box(0.30, 0.32, 0.012, 0.005), (-1.19 + 0.38 * (i % 2), y + 0.28, end - 0.010)
        ) if i < 2 else None
    ways: dict[str, Way] = {}
    rng, top = p.rng, y + tall
    width = 0.52  # of the glass
    for arm in range(2):
        # Laid out along x, and for the other arm along z.
        def on(along: float, across: float, arm: int = arm) -> Vec2:
            return (along, far + 0.03 + across) if arm == 0 else (far + 0.03 + across, along)

        def bar(name: str, a: Vec2, b: Vec2, up: float, thick: float = 0.018) -> None:
            (ax, az), (bx, bz) = on(*a), on(*b)
            size = (abs(bx - ax) + thick, thick, abs(bz - az) + thick)
            p.put(name, box(*size, 0.004), ((ax + bx) / 2, up, (az + bz) / 2))

        a0, a1 = -0.46, 1.38
        for across in (0.0, width):
            bar("brass", (a0, across), (a1, across), top + high)
            bar("brass", (a0, across), (a1, across), top + 0.008)
        for along in (a0, a1):
            bar("brass", (along, 0), (along, width), top + high)
            for across in (0.0, width):
                x, z = on(along, across)
                p.put("brass", box(0.018, high, 0.018, 0.004), (x, top + high / 2, z))
        x, z = on((a0 + a1) / 2, width / 2)
        long = (a1 - a0 - 0.02, width - 0.02)
        size = long if arm == 0 else long[::-1]
        p.put("cloth", box(size[0], 0.010, size[1], 0.003), (x, top + 0.006, z))
        for third in range(3):
            # Three panes side by side, so that no piece is a long one: what falls has to fit in the case.
            cx, cz = on(a0 + 0.01 + long[0] * (third + 0.5) / 3, width / 2)
            half = (size[0] / 6, size[1] / 2) if arm == 0 else (size[0] / 2, size[1] / 6)
            corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
            edge = [
                (cx + half[0] * (a + (c - a) * k / 5), -cz + half[1] * (b + (d - b) * k / 5))
                for (a, b), (c, d) in zip(corners, [*corners[1:], corners[0]], strict=True)
                for k in range(5)
            ]
            for i, name in enumerate(_pane(p, f"glass-{arm * 3 + third + 1}", edge, top + high)):
                at = p.pivots[name]
                ways[name] = flung(
                    0.08 + 0.03 * third + 0.01 * (i % 5),
                    0.05 + 0.3 * (i % 3),
                    ((cx - at[0]) * 0.2, -high + 0.03 + 0.02 * (i % 5), (cz - at[2]) * 0.2),
                    (rng.uniform(-7, 7) + 360 * (i % 2), rng.uniform(-40, 40), rng.uniform(-7, 7)),
                )
        for side in (0.0, width):  # the upright panes stay in their frame
            (ax, az), (bx, bz) = on(a0, side), on(a1, side)
            sheet = MeshBuilder()
            sheet.add_quad((ax, top + 0.02, az), (bx, top + 0.02, bz), (bx, top + high, bz), (ax, top + high, az))
            p.put("glass", sheet)
        for i in range(5):
            cx, cz = on(-0.22 + 0.37 * i, 0.26)
            name = f"cake-{arm * 5 + i + 1}"
            with p.part(name, (cx, top + 0.012, cz), loose=True):
                _cake(p, (cx, top + 0.012, cz), (i + 2 * arm) % 5, 0 if arm == 0 else 90)
            ways[name] = flung(
                0.16 + 0.03 * i,
                0.12 + 0.12 * (i * 2 % 5),
                (0.03, 0.0, 0.03 - 0.02 * i),
                (rng.uniform(-24, 24), 30, rng.uniform(-24, 24)),
            )
    # The till.
    x, z = -1.0, -1.0
    p.put("till", box(0.52, 0.12, 0.46, 0.014), (x, top + 0.06, z))
    wedge = MeshBuilder()
    wedge.add_extruded_zy([(-0.20, 0.0), (0.20, 0.0), (0.20, 0.06), (-0.05, 0.22), (-0.20, 0.22)], -0.21, 0.21)
    p.put("till", smooth(wedge, 20), (x, top + 0.12, z))
    for i in range(12):
        a, b = i % 4, i // 4
        p.put(
            "cream",
            lathe([(0.026, 0), (0.026, 0.016), (0, 0.018)], 10),
            (x - 0.12 + 0.08 * a, top + 0.195 + 0.047 * b, z + 0.165 - 0.075 * b),
            (32, 0, 0),
        )
    with p.part("till-sign", (x, top + 0.34, z - 0.13), loose=True):
        p.put("brass", box(0.30, 0.11, 0.05, 0.01), (x, top + 0.385, z - 0.13), (-30, 0, 0))
        p.put("cream", box(0.24, 0.07, 0.01, 0), (x, top + 0.398, z - 0.107), (-30, 0, 0))
        for i in range(3):
            p.put("ink", box(0.03, 0.045, 0.004, 0), (x - 0.07 + 0.07 * i, top + 0.401, z - 0.1015), (-30, 0, 0))
    with p.part("till-drawer", (x, top + 0.055, z + 0.23), loose=True):
        p.put("till", box(0.46, 0.085, 0.02, 0.005), (x, top + 0.055, z + 0.232))
        p.put("ink", box(0.42, 0.06, 0.30, 0), (x, top + 0.05, z + 0.07))
        p.put("brass", ball(0.016, 8, 5), (x, top + 0.055, z + 0.247))
        for i in range(8):
            p.put(
                "gold",
                lathe([(0.028, 0), (0.028, 0.008), (0, 0.009)], 10),
                (x - 0.15 + 0.1 * (i % 4), top + 0.081, z + 0.02 + 0.09 * (i // 4)),
            )
    for i in range(4):
        with p.part(f"coin-{i + 1}", (x - 0.12 + 0.08 * i, top + 0.09, z + 0.12)):
            p.put(
                "gold", lathe([(0.03, 0), (0.03, 0.009), (0, 0.010)], 10), (x - 0.12 + 0.08 * i, top + 0.09, z + 0.12)
            )
        ways[f"coin-{i + 1}"] = flung(0.3 + 0.04 * i, 0.5 + 0.12 * i, (0.10 * (i - 1.5), -0.08, 0.28), (720, 0, 0))
    ways["till-drawer"] = keyed(
        (0.22, REST, "ease"), (0.34, Pose((0, 0, 0.24)), "out"), (0.5, Pose((0, 0, 0.19)), "ease")
    )
    ways["till-sign"] = keyed(
        (0.2, REST, "ease"),
        (0.4, Pose(turn=(0, 0, 40)), "out"),
        (0.6, Pose(turn=(0, 0, 18)), "ease"),
        (0.8, Pose(turn=(0, 0, 27)), "ease"),
    )
    p.soft, p.flat = 0.05, 0.6
    p.squash = {k: v for k, v in ways.items() if k.startswith("glass-")}
    p.broken = (1.6, ways)


def _cake(p: Piece, at: Vec3, kind: int, turn: float) -> None:
    x, y, z = at
    if kind == 0:  # a sponge, iced, with cherries
        p.put("crust", lathe([(0.12, 0), (0.12, 0.075), (0, 0.075)], 18), at)
        p.put("icing", lathe([(0.123, 0.055), (0.127, 0.075), (0.115, 0.095), (0, 0.098)], 18), at)
        for k in range(6):
            a = math.tau * k / 6
            p.put("warning", ball(0.019, 8, 5), (x + 0.085 * math.cos(a), y + 0.11, z + 0.085 * math.sin(a)))
    elif kind == 1:  # a tart
        p.put("crust", lathe([(0.10, 0), (0.135, 0.05), (0.118, 0.05), (0.11, 0.035)], 18), at)
        p.put("warning", lathe([(0.114, 0.036), (0, 0.045)], 18), at)
        for k in (-1, 0, 1):
            p.put("crumb", box(0.20 - 0.05 * abs(k), 0.012, 0.018, 0.003), (x, y + 0.046, z + 0.06 * k), (0, 35, 0))
            p.put("crumb", box(0.20 - 0.05 * abs(k), 0.012, 0.018, 0.003), (x + 0.06 * k, y + 0.050, z), (0, 125, 0))
    elif kind == 2:
        _loaf(p, at, 0.30, 0.15, 0.085, turn + 90, 3)
    elif kind == 3:  # four buns, iced pink
        for k in range(4):
            bx, bz = x + (0.062 if k % 2 else -0.062), z + (0.062 if k > 1 else -0.062)
            p.put("crust", lathe([(0.045, 0), (0.058, 0.02), (0.050, 0.045)], 12), (bx, y, bz))
            p.put("icing", lathe([(0.053, 0.038), (0.040, 0.062), (0, 0.068)], 12), (bx, y, bz))
            p.put("warning", ball(0.013, 6, 4), (bx, y + 0.072, bz))
    else:  # chocolate, with cream
        p.put("chocolate", lathe([(0.115, 0), (0.12, 0.085), (0.105, 0.10), (0, 0.103)], 18), at)
        for k in range(8):
            a = math.tau * k / 8
            p.put(
                "cream",
                lathe([(0.02, 0), (0.016, 0.015), (0, 0.03)], 8),
                (x + 0.088 * math.cos(a), y + 0.10, z + 0.088 * math.sin(a)),
            )


def stage_plane(p: Piece) -> None:
    """The theatre's flying machine, of wood and canvas: a T, its wings a square deep and its tail behind them."""
    y, axis = DECK, DECK + 0.43
    ways: dict[str, Way] = {}

    def wing(half: float, lead: float, trail: float) -> list[Vec2]:
        """One side of a wing, from the middle out to a round tip."""
        tip = curve(
            [
                (half - 0.20, -trail),
                (half - 0.03, -trail + 0.06),
                (half, -(lead + trail) / 2),
                (half - 0.05, -lead - 0.06),
                (half - 0.20, -lead),
            ],
            4,
        )
        return [(0.0, -trail), *tip, (0.0, -lead)]

    with p.part("body", (0, y, -0.40)):
        hull = [
            (0.0, -0.91),
            (0.10, -0.90),
            (0.165, -0.82),
            (0.185, -0.66),
            (0.19, -0.30),
            (0.165, 0.15),
            (0.10, 0.62),
            (0.055, 0.90),
            (0.0, 0.905),
        ]
        p.put("paint", lathe([(r, t) for r, t in hull], 18), (0, axis, 0), (90, 0, 0))
        for t0, t1, r in ((-0.80, -0.74, 0.186), (0.34, 0.39, 0.150)):
            p.put(
                "cream", lathe([(r - 0.02, t0), (r, t0), (r - 0.002, t1), (r - 0.02, t1)], 18), (0, axis, 0), (90, 0, 0)
            )
        p.put(
            "upholstery",
            pipe(
                [(a, axis + 0.178 - 0.55 * a * a, b) for a, b in oval(0.115, 0.16, 18, (0, 0.06))],
                0.020,
                7,
                closed=True,
            ),
        )
        p.put("ink", plate(oval(0.11, 0.155, 18, (0, -0.06)), 0.012), (0, axis + 0.168, 0))
        for s in (-1, 1):
            low = [(s * a, b) for a, b in wing(1.42, -0.76, -0.30)]
            p.put("canvas", plate(low, 0.028, 0.010), (0, axis - 0.13, 0))
            for x in (0.35, 0.70, 1.05):
                p.put("oak", box(0.014, 0.006, 0.44, 0), (s * x, axis - 0.100, -0.53), grain=2)
            p.put("paint", plate([(s * a, b) for a, b in wing(0.435, 0.66, 0.885)], 0.022, 0.006), (0, axis + 0.02, 0))
            p.put("steel", pipe([(s * 0.10, axis - 0.13, -0.52), (s * 0.29, y + 0.13, -0.52)], 0.014, 6))
        fin = MeshBuilder()
        fin.add_extruded_zy([(0.58, 0.06), (0.905, 0.02), (0.905, 0.30), (0.84, 0.34), (0.76, 0.30)], -0.012, 0.012)
        p.put("paint", smooth(fin), (0, axis, 0))
        p.put("cream", box(0.027, 0.05, 0.13, 0.003), (0, axis + 0.22, 0.83))
        p.put("oak", pipe([(0, axis - 0.05, 0.80), (0, y + 0.015, 0.88)], 0.014, 6))
        p.put("steel", pipe([(-0.30, y + 0.13, -0.52), (0.30, y + 0.13, -0.52)], 0.013, 6))
        for x in (-0.07, 0.07):  # what the top wing stands on
            p.put("oak", pipe([(x, axis + 0.15, -0.36), (x * 1.6, axis + 0.40, -0.44)], 0.012, 6))
            p.put("oak", pipe([(x, axis + 0.15, -0.68), (x * 1.6, axis + 0.40, -0.62)], 0.012, 6))
    for n, s in enumerate((-1, 1)):
        with p.part("wing-left" if s < 0 else "wing-right", (s * 0.02, axis + 0.40, -0.53), loose=True) as name:
            p.put("canvas", plate([(s * a, b) for a, b in wing(1.42, -0.78, -0.28)], 0.030, 0.011), (0, axis + 0.40, 0))
            p.put(
                "paint",
                plate([(s * a, b) for a, b in ((1.02, 0.29), (1.12, 0.29), (1.12, 0.77), (1.02, 0.77))], 0.004),
                (0, axis + 0.4285, 0),
            )
            star = [
                (
                    s * 0.68 + (0.17 if k % 2 == 0 else 0.07) * math.sin(math.tau * k / 10),
                    0.53 + (0.17 if k % 2 == 0 else 0.07) * math.cos(math.tau * k / 10),
                )
                for k in range(10)
            ]
            p.put("gold", plate(star, 0.006, 0.002, crease=20), (0, axis + 0.4285, 0))
            for x in (0.30, 0.95):
                p.put("oak", box(0.014, 0.004, 0.46, 0), (s * x, axis + 0.431, -0.53), grain=2)
        ways[name] = swung(0.20 + 0.10 * n, 0.24, (4, 0, 9.5 if s < 0 else -15), (0, -0.05 * n, 0), rattle=0.25)
        for k, z in enumerate((-0.68, -0.38)):
            x = s * 1.0
            with p.part(f"strut-{2 * n + k + 1}", (x, axis - 0.10, z), loose=True) as strut:
                p.put("oak", box(0.022, 0.50, 0.034, 0.008), (x, axis + 0.15, z), grain=1)
                p.put("brass", ball(0.018, 8, 5), (x, axis - 0.09, z))
            ways[strut] = flung(0.16 + 0.05 * n, 0.2 + 0.1 * k, (-s * 0.10, 0.03, 0.05), (0, 20 * k, s * 82))
        with p.part("wheel-left" if s < 0 else "wheel-right", (s * 0.30, y + 0.13, -0.52)) as wheel:
            tyre = [(0.02, -0.022), (0.105, -0.022), (0.128, -0.012), (0.128, 0.012), (0.105, 0.022), (0.02, 0.022)]
            p.put("rubber", lathe(tyre, 18), (s * 0.30, y + 0.13, -0.52), (0, 0, 90))
            p.put(
                "cream",
                lathe([(0.08, -0.026), (0.08, 0.026), (0, 0.030)], 14),
                (s * 0.30, y + 0.13, -0.52),
                (0, 0, -90 * s),
            )
        if s > 0:
            ways[wheel] = flung(0.05, 0.16, (0.34, -0.10, 0.10), (0, 30, 82))
    ways["body"] = swung(0.10, 0.18, (0, 0, -6), (0, -0.02, 0), rattle=0.25)
    with p.part("propeller", (0, axis, -0.92), loose=True):
        for s in (-1, 1):
            blade = [
                (s * 0.03, -0.018),
                (s * 0.16, -0.045),
                (s * 0.30, -0.035),
                (s * 0.33, 0.0),
                (s * 0.29, 0.028),
                (s * 0.03, 0.018),
            ]
            made = MeshBuilder()
            made.merge(plate(blade, 0.018, 0.005), rotate_x=-math.pi / 2)
            p.put("walnut", made, (0, axis, -0.905))
        p.put("brass", ball(0.045, 12, 8, (1, 1, 0.55)), (0, axis, -0.925))
    ways["propeller"] = flung(0.04, 1.0, p.land("propeller", 0.27, y + 0.10, 0.45), (-90, 0, 1055))
    p.soft, p.flat = 0.08, 0.5
    p.squash = {"wing-left": swung(0.2, 0.2, (0, 0, 7)), "wing-right": swung(0.2, 0.2, (0, 0, -9))}
    p.broken = (1.8, ways)


def canoe(p: Piece) -> None:
    """Four squares long and one across, as a real one is four metres; right way up on padded chocks."""
    y, half, beam, deep = DECK, 1.93, 0.40, 0.33
    rows, ribs = 14, 9
    ways: dict[str, Way] = {}

    def at(s: int, i: float, k: int, thin: float = 0.0) -> Vec3:
        """A place on the skin: `i` of the way to an end, and `k` of the way round from one side to the other."""
        t = i / rows
        side = 2 * k / (ribs - 1) - 1  # -1 to 1 across the bottom
        wide = beam * (1 - t**2.4) ** 0.8 + 0.004
        rise, brim = 0.20 * t**5, deep + 0.17 * t**3.2
        up = abs(side) ** 2.8
        across = math.copysign(min(1.0, abs(side) * 1.25) ** 0.75, side) if side else 0.0
        jag = 0.05 * (1 if k % 2 else -1) * (1 - t) ** 8  # how it will break: both halves have the same edge
        x = s * half * t * (1 - 0.02 * (1 - up)) + jag
        inner = max(0.0, wide - thin)
        return (x, y + 0.09 + rise + (brim - rise) * up + thin * (1 - up), across * inner)

    for s in (-1, 1):
        with p.part("stern" if s < 0 else "bow", (s * 1.12, y + 0.10, 0)) as name:
            outer, inside = MeshBuilder(), MeshBuilder()
            for i in range(rows):
                for k in range(ribs - 1):
                    a, b, c, d = at(s, i, k), at(s, i + 1, k), at(s, i + 1, k + 1), at(s, i, k + 1)
                    outer.add_quad(*((d, c, b, a) if s < 0 else (a, b, c, d)))
                    a, b, c, d = (at(s, i + n, k + m, 0.018) for n, m in ((0, 0), (1, 0), (1, 1), (0, 1)))
                    inside.add_quad(*((a, b, c, d) if s < 0 else (d, c, b, a)))
            p.put("paint", smooth(outer, 60))
            p.put("pine", smooth(inside, 60))
            for k in (0, ribs - 1):  # the rail, and a cream line under it
                line = [at(s, i, k) for i in range(rows + 1)]
                p.put("oak", pipe([(a, b + 0.004, c) for a, b, c in line], 0.017, 7))
                p.put("cream", pipe([(a, b - 0.045, c * 0.992) for a, b, c in line[:-1]], 0.007, 5))
            for i in range(1, rows - 2):  # ribs
                hoop = [at(s, i + 0.0, k, 0.020) for k in range(ribs)]
                p.put("oak", pipe([(a + s * 0.02, b, c) for a, b, c in hoop], 0.008, 4))
            end = [at(s, rows, k) for k in (0, ribs // 2)]
            p.put(
                "brass",
                pipe(
                    [
                        (s * (half - 0.004), end[0][1] + 0.02, 0),
                        (s * (half - 0.010), (end[0][1] + end[1][1]) / 2, 0),
                        (s * (half - 0.10), end[1][1] - 0.02, 0),
                    ],
                    0.012,
                    6,
                ),
            )
            deck = [at(s, rows, 0), at(s, rows - 2.2, 0), at(s, rows - 2.2, ribs - 1), at(s, rows, ribs - 1)]
            flat = MeshBuilder()
            for q in (deck, deck[::-1]):
                flat.add_quad(*((a, b + 0.006, c) for a, b, c in q))
            p.put("oak", flat)
            seat = at(s, rows * 0.52, 0)
            p.put("oak", box(0.24, 0.022, abs(seat[2]) * 2 - 0.03, 0.006), (seat[0], seat[1] - 0.06, 0), grain=2)
            for i in range(4):
                p.put("rope", box(0.20, 0.006, 0.028, 0.002), (seat[0], seat[1] - 0.046, -0.105 + 0.07 * i))
        ways[name] = swung(0.10, 0.22, (0, 5.0, 4.6 * s), (0.03 * s, 0, 0), rattle=0.25)
        cradle = MeshBuilder()
        cradle.add_extruded_zy(
            [(-0.40, 0), (0.40, 0), (0.40, 0.15), (0.24, 0.085), (0, 0.065), (-0.24, 0.085), (-0.40, 0.15)],
            s * 1.12 - 0.06,
            s * 1.12 + 0.06,
        )
        p.put("blanket", smooth(cradle), (0, y, 0))
    p.put("oak", box(2.6, 0.03, 0.10, 0.006), (0, y + 0.015, 0))
    for n, (z, turn) in enumerate(((0.09, 3), (-0.10, 184))):
        with p.part(f"paddle-{n + 1}", (0, y + 0.20, z), loose=True):
            made = MeshBuilder()
            made.merge(pipe([(-0.62, 0.012, 0), (0.40, 0.012, 0)], 0.015, 7))
            grip = pipe([(-0.62, 0.012, -0.05), (-0.62, 0.012, 0.05)], 0.018, 7)
            made.merge(grip)
            blade = curve([(0.36, 0.02), (0.46, 0.075), (0.66, 0.085), (0.78, 0.045), (0.80, 0)], 3)
            p.put("walnut", made, (0, y + 0.20, z), (0, turn, 0))
            face = plate([*[(a, -b) for a, b in blade], *[(a, b) for a, b in reversed(blade[:-1])]], 0.020, 0.006)
            p.put("grip", face, (0, y + 0.202, z), (0, turn, 0))
    ways["paddle-1"] = flung(0.14, 0.75, (0.30, 0.10, 0.10), (0, 24, 360))
    ways["paddle-2"] = flung(0.18, 1.05, (-0.45, 0.16, -0.02), (360, -20, 14))
    # Splinters from the crack, which lie in the bottom until then.
    for i in range(6):
        x, z = -0.10 + 0.04 * i, -0.15 + 0.06 * i
        with p.part(f"splinter-{i + 1}", (x, y + 0.118, z)):
            p.put("pine", box(0.13, 0.010, 0.022, 0.002), (x, y + 0.118, z), (0, 23 * i, 0))
        ways[f"splinter-{i + 1}"] = flung(
            0.12 + 0.02 * i, 0.35 + 0.14 * (i * 2 % 5), (0.16 * (i - 2.5), -0.05, z * 0.4), (400, 200, 60 * i)
        )
    p.soft, p.flat = 0.10, 0.45
    p.squash = {"bow": swung(0.2, 0.2, (0, 0, 3)), "stern": swung(0.2, 0.2, (0, 0, -3))}
    p.broken = (1.7, ways)


MAKERS: dict[str, Callable[[Piece], None]] = {
    "piano": piano,
    "chaise-sofa": chaise_sofa,
    "corner-desk": corner_desk,
    "corner-counter": corner_counter,
    "curly-seat": curly_seat,
    "stage-plane": stage_plane,
    "canoe": canoe,
    "bench": bench,
    "corner-seat": corner_seat,
    "corner-seat-b": corner_seat,
    "long-bench": long_bench,
    "sofa": sofa,
    "crate": crate,
    "tea-chest": tea_chest,
    "harp": harp,
    "bread-trolley": bread_trolley,
    "wardrobe": wardrobe,
    "rolled-rug": rolled_rug,
    "trunk-mask": trunk,
    "trunk-drum": trunk,
    "trunk-crown": trunk,
    "parcel-fragile": parcel,
}

# The bases a thing can travel on, apart from what stands on them: one for each footprint as it lies unturned.
BASES: dict[str, tuple[tuple[int, int], ...]] = {
    "one": ((0, 0),),
    "two": ROW2,
    "three": ROW3,
    "four": FOOTPRINTS["canoe"],
    "corner": CORNER,
    "corner-front": FOOTPRINTS["piano"],
    "long-corner": FOOTPRINTS["corner-counter"],
    "ell": FOOTPRINTS["chaise-sofa"],
    "tee": FOOTPRINTS["stage-plane"],
    "ess": FOOTPRINTS["curly-seat"],
}
STYLES = {"fitted": "fitted base", "pallet": "pallet"}  # how it is packed: the file's word, and the thing's name
OWN["pallet"] = {"base rim": _wood("#c9a06a", "#a47d4c")}


def _base_of(stem: str) -> tuple[str, str] | None:
    """(style, shape) for a base's file, None for a thing's."""
    style, _, shape = stem.partition("-")
    return (style, shape) if style in STYLES and shape in BASES else None


ENTRIES: list[dict[str, Any]] = [
    # The things, under one name that says nothing of freight; the crate is the plain one.
    {
        "name": "prop",
        "file": f"freight-{stem}",
        "category": "home",
        **({} if stem == "crate" else {"variant": stem}),
        "tags": "prop animated",
        "parts": parts_of(stem),
    }
    for stem in FOOTPRINTS
] + [
    {
        "name": name,
        "file": f"freight-{style}-{shape}",
        "category": "transport",
        **({} if shape == "one" else {"variant": shape}),
        "tags": "freight base animated",
        "parts": parts_of(style),
    }
    for style, name in STYLES.items()
    for shape in BASES
]


def outside(stem: str, glb: bytes) -> list[str]:
    """What is wrong with a finished piece: a base must be its footprint to the millimetre, and a thing must keep inside
    its own, clear of where a base's rim is."""
    base = _base_of(stem)
    squares = BASES[base[1]] if base else FOOTPRINTS[stem]
    wide, deep = (max(s[k] for s in squares) + 1 for k in (0, 1))
    model, wrong = gltf.Glb(glb), []
    low, high = model.bounds
    want = (-wide / 2, 0.0, -deep / 2, wide / 2, deep / 2)
    if not base and abs(low[1]) > 0.0005:
        wrong.append(f"stands at y = {low[1]:.4f}, not 0")
    if base and max(abs(a - b) for a, b in zip((*low, high[0], high[2]), want, strict=True)) > 0.0005:
        wrong.append(f"bounds {low} {high}, not {want}")
    points = np.concatenate([s.points for s in model.surfaces])
    inside = np.zeros(len(points), dtype=bool)
    for x, z in squares:
        x0, z0 = x - wide / 2, z - deep / 2
        inside |= (np.abs(points[:, 0] - x0 - 0.5) < 0.5005) & (np.abs(points[:, 2] - z0 - 0.5) < 0.5005)
    if not inside.all():
        wrong.append(f"{int((~inside).sum())} corners outside the footprint")
    above = points[points[:, 1] > (RIM if base else RIM - DECK) + 0.004]
    clear = np.zeros(len(above), dtype=bool)
    for dx, dz in ((-CLEAR, -CLEAR), (CLEAR, -CLEAR), (-CLEAR, CLEAR), (CLEAR, CLEAR)):
        here = np.zeros(len(above), dtype=bool)
        for x, z in squares:
            here |= (np.abs(above[:, 0] + dx * 0.99 + wide / 2 - x - 0.5) <= 0.5) & (
                np.abs(above[:, 2] + dz * 0.99 + deep / 2 - z - 0.5) <= 0.5
            )
        clear |= ~here
    if clear.any():
        far = above[clear]
        wrong.append(f"{int(clear.sum())} corners over the rim, near {np.round(far[:3], 3).tolist()}")
    return wrong


def build(file_stem: str, path: Path) -> int:
    stem = file_stem.removeprefix("freight-")
    if base := _base_of(stem):
        style, shape = base
        p = Piece(style, squares=BASES[shape])
        p.base()
        # Only `dropped` moves a base: a knock, a weight or a break leaves it as it is. The other moves are there so a game
        # may play any on the thing and its base alike.
        p.broken = (1.0, {"whole": lambda _: REST})
    else:
        p = Piece(stem, bare=True)
        MAKERS[stem](p)
        # A base hid what hung a little below the deck, or stood a little above it; alone, the thing rests on y = 0.
        if abs(low := gltf.Glb(p.scene.to_glb()).bounds[0][1]) > 0.0005:
            p = Piece(stem, bare=True, lift=-low)
            MAKERS[stem](p)
    triangles = p.write(path)
    if wrong := outside(stem, path.read_bytes()):
        raise ValueError(f"{file_stem}: {'; '.join(wrong)}")  # the file is left there to be looked at
    return triangles


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Freight Shift's cargo.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", nargs="*", default=[])
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    wrong = 0
    for entry in ENTRIES:
        if args.only and entry["file"].removeprefix("freight-") not in args.only:
            continue
        path = args.out / f"{entry['file']}.glb"
        try:
            print(f"MADE {path.name} ({build(entry['file'], path)} tris, {path.stat().st_size // 1024} KB)")
        except ValueError as error:
            print(f"WRONG {error}")
            wrong += 1
    if wrong:
        raise SystemExit(1)  # or a script would take a model that failed its checks for a good one


if __name__ == "__main__":
    main()
