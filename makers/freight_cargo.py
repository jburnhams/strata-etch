"""Freight Shift's cargo: furniture, crates and theatre trunks, each on a fitted base that is exactly its footprint.

One grid square is 1 m. `FOOTPRINTS` lists the squares a piece fills as `(x, z)`, x to the right and z towards the viewer;
the origin is the middle of the footprint's bounding box, on the floor. The camera is nearly overhead, so what a thing is
has to show from above: the wardrobe travels on its back, the harp leans on a padded easel, the trunks' plates are on
their lids. Nothing but the base's rim comes within `CLEAR` of the footprint's edge, so the rim always shows all round.

Built with strata-python's `SceneBuilder`, so no Blender is needed:  uv run python makers/freight_cargo.py --out DIR
"""

from __future__ import annotations

import argparse
import io
import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from strata_python.model3d import gltf
from strata_python.model3d.builder import MaterialSpec, MeshBuilder, SceneBuilder
from strata_python.model3d.params import SeededRNG
from strata_python.model3d.slim import slim
from strata_python.model3d.textures import apply_pbr_textures, generate_pbr

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]

ROW2, ROW3 = ((0, 0), (1, 0)), ((0, 0), (1, 0), (2, 0))
CORNER = ((0, 0), (1, 0), (0, 1))
FOOTPRINTS: dict[str, tuple[tuple[int, int], ...]] = {
    "piano": ((0, 0), (1, 0), (0, 1), (1, 1)),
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
    "crate": {"rope": Skin("#cdb07c", 0.95)},
    "tea-chest": {"stencil": Skin("#2f5d43", 0.8)},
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
    },
    "rolled-rug": {
        "rug": _cloth("#b4343c", 0.8),
        "rug border": _cloth("#2f3d6b", 0.8),
        "rug pattern": _cloth("#f0d6a0", 0.8),
        "twine": Skin("#d8bd84", 0.95),
    },
    "trunk-mask": {"panel": Skin("#9c2f4a", 0.48, made="leather", tile=2.0, relief=0.5)},
    "trunk-drum": {"panel": Skin("#23707c", 0.48, made="leather", tile=2.0, relief=0.5)},
    "trunk-crown": {"panel": Skin("#5d4596", 0.48, made="leather", tile=2.0, relief=0.5)},
    "parcel-fragile": {
        "cardboard": Skin("#c99c63", 0.9, made="cardboard", dark="#b58a55", picture=True, scale=4.0, relief=0.6),
        "tape": Skin("#e6c98d", 0.35),
        "warning": Skin("#d8342f", 0.5),
        "label": Skin("#fffaf0", 0.7),
    },
}
# What a game may recolour, the main one first.
COLOURS: dict[str, tuple[str, ...]] = {
    "piano": ("lacquer",),
    "bench": ("upholstery", "piping"),
    "corner-seat": ("upholstery", "piping", "pillow"),
    "corner-seat-b": ("upholstery", "piping", "pillow"),
    "long-bench": ("paint", "oak"),
    "sofa": ("upholstery", "piping", "pillow"),
    "crate": ("pine",),
    "tea-chest": ("ply", "stencil"),
    "harp": ("gold", "cushion"),
    "bread-trolley": ("grip", "cloth"),
    "wardrobe": ("paint",),
    "rolled-rug": ("rug", "rug border", "rug pattern"),
    "trunk-mask": ("panel",),
    "trunk-drum": ("panel",),
    "trunk-crown": ("panel",),
    "parcel-fragile": ("cardboard",),
}


def _skin(stem: str, name: str) -> Skin:
    return OWN[stem].get(name) or SKINS[name]


def parts_of(stem: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i, name in enumerate((*COLOURS[stem], "base rim")):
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


class Piece:
    """One model: a root with two nodes, `base` (the footprint) and `cargo` (what stands on it)."""

    def __init__(self, stem: str) -> None:
        self.stem, self.squares = stem, FOOTPRINTS[stem]
        self.scene, self.rng = SceneBuilder(), SeededRNG(sum(map(ord, stem)))
        self.scene.add_node(stem)
        for node in ("base", "cargo"):
            self.scene.add_node(node, parent=stem)

    def put(
        self,
        name: str,
        mesh: MeshBuilder,
        at: Vec3 = (0, 0, 0),
        turn: Vec3 = (0, 0, 0),
        *,
        grain: int = 0,
        node: str = "cargo",
        slide: bool = True,
        then: Callable[[Vec3], Vec3] | None = None,
    ) -> None:
        """Adds a shape in the material `name`: turned (degrees about x, y, z), then set `at`. Wood grain runs along the
        shape's own axis `grain`, and each piece of wood is cut from another place."""
        if not self.scene.has_material(name):
            skin = _skin(self.stem, name)
            self.scene.define_material(MaterialSpec(name, skin.colour, skin.metal, skin.rough))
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
        into = self.scene.mesh(node, name)
        into.merge(mesh, offset=at, rotate_x=rx, rotate_y=ry, rotate_z=rz)

    def stretch(self, x: float, y: float, z: float) -> None:
        """Makes all that has been put on the base so far wider, taller or deeper."""
        for name in self.scene.material_names:
            self.scene.mesh("cargo", name).transform_matrix(np.diag([x, y, z, 1.0]))

    def base(self) -> None:
        """The fitted base: boards in a painted metal rim whose outer face is exactly the footprint, and a strip of the rim
        along each line between two squares, so they can be counted."""
        wide, deep = (max(s[k] for s in self.squares) + 1 for k in (0, 1))
        outline = [(-wide / 2, -deep / 2), (wide / 2, -deep / 2), (wide / 2, deep / 2), (-wide / 2, deep / 2)]
        if len(self.squares) < wide * deep:  # the only shape with a cut-out: a corner, its gap to the right and front
            outline = [(0.0, -1.0), (0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (-1.0, 1.0), (-1.0, -1.0)]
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


def piano(p: Piece) -> None:
    """A grand, its lid shut and the front flap folded back: the gold frame, music and keys all show from above."""
    left, right, front, keys = -0.74, 0.74, 0.60, 0.86
    tail = [(-0.42 + 0.32 * math.cos(a), 0.55 + 0.32 * math.sin(a)) for a in np.linspace(math.pi, 0, 13)]
    bend = [
        (1 - t) ** 3 * np.array(tail[-1]) + 3 * (1 - t) ** 2 * t * np.array((-0.10, 0.18))
        for t in np.linspace(0, 1, 15)
    ]
    bend = [
        q + 3 * (1 - t) * t**2 * np.array((right, 0.28)) + t**3 * np.array((right, -0.18))
        for q, t in zip(bend, np.linspace(0, 1, 15), strict=True)
    ]
    around = [
        (float(x), float(z)) for x, z in [*tail, *bend[1:]]
    ]  # left side, tail and bent side, away from the player
    y = DECK
    p.put("lacquer", plate([(left, -front), *around, (right, -front)], 0.29, 0.01), (0, y + 0.56, 0))
    wide = [(left - 0.012, -0.27), *[(x * 1.008, z * 1.012) for x, z in around], (right + 0.012, -0.27)]
    p.put("lacquer", plate(wide, 0.026, 0.008), (0, y + 0.92, 0))  # the lid
    p.put("lacquer", box(1.504, 0.022, 0.30, 0.008), (0, y + 0.960, 0.105))  # its flap, folded over
    for x in (-0.6, 0, 0.6):
        p.put("brass", box(0.10, 0.010, 0.034, 0.003), (x, y + 0.949, 0.266))
    for x in (left + 0.02, right - 0.02):  # the case's sides beside the frame, and the arms beside the keys
        p.put("lacquer", box(0.04, 0.09, 0.36, 0.008), (x, y + 0.885, 0.43))
        p.put(
            "lacquer", box(0.085, 0.27, keys - front + 0.02, 0.016), (x * 0.978, y + 0.70, (keys + front) / 2 - 0.004)
        )
    p.put("gold", box(1.40, 0.02, 0.33, 0.006), (0, y + 0.855, 0.435))
    for row in range(3):
        for i in range(24):
            x = -0.65 + 1.3 * (i + row / 3) / 23.7
            p.put("steel", lathe([(0.0075, 0), (0.0055, 0.026), (0, 0.027)], 5), (x, y + 0.864, 0.50 - row * 0.034))
    for i in range(34):
        p.put("ink", box(0.004, 0.004, 0.115, 0), (-0.65 + 1.3 * i / 33, y + 0.869, 0.345))
    # The music, on its desk.
    p.put("lacquer", box(0.74, 0.016, 0.24, 0.006), (0, y + 0.945, 0.39), (32, 0, 0))
    p.put("lacquer", box(0.74, 0.022, 0.03, 0.005), (0, y + 0.895, 0.50), (32, 0, 0))
    for side in (-1, 1):
        p.put("cream", box(0.165, 0.004, 0.215, 0), (side * 0.085, y + 0.958, 0.395), (32, 0, side * 2))
        for line in range(5):
            p.put(
                "ink",
                box(0.125, 0.002, 0.007, 0),
                (side * 0.085, y + 0.9825 - line * 0.0203, 0.327 + line * 0.0325),
                (32, 0, side * 2),
            )
    # The keys.
    p.put("lacquer", box(1.50, 0.11, keys - front, 0.012), (0, y + 0.615, (keys + front) / 2))
    p.put("lacquer", box(1.36, 0.13, 0.026, 0.008), (0, y + 0.80, front + 0.012), (-14, 0, 0))
    p.put("felt", box(1.32, 0.012, 0.022, 0), (0, y + 0.699, front + 0.036))
    p.put("gold", box(0.26, 0.018, 0.003, 0), (0, y + 0.815, front + 0.029), (-14, 0, 0))
    white = 1.32 / 38  # wider than a real one's, to be seen as keys from high up
    for i in range(38):
        p.put("ivory", box(white - 0.004, 0.034, 0.185, 0.004), (-0.66 + white * (i + 0.5), y + 0.687, front + 0.138))
        if i % 7 not in (2, 6) and i < 37:
            p.put("ebony", box(white * 0.56, 0.026, 0.115, 0.004), (-0.66 + white * (i + 1), y + 0.714, front + 0.102))
    for x, z in ((-0.58, 0.55), (0.58, 0.55), (-0.42, -0.62)):
        shape = [(0.035, 0.05), (0.04, 0.10), (0.052, 0.34), (0.075, 0.42), (0.058, 0.45), (0.09, 0.50), (0.09, 0.565)]
        p.put("lacquer", lathe(shape, 12), (x, y, z))
        p.put("brass", lathe([(0.03, 0), (0.042, 0.012), (0.042, 0.04), (0.03, 0.055)], 10), (x, y, z))
    for x in (-0.09, 0.09):
        p.put("lacquer", pipe([(x, 0.58, 0.42), (x * 0.7, 0.1, 0.48)], 0.014, 6), (0, y, 0))
    p.put("lacquer", box(0.22, 0.06, 0.12, 0.012), (0, y + 0.09, 0.48))
    for x in (-0.055, 0, 0.055):
        p.put("brass", box(0.026, 0.010, 0.10, 0.004), (x, y + 0.075, 0.575))
    p.stretch(1.17, 1.0, 1.03)


def bench(p: Piece) -> None:
    """The pianist's: a long buttoned seat for two."""
    y = DECK
    buttons = [(-0.66 + 0.33 * i, z) for i in range(5) for z in (-0.17, 0.17)] + [
        (-0.495 + 0.33 * i, 0.0) for i in range(4)
    ]
    p.put("upholstery", cushion(1.76, 0.15, 0.74, 0.05, 0.03, buttons=buttons), (0, y + 0.50, 0))
    for x, z in buttons:
        p.put(
            "brass",
            ball(0.017, 8, 4, (1, 0.6, 1)),
            (x, y + 0.578 - 0.0236 + 0.03 * (1 - (x / 0.88) ** 2) * (1 - (z / 0.37) ** 2), z),
        )
    corners = [(q[0], y + 0.437, q[1]) for q in _round(1.755, 0.735, 0.05)]
    p.put("piping", pipe(corners, 0.012, 6, closed=True))
    p.put("walnut", box(1.70, 0.10, 0.68, 0.014), (0, y + 0.375, 0))
    for x in (-0.78, 0.78):
        for z in (-0.27, 0.27):
            _leg(p, "walnut", x, z, 0.33, 0.045)
        p.put("walnut", box(0.035, 0.035, 0.5, 0.008), (x, y + 0.12, 0), grain=2)
    p.put("walnut", box(1.56, 0.035, 0.035, 0.008), (0, y + 0.12, 0))


def _round(x: float, z: float, r: float, each: int = 4) -> list[Vec2]:
    """The outline of a rectangle with round corners, anticlockwise as drawn."""
    out: list[Vec2] = []
    for q, (sx, sz) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        out += oval(r, r, each, (sx * (x / 2 - r), sz * (z / 2 - r)), q * 90, q * 90 + 90)
    return out


def _pillow(p: Piece, at: Vec3, turn: Vec3, size: float = 0.36) -> None:
    p.put("pillow", cushion(size, 0.07, size, 0.034, 0.045, cuts=6, thin=True), at, turn)


def _seat(p: Piece, x0: float, x1: float, z0: float, z1: float, low: float, high: float, puff: float = 0.025) -> None:
    """A seat cushion between two sets of sides, with its seam."""
    x, z, y = (x0 + x1) / 2, (z0 + z1) / 2, (low + high) / 2
    p.put("upholstery", cushion(x1 - x0 - 0.008, high - low, z1 - z0 - 0.008, 0.045, puff), (x, y, z))
    seam = [(x + q[0], high - 0.018, z + q[1]) for q in _round(x1 - x0 - 0.014, z1 - z0 - 0.014, 0.045, 3)]
    p.put("piping", pipe(seam, 0.008, 5, closed=True))


def sofa(p: Piece) -> None:
    y = DECK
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
        _seat(p, *sorted((s * 0.74, 0.0)), -0.23, 0.415, y + 0.27, y + 0.44)
        p.put("upholstery", cushion(0.71, 0.36, 0.15, 0.06, 0.03), (s * 0.37, y + 0.60, -0.185), (-14, 0, 0))
        for z in (-0.33, 0.34):
            p.put("foot", lathe([(0.022, 0), (0.035, 0.09)], 8), (s * 0.80, y, z))
    _pillow(p, (-0.52, y + 0.60, 0.0), (52, 22, 0))
    _pillow(p, (0.55, y + 0.58, 0.02), (46, -28, 0), 0.33)


def corner_seat(p: Piece) -> None:
    """Its back runs along the back and the left; the gap in the corner is empty right down to the van's floor."""
    y, out, cut, back = DECK, 0.93, -0.065, 0.19
    outline = [(-out, -out), (cut, -out), (cut, -cut), (out, -cut), (out, out), (-out, out)]
    p.put("upholstery", plate(inset(outline, 0.015), 0.20, 0.02), (0, y + 0.07, 0))
    p.put("upholstery", cushion(2 * out - 0.012, 0.60, back, 0.07, 0.008), (0, y + 0.42, -out + back / 2))
    p.put(
        "upholstery",
        cushion(back - 0.004, 0.60, 2 * out - back * 0.6 - 0.012, 0.07, 0.008),
        (-out + back / 2 + 0.002, y + 0.416, back * 0.3 - 0.006),
    )
    arm = 0.16
    p.put("upholstery", cushion(arm, 0.46, out + cut, 0.055, 0.008), (out - arm / 2, y + 0.33, (cut - out) / 2))
    p.put("upholstery", cushion(out + cut, 0.46, arm, 0.055, 0.008), ((cut - out) / 2, y + 0.33, out - arm / 2))
    inner = -out + back
    low, high = y + 0.26, y + 0.43
    _seat(p, inner, cut, inner, cut, low, high)
    _seat(p, cut, out - arm, inner, cut, low, high)
    _seat(p, inner, cut, cut, out - arm, low, high)
    lean, mid = 12, (cut + out - arm) / 2
    long = out - arm - cut - 0.02
    p.put("upholstery", cushion(long, 0.34, 0.14, 0.055, 0.03), (mid, y + 0.585, inner + 0.07), (-lean, 0, 0))
    p.put("upholstery", cushion(0.14, 0.34, long, 0.055, 0.03), (inner + 0.07, y + 0.585, mid), (0, 0, lean))
    short = cut - inner - 0.13
    p.put(
        "upholstery",
        cushion(short, 0.34, 0.14, 0.055, 0.03),
        (inner + 0.13 + short / 2, y + 0.585, inner + 0.07),
        (-lean, 0, 0),
    )
    p.put(
        "upholstery",
        cushion(0.14, 0.34, short, 0.055, 0.03),
        (inner + 0.07, y + 0.585, inner + 0.13 + short / 2),
        (0, 0, lean),
    )
    _pillow(p, (inner + 0.27, y + 0.59, inner + 0.27), (50, 45, 0), 0.38)
    _pillow(p, (out - arm - 0.17, y + 0.58, inner + 0.25), (48, -20, 0), 0.32)
    for x, z in ((-0.85, -0.85), (0.85, -0.85), (-0.85, 0.85), (0.85, -0.14), (-0.14, 0.85)):
        p.put("foot", lathe([(0.022, 0), (0.035, 0.08)], 8), (x, y, z))


def long_bench(p: Piece) -> None:
    """A station bench: oak slats on painted iron sides that curl at the arms."""
    y = DECK
    for i in range(5):
        p.put("oak", box(2.76, 0.034, 0.086, 0.011), (0, y + 0.45 - 0.004 * i, 0.31 - 0.112 * i))
    for i in range(3):
        p.put("oak", box(2.76, 0.092, 0.032, 0.011), (0, y + 0.565 + 0.125 * i, -0.225 - 0.048 * i), (-21, 0, 0))
    for x in (-1.30, -0.44, 0.44, 1.30):
        leg = [(0.40, 0.0), (0.36, 0.05), (0.315, 0.20), (0.325, 0.36), (0.33, 0.41)]
        rear = [(-0.36, 0.0), (-0.30, 0.10), (-0.235, 0.28), (-0.22, 0.42), (-0.285, 0.66), (-0.365, 0.88)]
        for line in (leg, rear):
            p.put("paint", pipe([(x, y + b, a) for a, b in curve(line, 3)], 0.022, 7))
        p.put("paint", box(0.04, 0.03, 0.62, 0.008), (x, y + 0.415, 0.035))
        p.put(
            "paint", pipe([(x, y + b, a) for a, b in curve([(0.33, 0.12), (0.05, 0.22), (-0.27, 0.16)], 4)], 0.014, 6)
        )
        arm = [(0.33, 0.41), (0.36, 0.56), (0.33, 0.645), (0.18, 0.665), (-0.05, 0.655), (-0.285, 0.665)]
        p.put("paint", pipe([(x, y + b, a) for a, b in curve(arm, 4)], 0.021, 7))
        curl = [
            (0.315 + 0.05 * (1 - t * 0.7) * math.cos(6.5 * t + 1), 0.60 + 0.05 * (1 - t * 0.7) * math.sin(6.5 * t + 1))
            for t in np.linspace(0, 1, 10)
        ]
        p.put("paint", pipe([(x, y + b, a) for a, b in curl], 0.011, 5))
        for i in range(5):
            p.put("brass", ball(0.012, 6, 4, (1, 0.5, 1)), (x, y + 0.468 - 0.004 * i, 0.31 - 0.112 * i))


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
    for s in (-1, 1):
        z = s * 0.182
        p.put("paint", box(1.50, 0.045, 0.352, 0.010), (0.02, top + 0.012, z))
        # A raised frame, the oval glass above and a panel below.
        p.put("mirror", plate(oval(0.36, 0.105, 28, (-0.28, -z)), 0.006), (0, top + 0.035, 0))
        ring = [(q[0], top + 0.038, -q[1]) for q in oval(0.365, 0.11, 32, (-0.28, -z))]
        p.put("brass", pipe(ring, 0.012, 6, closed=True))
        p.put("paint", box(0.50, 0.03, 0.235, 0.014), (0.44, top + 0.036, z))
        p.put("paint", box(0.40, 0.03, 0.135, 0.014), (0.44, top + 0.050, z))
        knob = [(0.012, 0), (0.012, 0.018), (0.024, 0.03), (0.024, 0.042), (0.012, 0.05), (0, 0.051)]
        p.put("brass", lathe(knob, 12), (0.135, top + 0.034, s * 0.045))
        for x in (-0.55, 0.60):
            p.put("brass", box(0.10, 0.02, 0.016, 0.004), (x, top + 0.030, s * 0.364))
    p.put("ink", box(1.50, 0.004, 0.008, 0), (0.02, top + 0.012, 0))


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
        p.put(name, pipe([stand(float(q[0]), float(q[1]), 0.138), stand(x_top, top, 0.125)], 0.0045, 4))
        p.put("brass", ball(0.009, 6, 4), stand(x_top, top + 0.004, 0.126))


# ---- boxes -----------------------------------------------------------------------------------------------------------


def crate(p: Piece) -> None:
    y, half, tall = DECK, 0.43, 0.76
    p.put("ink", box(0.76, tall - 0.06, 0.76, 0), (0, y + tall / 2, 0))
    for side in range(4):
        turn = side * 90.0

        def on(x: float, up: float, out: float, turn: float = turn) -> Vec3:
            a = math.radians(turn)
            return (x * math.cos(a) + out * math.sin(a), y + up, -x * math.sin(a) + out * math.cos(a))

        for i in range(5):
            p.put("pine", box(0.80, 0.138, 0.022, 0.006), on(0, 0.075 + i * 0.1475, half - 0.030), (0, turn, 0))
        for x in (-0.375, 0.375):
            p.put("pine", box(0.10, tall, 0.024, 0.007), on(x, tall / 2, half - 0.010), (0, turn, 0), grain=1)
        slope = math.degrees(math.atan2(0.60, 0.64))
        plank = MeshBuilder()
        plank.merge(box(0.84, 0.095, 0.020, 0.006), rotate_z=math.radians(slope if side % 2 else -slope))
        p.put("pine", plank, on(0, tall / 2, half - 0.012), (0, turn, 0))
        for x in (-0.375, 0.375):
            for up in (0.075, 0.665):
                p.put("iron", ball(0.012, 6, 4, (1, 1, 0.5)), on(x, up, half + 0.002), (0, turn, 0))
    top = y + tall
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


def tea_chest(p: Piece) -> None:
    """Thin ply, tin along every edge, tacks along the tin and a stencilled cup of tea."""
    y, half, tall = DECK, 0.415, 0.72
    p.put("ply", box(half * 2 - 0.01, tall, half * 2 - 0.01, 0.004), (0, y + tall / 2, 0))
    for s in (-1, 1):
        for t in (-1, 1):
            p.put(
                "tin",
                box(half * 2 + 0.008, 0.062, 0.062, 0.006),
                (0, y + tall / 2 + s * (tall / 2 - 0.027), t * (half - 0.027)),
            )
            p.put(
                "tin",
                box(0.062, 0.062, half * 2 + 0.008, 0.006),
                (t * (half - 0.027), y + tall / 2 + s * (tall / 2 - 0.027), 0),
            )
            p.put("tin", box(0.0624, tall, 0.0624, 0.006), (s * (half - 0.027), y + tall / 2, t * (half - 0.027)))
            p.put(
                "tin",
                lathe([(0.075, 0), (0.075, 0.005), (0.068, 0.007), (0, 0.0075)], 12),
                (s * (half - 0.071), y + tall + 0.003, t * (half - 0.071)),
            )
        for i in range(7):
            at = -0.30 + 0.10 * i
            p.put("iron", ball(0.009, 6, 4, (1, 0.6, 1)), (at, y + tall + 0.005, s * (half - 0.027)))
            p.put("iron", ball(0.009, 6, 4, (1, 0.6, 1)), (s * (half - 0.027), y + tall + 0.005, at))
            p.put("iron", ball(0.009, 6, 4, (1, 1, 0.6)), (at, y + tall - 0.028, half + 0.005))
    marks = _teacup()
    for mark in marks:
        p.put("stencil", plate(mark, 0.003), (0, y + tall - 0.0015, 0))
        front = MeshBuilder()
        front.merge(plate([(a * 0.9, b * 0.9) for a, b in mark], 0.003), rotate_x=math.pi / 2)
        p.put("stencil", front, (0, y + tall / 2, half - 0.0065))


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
    p.put("cardboard", box(half * 2, tall, half * 2, 0.012), (0, y + tall / 2, 0))
    for s in (-1, 1):  # the flaps, a finger apart under the tape
        p.put("cardboard", box(half * 2 - 0.006, 0.008, half - 0.006, 0.003), (0, y + tall + 0.003, s * half / 2))
    top = y + tall + 0.007
    p.put("tape", box(half * 2 + 0.004, 0.003, 0.085, 0), (0, top + 0.001, 0))
    for s in (-1, 1):
        p.put("tape", box(0.003, 0.15, 0.085, 0), (s * (half + 0.001), top - 0.074, 0))
        for t in (-1, 1):  # red tape up the corners
            p.put("warning", box(0.075, tall - 0.02, 0.003, 0), (s * (half - 0.05), y + tall / 2, t * (half + 0.001)))
            p.put("warning", box(0.003, tall - 0.02, 0.075, 0), (s * (half + 0.001), y + tall / 2, t * (half - 0.05)))
    p.put("label", plate(_round(0.66, 0.66, 0.04), 0.004), (0, top + 0.002, 0))
    _no_stacking(p, (0, top + 0.006, 0), 1.0, 0.0)
    p.put("label", plate(_round(0.40, 0.40, 0.03), 0.003), (0, y + 0.31, half - 0.001), (90, 0, 0))
    _no_stacking(p, (0, y + 0.31, half + 0.002), 0.6, 90.0)


def _no_stacking(p: Piece, at: Vec3, size: float, tip: float) -> None:
    def mark(name: str, outline: list[Vec2], thick: float) -> None:
        p.put(name, plate([(a * size, b * size) for a, b in outline], thick), at, (tip, 0, 0))

    for low, high, half in ((-0.165, 0.0, 0.10), (0.018, 0.150, 0.075)):  # a box, and one on top of it, each with a lid
        lid = high - 0.042
        mark("ink", [(-half, low), (half, low), (half, lid - 0.011), (-half, lid - 0.011)], 0.002)
        mark("ink", [(-half - 0.016, lid), (half + 0.016, lid), (half + 0.016, high), (-half - 0.016, high)], 0.002)
    ring, n = MeshBuilder(), 40
    for i in range(n):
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
    p.put("panel", box(half * 2 - 0.016, tall - 0.016, half * 2 - 0.016, 0.004), (0, y + tall / 2, 0))
    edge = 0.046
    for s in (-1, 1):
        for t in (-1, 1):
            for up in (edge / 2, tall - edge / 2):
                if s > 0:
                    p.put("steel", box(half * 2 - 0.05, edge, edge, 0.012), (0, y + up, t * (half - edge / 2)))
                if s > 0:
                    p.put("steel", box(edge, edge, half * 2 - 0.05, 0.012), (t * (half - edge / 2), y + up, 0))
                corner = (s * (half - 0.030), y + (0.034 if up < tall / 2 else tall - 0.034), t * (half - 0.030))
                p.put("steel", ball(0.043, 10, 6), corner)
            p.put(
                "steel",
                box(edge, tall - 0.05, edge, 0.012),
                (s * (half - edge / 2), y + tall / 2, t * (half - edge / 2)),
            )
        for up in (lid - 0.013, lid + 0.013):
            p.put("steel", box(half * 2 - 0.05, 0.024, 0.02, 0.005), (0, y + up, s * (half - 0.012)))
            p.put("steel", box(0.02, 0.024, half * 2 - 0.05, 0.005), (s * (half - 0.012), y + up, 0))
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
        p.put("steel", box(0.105, 0.125, 0.010, 0.004), (s * 0.20, y + lid, half + 0.001))
        p.put(
            "brass",
            lathe([(0.032, 0), (0.032, 0.006), (0.022, 0.010), (0, 0.011)], 12),
            (s * 0.20, y + lid, half + 0.006),
            (90, 0, 0),
        )
        p.put("brass", box(0.062, 0.016, 0.014, 0.005), (s * 0.20, y + lid, half + 0.019))
    top = y + tall - 0.008
    p.put("brass", plate(_round(0.52, 0.185, 0.03), 0.010, 0.004), (0, top, 0.255))
    for x in (-0.228, 0.228):
        p.put("steel", ball(0.011, 8, 4, (1, 0.5, 1)), (x, top + 0.010, 0.255))
    count = WEIGHTS[p.stem]
    for i in range(count):
        _weight(p, ((i - (count - 1) / 2) * 0.17, top + 0.009, 0.255))
    emblem = {"trunk-mask": _mask, "trunk-drum": _drum, "trunk-crown": _crown}[p.stem]
    for name, outline, low, thick in emblem():
        outline = [(a * 1.12, b * 1.12) for a, b in outline]
        p.put(name, plate(outline, thick, min(0.004, thick * 0.4), crease=30), (0, top + low, -0.095))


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
    y = DECK
    for x in (-0.80, 0.80):
        for z in (-0.35, 0.35):
            p.put("steel", pipe([(x, y + 0.13, z), (x, y + 0.80, z)], 0.018, 8))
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
    rng = p.rng
    for i in range(4):  # long loaves, side by side
        _loaf(p, (-0.50, top + 0.008, -0.24 + 0.16 * i), 0.50, 0.135, 0.075, rng.uniform(-3, 3), 4)
    for i in range(2):
        _loaf(p, (0.03, top + 0.008, -0.165 + 0.33 * i), 0.40, 0.27, 0.115, rng.uniform(-4, 16), 3)
    for i, (x, z) in enumerate(((0.40, -0.2), (0.62, -0.2), (0.40, 0.03), (0.62, 0.03), (0.40, 0.25), (0.62, 0.25))):
        bun = [(0.0, 0.0), (0.075, 0.0), (0.097, 0.022), (0.092, 0.055), (0.062, 0.084), (0.0, 0.096)]
        p.put("crust", lathe(bun, 14), (x, top + 0.008, z))
        for turn in (45, -45):
            p.put("crumb", ball(1.0, 8, 4, (0.055, 0.007, 0.010)), (x, top + 0.098, z), (0, turn + 12 * i, 0))
    for up in (0.215, 0.485):
        for i in range(3):
            _loaf(p, (-0.50 + 0.50 * i, y + up, 0.20), 0.40, 0.22, 0.10, 0, 3)


def rolled_rug(p: Piece) -> None:
    """A big carpet, its good side out, tied twice; the last turn lies loose towards the front and shows the border."""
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
    for x in (-0.645, 0.645):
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
    for x in (-1.0, 0, 1.0):  # chocks behind, so that it cannot roll
        wedge = MeshBuilder()
        wedge.add_extruded_zy([(-0.435, 0), (-0.25, 0), (-0.435, 0.12)], x - 0.05, x + 0.05)
        p.put("oak", smooth(wedge), (0, DECK, 0))


MAKERS: dict[str, Callable[[Piece], None]] = {
    "piano": piano,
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

ENTRIES: list[dict[str, Any]] = [
    {
        "name": "freight shift",
        "file": f"freight-{stem}",
        "category": "transport",
        "variant": stem,
        "tags": "freight cargo",
        "parts": parts_of(stem),
    }
    for stem in FOOTPRINTS
]


def outside(stem: str, glb: bytes) -> list[str]:
    """What is wrong with a finished piece: its base must be its footprint to the millimetre and nothing may reach past it."""
    squares = FOOTPRINTS[stem]
    wide, deep = (max(s[k] for s in squares) + 1 for k in (0, 1))
    model, wrong = gltf.Glb(glb), []
    low, high = model.bounds
    want = (-wide / 2, 0.0, -deep / 2, wide / 2, deep / 2)
    if max(abs(a - b) for a, b in zip((*low, high[0], high[2]), want, strict=True)) > 0.0005:
        wrong.append(f"bounds {low} {high}, not {want}")
    points = np.concatenate([s.points for s in model.surfaces])
    inside = np.zeros(len(points), dtype=bool)
    for x, z in squares:
        x0, z0 = x - wide / 2, z - deep / 2
        inside |= (np.abs(points[:, 0] - x0 - 0.5) < 0.5005) & (np.abs(points[:, 2] - z0 - 0.5) < 0.5005)
    if not inside.all():
        wrong.append(f"{int((~inside).sum())} corners outside the footprint")
    above = points[points[:, 1] > RIM + 0.004]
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
    p = Piece(stem)
    p.base()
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
        if args.only and entry["variant"] not in args.only:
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
