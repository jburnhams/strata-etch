"""The parts a living hedge is made of, each its own model with its own clips, forming the `hedge` pack.

One detailed master each: the library makes the lighter levels (`model3d.detail`), which only thins closed solids
without UVs, so every blade has two faces that meet round its rim. Each leaf sprig faces +y from a pivot at its stalk.
Butterflies and
hedgehogs are not here: the library has them already."""

from __future__ import annotations

import json
import math
import random
import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from strata_python.files import write_text_atomic
from strata_python.film_looks import linear_to_srgb
from strata_python.model3d import gltf
from strata_python.model3d.builder import MaterialSpec, SceneBuilder

Vec = tuple[float, float, float]
# One value a keyframe: a turn in radians about an axis, a move in metres, or a size.
Pose = Callable[[float], Vec | tuple[float, float, float, float]]

HEDGE_PACK_MANIFEST = Path(__file__).resolve().parent.parent / "solid" / "packs" / "hedge.toml"
STEPS = 24


@dataclass(frozen=True)
class Track:
    node: str
    path: str  # "rotation", "translation" or "scale"
    pose: Pose  # of the time through the clip, 0..1; the first and last agree, so it loops


@dataclass(frozen=True)
class Clip:
    name: str
    seconds: float
    tracks: tuple[Track, ...]


def turn(axis: Vec, angle: float) -> tuple[float, float, float, float]:
    s = math.sin(angle / 2)
    return (axis[0] * s, axis[1] * s, axis[2] * s, math.cos(angle / 2))


def swing(node: str, axis: Vec, size: float, *, beats: int = 1, lag: float = 0.0) -> Track:
    return Track(node, "rotation", lambda t: turn(axis, size * math.sin(2 * math.pi * (beats * t + lag))))


Tone = tuple[float, float, float]  # what a material's colour is multiplied by at one corner, 0..1


class Canvas(SceneBuilder):
    """A scene that also keeps the tone of each corner, which the builder has no place for."""

    def __init__(self) -> None:
        super().__init__()
        self.tones: dict[tuple[str, str, tuple[int, int, int]], Tone] = {}

    def tone(self, node: str, material: str, at: Vec, tone: Tone) -> None:
        self.tones[node, material, _key(at)] = tone


def _key(at: Sequence[float]) -> tuple[int, int, int]:
    return (round(at[0] * 2e4), round(at[1] * 2e4), round(at[2] * 2e4))


def add_colours(glb: bytes, scene: Canvas, ambient: Callable[[Vec], float]) -> bytes:
    """Vertex colours for every shape: the tones the scene kept, or else lighter on top than underneath, all darkened by
    `ambient` where one part shades another."""
    doc, rest = gltf.split_glb(glb)
    binary = bytearray(rest[: doc["buffers"][0]["byteLength"]])
    views = cast("list[dict[str, Any]]", doc["bufferViews"])
    accessors = cast("list[dict[str, Any]]", doc["accessors"])

    def read(index: int) -> list[Vec]:
        accessor = accessors[index]
        view = views[cast("int", accessor["bufferView"])]
        start = cast("int", view.get("byteOffset", 0)) + cast("int", accessor.get("byteOffset", 0))
        stride = cast("int", view.get("byteStride", 12))
        count = cast("int", accessor["count"])
        return [struct.unpack_from("<3f", binary, start + i * stride) for i in range(count)]

    for node in doc["nodes"]:
        if "mesh" not in node:
            continue
        for primitive in doc["meshes"][node["mesh"]]["primitives"]:
            material = doc["materials"][primitive["material"]]["name"]
            places = read(primitive["attributes"]["POSITION"])
            normals = read(primitive["attributes"]["NORMAL"])
            flat: list[float] = []
            for at, normal in zip(places, normals, strict=True):
                light = 0.86 + 0.14 * normal[1]
                tone = scene.tones.get((node["name"], material, _key(at)), (light, light, light))
                shade = ambient(at)
                flat.extend(min(1.0, max(0.0, t * shade)) for t in tone)
            views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(flat) * 4})
            binary.extend(struct.pack(f"<{len(flat)}f", *flat))
            accessors.append(
                {"bufferView": len(views) - 1, "componentType": 5126, "count": len(places), "type": "VEC3"}
            )
            primitive["attributes"]["COLOR_0"] = len(accessors) - 1
    doc["buffers"][0]["byteLength"] = len(binary)
    return gltf.join_glb(doc, bytes(binary))


def add_clips(glb: bytes, clips: Sequence[Clip]) -> bytes:
    """Named keyframe clips appended to a GLB; the scene builder itself only makes a `move` clip from physics joints."""
    doc, rest = gltf.split_glb(glb)
    binary = bytearray(rest[: doc["buffers"][0]["byteLength"]])
    nodes = {n["name"]: i for i, n in enumerate(doc["nodes"])}
    views = cast("list[dict[str, Any]]", doc["bufferViews"])
    accessors = cast("list[dict[str, Any]]", doc["accessors"])

    def keep(rows: Sequence[Sequence[float]], kind: str, *, bounds: bool = False) -> int:
        flat = [v for row in rows for v in row]
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(flat) * 4})
        binary.extend(struct.pack(f"<{len(flat)}f", *flat))
        accessor: dict[str, Any] = {
            "bufferView": len(views) - 1,
            "componentType": 5126,
            "count": len(rows),
            "type": kind,
        }
        if bounds:
            accessor |= {"min": [min(flat)], "max": [max(flat)]}
        accessors.append(accessor)
        return len(accessors) - 1

    for mesh in doc["meshes"]:  # no part has a texture, and the library only makes lighter copies of one without UVs
        for primitive in mesh["primitives"]:
            primitive["attributes"].pop("TEXCOORD_0", None)

    animations: list[dict[str, Any]] = []
    for clip in clips:
        times = keep([(clip.seconds * i / STEPS,) for i in range(STEPS + 1)], "SCALAR", bounds=True)
        samplers: list[dict[str, Any]] = []
        channels: list[dict[str, Any]] = []
        for track in clip.tracks:
            values = [track.pose(i / STEPS) for i in range(STEPS + 1)]
            output = keep(values, "VEC4" if track.path == "rotation" else "VEC3")
            samplers.append({"input": times, "output": output, "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": nodes[track.node], "path": track.path}})
        animations.append({"name": clip.name, "channels": channels, "samplers": samplers})
    doc["animations"] = animations
    doc["buffers"][0]["byteLength"] = len(binary)
    return gltf.join_glb(doc, bytes(binary))


def _add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a: Vec, s: float) -> Vec:
    return (a[0] * s, a[1] * s, a[2] * s)


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a: Vec) -> Vec:
    return _mul(a, 1 / (math.hypot(*a) or 1.0))


def _sheet(
    scene: Canvas,
    node: str,
    material: str,
    rows: Sequence[Sequence[Vec]],
    *,
    wrap: bool = False,
    tones: Sequence[Sequence[Tone]] = (),
) -> None:
    """A surface through rows of points, shaded smooth: the normal at a point is that of all the faces that meet there.
    `wrap` joins the last point of each row to its first, for a closed body."""
    for row, shades in zip(rows, tones, strict=False):
        for at, tone in zip(row, shades, strict=True):
            scene.tone(node, material, at, tone)
    width = len(rows[0])
    cells = [(i, j) for i in range(len(rows) - 1) for j in range(width if wrap else width - 1)]
    faces = [
        face
        for i, j in cells
        for face in (
            ((i, j), (i + 1, j), (i + 1, (j + 1) % width)),
            ((i, j), (i + 1, (j + 1) % width), (i, (j + 1) % width)),
        )
    ]
    sums: dict[tuple[int, int], Vec] = {}
    for face in faces:
        a, b, c = (rows[i][j] for i, j in face)
        n = _cross(_sub(b, a), _sub(c, a))  # its length is twice the area, so larger faces count for more
        for at in face:
            sums[at] = _add(sums.get(at, (0.0, 0.0, 0.0)), n)
    mesh = scene.mesh(node, material)
    for face in faces:
        a, b, c = (rows[i][j] for i, j in face)
        if math.hypot(*_cross(_sub(b, a), _sub(c, a))) < 1e-12:
            continue  # the pinched end of a blade
        na, nb, nc = (_unit(sums[at]) for at in face)
        mesh.add_triangle(a, b, c, normals=(na, nb, nc))


@dataclass(frozen=True)
class Blade:
    """The shape of a leaf or a petal, as shares of its length."""

    wide: float  # half its width
    belly: float = 0.8  # below 1 is widest near the stalk, above 1 near the tip
    point: float = 1.0  # below 1 rounds the tip, above 1 draws it out
    teeth: int = 0  # how many serrations a side
    fold: float = 0.1  # how far the edges rise from the midrib
    droop: float = 0.18  # how far the tip hangs; negative cups it upward
    notch: float = 0.0  # a dent in the tip, as a petal has


def _blade(
    scene: Canvas,
    node: str,
    material: str,
    base: Vec,
    along: Vec,
    long: float,
    shape: Blade,
    *,
    vein: str = "",
    stalk: float = 0.0,
    wave: float = 0.0,
    fine: bool = True,  # off where there are hundreds of blades in one model
    shade: Tone = (1.0, 1.0, 1.0),  # this blade's own cast over the material's colour
) -> None:
    side = _unit(_cross(along, (0.0, 1.0, 0.0)) if abs(along[1]) < 0.99 else (1.0, 0.0, 0.0))
    up = _unit(_cross(side, along))
    start = _add(base, _mul(along, long * stalk))
    length = long * (1 - stalk)
    count = max(shape.teeth * 6, 40) if fine else 16
    across = tuple(i / 7 - 1 for i in range(15)) if fine else (-1.0, -0.5, 0.0, 0.5, 1.0)

    def spine(t: float) -> Vec:
        return _add(_add(start, _mul(along, length * t)), _mul(up, -length * shape.droop * t * t))

    petal = vein == material and shape.notch > 0
    rows: list[list[Vec]] = []
    tones: list[list[Tone]] = []
    for k in range(count + 1):
        t = k / count
        half = length * shape.wide * max(0.0, math.sin(math.pi * min(1.0, t**shape.belly))) ** (1 / shape.point)
        if shape.teeth and 0 < k < count:
            half *= 1.0 + 0.09 * math.sin(math.pi * shape.teeth * 2 * t)
        row: list[Vec] = []
        shades: list[Tone] = []
        for c in across:
            lift = abs(c) * half / max(shape.wide, 1e-6) * shape.fold + wave * length * math.sin(9 * t) * c * c
            dent = -length * shape.notch * (1 - abs(c)) * t**6
            tone, groove = _petal(t, c) if petal else _leaf(t, c, bool(vein))
            lift -= groove * length * 0.012 * min(1.0, half / max(length * shape.wide * 0.3, 1e-9))
            row.append(_add(_add(spine(t), _mul(side, c * half)), _add(_mul(up, lift), _mul(along, dent))))
            shades.append((tone[0] * shade[0], tone[1] * shade[1], tone[2] * shade[2]))
        rows.append(row)
        tones.append(shades)
    # Two faces that meet round the rim: a closed solid, which the library can make lighter copies of.
    under = [
        [
            p if k in (0, count) or j in (0, len(across) - 1) else _add(p, _mul(up, -length * 0.012))
            for j, p in enumerate(row)
        ]
        for k, row in enumerate(rows)
    ]
    _sheet(scene, node, material, under, tones=tones)
    _sheet(scene, node, material, [row[::-1] for row in rows], tones=[row[::-1] for row in tones])
    if stalk:
        scene.mesh(node, material).add_tube([base, start], long * 0.012, segments=6)


def _leaf(t: float, c: float, veined: bool) -> tuple[Tone, float]:
    """A leaf's tone and how deep it is creased at `t` along and `c` across: a pale midrib, veins running out and up
    from it, darker between them, toward the rim and at the stalk."""
    mid = max(0.0, 1 - abs(c) * 7)
    run = (t - abs(c) * 0.22) * 6
    side = max(0.0, 1 - abs(run - round(run)) * 5) * (1 - abs(c)) if veined else 0.0
    vein = max(mid, side)
    body = (0.46 + 0.22 * t) * (1 - 0.18 * c * c) * (0.96 + 0.04 * math.sin(t * 37 + c * 23))
    return (body + (1 - body) * vein, body + (1 - body) * vein, body + (0.8 - body) * vein), vein


def _petal(t: float, c: float) -> tuple[Tone, float]:
    """Deep pink at the throat paling to the tip, with fine streaks."""
    pale = min(1.0, t * 1.5) ** 0.8
    streak = 0.07 * max(0.0, math.cos(c * 16)) * (1 - pale * 0.6)
    return (0.96 + 0.04 * pale, 0.55 + 0.45 * pale - streak, 0.66 + 0.34 * pale - streak * 0.6), streak * 2


def _spray(
    scene: Canvas,
    node: str,
    materials: tuple[tuple[str, ...], str, str],
    seed: int,
    leaves: int,
    long: float,
    shape: Blade,
) -> list[tuple[str, Vec]]:
    """A twig with leaves set up it in turn and one at its end. Each leaf is its own node, pivoting where its stalk
    joins the twig, so it can move by itself: gives back each one's node and the way it points."""
    groups, vein, wood = materials
    rng = random.Random(seed)  # noqa: S311 - a fixed seed, so a part is the same each time
    tint = random.Random(seed + 1)  # noqa: S311 - its own, so shading does not move the leaves
    lean = (rng.uniform(-0.25, 0.25), 1.0, rng.uniform(-0.25, 0.25))
    twig = [_mul(lean, long * 0.55 * t) for t in (0.0, 0.35, 0.7, 1.0)]
    scene.mesh(node, wood).add_tube(twig, long * 0.022, segments=5)
    grown: list[tuple[str, Vec]] = []
    for k in range(leaves):
        t = k / max(1, leaves - 1)
        a = k * 2.39996 + rng.uniform(-0.3, 0.3)
        along = _unit((math.cos(a), 0.15 + 0.9 * t + rng.uniform(-0.15, 0.25), math.sin(a)))
        size = long * (0.75 + rng.random() * 0.45)
        own = scene.add_node(f"{node}-leaf{k}", parent=node, translation=_mul(lean, long * 0.55 * t))
        _blade(
            scene,
            own,
            groups[k % len(groups)],
            (0.0, 0.0, 0.0),
            along,
            size,
            shape,
            vein=vein,
            stalk=0.16,
            shade=_shade(tint),
        )
        grown.append((own, along))
    return grown


def _flutter(node: str, along: Vec, k: int, *, twist: float, bob: float, beats: int = 1) -> Track:
    """One leaf on its stalk, twisting about its midrib and nodding, out of step with its neighbours."""
    side = _unit(_cross(along, (0.0, 1.0, 0.0)) if abs(along[1]) < 0.99 else (1.0, 0.0, 0.0))
    lag = k * 0.382

    def pose(t: float) -> tuple[float, float, float, float]:
        phase = 2 * math.pi * (beats * t + lag)
        ax, ay, az, aw = turn(along, twist * math.sin(phase))
        bx, by, bz, bw = turn(side, bob * math.sin(phase + 1.9))
        return (
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz,
        )

    return Track(node, "rotation", pose)


def _shade(rng: random.Random) -> Tone:
    """One leaf's own cast: lighter or darker, a little toward yellow or blue, so no two look stamped."""
    light, warm = rng.uniform(0.78, 1.0), rng.uniform(-0.14, 0.14)
    return (light * min(1.0, 1.0 + warm), light, light * min(1.0, 1.0 - warm))


@dataclass(frozen=True)
class Made:
    scene: Canvas
    clips: tuple[Clip, ...]
    ambient: Callable[[Vec], float] = lambda _: 1.0  # how much light reaches a place, given in its node's own space


def _paint(scene: Canvas, name: str, colour: str, *, rough: float = 0.75, both: bool = False) -> str:
    scene.define_material(MaterialSpec(name, colour, roughness=rough, double_sided=both))
    return name


# A sprig's leaves are dealt into these in turn, all one colour until a caller paints a group another.
LEAF_GROUPS = ("leaves", "leaves 2", "leaves 3")
# Materials a caller may repaint; the rest (twigs, stamens, the robin) keep their own colours.
TINTABLE = (*LEAF_GROUPS, "light leaves", "petals", "berries")


def _lit(colour: str, by: float) -> str:
    return "#" + "".join(f"{min(255, round(int(colour[i : i + 2], 16) * by)):02x}" for i in (1, 3, 5))


def leaves(seed: int, count: int, long: float, shape: Blade, colour: str, vein: str) -> Made:
    scene = Canvas()
    # A hair apart, so the groups differ a little as drawn (and two parts may not claim the same shade).
    groups = tuple(
        _paint(scene, n, _lit(colour, by), rough=0.55, both=True)
        for n, by in zip(LEAF_GROUPS, (1.0, 0.95, 1.05), strict=True)
    )
    rib = _paint(scene, "veins", vein, rough=0.6)
    wood = _paint(scene, "twig", "#6a5233", rough=0.9)
    scene.add_node("sprig")
    grown = _spray(scene, "sprig", (groups, rib, wood), seed, count, long, shape)
    sway = tuple(_flutter(n, along, k, twist=0.3, bob=0.18) for k, (n, along) in enumerate(grown))
    rustle = tuple(_flutter(n, along, k, twist=0.55, bob=0.25, beats=2) for k, (n, along) in enumerate(grown))
    clips = (
        Clip("sway", 3.0, (swing("sprig", (0, 0, 1), 0.04), *sway)),
        Clip("rustle", 0.8, rustle),
    )
    return Made(scene, clips)


def blossom() -> Made:
    """A dog rose: five cupped, notched petals about a head of stamens, over five sepals."""
    scene = Canvas()
    petal = _paint(scene, "petals", "#f8eef0", rough=0.5, both=True)
    heart = _paint(scene, "heart", "#d9a21b")
    pollen = _paint(scene, "pollen", "#ffd84a")
    green = _paint(scene, "sepals", "#4e8c34", both=True)
    scene.add_node("flower")
    mesh = scene.mesh("flower", heart)
    mesh.add_sphere((0.0, 0.004, 0.0), 0.0065, segments=10, rings=5, scale=(1, 0.7, 1))
    rng = random.Random(7)  # noqa: S311 - a fixed seed, so a part is the same each time
    for k in range(26):
        a, r = k * 2.39996, 0.0035 + 0.006 * rng.random()
        tip = (math.cos(a) * r, 0.011 + rng.random() * 0.006, math.sin(a) * r)
        scene.mesh("flower", heart).add_tube([(tip[0] * 0.4, 0.004, tip[2] * 0.4), tip], 0.00025, segments=3)
        scene.mesh("flower", pollen).add_sphere(tip, 0.001, segments=5, rings=3)
    scene.mesh("flower", green).add_tube([(0.0, -0.022, 0.0), (0.0, 0.0, 0.0)], 0.0016, segments=5)
    spread: list[Track] = []
    stir: list[Track] = []
    for k in range(5):
        a = k / 5 * math.tau
        node = scene.add_node(f"petal{k}", parent="flower")
        out = _unit((math.cos(a), 0.3, math.sin(a)))
        round_end = Blade(wide=0.46, belly=1.5, point=0.55, fold=0.2, droop=-0.18, notch=0.12)
        _blade(
            scene,
            node,
            petal,
            (0.0, 0.0, 0.0),
            out,
            0.034,
            round_end,
            vein=petal,
            wave=0.025,
        )
        between = a + math.tau / 10
        back = _unit((math.cos(between), -0.05, math.sin(between)))
        _blade(
            scene,
            "flower",
            green,
            (0.0, -0.001, 0.0),
            back,
            0.024,
            Blade(wide=0.16, point=1.6),
        )
        stir.append(_flutter(node, out, k, twist=0.16, bob=0.12))
        hinge = (math.sin(a), 0.0, -math.cos(a))  # turning about it lifts this petal
        spread.append(Track(node, "rotation", lambda t, h=hinge: turn(h, -1.1 * (0.5 + 0.5 * math.cos(math.tau * t)))))
    clips = (Clip("open", 4.0, tuple(spread)), Clip("sway", 3.0, (swing("flower", (0, 0, 1), 0.08), *stir)))
    return Made(scene, clips)


def berries() -> Made:
    scene = Canvas()
    skin = _paint(scene, "berries", "#b3142f", rough=0.18)
    leaf = _paint(scene, "leaves", "#72b85a", rough=0.5, both=True)
    rib = _paint(scene, "veins", "#7fae55")
    wood = _paint(scene, "stalk", "#6a5233")
    eye = _paint(scene, "eye", "#2a1a14")
    scene.add_node("cluster")
    rng = random.Random(13)  # noqa: S311 - a fixed seed, so a part is the same each time
    for k in range(9):
        a = k * 2.39996
        r = 0.006 + 0.016 * math.sqrt(k / 9)
        at = (math.cos(a) * r, 0.026 - 0.9 * r + rng.uniform(-0.003, 0.003), math.sin(a) * r)
        size = 0.0075 + rng.random() * 0.0022
        scene.mesh("cluster", skin).add_sphere(at, size, segments=12, rings=8)
        scene.mesh("cluster", wood).add_tube(
            [(0.0, 0.044, 0.0), (at[0] * 0.6, at[1] + 0.012, at[2] * 0.6), at], 0.0007, segments=3
        )
        out = _unit((at[0], -0.01, at[2]))
        scene.mesh("cluster", eye).add_sphere(_add(at, _mul(out, size * 0.95)), size * 0.16, segments=5, rings=3)
    shape = Blade(wide=0.3, point=1.3, teeth=7)
    nods: list[Track] = []
    for k, along in enumerate(((0.9, 0.3, 0.1), (-0.7, 0.35, -0.6), (-0.2, 0.2, 0.95))):
        own = scene.add_node(f"leaf{k}", parent="cluster", translation=(0.0, 0.044, 0.0))
        _blade(scene, own, leaf, (0.0, 0.0, 0.0), _unit(along), 0.055, shape, vein=rib, stalk=0.15, shade=_shade(rng))
        nods.append(_flutter(own, _unit(along), k, twist=0.3, bob=0.2))
    clips = (Clip("bob", 2.0, (swing("cluster", (1, 0, 0), 0.1), *nods)),)
    return Made(scene, clips)


def _loft(
    scene: Canvas,
    node: str,
    stations: Sequence[tuple[float, float, float, float]],
    sides: int,
    paint: Callable[[float, float], str],
) -> None:
    """A smooth body through oval sections `(z, height of centre, half width, half height)`; `paint(z, up)` says which
    material a face takes, `up` running from -1 underneath to 1 on top."""

    tones: dict[tuple[int, int, int], Tone] = {}

    def ring(s: tuple[float, float, float, float]) -> list[tuple[Vec, Vec]]:
        z, y, w, h = s
        out: list[tuple[Vec, Vec]] = []
        for k in range(sides):
            a = k / sides * math.tau
            row = z / 0.0075 + 0.5 * math.sin(a * 9)  # feathers lying in rows, each standing a little proud at its end
            ruffle = 1 + 0.035 * (row - math.floor(row))
            p = (math.sin(a) * w * ruffle, y + math.cos(a) * h * ruffle, z)
            speckle = 0.9 + 0.1 * math.sin(z * 2900 + a * 23) * math.sin(a * 31 - z * 1700)
            tone = (0.78 + 0.22 * (row - math.floor(row))) * speckle * (1 - 0.12 * max(0.0, math.cos(a)))
            tones[_key(p)] = (tone, tone, tone)
            out.append((p, _unit((math.sin(a) / max(w, 1e-5), math.cos(a) / max(h, 1e-5), 0.0))))
        return out

    def between(i: int, f: float) -> tuple[float, float, float, float]:
        """Catmull-Rom through the sections, so the outline is a curve and not a run of straight pieces."""
        p0, p1, p2, p3 = (stations[max(0, min(len(stations) - 1, i + k))] for k in (-1, 0, 1, 2))
        v = [
            0.5 * (2 * b + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f * f + (3 * b - a - 3 * c + d) * f**3)
            for a, b, c, d in zip(p0, p1, p2, p3, strict=True)
        ]
        return (v[0], v[1], max(v[2], 0.0005), max(v[3], 0.0005))

    stations_given = stations
    fine = [between(i, k / 10) for i in range(len(stations) - 1) for k in range(10)]
    stations = [*fine, stations_given[-1]]
    rings = [ring(s) for s in stations]
    for i in range(len(rings) - 1):
        dz = stations[i + 1][0] - stations[i][0]
        slope = ((stations[i + 1][2] + stations[i + 1][3]) - (stations[i][2] + stations[i][3])) / 2 / max(dz, 1e-5)
        for k in range(sides):
            j = (k + 1) % sides
            quad = (rings[i][k], rings[i + 1][k], rings[i + 1][j], rings[i][j])
            a = (k + 0.5) / sides * math.tau
            material = paint((stations[i][0] + stations[i + 1][0]) / 2, math.cos(a))
            mesh = scene.mesh(node, material)
            for corner, _ in quad:
                scene.tone(node, material, corner, tones[_key(corner)])
            for tri in ((0, 1, 2), (0, 2, 3)):  # anticlockwise from outside: single-sided faces show
                p = [quad[t][0] for t in tri]
                if math.hypot(*_cross(_sub(p[1], p[0]), _sub(p[2], p[0]))) < 1e-12:
                    continue
                n = [_unit((quad[t][1][0], quad[t][1][1], -slope)) for t in tri]
                mesh.add_triangle(p[0], p[1], p[2], normals=(n[0], n[1], n[2]))


def robin() -> Made:
    """About 14 cm from beak to tail, facing +z, standing on its feet at the origin."""
    scene = Canvas()
    back = _paint(scene, "back", "#7a5a3c", rough=0.85)
    flight = _paint(scene, "flight feathers", "#5b422d", rough=0.8, both=True)
    edge = _paint(scene, "feather edges", "#a4825c", rough=0.8, both=True)
    breast = _paint(scene, "breast", "#dd5f27", rough=0.85)
    fringe = _paint(scene, "fringe", "#9aa3a6", rough=0.85)
    belly = _paint(scene, "belly", "#eee6d8", rough=0.9)
    dark = _paint(scene, "dark", "#241e1a", rough=0.45)
    shine = _paint(scene, "shine", "#ffffff", rough=0.2)
    leg = _paint(scene, "legs", "#7b5844", rough=0.7)
    sides = 40
    feather = Blade(wide=0.17, belly=0.9, point=0.45, fold=0.06, droop=0.03)

    def coat(z: float, up: float, front: float) -> str:
        if z > front and up < 0.45:
            return breast if up > -0.75 or z > front + 0.02 else belly
        if up < -0.45:
            return belly
        return fringe if z > front - 0.008 and up < 0.62 else back

    scene.add_node("robin")
    body = scene.add_node("body", parent="robin", translation=(0.0, 0.052, 0.0))
    shape = (
        (-0.048, 0.008, 0.001, 0.001), (-0.040, 0.006, 0.013, 0.014), (-0.026, 0.002, 0.027, 0.028),
        (-0.008, -0.001, 0.035, 0.037), (0.010, 0.001, 0.035, 0.038), (0.026, 0.008, 0.029, 0.032),
        (0.038, 0.018, 0.018, 0.02), (0.043, 0.024, 0.001, 0.001),
    )  # fmt: skip
    _loft(scene, body, shape, sides, lambda z, up: coat(z, up, 0.006))
    for k in range(-2, 3):  # the tail, a fan
        along = _unit((0.06 * k, 0.24 - abs(k) * 0.02, -1.0))
        _blade(
            scene,
            body,
            flight if k % 2 else back,
            (0.003 * k, 0.008 - abs(k) * 0.0008, -0.036),
            along,
            0.056,
            feather,
        )
    head = scene.add_node("head", parent=body, translation=(0.0, 0.031, 0.026))
    skull = (
        (-0.022, 0.0, 0.001, 0.001), (-0.016, 0.004, 0.015, 0.016), (-0.004, 0.008, 0.022, 0.022),
        (0.008, 0.008, 0.021, 0.021), (0.018, 0.005, 0.014, 0.014), (0.024, 0.003, 0.001, 0.001),
    )  # fmt: skip
    _loft(scene, head, skull, sides, lambda z, up: back if up > 0.55 or z < -0.012 else coat(z, up, -0.002))
    for y, long, deep in ((0.0045, 0.018, 0.0045), (0.0005, 0.013, 0.003)):  # the beak, upper over lower
        tip = (0.0, y - 0.0015, 0.022 + long)
        rows = [
            [(math.sin(a) * deep * (1 - t), y + math.cos(a) * deep * 0.7 * (1 - t) - 0.0015 * t * t, 0.022 + long * t)
             for a in (k / 6 * math.tau for k in range(6))]
            for t in (0.0, 0.5)
        ]  # fmt: skip
        _sheet(scene, head, dark, [*rows, [tip] * 6], wrap=True)
    for side in (-1, 1):
        eye = (0.0178 * side, 0.012, 0.009)
        scene.mesh(head, dark).add_sphere(eye, 0.0047, segments=10, rings=6)
        scene.mesh(head, shine).add_sphere(_add(eye, (0.0038 * side, 0.0018, 0.0018)), 0.0011, segments=6, rings=4)
        wing = scene.add_node(f"wing{side + 1}", parent=body, translation=(0.033 * side, -0.001, -0.004))
        cover = (
            (-0.044, -0.008, 0.0005, 0.001), (-0.032, -0.008, 0.003, 0.010), (-0.018, -0.006, 0.0055, 0.017),
            (-0.008, -0.002, 0.006, 0.016), (0.002, -0.001, 0.0005, 0.001),
        )  # fmt: skip
        _loft(scene, wing, cover, sides // 2, lambda z, up: edge if -0.02 < z < -0.008 and up < 0.3 else back)
        for k in range(4):  # the long flight feathers, lying over one another past the cover
            base = (0.0006 * k * side, -0.004 - 0.003 * k, -0.02 - 0.002 * k)
            along = _unit((0.06 * side, -0.02 - 0.07 * k, -1.0))
            _blade(scene, wing, flight, base, along, 0.042 - 0.004 * k, feather)
        hip = (0.012 * side, 0.024, 0.004)
        foot = (0.014 * side, 0.002, 0.008)
        legs = scene.mesh("robin", leg)
        legs.add_tube([hip, (0.013 * side, 0.012, -0.001), foot], 0.0018, segments=6)
        for dx, dz in ((0.0, 0.015), (0.009, 0.011), (-0.008, 0.011), (0.0, -0.01)):
            legs.add_tube([foot, (foot[0] + dx * side, 0.001, foot[2] + dz)], 0.001, segments=4)
    flap = tuple(
        Track(
            f"wing{side + 1}", "rotation", lambda t, s=side: turn((0, 0, 1), s * 1.2 * abs(math.sin(3 * math.pi * t)))
        )
        for side in (-1, 1)
    )
    hop = Track("robin", "translation", lambda t: (0.0, 0.035 * abs(math.sin(math.tau * t)), 0.0))
    peck = Track("body", "rotation", lambda t: turn((1, 0, 0), 0.7 * max(0.0, math.sin(2 * math.tau * t))))
    # A clip moves a whole translation, so the hop is from the robin's own origin and the body keeps its height.
    clips = (
        Clip("hop", 0.9, (hop,)),
        Clip("peck", 1.6, (peck,)),
        Clip("flap", 0.7, flap),
        Clip("look", 3.0, (swing("head", (0, 1, 0), 0.6),)),
    )
    return Made(scene, clips)


def clump() -> Made:
    """A tuft of hedge about 40 cm across; every third bunch of three leaves stirs on its own stalk."""
    scene = Canvas()
    shades = [
        _paint(scene, n, c, rough=0.55, both=True) for n, c in (("leaves", "#86bd52"), ("light leaves", "#c3e26a"))
    ]
    wood = _paint(scene, "twig", "#5a4329", rough=0.9)
    core = _paint(scene, "shade", "#27481f", rough=0.95)
    scene.add_node("clump")
    scene.mesh("clump", core).add_sphere((0.0, 0.14, 0.0), 0.11, segments=12, rings=8, scale=(1.1, 0.95, 1.0))
    rng = random.Random(41)  # noqa: S311 - a fixed seed, so a part is the same each time
    tint = random.Random(42)  # noqa: S311 - its own, so shading does not move the leaves
    moving: list[tuple[str, Vec]] = []  # every third tuft, each pivoting on its own stalk
    count = 90
    shape = Blade(wide=0.3, point=1.3, teeth=3)
    for k in range(count):
        up = 1 - 1.7 * (k + 0.5) / count  # even over the ball, bare underneath
        ring, a = math.sqrt(1 - up * up), k * 2.39996
        out = (math.cos(a) * ring, up, math.sin(a) * ring)
        base = (out[0] * 0.12, out[1] * 0.1, out[2] * 0.11)
        at, node = (0.0, 0.14, 0.0), "clump"
        scene.mesh(node, wood).add_tube([_add(at, _mul(base, 0.6)), _add(at, _mul(base, 1.15))], 0.0022, segments=3)
        if k % 3 == 0:  # a node a tuft costs a draw each, so not all of them
            node = scene.add_node(f"tuft{k}", parent="clump", translation=_add(at, base))
            moving.append((node, _unit(out)))
            at = (0.0, 0.0, 0.0)
        else:
            at = _add(at, base)
        for _ in range(3):
            along = _unit(_add(out, (rng.uniform(-0.9, 0.9), rng.uniform(-0.4, 0.9), rng.uniform(-0.9, 0.9))))
            size = 0.06 * rng.uniform(0.7, 1.35)
            _blade(
                scene,
                node,
                shades[(k // 3) % 2],
                at,
                along,
                size,
                shape,
                fine=False,
                shade=_shade(tint),
                vein=shades[(k // 3) % 2] + " veined",
            )
    sway = tuple(_flutter(n, out, k, twist=0.35, bob=0.2) for k, (n, out) in enumerate(moving))
    rustle = tuple(_flutter(n, out, k, twist=0.6, bob=0.3, beats=2) for k, (n, out) in enumerate(moving))
    return Made(
        scene,
        (Clip("sway", 3.5, sway), Clip("rustle", 0.9, rustle)),
        lambda p: 0.4 + 0.6 * min(1.0, max(0.0, (math.hypot(*p) - 0.09) / 0.09)),  # dark inside the tuft
    )


@dataclass(frozen=True)
class HedgePart:
    name: str
    file: str
    make: Callable[[], Made]
    category: str = "plant"
    variant: str = ""


def _leaves(*args: Any) -> Callable[[], Made]:
    return lambda: leaves(*args)


_KINDS: tuple[HedgePart, ...] = (
    HedgePart("hedge leaves", "hedge-leaves", _leaves(3, 9, 0.075, Blade(0.3, teeth=6), "#86bd52", "#8cc05a")),
    HedgePart(
        "hedge leaves", "hedge-leaves-broad",
        _leaves(11, 5, 0.13, Blade(0.38, belly=0.75, point=1.2, teeth=9), "#5c9c48", "#78a85a"), variant="broad",
    ),
    HedgePart(
        "hedge leaves", "hedge-leaves-willow",
        _leaves(23, 9, 0.11, Blade(0.11, point=1.6, droop=0.35), "#c3e26a", "#cfe38a"), variant="willow",
    ),
    HedgePart(
        "hedge leaves", "hedge-leaves-copper",
        _leaves(31, 7, 0.085, Blade(0.34, belly=0.9, teeth=5, fold=0.14), "#d8743e", "#d99a55"), variant="copper",
    ),
    HedgePart("hedge blossom", "hedge-blossom", blossom),
    HedgePart("hedge berries", "hedge-berries", berries),
    HedgePart("hedge clump", "hedge-clump", clump),
    HedgePart("robin", "robin", robin, category="animal"),
)  # fmt: skip
# One detailed master each: the library makes its own lighter copies.
HEDGE_PARTS: tuple[HedgePart, ...] = _KINDS


def _tintable(glb: bytes) -> list[dict[str, Any]]:
    """One part for each leaf group, petal or berry material. `shaded`: the vertex colours over them are only shading."""
    doc = gltf.split_glb(glb)[0]
    parts: list[dict[str, Any]] = []
    for material in cast("list[dict[str, Any]]", doc["materials"]):
        name = cast("str", material["name"])
        if name not in TINTABLE:
            continue
        factor = cast("list[float]", material["pbrMetallicRoughness"]["baseColorFactor"])
        colour = "#" + "".join(f"{round(linear_to_srgb(c) * 255):02x}" for c in factor[:3])
        part = {"id": name.replace(" ", "-"), "default": colour, "any_colour": True, "shaded": True}
        parts.append(part | {"materials": [name]} | ({} if parts else {"main": True}))
    return parts


def generate_hedge_part(part: HedgePart) -> tuple[bytes, list[dict[str, Any]]]:
    """The part's GLB with its clips, and what of it can be repainted."""
    made = part.make()
    glb = add_colours(add_clips(made.scene.to_glb(), made.clips), made.scene, made.ambient)
    return glb, _tintable(glb) if part.category == "plant" else []


def _toml(value: Any) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(_toml(v) for v in cast("list[Any]", value)) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{k} = {_toml(v)}" for k, v in cast("dict[str, Any]", value).items()) + " }"
    return json.dumps(value)  # strings and booleans are written alike in JSON and TOML


def build_hedge_pack(
    out_dir: Path | None = None, *, write_pack: bool = False, manifest_path: Path = HEDGE_PACK_MANIFEST
) -> list[tuple[HedgePart, bytes]]:
    """Builds every part, optionally writing the GLBs to `out_dir` and rewriting `hedge.toml`."""
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
    built: list[tuple[HedgePart, bytes]] = []
    entries: list[dict[str, Any]] = []
    for part in HEDGE_PARTS:
        glb, parts = generate_hedge_part(part)
        built.append((part, glb))
        entry: dict[str, Any] = {
            "name": part.name,
            "file": part.file,
            "category": part.category,
            "tags": "procedural hedge animated",
        } | ({"parts": parts} if parts else {})
        entries.append(entry | ({"variant": part.variant} if part.variant else {}))
        if out_dir is not None:
            (out_dir / f"{part.file}.glb").write_bytes(glb)
    if write_pack:
        lines = [
            "# Generated by `etch generate hedge-pack --write-pack`: build the GLBs to a folder and import with",
            "# `etch models import hedge --folder <dir>`. Nothing is served until a person approves it.",
            'title = "Living hedge parts"',
            'author = "strata-etch generators"',
            'licence = "CC0-1.0"',
            'home = "https://github.com/jburnhams/strata-etch/tree/main/src/etch/generators"',
            'ext = ".glb"',
            "real_size = true",
            "own_physics = true",
            "review = true",
            "",
            "models = [",
            *(f"    {_toml(e)}," for e in entries),
            "]",
            "",
        ]
        write_text_atomic(manifest_path, "\n".join(lines))
    return built
