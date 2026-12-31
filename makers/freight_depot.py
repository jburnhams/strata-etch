"""Freight Shift's removal van and depot: the van is a kit, so the game can build any floor from 2x1 to 4x3 squares.

Everything here is `strata_python.model3d.builder` geometry (no Blender) with the procedural surfaces of
`strata_python.model3d.textures`. A painted part keeps its colour in the material, so `recolour_glb` can change it, and
takes only its sheen and grain from pictures (`dress`). Wood, brick and concrete carry a picture of their colour too.

HOW THE PIECES GO TOGETHER (metres, Y up, the player looks from high above on the +Z side)

One plane holds all cargo: y = 0 is the top of the van's floor AND the top of the apron. The road the van stands on is
`ROAD` = -0.6. For a floor of C squares along X and R squares along Z, centred on (0, 0, 0), square (c, r) has its middle
at x = c - (C - 1) / 2, z = r - (R - 1) / 2. Nothing of the van stands on or over a square, except the roof.

    piece                     position                              notes
    van-floor, -b, -c         (x, 0, z) of every square             three cuts of wood: mix them, any order
    van-wall                  (x, 0, +R/2) for every column         the low near side, 0.10 m high, fills z 0..+0.10
    van-wall-arch             the same, for the last column         a wheel arch in the skirt; put van-wheel there
    van-wall-far, -blanket    (x, 0, -R/2) for every column         1.5 m high, fills z -0.10..0
    van-wall-far-arch         the same, for the last column
    van-cab-R                 (-C/2, 0, 0)                          extends to -X: cab, front wheels and the head wall
    van-shutter-R             (+C/2, 0, 0)                          extends to +X: rear frame, header box and shutter
    van-wheel                 (C/2 - 0.5, -0.6, +(R/2 + 0.01))      its outer side is +Z
    van-wheel, turned 180     (C/2 - 0.5, -0.6, -(R/2 + 0.01))
    van-roof, van-roof-emblem (x, 1.5, z) of every square           lifts off; one emblem square is enough

To close the van for the drive, take away each van-wall and put a van-wall-far (or -arch) there turned 180 about Y, add the
roof, and play the shutter's `roll`. `etch.solid.kit_layouts.van_layout(C, R)` returns exactly this list, and Etch serves
the van whole at `/api/v1/kits/box-van/model.glb`.

The apron keeps the van's grid, one square out: apron square (c, r) has its middle at z = R/2 + 1 + r, so its near edge is
half a metre from the load floor. dock-edge goes at (x, 0, R/2 + 0.5) and fills the space back towards the van to
0.06 m from its side. yard-tile (top at its own 0) goes under and round the van at y = -0.6. depot-wall is 2 m wide, its
front face on z = 0, and reaches from -0.6 to 3 m: stand it behind the van at z <= -(R/2 + 0.4).

Going in and out: the doorway is as wide as the floor and 1.2 m high, so what slides out taller than that passes through
the header box. The cab's mirrors stand 0.2 m out from the floor's edge, 0.6 m up; the wheel arches fill the walls' 0.10.

Moves: van-shutter-R `roll` (1.5 s, from open to shut, with a bounce; play it backwards to open), under the node
`shutter`; van-cab-R and van-wheel `drive` (one turn of the wheels in 1 s, rolling towards -X; on the far wheel, which is turned 180,
play it backwards, or it rolls the other way); dispatch-button `press`
(the node `button` goes down 0.05 m and returns); depot-hoist `lower` (the node `hook` goes down 1.2 m, and `cable`
grows after it); depot-trolley `drive`. The hoist's own 0 is the tip of its hook at rest.
"""

from __future__ import annotations

import io
import math
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from strata_python.model3d import gltf
from strata_python.model3d.builder import MaterialSpec, MeshBuilder, Opening, SceneBuilder, Vec2, Vec3
from strata_python.model3d.slim import slim
from strata_python.model3d.textures import generate_pbr

from etch.solid.kit_layouts import HIGH, ROAD, TYRE

WALL = 0.10  # how far a side stands out from the squares
LOW = 0.10  # the near side: low enough to hide 4 cm of floor from a camera 20 degrees off the vertical
WAIST = 0.40  # the paint changes here, in one line from the cab to the doors
LINE = 0.014  # half of a grid line: a square brings one half and its neighbour the other


# ---- skins -----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Skin:
    """A material: its colour, and the program that draws its surface. `tinted` keeps the colour out of the pictures,
    so it can be changed; without a program it is one plain colour."""

    colour: str
    rough: float
    metal: float = 0.0
    program: str = ""
    tinted: bool = True
    size: int = 256
    alpha: float = 1.0
    glow: str | None = None
    glowing: float = 1.0
    more: Mapping[str, Any] = field(default_factory=dict[str, Any])
    often: float = 1.0  # how many times the surface repeats in a metre: small things want a finer one


PAINT: dict[str, Any] = {"normal_strength": 0.15}  # a broad satin with a little orange peel
SKINS: dict[str, Skin] = {
    "paint": Skin("#1f6670", 0.38, program="plastic", size=128, more=PAINT, often=3),
    "cream": Skin("#f2e5c8", 0.40, program="plastic", size=128, more=PAINT, often=3),
    "stripe": Skin("#e9a23b", 0.40),
    "mark": Skin("#1f6670", 0.45),
    "floor": Skin(
        "#b98350",
        0.72,
        program="wood_grain",
        tinted=False,
        more={"secondary_colour": "#8f6138", "normal_strength": 0.35},
    ),
    "gridline": Skin("#f6ecd6", 0.85),
    "lining": Skin(
        "#d6b27c",
        0.75,
        program="wood_grain",
        tinted=False,
        more={"secondary_colour": "#c39a62", "normal_strength": 0.2},
    ),
    "rail": Skin("#8f5f38", 0.7),
    "aluminium": Skin("#cfd2d6", 0.42, 0.85, "brushed_metal", size=128),
    "steel": Skin("#5d666d", 0.5, 0.6),
    "chassis": Skin("#2b3036", 0.7),
    "tyre": Skin("#26282b", 0.9),
    "hub": Skin("#e9a23b", 0.4),
    "chrome": Skin("#dfe3e6", 0.18, 1.0),
    "glass": Skin("#2c4552", 0.12),
    "rubber": Skin("#202226", 0.85),
    "headlight": Skin("#fff3d0", 0.2, glow="#ffdf9a", glowing=0.6),
    "tail light": Skin("#c22d24", 0.25, glow="#c22d24", glowing=0.35),
    "amber": Skin("#f08a1d", 0.3, glow="#f08a1d", glowing=0.4),
    "blanket": Skin(
        "#5d7fa8",
        0.95,
        program="fabric_weave",
        size=128,
        more={"normal_strength": 0.4, "secondary_colour": "#7f9cc0"},
        often=4,
    ),
    "concrete": Skin(
        "#a5a39c", 0.9, program="concrete", tinted=False, more={"secondary_colour": "#8b8c88", "normal_strength": 0.6}
    ),
    "asphalt": Skin("#585b60", 0.95, program="concrete", tinted=False, more={"secondary_colour": "#484b50"}),
    "hazard": Skin("#efb52c", 0.6),
    "black": Skin("#26272b", 0.65),
    "brick": Skin(
        "#c07a5c",
        0.92,
        program="brick",
        tinted=False,
        more={"secondary_colour": "#cbb598", "normal_strength": 0.35, "scale": 1.5, "wear": 0.0},
    ),
    "dado": Skin("#5d8f88", 0.6),
    "stone": Skin("#d9cdb6", 0.85),
    "frame": Skin("#35555a", 0.5),
    "pane": Skin("#ffe6bd", 0.1, alpha=0.45, glow="#ffcf8f", glowing=0.8),
    "button": Skin("#dc4a32", 0.32),
    "ring": Skin("#ffd27a", 0.35, glow="#ffb545", glowing=0.7),
    "symbol": Skin("#fff4dc", 0.55),
    "board": Skin("#7a2740", 0.5, program="plastic", size=128, more=PAINT, often=3),
    "wood": Skin(
        "#9a6a40",
        0.7,
        program="wood_grain",
        tinted=False,
        more={"secondary_colour": "#75492a", "normal_strength": 0.4},
        often=1.6,
    ),
    "brass": Skin("#c9a04a", 0.32, 1.0, "brass", size=128),
    "carpet": Skin(
        "#a8483c",
        0.97,
        program="fabric_weave",
        size=128,
        more={"normal_strength": 0.6, "secondary_colour": "#8d392f"},
        often=4,
    ),
    # The flatbed lorry's (`freight_lorry`). What Etch may swap for another material is never shared between two parts, and
    # repeats once a metre, which is the size a baked surface is.
    "running gear": Skin("#8a3a30", 0.5, 0.1),
    "bed frame": Skin("#464e55", 0.5, 0.35, "brushed_metal", size=128),
    "deck wood": Skin(
        "#a8794c",
        0.78,
        program="wood_grain",
        tinted=False,
        more={"secondary_colour": "#7c5432", "normal_strength": 0.4},
    ),
    "deck ply": Skin(
        "#c9a26a",
        0.7,
        program="wood_grain",
        tinted=False,
        more={"secondary_colour": "#b0874f", "normal_strength": 0.12, "scale": 0.5},
    ),
    "deck steel": Skin("#a7afb5", 0.45, 0.6),
    "side wood": Skin(
        "#c08a52",
        0.75,
        program="wood_grain",
        tinted=False,
        more={"secondary_colour": "#966538", "normal_strength": 0.35},
    ),
    "side paint": Skin("#e9a23b", 0.42, program="plastic", size=128, more=PAINT),
    # The cage's and the glass case's (`holders`), each part's its own, as the lorry's are.
    "cage paint": Skin("#b3392f", 0.42, program="plastic", size=128, more=PAINT),
    "cage bars": Skin("#4b5158", 0.45, 0.35),
    "cage floor": Skin(
        "#b98d5a",
        0.8,
        program="wood_grain",
        tinted=False,
        more={"secondary_colour": "#8d6539", "normal_strength": 0.4},
    ),
    "straw": Skin("#e5c25c", 0.9),
    "case wood": Skin(
        "#7b4a2d",
        0.5,
        program="wood_grain",
        tinted=False,
        more={"secondary_colour": "#54301c", "normal_strength": 0.15},
    ),
    "case metal": Skin("#c9a04a", 0.32, 1.0, "brass", size=128),
    "case lining": Skin("#7d2340", 0.95, program="fabric_weave", size=128, more={"normal_strength": 0.4}, often=4),
    "case glass": Skin("#cfe8ee", 0.06, alpha=0.14),
    "glint": Skin("#ffffff", 0.3, alpha=0.3),
    # The signs' pictures. Each picture has a shape of its own; its colours only help.
    "gold": Skin("#f2c04e", 0.45),
    "dark": Skin("#37222b", 0.6),
    "red": Skin("#c93b34", 0.55),
    "crust": Skin("#d18a3c", 0.65),
    "crumb": Skin("#f6d79a", 0.7),
    "sky": Skin("#8cc3cf", 0.6),
    "brickwork": Skin("#d8694a", 0.65),
    "slate": Skin("#3f5066", 0.6),
    # The old works' machines, stood along the warehouse wall.
    "works green": Skin("#4f6b52", 0.55, 0.15, "plastic", size=128, more=PAINT, often=3),
    "works yellow": Skin("#c79a2c", 0.55, 0.1, "plastic", size=128, more=PAINT, often=3),
    "works iron": Skin("#3d4044", 0.6, 0.6, "brushed_metal", size=128),
    "rust": Skin("#8a4b2d", 0.85, 0.2, "concrete", size=128),
}


def _picture(pixels: np.ndarray[Any, Any], quality: int) -> bytes:
    """JPEG with its colours at full size: a quarter of a PNG's bytes, and a fine grain shows no difference."""
    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "JPEG", quality=quality, subsampling=0)
    return out.getvalue()


def dress(glb: bytes, skins: Mapping[str, Skin], seed: int = 0) -> bytes:
    """`glb` with the surface of each skin on the material of its name.

    `apply_pbr_textures` always paints the colour from a picture, which `recolour_glb` refuses; here a `tinted` skin keeps
    its colour in the material and has only relief, roughness and metal from pictures. Two skins of one surface share it.
    """
    doc, binary = gltf.split_glb(glb)
    data = bytearray(binary)
    held: dict[bytes, int] = {}

    def texture(pixels: np.ndarray[Any, Any], quality: int) -> dict[str, int]:
        payload = _picture(pixels, quality)
        if payload not in held:
            data.extend(b"\0" * (-len(data) % 4))
            views, images, textures = (doc.setdefault(k, []) for k in ("bufferViews", "images", "textures"))
            views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(payload)})
            data.extend(payload)
            images.append({"bufferView": len(views) - 1, "mimeType": "image/jpeg"})
            textures.append({"sampler": 0, "source": len(images) - 1})
            held[payload] = len(textures) - 1
        return {"index": held[payload]}

    for material in doc["materials"]:
        skin = skins[material["name"]]
        if not skin.program:
            continue
        doc.setdefault("samplers", [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}])
        maps = generate_pbr(
            skin.program,
            skin.size,
            colour=skin.colour,
            roughness=skin.rough,
            metallic=skin.metal,
            seed=seed,
            **skin.more,
        )
        pbr = material["pbrMetallicRoughness"]
        if not skin.tinted:
            pbr["baseColorTexture"] = texture(maps.albedo, 86)
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        orm = texture(np.stack((maps.ao, maps.roughness, maps.metallic), axis=-1), 84)
        pbr.update(metallicRoughnessTexture=orm, metallicFactor=1.0, roughnessFactor=1.0)
        material["normalTexture"] = texture(maps.normal, 88)
        material["occlusionTexture"] = orm
    doc["buffers"][0]["byteLength"] = len(data)
    return gltf.join_glb(doc, bytes(data))


# ---- a model in the making -------------------------------------------------------------------------------------------

Quat = tuple[float, float, float, float]
Track = tuple[str, str, Sequence[Sequence[float]]]  # a node, what moves (translation, rotation, scale), and its values


class Model:
    """A `SceneBuilder` whose materials are the skins it is drawn with, and which can hold named moves."""

    def __init__(self, seed: int = 0) -> None:
        self.scene = SceneBuilder()
        self.scene.add_node("body")
        self.seed = seed
        self.moves: list[tuple[str, Sequence[float], list[Track]]] = []
        self.drawn: dict[tuple[str, str], MeshBuilder] = {}

    def node(self, name: str, at: Vec3 = (0.0, 0.0, 0.0), parent: str = "body", turn: Quat | None = None) -> str:
        return self.scene.add_node(name, parent=parent, translation=at, rotation=turn)

    def use(self, *skins: str) -> None:
        for name in skins:
            if not self.scene.has_material(name):
                s = SKINS[name]
                self.scene.define_material(
                    MaterialSpec(name, s.colour, s.metal, s.rough, s.alpha, s.glow, s.glowing, double_sided=s.alpha < 1)
                )

    def mesh(self, skin: str, node: str = "body") -> MeshBuilder:
        self.use(skin)
        self.drawn[skin, node] = self.scene.mesh(node, skin)
        return self.drawn[skin, node]

    def box(self, skin: str, low: Vec3, high: Vec3, bevel: float = 0.0, node: str = "body", grain: str = "x") -> None:
        """A box between two corners. `grain` is the axis its wood runs along, and no two boxes show the same wood."""
        middle: Vec3 = ((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, (low[2] + high[2]) / 2)
        made = MeshBuilder()
        made.add_beveled_box(middle, (high[0] - low[0], high[1] - low[1], high[2] - low[2]), bevel)
        if SKINS[skin].program == "wood_grain":
            _grained(made, grain, (middle[0] * 0.37 + middle[1] * 1.7, middle[2] * 2.3 + middle[1] * 0.9))
        self.mesh(skin, node).merge(made)

    def move(self, name: str, times: Sequence[float], tracks: list[Track]) -> None:
        self.moves.append((name, times, tracks))

    def write(self, path: Path) -> int:
        for (skin, _), mesh in self.drawn.items():
            if (often := SKINS[skin].often) != 1:
                mesh.uvs = [(u * often, v * often) for u, v in mesh.uvs]
        glb = dress(self.scene.to_glb(), SKINS, self.seed)
        glb = _with_moves(glb, self.moves)
        path.write_bytes(slim(glb))
        return self.scene.triangle_count()


def _grained(mesh: MeshBuilder, axis: str, shift: Vec2) -> None:
    """Lays the wood's grain (its picture's first direction) along `axis` on every side of a piece."""
    along = "xyz".index(axis)
    uvs: list[Vec2] = []
    for p, n in zip(mesh.positions, mesh.normals, strict=True):
        flat = max(range(3), key=lambda i: abs(n[i]))
        across = next(i for i in (0, 1, 2) if i not in (along, flat))
        other = next(i for i in (0, 1, 2) if i not in (flat, across))  # the end of a board has no long side
        uvs.append((p[along if flat != along else other] + shift[0], p[across] + shift[1]))
    mesh.uvs = uvs


def _with_moves(glb: bytes, moves: Sequence[tuple[str, Sequence[float], list[Track]]]) -> bytes:
    if not moves:
        return glb
    doc, binary = gltf.split_glb(glb)
    data = bytearray(binary)
    names = {n["name"]: i for i, n in enumerate(doc["nodes"])}

    def numbers(rows: Sequence[Sequence[float]], kind: str, *, bounds: bool = False) -> int:
        block = np.asarray(rows, "<f4")
        data.extend(b"\0" * (-len(data) % 4))
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": block.nbytes})
        data.extend(block.tobytes())
        view = len(doc["bufferViews"]) - 1
        accessor: dict[str, Any] = {"bufferView": view, "componentType": 5126, "count": len(rows), "type": kind}
        if bounds:
            accessor.update(min=[float(block.min())], max=[float(block.max())])
        doc["accessors"].append(accessor)
        return len(doc["accessors"]) - 1

    for name, times, tracks in moves:
        clock = numbers([(t,) for t in times], "SCALAR", bounds=True)
        animation: dict[str, Any] = {"name": name, "samplers": [], "channels": []}
        for node, path, values in tracks:
            out = numbers(values, "VEC4" if path == "rotation" else "VEC3")
            animation["samplers"].append({"input": clock, "output": out, "interpolation": "LINEAR"})
            target = {"node": names[node], "path": path}
            animation["channels"].append({"sampler": len(animation["samplers"]) - 1, "target": target})
        doc.setdefault("animations", []).append(animation)
    doc["buffers"][0]["byteLength"] = len(data)
    return gltf.join_glb(doc, bytes(data))


def _spin(model: Model, nodes: Sequence[str]) -> None:
    """`drive`: one turn of the wheels in a second, the way they roll towards -X."""
    times = [i / 8 for i in range(9)]
    turns = [(0.0, 0.0, math.sin(math.pi * t), math.cos(math.pi * t)) for t in times]
    model.move("drive", times, [(n, "rotation", turns) for n in nodes])


# ---- flat shapes -----------------------------------------------------------------------------------------------------


def rounded(points: Sequence[tuple[float, float, float]], steps: int = 4) -> list[Vec2]:
    """An outline through `(x, y, radius)` corners, each rounded by its radius."""
    out: list[Vec2] = []
    for i, (x, y, r) in enumerate(points):
        (ax, ay, _), (bx, by, _) = points[i - 1], points[(i + 1) % len(points)]
        la, lb = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
        ua, ub = ((ax - x) / la, (ay - y) / la), ((bx - x) / lb, (by - y) / lb)
        half = math.acos(max(-1.0, min(1.0, ua[0] * ub[0] + ua[1] * ub[1]))) / 2
        cut = min(r / math.tan(half), la * 0.49, lb * 0.49) if r > 0 else 0.0
        if cut < 1e-4:
            out.append((x, y))
            continue
        p, q = (x + ua[0] * cut, y + ua[1] * cut), (x + ub[0] * cut, y + ub[1] * cut)
        # A quadratic through the corner is within a hair of the arc for corners this small, and needs no centre.
        for k in range(steps + 1):
            t = k / steps
            a, b, c = (1 - t) ** 2, 2 * t * (1 - t), t * t
            out.append((a * p[0] + b * x + c * q[0], a * p[1] + b * y + c * q[1]))
    return out


def box2(x0: float, y0: float, x1: float, y1: float, r: float = 0.0) -> list[Vec2]:
    return rounded([(x0, y0, r), (x1, y0, r), (x1, y1, r), (x0, y1, r)])


def oval(
    x: float, y: float, rx: float, ry: float | None = None, n: int = 20, a: float = 0, b: float = 360
) -> list[Vec2]:
    """An ellipse, or the part of it from `a` to `b` degrees."""
    ry, whole = rx if ry is None else ry, b - a >= 360
    turns = [math.radians(a + (b - a) * k / (n if whole else n - 1)) for k in range(n)]
    return [(x + rx * math.cos(t), y + ry * math.sin(t)) for t in turns]


def stroke(path: Sequence[Vec2], wide: float) -> list[Vec2]:
    """The outline of a line of one width along `path`."""
    left: list[Vec2] = []
    right: list[Vec2] = []
    for i, (x, y) in enumerate(path):
        (ax, ay), (bx, by) = path[max(0, i - 1)], path[min(len(path) - 1, i + 1)]
        d = math.hypot(bx - ax, by - ay)
        nx, ny = -(by - ay) / d * wide / 2, (bx - ax) / d * wide / 2
        left.append((x + nx, y + ny))
        right.append((x - nx, y - ny))
    return [*left, *reversed(right)]


Layer = tuple[str, Sequence[Vec2], float, float]  # a skin, an outline, and from what height to what height


def emboss(model: Model, node: str, layers: Sequence[Layer], place: Callable[[MeshBuilder, MeshBuilder], None]) -> None:
    """Draws a picture of raised flat shapes: made facing +Z, and put where `place` says."""
    for skin, outline, low, high in layers:
        made = MeshBuilder()
        made.add_extruded_xy(outline, low, high)
        place(model.mesh(skin, node), made)


def lying(at: Vec3, scale: float = 1.0) -> Callable[[MeshBuilder, MeshBuilder], None]:
    """Face up, its top away from the player."""

    def place(onto: MeshBuilder, made: MeshBuilder) -> None:
        onto.merge(made, offset=at, rotate_x=-math.pi / 2, scale=(scale, scale, 1.0))

    return place


def upright(at: Vec3, scale: float = 1.0) -> Callable[[MeshBuilder, MeshBuilder], None]:
    def place(onto: MeshBuilder, made: MeshBuilder) -> None:
        onto.merge(made, offset=at, scale=(scale, scale, 1.0))

    return place


def armchair() -> list[Layer]:
    """The removal firm's badge, about 1 across: an armchair in a ring."""
    halves = [
        [*oval(0, 0, 0.5, n=16, a=a, b=a + 180), *reversed(oval(0, 0, 0.44, n=16, a=a, b=a + 180))] for a in (0, 180)
    ]
    back = rounded([(-0.2, -0.05, 0.02), (0.2, -0.05, 0.02), (0.2, 0.27, 0.12), (-0.2, 0.27, 0.12)])
    arms = [rounded([(s - 0.075, -0.2, 0.02), (s + 0.075, -0.2, 0.02), (s + 0.075, 0.07, 0.07), (s - 0.075, 0.07, 0.07)])
            for s in (-0.265, 0.265)]  # fmt: skip
    return [
        ("cream", oval(0, 0, 0.45, n=28), 0.0, 0.014),
        *(("stripe", h, 0.0, 0.020) for h in halves),
        ("mark", back, 0.014, 0.022),
        *(("mark", a, 0.014, 0.026) for a in arms),
        ("mark", box2(-0.17, -0.2, 0.17, -0.07, 0.03), 0.014, 0.026),
        *(("mark", box2(x - 0.025, -0.27, x + 0.025, -0.2), 0.014, 0.022) for x in (-0.24, 0.24)),
    ]


# ---- the van ---------------------------------------------------------------------------------------------------------


def _floor_tile(seed: int) -> Callable[[Model], None]:
    def make(m: Model) -> None:
        inner, boards = 0.5 - LINE, 6
        wide = 2 * inner / boards
        m.box("chassis", (-0.5, -0.12, -0.5), (0.5, -0.03, 0.5))
        for i in range(boards):
            z0 = -inner + i * wide
            made = MeshBuilder()
            made.add_beveled_box((0, -0.02, z0 + wide / 2), (2 * inner, 0.04, wide - 0.007), 0.006)
            _grained(made, "x", (seed * 0.31 + i * 0.43, seed * 0.19 + i * 0.27))
            m.mesh("floor").merge(made)
        _grid_edge(m, "gridline")

    return make


def _grid_edge(m: Model, skin: str) -> None:
    """Half a grid line round the square, let in level with its top: two squares side by side make a whole one."""
    e, i = 0.5, 0.5 - LINE
    for low, high in (((-e, i), (e, e)), ((-e, -e), (e, -i)), ((-e, -i), (-i, i)), ((i, -i), (e, i))):
        middle, size = (
            ((low[0] + high[0]) / 2, -0.02, (low[1] + high[1]) / 2),
            (high[0] - low[0], 0.04, high[1] - low[1]),
        )
        m.mesh(skin).add_box(middle, size, faces=("py",))


def _skirt(m: Model, near: float, arch: bool) -> None:
    """The painted side below the floor, on the outside of a wall that stands from z = 0 to z = near * WALL."""
    outer = near * (WALL - 0.004)
    low, high = min(outer * 0.4, outer), max(outer * 0.4, outer)
    outline: list[Vec2] = [(-0.5, -0.36), (0.5, -0.36), (0.5, 0.0), (-0.5, 0.0)]
    if arch:
        r, y = TYRE + 0.05, ROAD + TYRE
        cut = [(r * math.cos(a), y + r * math.sin(a)) for a in (math.pi * k / 16 for k in range(17))]
        cut = [(x, py) for x, py in cut if py > -0.36]
        outline = [(-0.5, -0.36), *reversed(cut), (0.5, -0.36), (0.5, 0.0), (-0.5, 0.0)]
        lip = [(x * 1.12, y + (py - y) * 1.12) for x, py in cut]
        ring = [*cut, *reversed(lip)]
        m.mesh("stripe").add_extruded_xy(ring, min(outer * 0.9, outer * 1.04), max(outer * 0.9, outer * 1.04))
    m.mesh("paint").add_extruded_xy(outline, low, high)
    if not arch:
        m.box("aluminium", (-0.5, -0.37, min(outer * 0.7, near * WALL)), (0.5, -0.33, max(outer * 0.7, near * WALL)))


def _near_wall(arch: bool) -> Callable[[Model], None]:
    def make(m: Model) -> None:
        _skirt(m, 1, arch)
        m.box("paint", (-0.5, 0.0, 0.03), (0.5, LOW - 0.02, WALL - 0.004))
        m.box("lining", (-0.5, -0.03, 0.0), (0.5, LOW - 0.02, 0.03))
        m.box("aluminium", (-0.5, LOW - 0.02, 0.0), (0.5, LOW, WALL), 0.005)

    return make


def _lined(m: Model, wide: float, place: Callable[[MeshBuilder, MeshBuilder], None], bays: int) -> None:
    """The inside of a tall wall `wide` across: boards, posts and the rails cargo is tied to. Made with its face on
    z = 0 and its back at -0.045, and put where `place` says."""

    def add(skin: str, low: Vec3, high: Vec3, bevel: float = 0.0, grain: str = "x", shift: float = 0.0) -> None:
        middle: Vec3 = ((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, (low[2] + high[2]) / 2)
        made = MeshBuilder()
        made.add_beveled_box(middle, (high[0] - low[0], high[1] - low[1], high[2] - low[2]), bevel)
        if SKINS[skin].program == "wood_grain":
            _grained(made, grain, (shift * 0.41, shift * 0.23))
        place(m.mesh(skin), made)

    h = wide / 2
    for i in range(bays):  # upright boards, a bay to a sheet
        x0, x1 = -h + wide * i / bays, -h + wide * (i + 1) / bays
        add("lining", (x0 + 0.002, -0.03, -0.045), (x1 - 0.002, HIGH - 0.05, -0.03), 0.0, "y", i + 1)
    for i in range(bays + 1):
        x = -h + wide * i / bays
        a, b = max(-h, x - 0.02), min(h, x + 0.02)
        add("aluminium", (a, -0.03, -0.03), (b, HIGH - 0.05, -0.012))
    for y in (0.30, 0.72, 1.14):
        add("rail", (-h, y, -0.03), (h, y + 0.09, 0.0), 0.006)


def _far_wall(arch: bool = False, blanket: bool = False) -> Callable[[Model], None]:
    def make(m: Model) -> None:
        _skirt(m, -1, arch)
        m.box("paint", (-0.5, 0.0, -0.096), (0.5, WAIST, -0.045))
        m.box("cream", (-0.5, WAIST, -0.096), (0.5, HIGH - 0.05, -0.045))
        m.box("stripe", (-0.5, WAIST - 0.03, -0.10), (0.5, WAIST + 0.04, -0.09))
        _lined(m, 1.0, upright((0, 0, 0)), 2)
        m.box("aluminium", (-0.5, HIGH - 0.05, -WALL), (0.5, HIGH, 0.0), 0.008)
        if blanket:
            _blanket(m)

    return make


def _blanket(m: Model) -> None:
    """A quilted removal blanket over the top rail, inside the depth of the rails so it takes no room from a square."""
    x0, x1, y0, y1, n, k = -0.36, 0.36, 0.42, 1.27, 24, 28
    mesh = m.mesh("blanket")

    def at(i: int, j: int) -> Vec3:
        u, v = i / n, j / k
        puff = abs(math.sin(math.pi * (u * 6 + v * 7)) * math.sin(math.pi * (u * 6 - v * 7))) ** 0.5
        hem = min(1.0, 14 * min(u, 1 - u, v, 1 - v))
        return (x0 + (x1 - x0) * u, y0 + (y1 - y0) * v + 0.012 * math.sin(u * 9), -0.012 + 0.011 * puff * hem)

    _sheet(mesh, [[at(i, j) for i in range(n + 1)] for j in range(k + 1)])


def _sheet(mesh: MeshBuilder, rows: Sequence[Sequence[Vec3]], flip: bool = False) -> None:
    """A smooth skin over a grid of points, seen from the side its rows run anticlockwise on. UVs are in metres."""
    p = np.array(rows, float)
    normal = np.cross(np.gradient(p, axis=1), np.gradient(p, axis=0))
    normal /= np.maximum(np.linalg.norm(normal, axis=-1, keepdims=True), 1e-9)
    if flip:
        normal = -normal

    def along(line: Any) -> list[float]:
        steps: Any = np.linalg.norm(np.diff(line, axis=0), axis=-1)
        return [0.0, *np.cumsum(steps).tolist()]

    across, up = along(p[len(p) // 2]), along(p[:, p.shape[1] // 2])
    corner = [[tuple(map(float, q)) for q in row] for row in p]
    facing = [[tuple(map(float, q)) for q in row] for row in normal]
    for j in range(len(p) - 1):
        for i in range(p.shape[1] - 1):
            for tri in (((j, i), (j, i + 1), (j + 1, i + 1)), ((j, i), (j + 1, i + 1), (j + 1, i))):
                a, b, c = tri if not flip else (tri[0], tri[2], tri[1])
                pts: Any = [corner[r][s] for r, s in (a, b, c)]
                if min(math.dist(pts[0], pts[1]), math.dist(pts[1], pts[2]), math.dist(pts[2], pts[0])) < 1e-5:
                    continue
                normals: Any = tuple(facing[r][s] for r, s in (a, b, c))
                uvs: Any = tuple((across[s], up[r]) for r, s in (a, b, c))
                mesh.add_triangle(*pts, normals=normals, uvs=uvs)


def _wheel(m: Model, node: str, out: float = 1.0) -> None:
    """A wheel on its own middle, its outer side towards +Z, or -Z when `out` is -1."""
    tyre = [(0.15, -0.07), (0.225, -0.075), (TYRE, -0.045), (TYRE, 0.045), (0.225, 0.075), (0.155, 0.07), (0.15, 0.03)]
    disc = [(0.15, 0.03), (0.12, 0.045), (0.075, 0.02), (0.07, 0.06), (0.045, 0.075), (0.0, 0.078)]
    for skin, profile in (("tyre", tyre), ("hub", disc)):
        made = MeshBuilder()
        made.add_lathe(profile, segments=24, axis="z")
        m.mesh(skin, node).merge(made, rotate_y=0.0 if out > 0 else math.pi)
    for k in range(5):  # nuts, so that it can be seen to turn
        a = 2 * math.pi * k / 5
        m.mesh("chassis", node).add_cylinder(
            (0.105 * math.cos(a), 0.105 * math.sin(a), out * 0.04), 0.012, 0.012, 0.02, segments=6, axis="z"
        )


def _road_wheel(m: Model) -> None:
    m.node("wheel", (0.0, TYRE, 0.0))
    _wheel(m, "wheel")
    m.mesh("chassis").add_cylinder((0, TYRE, -0.2), 0.04, 0.04, 0.3, segments=10, axis="z")
    _spin(m, ["wheel"])


class _Cab:
    """The cab's skin: a side view with round corners, drawn across the van, rounded off at both sides and bowed in front.

    A place on it is `s`, metres along the side view from the bottom of the back, forwards, up and over, and `z`."""

    ROUND = 0.10
    CORNERS = ((-0.06, -0.30, 0.0), (-1.30, -0.30, 0.10), (-1.36, 0.05, 0.2), (-1.30, WAIST, 0.12), (-0.94, 1.07, 0.22), (-0.06, 1.11, 0.0))  # fmt: skip

    def __init__(self, half: float) -> None:
        self.half = half
        line = np.array(rounded(self.CORNERS, 6))
        # Even steps, or the long flat of the roof would have no place to bend.
        gaps = np.linalg.norm(np.diff(line, axis=0), axis=1)
        self.line, self.length = line, np.concatenate(([0.0], np.cumsum(gaps)))
        way = np.gradient(line, axis=0)
        way /= np.linalg.norm(way, axis=1, keepdims=True)
        self.out = np.stack((way[:, 1], -way[:, 0]), axis=1) * -1.0  # it runs clockwise seen from +Z

    def height(self, y: float) -> float:
        """`s` where the front is `y` high."""
        front = [i for i in range(len(self.line)) if self.line[i, 0] < -0.9 and self.length[i] > 1.29]
        return float(np.interp(y, self.line[front, 1], self.length[front]))

    def at(self, s: float, z: float, lift: float = 0.0) -> Vec3:
        x, y = (float(np.interp(s, self.length, self.line[:, i])) for i in (0, 1))
        nx, ny = (float(np.interp(s, self.length, self.out[:, i])) for i in (0, 1))
        edge = max(0.0, self.ROUND - (self.half - abs(z)))
        inset = self.ROUND - math.sqrt(max(0.0, self.ROUND**2 - edge**2)) - lift
        bow = 0.07 * (1 - (z / self.half) ** 2) * max(0.0, min(1.0, (-x - 0.7) / 0.5))
        return (x - nx * inset - bow, y - ny * inset, z)

    def zs(self, low: float, high: float, n: int) -> list[float]:
        return [low + (high - low) * k / n for k in range(n + 1)]

    def patch(
        self,
        s0: float,
        s1: float,
        z0: float,
        z1: float,
        lift: float,
        corner: float = 0.0,
        n: int = 6,
        zs: Sequence[float] = (),
    ) -> list[list[Vec3]]:
        """A piece of the skin, `lift` off it, with round corners: a window, a line of paint."""
        rows: list[list[Vec3]] = []
        bend = [corner * (1 - math.cos(math.radians(15 * k))) for k in range(7)] if corner else [0.0]
        flat = [s0 + corner + (s1 - s0 - 2 * corner) * k / 5 for k in range(1, 5)]
        for s in (*(s0 + b for b in bend), *flat, *(s1 - b for b in reversed(bend))):
            near = max(0.0, corner - min(s - s0, s1 - s))
            cut = corner - math.sqrt(max(0.0, corner**2 - near**2))
            rows.append([self.at(s, z, lift) for z in (zs or self.zs(z0 + cut, z1 - cut, n))])
        return rows

    def body(self, n: int) -> tuple[list[float], list[float]]:
        """The places its skin is made at."""
        side = [self.ROUND * (1 - math.sin(math.radians(a))) for a in (90, 65, 40, 18, 0)]
        zs = [-self.half + d for d in side] + self.zs(-self.half + self.ROUND, self.half - self.ROUND, n)[1:-1]
        return [float(s) for s in self.length], [*zs, *(self.half - d for d in reversed(side))]


def _above(outline: Sequence[Vec2], y: float, keep: float) -> list[Vec2]:
    """The part of an outline above the line `y` (`keep` 1) or below it (-1)."""
    out: list[Vec2] = []
    for (ax, ay), (bx, by) in zip(outline, [*outline[1:], outline[0]], strict=True):
        if (ay - y) * keep >= 0:
            out.append((ax, ay))
        if (ay - y) * (by - y) < 0:
            out.append((ax + (bx - ax) * (y - ay) / (by - ay), y))
    return out


def _cab(rows: int) -> Callable[[Model], None]:
    """The cab for a van `rows` squares deep, with the head wall between it and the load."""

    def make(m: Model) -> None:
        wide = rows / 2 + WALL  # the box behind it
        cab = _Cab(rows / 2 + 0.03)  # a little narrower, so that the mudguards stay in line with the box
        w, across = cab.half, 2 + 2 * rows
        ss, zs = cab.body(across)
        waist = cab.height(WAIST)
        cut = min(range(len(ss)), key=lambda i: abs(ss[i] - waist))
        for skin, part in (("paint", ss[: cut + 1]), ("cream", ss[cut:])):
            _sheet(m.mesh(skin), [[cab.at(s, z) for z in zs] for s in part])
        side = [cab.at(s, w)[:2] for s in ss]
        for out in (-1.0, 1.0):
            for skin, keep in (("paint", -1.0), ("cream", 1.0)):
                pts: list[Vec3] = [(x, y, out * w) for x, y in _above(side, WAIST, keep)]
                m.mesh(skin).add_polygon(pts, normal=(0.0, 0.0, out))
        # The line of paint, round the front and along the sides.
        _sheet(
            m.mesh("stripe"),
            cab.patch(waist - 0.035, waist + 0.035, -w, w, 0.004, zs=zs),
        )
        # Glass in a rubber edge; a wide van has a post in the middle of its windscreen.
        s0, s1 = cab.height(WAIST + 0.09), cab.height(0.98)
        panes = [(-w + 0.11, w - 0.11)] if rows < 2 else [(-w + 0.11, -0.025), (0.025, w - 0.11)]
        for z0, z1 in panes:
            _sheet(
                m.mesh("rubber"),
                cab.patch(s0 - 0.02, s1 + 0.02, z0 - 0.02, z1 + 0.02, 0.003, 0.07, 2 + rows),
            )
            _sheet(m.mesh("glass"), cab.patch(s0, s1, z0, z1, 0.007, 0.055, 2 + rows))
            for k in (0.3, 0.75):  # wipers
                z = z0 + (z1 - z0) * k
                a, b = cab.at(s0 + 0.01, z, 0.014), cab.at(s0 + 0.24, z - 0.12, 0.014)
                m.mesh("rubber").add_capsule(a, b, 0.006, segments=4, rings=2)
        _cab_front(m, cab, rows)
        for out in (-1.0, 1.0):
            _cab_side(m, cab, out)
        # On the roof, where the player looks: the firm's badge, and the lamps.
        emboss(m, "body", armchair(), lying((-0.53, 1.082, 0), 0.6))
        lamps = [0.0] if rows < 2 else [-w * 0.6, 0.0, w * 0.6]
        for z in lamps:
            x, y, _ = cab.at(cab.length[-1] - 0.88, z)
            m.mesh("amber").add_sphere((x, y + 0.004, z), 0.034, scale=(1.3, 0.8, 1.3), segments=10, rings=6)
        # The head wall: rails and boards towards the load, paint towards the cab.
        turned: Callable[[MeshBuilder, MeshBuilder], None] = lambda onto, made: onto.merge(made, rotate_y=math.pi / 2)  # noqa: E731
        _lined(m, rows, turned, 2 * rows)
        m.box("paint", (-0.096, -0.36, -wide), (-0.045, WAIST, wide))
        m.box("cream", (-0.096, WAIST, -wide), (-0.045, HIGH - 0.05, wide))
        for z in (-1, 1):  # the corner posts that the sides meet
            low, high = sorted((z * rows / 2, z * wide))
            m.box("paint", (-0.045, -0.36, low), (0.0, WAIST, high))
            m.box("cream", (-0.045, WAIST, low), (0.0, HIGH - 0.05, high))
            m.box(
                "stripe",
                (-0.10, WAIST - 0.03, z * (rows / 2 + 0.05) - 0.048),
                (-0.002, WAIST + 0.04, z * (rows / 2 + 0.05) + 0.054),
            )
        m.box("aluminium", (-WALL, HIGH - 0.05, -wide), (0.0, HIGH, wide), 0.008)
        m.box("chassis", (-1.2, -0.42, -0.3 * rows), (0.0, -0.28, 0.3 * rows))
        _spin(m, ["wheel.near", "wheel.far"])

    return make


def _cab_front(m: Model, cab: _Cab, rows: int) -> None:
    w = cab.half
    bars = min(0.62 * w, 0.62)
    for k in range(4):
        s = cab.height(-0.06 + 0.075 * k)
        _sheet(m.mesh("chrome"), cab.patch(s - 0.014, s + 0.014, -bars, bars, 0.012, n=4 + rows))
    _sheet(m.mesh("chassis"), cab.patch(cab.height(-0.1), cab.height(0.21), -bars - 0.03, bars + 0.03, 0.004, 0.04, 4 + rows))  # fmt: skip
    for z in (-w + 0.17, w - 0.17):
        x, y, _ = cab.at(cab.height(0.08), z)
        m.mesh("chrome").add_cylinder((x, y, z), 0.088, 0.088, 0.05, segments=18, axis="x")
        m.mesh("headlight").add_sphere((x - 0.02, y, z), 0.074, scale=(0.55, 1, 1), segments=14, rings=8)
    # The bumper bends with the front, and stands far enough out to show from above.
    line = [cab.at(cab.height(-0.18), z, 0.075) for z in cab.zs(-w + 0.03, w - 0.03, 6 + 2 * rows)]
    profile = [(0.03, -0.06), (0.03, 0.06), (0.0, 0.075), (-0.03, 0.06), (-0.03, -0.06), (0.0, -0.075), (0.03, -0.06)]
    _sheet(m.mesh("cream"), [[(x + dx, y + dy, z) for dx, dy in profile] for x, y, z in line])
    for x, y, z in (line[0], line[-1]):
        m.mesh("cream").add_sphere((x, y, z), 0.03, scale=(1, 2.45, 1), segments=8, rings=6)


def _cab_side(m: Model, cab: _Cab, out: float) -> None:
    w = cab.half

    def slab(skin: str, outline: Sequence[Vec2], a: float, b: float) -> None:
        low, high = sorted((out * (w + a), out * (w + b)))
        m.mesh(skin).add_extruded_xy(outline, low, high)

    window = [(-0.2, WAIST + 0.1, 0.05), (-1.08, WAIST + 0.1, 0.06), (-0.86, 0.92, 0.07), (-0.2, 0.94, 0.05)]
    slab("rubber", rounded(window), -0.01, 0.003)
    middle = (-0.6, 0.7)
    slab(
        "glass",
        [(middle[0] + (x - middle[0]) * 0.95, middle[1] + (y - middle[1]) * 0.91) for x, y in rounded(window)],
        0,
        0.007,
    )
    slab("stripe", box2(-1.203, WAIST - 0.034, -0.1, WAIST + 0.04), -0.01, 0.004)
    for x in (-0.17, -0.7):  # the door's edges
        slab("chassis", box2(x - 0.004, -0.02, x + 0.004, WAIST - 0.03), -0.01, 0.002)
    slab("chrome", box2(-0.66, 0.27, -0.54, 0.295, 0.01), 0.0, 0.03)
    slab("aluminium", box2(-0.62, -0.28, -0.2, -0.24), -0.04, 0.06)  # the step
    x, y, r = -0.95, ROAD + TYRE, TYRE
    slab("chassis", oval(x, y, r + 0.03, n=20, a=0, b=180), -0.01, 0.004)
    guard = [*oval(x, y, r + 0.075, n=15, a=2, b=178), *reversed(oval(x, y, r + 0.035, n=15, a=2, b=178))]
    slab("stripe", guard, -0.02, 0.07)
    name = "wheel.near" if out > 0 else "wheel.far"
    m.node(name, (x, y, out * (w - 0.02)))
    _wheel(m, name, out)
    # The mirror reaches out over the dock, above everything there.
    foot: Vec3 = (-1.06, 0.62, out * (w - 0.02))
    head: Vec3 = (-1.12, 0.74, out * (w + 0.13))
    m.mesh("chassis").add_capsule(foot, head, 0.011, segments=6, rings=2)
    m.box("paint", (-1.15, 0.64, head[2] - 0.045), (-1.105, 0.86, head[2] + 0.045), 0.01)
    m.box("chrome", (-1.107, 0.655, head[2] - 0.036), (-1.1, 0.845, head[2] + 0.036))


SLATS = 12


def _shutter(rows: int) -> Callable[[Model], None]:
    """The rear frame and roll-up shutter for a van `rows` squares deep, as wide as the whole floor."""

    def make(m: Model) -> None:
        half, wide, box = rows / 2, rows / 2 + WALL, HIGH - 0.3
        for side in (-1, 1):
            low, high = sorted((side * half, side * wide))
            m.box("paint", (0.0, -0.36, low), (0.16, WAIST, high), 0.008)
            m.box("cream", (0.0, WAIST, low), (0.16, box, high), 0.008)
            m.box(
                "stripe",
                (0.002, WAIST - 0.03, low + 0.002 if side > 0 else low - 0.003),
                (0.164, WAIST + 0.04, high + 0.003 if side > 0 else high - 0.002),
            )
            inner = side * (half - 0.001)
            m.box(
                "aluminium",
                (0.03, 0.0, min(inner, inner + side * 0.03)),
                (0.13, box, max(inner, inner + side * 0.03)),
            )
            for y, skin in ((-0.12, "tail light"), (-0.24, "amber")):
                m.mesh("chrome").add_cylinder(
                    (0.163, y, side * (half + 0.05)), 0.045, 0.045, 0.012, segments=14, axis="x"
                )
                m.mesh(skin).add_sphere(
                    (0.166, y, side * (half + 0.05)), 0.037, scale=(0.5, 1, 1), segments=12, rings=6
                )
        # The box the shutter rolls into, round along its top so that the light runs down it.
        profile = rounded(
            [(0.0, box, 0), (0.2, box, 0.02), (0.2, HIGH - 0.03, 0.06), (0.13, HIGH, 0.05), (0.0, HIGH, 0)]
        )
        m.mesh("cream").add_extruded_xy(profile, -wide, wide)
        m.box("stripe", (0.196, box + 0.09, -wide + 0.03), (0.204, box + 0.15, wide - 0.03))
        for z in [0.0] if rows < 2 else [-half * 0.7, 0.0, half * 0.7]:
            m.mesh("tail light").add_sphere((0.12, HIGH, z), 0.03, scale=(1.2, 0.8, 1.6), segments=10, rings=6)
        # The sill at the doors, level with the floor, and a bumper.
        m.box("aluminium", (0.0, -0.05, -half), (0.16, -0.001, half), 0.004)
        for z in range(rows * 6):
            at = -half + (z + 0.5) / 6
            m.box("steel", (0.03, -0.004, at - 0.05), (0.13, 0.0, at + 0.05))
        m.box("paint", (0.0, -0.36, -half), (0.12, -0.05, half))
        m.box("rubber", (0.10, -0.40, -wide + 0.02), (0.2, -0.31, wide - 0.02), 0.012)
        m.node("shutter", (0.075, 0.0, 0.0))
        tall, shut, rest = box / SLATS, box, box + 0.14
        for k in range(SLATS):
            name = f"slat.{k}"
            m.node(name, (0.0, rest, 0.0), "shutter")
            skin = "paint" if k == 0 else "aluminium"
            m.mesh(skin, name).add_extruded_xy(
                [(-0.012, -tall / 2), (0.006, -tall / 2), (0.018, -tall * 0.25), (0.018, tall * 0.25), (0.006, tall / 2 - 0.002), (-0.012, tall / 2 - 0.002)],
                -half + 0.012,
                half - 0.012,
            )  # fmt: skip
        m.box("rubber", (-0.016, -tall / 2, -half + 0.012), (0.022, -tall / 2 + 0.02, half - 0.012), node="slat.0")
        m.mesh("chrome", "slat.0").add_tube(
            [(0.02, 0, -0.12), (0.045, 0, -0.1), (0.045, 0, 0.1), (0.02, 0, 0.12)], 0.009, segments=6
        )
        _roll(m, tall, shut, rest)

    return make


def _roll(m: Model, tall: float, shut: float, rest: float) -> None:
    """`roll`: the bottom slat leads and draws the others out of the box one by one; it lands, hops, and settles."""
    times = [i / 24 for i in range(37)]

    def lead(t: float) -> float:
        fall = (t / 1.0) ** 1.6
        if t < 1.0:
            return rest - (rest - tall / 2) * fall
        hop = (t - 1.0) / 0.26
        return tall / 2 + (
            0.05 * math.sin(math.pi * hop) if hop < 1 else 0.012 * abs(math.sin(math.pi * (hop - 1) * 1.1))
        )

    tracks: list[Track] = []
    for k in range(SLATS):
        ys = [min(rest, lead(t) + k * tall) for t in times]
        ys[-1] = tall * (k + 0.5)
        shake = [0.0 if y >= shut else 0.004 * math.sin(k * 2.4 + i * 2.1) * (1 - t / 1.5) for i, (t, y) in enumerate(zip(times, ys, strict=True))]  # fmt: skip
        tracks.append((f"slat.{k}", "translation", [(x, y, 0.0) for x, y in zip(shake, ys, strict=True)]))
    m.move("roll", times, tracks)


def _roof(emblem: bool) -> Callable[[Model], None]:
    def make(m: Model) -> None:
        m.box("cream", (-0.5, 0.0, -0.5), (0.5, 0.03, 0.5))
        for i in range(5):
            x = -0.4 + 0.2 * i
            if not emblem:
                m.box("cream", (x - 0.03, 0.03, -0.5), (x + 0.03, 0.045, 0.5), 0.007)
        if emblem:
            emboss(m, "body", armchair(), lying((0, 0.03, 0), 0.86))
        for x in (-0.5, 0.47):
            m.box("aluminium", (x, 0.03, -0.5), (x + 0.03, 0.036, 0.5))

    return make


# ---- the depot -------------------------------------------------------------------------------------------------------


def _slab_tile(seed: int) -> Callable[[Model], None]:
    def make(m: Model) -> None:
        inner = 0.5 - LINE
        made = MeshBuilder()
        made.add_beveled_box((0, -0.06, 0), (2 * inner, 0.12, 2 * inner), 0.004)
        made.uvs = [(u + seed * 0.37, v + seed * 0.61) for u, v in made.uvs]
        m.mesh("concrete").merge(made)
        # The van's floor is lined all round; the apron only marks where its squares meet, so the two cannot be mixed up.
        m.mesh("black").add_box((0, -0.066, 0), (1.0, 0.12, 1.0), faces=("py",))
        for sx in (-1, 1):
            for sz in (-1, 1):
                for a, b in ((0.13, 0.02), (0.02, 0.13)):
                    x, z = sx * (0.5 - a / 2), sz * (0.5 - b / 2)
                    m.mesh("gridline").add_box((x, 0.0005, z), (a, 0.002, b), faces=("py",))

    return make


def _yard(m: Model) -> None:
    m.box("asphalt", (-0.5, -0.08, -0.5), (0.5, 0.0, 0.5))


def _dock_edge(m: Model) -> None:
    """The lip of the dock: from the apron's edge (z = 0) towards the van, and down to the road."""
    deep = 0.34
    m.box("concrete", (-0.5, ROAD, -deep + 0.02), (0.5, -0.02, 0.0))
    m.box("steel", (-0.5, -0.09, -deep), (0.5, -0.004, 0.0), 0.006)
    m.mesh("hazard").add_box((0, -0.002, -0.17), (1.0, 0.004, 0.26))
    for k in range(5):
        x = -0.5 + 0.2 * k
        slant = [(x, -0.30), (x + 0.1, -0.30), (x + 0.2, -0.04), (x + 0.1, -0.04)]
        m.mesh("black").add_prism(slant, 0.0, 0.0015, cap_bottom=False)
    for x in (-0.25, 0.25):
        m.box("rubber", (x - 0.09, -0.5, -deep - 0.03), (x + 0.09, -0.12, -deep + 0.03), 0.015)


def _back_wall(m: Model) -> None:
    """Two metres of the depot's back wall: brick over a painted dado, and one high window that is a real hole, so a low
    sun behind it falls through the bars onto the floor."""
    low, high, thick, sill, head, w, arch = ROAD, 3.0, 0.24, 1.55, 2.65, 1.36, 0.3
    dado = 0.85
    m.mesh("dado").add_box((0, (low + dado) / 2, -thick / 2), (2.0, dado - low, thick))
    hole = Opening(1 - w / 2, sill - dado, 1 + w / 2, head - dado, arch_height=arch, arch_segments=12)
    m.mesh("brick").add_wall_with_openings((-1.0, dado, 0.0), 2.0, high - dado, thick, [hole])
    m.box("stone", (-1.0, dado, -0.02), (1.0, dado + 0.07, 0.03), 0.01)
    m.box("stone", (-1.0, high - 0.08, -thick - 0.02), (1.0, high, 0.05), 0.012)
    m.box("chassis", (-1.0, low, -0.02), (1.0, low + 0.16, 0.02), 0.006)

    # `kit.add_framed_window` leaves the top of an arch open above its pane, so this one is drawn here.
    def arched(inset: float) -> list[Vec2]:
        half, spring = w / 2 - inset, head - arch
        return [(-half, sill + inset), (half, sill + inset), *oval(0, spring, half, arch - inset, 17, 0, 180)]

    def arch_at(x: float) -> float:
        return head - arch + (arch - 0.03) * math.sqrt(1 - (x / (w / 2)) ** 2)

    outside, inside = arched(0.0), arched(0.055)
    for k in range(len(outside)):  # the frame, a piece at a time, as a ring is no plain outline
        n = (k + 1) % len(outside)
        m.mesh("frame").add_extruded_xy([outside[k], outside[n], inside[n], inside[k]], -0.17, -0.07)
    m.node("window")
    m.mesh("pane", "window").add_extruded_xy(arched(0.04), -0.125, -0.115)
    for k in (-1, 0, 1):
        x = k * w / 4
        m.box("frame", (x - 0.016, sill + 0.04, -0.15), (x + 0.016, arch_at(x), -0.09))
    for y in (sill + 0.38, sill + 0.76):
        m.box("frame", (-w / 2 + 0.04, y - 0.014, -0.146), (w / 2 - 0.04, y + 0.014, -0.094))
    m.box("stone", (-w / 2 - 0.07, sill - 0.07, -0.1), (w / 2 + 0.07, sill, 0.06), 0.012)
    ring = [
        *oval(0, head - arch, w / 2 + 0.1, arch + 0.1, 17, 0, 180),
        *reversed(oval(0, head - arch, w / 2, arch, 17, 0, 180)),
    ]
    m.mesh("stone").add_extruded_xy(ring, -0.02, 0.025)
    # Half a steel post at each end, so two sections side by side make a whole one.
    for side in (-1, 1):
        a, b = sorted((side * 1.0, side * 0.93))
        m.box("frame", (a, low, 0.0), (b, high - 0.08, 0.09))
        a, b = sorted((side * 1.0, side * 0.89))
        m.box("frame", (a, low, 0.09), (b, high - 0.08, 0.11))


def _dispatch(m: Model) -> None:
    """The big shutter button. It is read from above, so its picture is on its top: a shutter, and an arrow down."""
    m.mesh("chassis").add_lathe([(0, 0), (0.37, 0), (0.37, 0.03), (0.34, 0.06), (0, 0.06)], segments=32)
    m.mesh("steel").add_lathe([(0.30, 0.06), (0.27, 0.12), (0.27, 0.26), (0.31, 0.32)], segments=32)
    m.mesh("hazard").add_lathe(
        [(0.31, 0.32), (0.34, 0.34), (0.34, 0.40), (0.32, 0.42), (0.265, 0.42), (0.265, 0.36)], segments=36
    )
    for k in range(12):  # stripes round the collar
        a0 = 2 * math.pi * k / 12
        band = [*oval(0, 0, 0.326, n=4, a=math.degrees(a0), b=math.degrees(a0) + 15), *reversed(oval(0, 0, 0.268, n=4, a=math.degrees(a0) + 6, b=math.degrees(a0) + 21))]  # fmt: skip
        made = MeshBuilder()
        made.add_extruded_xy(band, 0.0, 0.003)
        lying((0, 0.4195, 0))(m.mesh("black"), made)
    m.mesh("ring").add_lathe([(0.262, 0.36), (0.262, 0.408), (0.248, 0.408), (0.248, 0.36)], segments=36)
    m.node("button", (0, 0.40, 0))
    dome = [(0.24, -0.06), (0.24, 0.045), (0.232, 0.068), (0.21, 0.082), (0.0, 0.086)]
    m.mesh("button", "button").add_lathe(dome, segments=40)
    frame = [(-0.13, -0.115), (-0.13, 0.125), (0.13, 0.125), (0.13, -0.115), (0.1, -0.115), (0.1, 0.095), (-0.1, 0.095), (-0.1, -0.115)]  # fmt: skip
    arrow = [(0.0, -0.135), (0.058, -0.07), (0.021, -0.07), (0.021, -0.01), (-0.021, -0.01), (-0.021, -0.07), (-0.058, -0.07)]  # fmt: skip
    icon: list[Layer] = [("symbol", frame, 0, 0.012), ("symbol", arrow, 0, 0.012)]
    icon += [("symbol", box2(-0.088, y, 0.088, y + 0.02), 0, 0.012) for y in (0.065, 0.035, 0.005)]
    emboss(m, "button", icon, lying((0, 0.081, 0), 1.12))
    times = [0.0, 0.05, 0.1, 0.16, 0.26, 0.34, 0.42, 0.5]
    downs = [0.0, 0.6, 1.0, 1.0, 0.45, 0.0, -0.08, 0.0]
    m.move("press", times, [("button", "translation", [(0.0, 0.40 - 0.05 * d, 0.0) for d in downs])])


# ---- the stops -------------------------------------------------------------------------------------------------------


def _theatre() -> tuple[list[Vec2], list[Layer]]:
    """A pediment, open curtains, and a laughing mask between them."""
    board = rounded([(-0.5, -0.5, 0.03), (0.5, -0.5, 0.03), (0.5, 0.26, 0.03), (0.0, 0.56, 0.02), (-0.5, 0.26, 0.03)])
    roof = [(-0.46, 0.25), (0.46, 0.25), (0.0, 0.525)]
    layers: list[Layer] = [("gold", roof, 0, 0.02), ("gold", box2(-0.47, 0.17, 0.47, 0.235), 0, 0.03)]
    layers += [("dark", oval(0, 0.335, 0.05, n=12), 0.02, 0.026)]
    for s in (-1.0, 1.0):
        drape = [(0.46, 0.17), (0.46, -0.46), (0.33, -0.46), (0.31, -0.25), (0.35, -0.12), (0.27, 0.02), (0.17, 0.17)]
        layers.append(("red", [(s * x, y) for x, y in drape], 0, 0.022))
        layers.append(("gold", [(s * x, y) for x, y in box2(0.3, -0.15, 0.46, -0.105, 0.01)], 0.022, 0.032))
    face = rounded(
        [(-0.21, 0.09, 0.05), (0.21, 0.09, 0.05), (0.2, -0.2, 0.12), (0.0, -0.42, 0.12), (-0.2, -0.2, 0.12)], 6
    )
    layers.append(("symbol", face, 0, 0.045))
    for s in (-1.0, 1.0):
        layers.append(
            (
                "dark",
                stroke([(s * 0.1 + p, q) for p, q in oval(0, -0.075, 0.055, 0.05, 9, 15, 165)], 0.032),
                0.045,
                0.052,
            )
        )
    grin = [*oval(0, -0.19, 0.13, 0.13, 13, 180, 360), *reversed(oval(0, -0.19, 0.13, 0.03, 9, 180, 360))]
    layers.append(("dark", grin, 0.045, 0.052))
    return board, layers


def _bakery() -> tuple[list[Vec2], list[Layer]]:
    """A striped awning over a warm loaf."""
    board = rounded([(-0.46, -0.5, 0.06), (0.46, -0.5, 0.06), (0.46, 0.2, 0.0), (0.53, 0.2, 0.03), (0.42, 0.5, 0.05), (-0.42, 0.5, 0.05), (-0.53, 0.2, 0.03), (-0.46, 0.2, 0.0)])  # fmt: skip
    layers: list[Layer] = []
    for k in range(5):
        x0, x1 = -0.5 + 0.2 * k, -0.3 + 0.2 * k
        top0, top1 = x0 * 0.8, x1 * 0.8
        flap = [
            (x0, 0.2),
            *oval((x0 + x1) / 2, 0.2, 0.1, 0.075, 9, 180, 360)[1:-1],
            (x1, 0.2),
            (top1, 0.46),
            (top0, 0.46),
        ]
        layers.append(("red" if k % 2 == 0 else "symbol", flap, 0, 0.045))
    loaf = rounded([(-0.36, -0.36, 0.08), (0.36, -0.36, 0.08), (0.39, -0.14, 0.14), (0.22, -0.02, 0.14), (-0.22, -0.02, 0.14), (-0.39, -0.14, 0.14)], 6)  # fmt: skip
    layers.append(("crust", loaf, 0, 0.05))
    for x in (-0.2, 0.0, 0.2):
        cut = rounded(
            [(x - 0.075, -0.27, 0.02), (x - 0.025, -0.27, 0.02), (x + 0.075, -0.09, 0.02), (x + 0.025, -0.09, 0.02)]
        )
        layers.append(("crumb", cut, 0.05, 0.058))
    for x in (-0.13, 0.13):
        curl = [(x + 0.025 * math.sin(t * 2 * math.pi), 0.005 + 0.10 * t) for t in (k / 8 for k in range(9))]
        layers.append(("symbol", stroke(curl, 0.028), 0, 0.02))
    layers.append(("dark", box2(-0.4, -0.425, 0.4, -0.385, 0.015), 0, 0.03))
    return board, layers


def _school() -> tuple[list[Vec2], list[Layer]]:
    """A schoolhouse with a bell in its tower."""
    board = rounded([(-0.5, -0.5, 0.05), (0.5, -0.5, 0.05), (0.5, 0.12, 0.05), (0.2, 0.28, 0.03), (0.2, 0.42, 0.03), (0.0, 0.56, 0.03), (-0.2, 0.42, 0.03), (-0.2, 0.28, 0.03), (-0.5, 0.12, 0.05)])  # fmt: skip
    layers: list[Layer] = [
        ("brickwork", box2(-0.38, -0.42, 0.38, 0.0), 0, 0.025),
        ("slate", [(-0.45, -0.01), (0.45, -0.01), (0.31, 0.15), (-0.31, 0.15)], 0, 0.035),
        ("symbol", box2(-0.135, -0.42, 0.135, 0.33), 0, 0.045),
        ("slate", [(-0.175, 0.32), (0.175, 0.32), (0.0, 0.5)], 0, 0.055),
        ("dark", box2(-0.095, 0.09, 0.095, 0.3, 0.09), 0.045, 0.049),
        ("gold", [*rounded([(-0.08, 0.125, 0.01), (0.08, 0.125, 0.01), (0.05, 0.17, 0.01), (0.045, 0.25, 0.04), (-0.045, 0.25, 0.04), (-0.05, 0.17, 0.01)])], 0.049, 0.062),
        ("gold", oval(0, 0.115, 0.022, n=10), 0.049, 0.058),
        ("slate", rounded([(-0.075, -0.42, 0), (0.075, -0.42, 0), (0.075, -0.17, 0.07), (-0.075, -0.17, 0.07)]), 0.045, 0.052),
        ("dark", box2(-0.46, -0.45, 0.46, -0.415), 0, 0.03),
    ]  # fmt: skip
    layers.append(("slate", oval(0, -0.04, 0.062, n=16), 0.045, 0.052))
    layers.append(("symbol", oval(0, -0.04, 0.048, n=16), 0.052, 0.055))
    layers.append(("dark", stroke([(0.0, -0.005), (0.0, -0.04), (0.026, -0.04)], 0.012), 0.055, 0.058))
    for x in (-0.255, 0.255):
        layers.append(("symbol", box2(x - 0.075, -0.3, x + 0.075, -0.09), 0.025, 0.035))
        layers += [
            ("slate", box2(x + a, y, x + a + 0.055, y + 0.085), 0.035, 0.038)
            for a in (-0.062, 0.007)
            for y in (-0.288, -0.187)
        ]
    return board, layers


STOPS: dict[str, tuple[Callable[[], tuple[list[Vec2], list[Layer]]], str]] = {
    "theatre": (_theatre, "#5b2a50"),
    "bakery": (_bakery, "#3f7f86"),
    "school": (_school, "#8cc3cf"),
}


def _grown(outline: Sequence[Vec2], by: float) -> list[Vec2]:
    """An outline moved outwards by `by`: a frame round a board."""
    n, out = len(outline), list[Vec2]()
    for i, (x, y) in enumerate(outline):
        (ax, ay), (bx, by_) = outline[i - 1], outline[(i + 1) % n]
        a, b = np.array([y - ay, ax - x]), np.array([by_ - y, x - bx])
        a, b = a / max(np.linalg.norm(a), 1e-9), b / max(np.linalg.norm(b), 1e-9)
        way = a + b
        way = way / max(float(way @ a), 0.35)
        out.append((x + by * float(way[0]), y + by * float(way[1])))
    return out


def _sign(stop: str) -> Callable[[Model], None]:
    """A stop's board on an easel, leaning well back so that it reads from above. The board has the building's outline."""

    def make(m: Model) -> None:
        draw, colour = STOPS[stop]
        board, picture = draw()
        lean, size = math.radians(48), 0.78
        turn: Quat = (-math.sin(lean / 2), 0.0, 0.0, math.cos(lean / 2))
        m.scene.define_material(MaterialSpec("board", colour, 0.0, SKINS["board"].rough))
        m.node("board", (0.0, 0.42, 0.0), turn=turn)
        place = upright((0, 0, 0), size)
        emboss(m, "board", [("wood", _grown(board, 0.045), -0.035, 0.012), ("board", board, 0.0, 0.014)], place)
        emboss(m, "board", [(s, o, a + 0.013, b + 0.014) for s, o, a, b in picture], place)
        for x in (-0.24, 0.24):  # the easel: two legs in front of the board's foot, one behind
            m.mesh("wood").add_capsule((x, 0.02, 0.36), (x * 0.55, 0.62, -0.26), 0.018, segments=6, rings=2)
        m.mesh("wood").add_capsule((0, 0.02, -0.38), (0, 0.62, -0.27), 0.018, segments=6, rings=2)
        m.box("wood", (-0.3, 0.08, 0.27), (0.3, 0.12, 0.34), 0.008)

    return make


def _tag(stop: str) -> Callable[[Model], None]:
    """The same picture on a brass plate, to lie on a piece of cargo: 0.34 m across, and 2 cm thick."""

    def make(m: Model) -> None:
        draw, colour = STOPS[stop]
        _, picture = draw()
        m.scene.define_material(MaterialSpec("board", colour, 0.0, SKINS["board"].rough))
        m.mesh("brass").add_lathe(
            [(0.17, 0), (0.17, 0.010), (0.164, 0.014), (0.152, 0.014), (0.150, 0.008)], segments=36
        )
        m.mesh("board").add_lathe([(0.152, 0.008), (0, 0.008)], segments=36)
        flat = [(s, o, a * 0.2, b * 0.2 + 0.0005) for s, o, a, b in picture]
        emboss(m, "body", flat, lying((0, 0.008, 0), 0.232))

    return make


# ---- what the loader uses --------------------------------------------------------------------------------------------


# ---- the old works ---------------------------------------------------------------------------------------------------
# Each stands on the floor at its own 0, with its back to +X, where the wall is, and reaches toward -X into the room.


def _jib_crane(m: Model) -> None:
    """A workshop jib crane: a post by the wall, an arm 2.2 m out at 3 m, a trolley, a chain and a hook."""
    m.box("works iron", (-0.3, 0.0, -0.3), (0.3, 0.08, 0.3), 0.01)
    m.mesh("works yellow").add_cylinder((0, 1.65, 0), 0.13, 0.13, 3.2, segments=16)
    m.box("works yellow", (-2.25, 3.0, -0.07), (0.15, 3.2, 0.07), 0.02)
    m.mesh("works yellow").add_tube([(-0.05, 2.1, 0.0), (-1.3, 3.0, 0.0)], 0.05, segments=8)
    m.box("works iron", (-1.85, 2.84, -0.11), (-1.55, 3.0, 0.11), 0.02)
    for link in range(18):
        y = 2.8 - link * 0.085
        across = (0.028, 0.0, 0.0) if link % 2 else (0.0, 0.0, 0.028)
        ring = [(-1.7, y, 0.0), (-1.7 + across[0], y - 0.05, across[2]), (-1.7, y - 0.1, 0.0)]
        ring += [(-1.7 - across[0], y - 0.05, -across[2]), (-1.7, y, 0.0)]
        m.mesh("works iron").add_tube(ring, 0.009, segments=6)
    m.box("rust", (-1.79, 1.14, -0.07), (-1.61, 1.3, 0.07), 0.02)
    hook = [(-1.7, 1.14, 0.0), (-1.7, 1.02, 0.0), (-1.62, 0.95, 0.0), (-1.66, 0.86, 0.0), (-1.77, 0.9, 0.0)]
    m.mesh("works iron").add_tube([*hook, (-1.79, 0.97, 0.0)], 0.025, segments=8)


def _lathe(m: Model) -> None:
    """An engine lathe 2.1 m long, along Z: two cast legs, the bed, headstock, chuck, tool post and tailstock."""
    for z in (-0.85, 0.85):
        m.box("works green", (-0.3, 0.0, z - 0.17), (0.3, 0.72, z + 0.17), 0.05)
    m.box("works iron", (-0.2, 0.72, -1.05), (0.2, 0.86, 1.05), 0.02)
    m.box("works green", (-0.27, 0.86, -1.05), (0.27, 1.32, -0.55), 0.08)
    m.mesh("works iron").add_cylinder((0, 1.1, -0.48), 0.18, 0.18, 0.14, segments=24, axis="z")
    m.mesh("rust").add_cylinder((0, 1.1, 0.05), 0.055, 0.055, 0.95, segments=14, axis="z")
    m.box("works iron", (-0.3, 0.86, -0.02), (0.08, 0.98, 0.3), 0.02)
    m.box("works green", (-0.14, 0.98, 0.05), (0.04, 1.12, 0.23), 0.02)
    m.box("works green", (-0.17, 0.86, 0.55), (0.17, 1.2, 0.95), 0.06)
    for x, y, z, r in ((-0.33, 0.72, 0.15, 0.11), (-0.06, 1.1, 1.04, 0.13), (-0.3, 1.1, -0.8, 0.09)):
        axis = "z" if z > 1 else "x"
        m.mesh("works iron").add_cylinder((x, y, z), r, r, 0.035, segments=20, axis=axis)
    m.mesh("rust").add_cylinder((-0.23, 0.6, 0.0), 0.02, 0.02, 1.7, segments=8, axis="z")


def _pillar_drill(m: Model) -> None:
    """A pillar drill 2.1 m tall: foot, column, table with its crank, motor, belt cover and spindle."""
    m.box("works iron", (-0.42, 0.0, -0.3), (0.28, 0.12, 0.3), 0.03)
    m.mesh("works iron").add_cylinder((0.08, 1.02, 0), 0.075, 0.075, 1.8, segments=16)
    m.mesh("works iron").add_cylinder((-0.24, 0.95, 0), 0.26, 0.26, 0.07, segments=28)
    m.box("works green", (-0.24, 0.86, -0.08), (0.18, 0.93, 0.08), 0.02)
    m.box("works green", (-0.45, 1.66, -0.17), (0.3, 2.08, 0.17), 0.09)
    m.mesh("works green").add_cylinder((0.34, 1.84, 0), 0.15, 0.15, 0.3, segments=20)
    m.mesh("rust").add_cylinder((-0.3, 1.52, 0), 0.06, 0.06, 0.3, segments=14)
    m.mesh("works iron").add_cylinder((-0.3, 1.27, 0), 0.014, 0.014, 0.24, segments=8)
    for turn in (0.0, 2.1, 4.2):
        end = (-0.22, 1.78 + 0.22 * math.cos(turn), 0.19 + 0.12 * math.sin(turn))
        m.mesh("works iron").add_tube([(-0.22, 1.78, 0.19), end], 0.012, segments=6)
        m.mesh("rust").add_capsule(end, (end[0], end[1], end[2] + 0.03), 0.028, segments=8, rings=3)


def _boiler(m: Model) -> None:
    """A riveted upright boiler with a fire door, a gauge and a flue that goes up and into the wall."""
    m.box("works iron", (-0.6, 0.0, -0.6), (0.6, 0.14, 0.6), 0.03)
    dome = [(0.0, 0.14), (0.52, 0.14), (0.52, 1.75), (0.47, 1.9), (0.3, 2.02), (0.0, 2.08)]
    m.mesh("rust").add_lathe(dome, segments=32)
    for y in (0.3, 1.0, 1.7):
        band = [(0.52, y - 0.04), (0.545, y - 0.04), (0.545, y + 0.04), (0.52, y + 0.04)]
        m.mesh("works iron").add_lathe(band, segments=32)
        for k in range(20):
            a = math.tau * k / 20
            at = (0.545 * math.cos(a), y, 0.545 * math.sin(a))
            m.mesh("works iron").add_capsule(at, (at[0] * 1.02, y, at[2] * 1.02), 0.018, segments=6, rings=2)
    m.box("works iron", (-0.6, 0.45, -0.2), (-0.48, 0.82, 0.2), 0.04)
    m.mesh("brass").add_cylinder((-0.55, 1.35, 0.14), 0.11, 0.11, 0.06, segments=20, axis="x")
    m.mesh("headlight").add_cylinder((-0.585, 1.35, 0.14), 0.085, 0.085, 0.012, segments=20, axis="x")
    m.mesh("brass").add_tube([(-0.5, 0.9, -0.3), (-0.62, 0.9, -0.3), (-0.62, 1.6, -0.3), (-0.42, 1.6, -0.3)], 0.03)
    m.mesh("works iron").add_tube([(0.0, 2.0, 0.0), (0.0, 2.75, 0.0), (0.12, 2.95, 0.0), (0.75, 2.95, 0.0)], 0.13)


def _gears(m: Model) -> None:
    """Old cogs taken off something big: two lying in a stack and one leaning, with their teeth."""
    for at, radius, lean in (
        ((0.0, 0.07, 0.0), 0.46, False),
        ((0.05, 0.2, 0.06), 0.3, False),
        ((0.3, 0.36, -0.55), 0.34, True),
    ):
        axis = "x" if lean else "y"
        m.mesh("rust").add_cylinder(at, radius, radius, 0.1, segments=28, axis=axis)
        m.mesh("works iron").add_cylinder(at, radius * 0.24, radius * 0.24, 0.16, segments=14, axis=axis)
        for k in range(14):
            a = math.tau * k / 14
            u, w = (radius + 0.025) * math.cos(a), (radius + 0.025) * math.sin(a)
            x, y, z = (at[0], at[1] + u, at[2] + w) if lean else (at[0] + u, at[1], at[2] + w)
            m.box("rust", (x - 0.045, y - 0.045, z - 0.045), (x + 0.045, y + 0.045, z + 0.045), 0.01)


def _trolley(m: Model) -> None:
    """A removal man's flat trolley, 0.92 by 0.64: carpet on its bed, a push bar at its -X end."""
    m.box("wood", (-0.46, 0.17, -0.32), (0.46, 0.215, 0.32), 0.01)
    for z in (-0.2, 0.0, 0.2):
        m.box("carpet", (-0.4, 0.213, z - 0.075), (0.43, 0.228, z + 0.075), 0.006)
    m.box("rubber", (-0.475, 0.165, -0.335), (-0.45, 0.22, 0.335), 0.006)
    m.box("rubber", (0.45, 0.165, -0.335), (0.475, 0.22, 0.335), 0.006)
    bar: list[Vec3] = [(-0.43, 0.2, -0.24), (-0.47, 0.82, -0.24), (-0.5, 0.9, -0.2), (-0.5, 0.9, 0.2), (-0.47, 0.82, 0.24), (-0.43, 0.2, 0.24)]  # fmt: skip
    m.mesh("paint").add_tube(bar, 0.018, segments=8)
    m.mesh("rubber").add_cylinder((-0.5, 0.9, 0), 0.025, 0.025, 0.3, segments=10, axis="z")
    m.mesh("paint").add_capsule((-0.452, 0.52, -0.24), (-0.452, 0.52, 0.24), 0.013, segments=6, rings=2)
    names: list[str] = []
    for x in (-0.33, 0.33):
        for z in (-0.24, 0.24):
            m.box("steel", (x - 0.035, 0.1, z - 0.032), (x + 0.035, 0.17, z - 0.024))
            m.box("steel", (x - 0.035, 0.1, z + 0.024), (x + 0.035, 0.17, z + 0.032))
            name = f"wheel.{len(names)}"
            m.node(name, (x, 0.075, z))
            made = [(0, -0.022), (0.066, -0.022), (0.075, -0.014), (0.075, 0.014), (0.066, 0.022), (0, 0.022)]
            m.mesh("tyre", name).add_lathe(made, segments=16, axis="z")
            m.mesh("hub", name).add_lathe(
                [(0.0, -0.026), (0.03, -0.026), (0.03, 0.026), (0, 0.026)], segments=6, axis="z"
            )
            names.append(name)
    _spin(m, names)


def _hoist(m: Model) -> None:
    """A small electric hoist, to hang over the van: its hook at rest is at 0, and goes down 1.2 m."""
    m.box("paint", (-0.2, 0.62, -0.13), (0.2, 0.86, 0.13), 0.03)
    m.mesh("aluminium").add_cylinder((0.26, 0.74, 0), 0.1, 0.1, 0.14, segments=20, axis="x")
    m.mesh("aluminium").add_cylinder((-0.25, 0.74, 0), 0.085, 0.085, 0.12, segments=20, axis="x")
    m.box("stripe", (-0.205, 0.70, -0.134), (0.205, 0.75, 0.134), 0.01)
    emboss(m, "body", armchair(), lying((0, 0.858, 0), 0.2))
    for x in (-0.13, 0.13):
        for z in (-0.085, 0.085):
            m.mesh("steel").add_cylinder((x, 0.93, z), 0.045, 0.045, 0.03, segments=14, axis="z")
        m.box("steel", (x - 0.03, 0.84, -0.11), (x + 0.03, 0.95, -0.1))
        m.box("steel", (x - 0.03, 0.84, 0.1), (x + 0.03, 0.95, 0.11))
    m.node("cable", (0, 0.62, 0))
    for x in (-0.03, 0.03):
        m.mesh("chassis", "cable").add_cylinder((x, -0.18, 0), 0.007, 0.007, 0.36, segments=6)
    m.node("hook", (0, 0.0, 0))
    m.box("hazard", (-0.07, 0.17, -0.035), (0.07, 0.28, 0.035), 0.015, "hook")
    m.mesh("steel", "hook").add_cylinder((0, 0.225, 0), 0.03, 0.03, 0.085, segments=12, axis="z")
    curve = [(0.0, 0.17, 0.0), (0.0, 0.13, 0.0)]
    curve += [
        (0.052 * math.sin(a), 0.066 + 0.052 * math.cos(a), 0.0) for a in (math.radians(20 + 30 * k) for k in range(9))
    ]
    m.mesh("steel", "hook").add_tube(curve, 0.014, segments=8)
    times = [i / 10 for i in range(16)]
    down = [1.2 * (t / 1.5) ** 2 * (3 - 2 * t / 1.5) for t in times]
    hook: Track = ("hook", "translation", [(0.0, -d, 0.0) for d in down])
    m.move("lower", times, [hook, ("cable", "scale", [(1.0, (0.36 + d) / 0.36, 1.0) for d in down])])


# ---- the list --------------------------------------------------------------------------------------------------------

Maker = Callable[[Model], None]
MODELS: dict[str, tuple[Maker, str, str]] = {
    **{f"van-cab-{r}": (_cab(r), "vehicle", "van animated") for r in (1, 2, 3)},
    "van-floor": (_floor_tile(0), "vehicle", "van tile"),
    "van-floor-b": (_floor_tile(1), "vehicle", "van tile"),
    "van-floor-c": (_floor_tile(2), "vehicle", "van tile"),
    "van-wall": (_near_wall(False), "vehicle", "van tile"),
    "van-wall-arch": (_near_wall(True), "vehicle", "van tile"),
    "van-wall-far": (_far_wall(), "vehicle", "van tile"),
    "van-wall-far-blanket": (_far_wall(blanket=True), "vehicle", "van tile"),
    "van-wall-far-arch": (_far_wall(arch=True), "vehicle", "van tile"),
    **{f"van-shutter-{r}": (_shutter(r), "vehicle", "van animated") for r in (1, 2, 3)},
    "van-roof": (_roof(False), "vehicle", "van tile"),
    "van-roof-emblem": (_roof(True), "vehicle", "van tile"),
    "van-wheel": (_road_wheel, "vehicle", "van animated"),
    "apron-tile": (_slab_tile(0), "building", "depot tile"),
    "apron-tile-b": (_slab_tile(1), "building", "depot tile"),
    "apron-tile-c": (_slab_tile(2), "building", "depot tile"),
    "yard-tile": (_yard, "building", "depot tile"),
    "dock-edge": (_dock_edge, "building", "depot tile"),
    "depot-wall": (_back_wall, "building", "depot"),
    "dispatch-button": (_dispatch, "tool device", "depot animated"),
    **{f"sign-{s}": (_sign(s), "tool device", f"depot sign {s}") for s in STOPS},
    **{f"tag-{s}": (_tag(s), "tool device", f"depot sign {s}") for s in STOPS},
    "works-crane": (_jib_crane, "building", "depot"),
    "works-lathe": (_lathe, "building", "depot"),
    "works-drill": (_pillar_drill, "building", "depot"),
    "works-boiler": (_boiler, "building", "depot"),
    "works-gears": (_gears, "building", "depot"),
    "depot-trolley": (_trolley, "tool device", "depot animated"),
    "depot-hoist": (_hoist, "tool device", "depot animated"),
}


# What may be painted: a part's name, and the materials that change with it. Only those a model has are listed.
PAINTED: dict[str, tuple[str, ...]] = {
    "paint": ("paint", "mark"),
    "cream": ("cream",),
    "stripe": ("stripe", "hub"),
    "gridline": ("gridline",),
    "blanket": ("blanket",),
    "board": ("board",),
    "button": ("button",),
    "symbol": ("symbol",),
    "carpet": ("carpet",),
    "dado": ("dado",),
    "frame": ("frame",),
    "hazard": ("hazard",),
    "trim": ("aluminium",),
    "rail": ("rail",),
    "lining": ("lining",),
    "chassis": ("chassis",),
    "floor": ("floor",),
    "brick": ("brick", "brickwork"),
    "stone": ("stone",),
    "wood": ("wood",),
    "apron": ("concrete",),
    "yard": ("asphalt",),
    "machine": ("works green",),
    "jib": ("works yellow",),
    "rust": ("rust",),
}


def _made(stem: str) -> Model:
    m = Model(seed=7)
    MODELS[stem][0](m)
    return m


def _parts(stem: str) -> list[dict[str, Any]]:
    scene = _made(stem).scene
    out: list[dict[str, Any]] = []
    for part, materials in PAINTED.items():
        here = [n for n in materials if scene.has_material(n)]
        if here:
            entry = {"id": part, "default": scene.material(here[0]).colour, "any_colour": True, "materials": here}
            if not SKINS[here[0]].tinted:  # its colour is in its picture: the whole of it is the patch
                entry["swatches"] = [[0.0, 0.0, 1.0, 1.0]]
            out.append(entry)
    if out:
        out[0]["main"] = True
    return out


def _entries() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for stem, (_, category, tags) in MODELS.items():
        entry: dict[str, Any] = {
            "name": "freight shift",
            "variant": stem,
            "file": f"freight-{stem}",
            "category": category,
        }
        entry["tags"] = f"freight {tags}"
        if parts := _parts(stem):
            entry["parts"] = parts
        out.append(entry)
    return out


ENTRIES: list[dict[str, Any]] = _entries()


def build(file_stem: str, path: Path) -> int:
    """Writes the model `freight-<stem>` to `path` and returns how many triangles it has."""
    return _made(file_stem.removeprefix("freight-")).write(path)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for made in ENTRIES:
        to = folder / f"{made['file']}.glb"
        triangles = build(made["file"], to)
        print(f"{made['file']:32} {triangles:6} tris {to.stat().st_size / 1024:6.0f} KB")
