"""How Freight Shift's cargo comes to grief: the moves a piece can play, as functions of time sampled into a GLB's clips.

Every piece has the same four, so a game may ask any of them of any piece:

- `bumped`: knocked where it stands. It rocks, what is loose on it hops, and it is whole again at the end.
- `dropped`: let go of from `HELD` above the floor, base and all. It bounces, settles and is whole again.
- `squashed`: something heavy lands on it. It ends flat.
- `broken`: what breaking means for that piece: keys fly, glass falls out, a lid bursts. It ends broken.

The last two hold their end, so a game mends a piece by going back through the move. A clip keys only what it moves: before
playing another, put the first back to its start.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any, NamedTuple

import numpy as np
from strata_python.model3d import gltf

Vec3 = tuple[float, float, float]

HELD = 0.55  # metres: how high the game holds a piece, and so what it drops from
GRAVITY = 9.8
RATE = 30  # poses to a second; `slim` then drops those the ones beside them imply
ONE: Vec3 = (1.0, 1.0, 1.0)
NONE: Vec3 = (0.0, 0.0, 0.0)


class Pose(NamedTuple):
    """What a node is moved by from where it rests: metres, degrees about x then y then z, and times its size."""

    at: Vec3 = NONE
    turn: Vec3 = NONE
    size: Vec3 = ONE


REST = Pose()
Way = Callable[[float], Pose]  # seconds into the clip -> where the node is
Clip = tuple[float, Mapping[str, Way]]  # how long it lasts, and each node's way


def _mix(a: Pose, b: Pose, t: float) -> Pose:
    def mixed(p: Vec3, q: Vec3) -> Vec3:
        return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t, p[2] + (q[2] - p[2]) * t)

    return Pose(mixed(a.at, b.at), mixed(a.turn, b.turn), mixed(a.size, b.size))


def keyed(*marks: tuple[float, Pose, str]) -> Way:
    """From rest through each `(seconds, pose, how)`: `in` gathers speed on its way there, as a fall does, `out` loses it
    and `ease` does both."""

    def way(t: float) -> Pose:
        before, since = REST, 0.0
        for when, pose, how in marks:
            if t < when:
                s = max(0.0, (t - since) / (when - since))
                s = {"in": s * s, "out": 1 - (1 - s) ** 2, "ease": s * s * (3 - 2 * s)}[how]
                return _mix(before, pose, s)
            before, since = pose, when
        return before

    return way


def swung(start: float, seconds: float, turn: Vec3, at: Vec3 = NONE, *, rattle: float = 0.12) -> Way:
    """Falls or swings to `turn` about its own origin, and springs back a little when it gets there."""
    end = start + seconds
    back = _mix(Pose(at, turn), REST, rattle)
    return keyed(
        (start, REST, "ease"),
        (end, Pose(at, turn), "in"),
        (end + 0.12, back, "out"),
        (end + 0.24, Pose(at, turn), "in"),
    )


def flung(start: float, up: float, to: Vec3 = NONE, turn: Vec3 = NONE, *, bounce: float = 0.3) -> Way:
    """Thrown `up` metres into the air at `start` to land at `to`, turning by `turn` as it goes, then one small bounce."""
    rise = math.sqrt(2 * GRAVITY * up)
    air = (rise + math.sqrt(max(0.0, 2 * GRAVITY * (up - to[1])))) / GRAVITY
    hop = rise * bounce
    again = 2 * hop / GRAVITY
    where = 1 / (1 + bounce * 0.4)  # how far along it is when it first lands

    def way(t: float) -> Pose:
        s = t - start
        if s <= 0:
            return REST
        if s < air:
            part, y = s / air * where, rise * s - GRAVITY * s * s / 2
        elif s < air + again:
            left = s - air
            part, y = where + (1 - where) * left / again, to[1] + hop * left - GRAVITY * left * left / 2
        else:
            part, y = 1.0, to[1]
        return Pose((to[0] * part, y, to[2] * part), (turn[0] * part, turn[1] * part, turn[2] * part))

    return way


def _give(t: float, by: float) -> Vec3:
    """How a soft thing's size goes just after it lands: flatter and wider, then back past itself, dying away."""
    if t <= 0:
        return ONE
    y = by * math.sin(17 * t) * math.exp(-6 * t)
    return (1 + y * 0.12, 1 - y, 1 + y * 0.12)


def dropped(loose: Sequence[str], soft: float) -> Clip:
    """The whole piece falls from the hand. Loose things leave their places when it lands, and come back to them."""
    speed, lands = math.sqrt(2 * GRAVITY * HELD), math.sqrt(2 * HELD / GRAVITY)
    hop = speed * 0.24
    air = 2 * hop / GRAVITY

    def whole(t: float) -> Pose:
        if t < lands:
            return Pose((0.0, HELD - GRAVITY * t * t / 2, 0.0))
        s = t - lands
        if s >= air:
            return REST
        lean = math.sin(math.pi * s / air)  # one side first, so that it does not land like a lift
        return Pose((0.0, hop * s - GRAVITY * s * s / 2 + 0.02 * lean, 0.0), (1.4 * lean, 0.0, -1.8 * lean))

    ways: dict[str, Way] = {"whole": whole, "cargo": lambda t: Pose(size=_give(t - lands, 0.10 + 0.5 * soft))}
    for i, name in enumerate(loose):
        side = 1 if i % 2 else -1
        ways[name] = _hop(lands + 0.02 * (i % 3), 0.05 + 0.02 * (i % 4), side * 7.0)
    return 1.3, ways


def _hop(start: float, up: float, tip: float) -> Way:
    """Up off its place and back onto it."""
    air = 2 * math.sqrt(2 * up / GRAVITY)

    def way(t: float) -> Pose:
        s = (t - start) / air
        if not 0 < s < 1:
            return REST
        lean = tip * math.sin(math.tau * s) * (1 - s)
        return Pose((0.0, 4 * up * s * (1 - s), 0.0), (lean, 0.0, lean * 0.6))

    return way


def bumped(loose: Sequence[str], soft: float) -> Clip:
    """Hit at walking pace. It rocks about its foot both ways, since a game may have it turned to any side."""
    most = 3.2 - 1.4 * soft

    def cargo(t: float) -> Pose:
        by = most * math.exp(-4.5 * t) * math.sin(19 * t)
        lift = 0.05 * math.exp(-5 * t) * abs(math.sin(19 * t))
        return Pose((0.0, lift, 0.0), (by * 0.6, 0.0, -by), _give(t, 0.25 * soft))

    ways: dict[str, Way] = {"cargo": cargo}
    for i, name in enumerate(loose):
        ways[name] = _hop(0.03 * (i % 4), 0.025 + 0.015 * (i % 3), 6.0 if i % 2 else -6.0)
    return 1.1, ways


def squashed(flat: float, loose: Sequence[str], more: Mapping[str, Way] | None = None) -> Clip:
    """Something heavy on top: down to `flat` of its height, up a little, and down for good."""
    wide = (
        1 + (1 - flat) * 0.06
    )  # what is as good as solid has nowhere to go, and the squares beside it are not its own
    down, back = Pose(size=(wide, flat, wide)), Pose(size=(1.0, flat + (1 - flat) * 0.22, 1.0))
    ways: dict[str, Way] = {
        "cargo": keyed((0.1, REST, "ease"), (0.22, down, "in"), (0.38, back, "out"), (0.52, down, "in"))
    }
    for i, name in enumerate(loose):
        ways[name] = _hop(0.2 + 0.02 * (i % 3), 0.10 + 0.04 * (i % 3), 14.0 if i % 2 else -14.0)
    return 1.0, ways | dict(more or {})


def _turned(turn: Vec3) -> tuple[float, float, float, float]:
    """The quaternion that turns about x, then y, then z."""
    out = (0.0, 0.0, 0.0, 1.0)
    for axis, degrees in enumerate(turn):
        half = math.radians(degrees) / 2
        q = [0.0, 0.0, 0.0, math.cos(half)]
        q[axis] = math.sin(half)
        ax, ay, az, aw = q
        bx, by, bz, bw = out
        out = (
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz,
        )
    return out


def with_clips(glb: bytes, clips: Mapping[str, Clip]) -> bytes:
    """The model with these moves. A node's rest is added to, never replaced, and none of these nodes is turned or scaled
    at rest."""
    doc, binary = gltf.split_glb(glb)
    data = bytearray(binary)
    nodes = {n["name"]: i for i, n in enumerate(doc["nodes"])}

    def numbers(rows: Any, kind: str) -> int:
        block = np.asarray(rows, "<f4")
        data.extend(b"\0" * (-len(data) % 4))
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": block.nbytes})
        data.extend(block.tobytes())
        accessor = {"bufferView": len(doc["bufferViews"]) - 1, "componentType": 5126, "count": len(block), "type": kind}
        if kind == "SCALAR":
            accessor |= {"min": [float(block.min())], "max": [float(block.max())]}
        doc["accessors"].append(accessor)
        return len(doc["accessors"]) - 1

    for name, (seconds, ways) in clips.items():
        times = np.linspace(0, seconds, round(seconds * RATE) + 1)
        clock = numbers(times[:, None], "SCALAR")
        samplers: list[dict[str, Any]] = []
        channels: list[dict[str, Any]] = []
        for node, way in ways.items():
            poses = [way(float(t)) for t in times]
            rest = np.array(doc["nodes"][nodes[node]].get("translation", NONE))
            for path, kind, rows in (
                ("translation", "VEC3", np.array([p.at for p in poses]) + rest),
                ("rotation", "VEC4", _same_side([_turned(p.turn) for p in poses])),
                ("scale", "VEC3", np.array([p.size for p in poses])),
            ):
                samplers.append({"input": clock, "output": numbers(rows, kind), "interpolation": "LINEAR"})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": nodes[node], "path": path}})
        doc.setdefault("animations", []).append({"name": name, "samplers": samplers, "channels": channels})
    doc["buffers"][0]["byteLength"] = len(data)
    return gltf.join_glb(doc, bytes(data))


def _same_side(turns: Sequence[Sequence[float]]) -> Any:
    """The same turns, each quaternion with the sign nearest the one before, so that none goes the long way round."""
    out = np.array(turns)
    for i in range(1, len(out)):
        if out[i] @ out[i - 1] < 0:
            out[i] = -out[i]
    return out
