"""Freight Shift's flatbed lorry: a kit of small pieces, so one set of models makes every length, width and kind of bed.

The surfaces, the `Model` and the drawing helpers are the van's (`freight_depot`). No piece is ever stretched: a longer
lorry has more of them. `lorry_layout` returns the pieces of one lorry and where they go.

HOW THE PIECES GO TOGETHER (metres, Y up, a unit is one game square, the cab is at -X)

As for the van, y = 0 is the top of the load floor and the road is `ROAD` = -0.6. A bed of C squares along X and R along Z is
centred on (0, 0, 0), so cargo goes exactly where it goes in a van. FRONT = -C/2 is the front edge of the bed and of the
chassis: a chassis of L units runs from FRONT to END = FRONT + L.

    piece (all lorry-...)       position                         notes
    cab-<style>-W               (FRONT, 0, 0)                    W is the chassis' width, 1 or 2; reaches 1.4 to 1.8 m to -X
    chassis-frame-W             (FRONT + i + 0.5, 0, 0)          one for each unit of length
    chassis-axle-W              (END - AXLES[L], 0, 0)           two wheels and their guards; two axles on the longest
    chassis-tail-W              (END, 0, 0)                      the rear beam and its lamps
    chassis-tank, chassis-box   (FRONT + i + 0.5, 0, +-W/2)      made for the +Z side; turn 180 for the far one
    chassis-outrigger           (x, 0, +-W/2)                    the same; holds up a bed that is wider than its chassis
    bed-deck-<deck>             (x, 0, z) of every square        `timber` has two more cuts, -b and -c, to mix
    bed-side-<style>            (x, 0, R/2) and round            one a metre; stands outside the squares, 0.08 m deep
    bed-corner-<style>          (C/2, 0, R/2) and round          where two sides meet; turn 90 for the far one
    bed-head-<head>             (FRONT, 0, z), turned -90        the headboard that keeps a load off the cab
    bed-post                    (FRONT, 0, +-R/2)                its end posts, the same at both sides

SIZES. A chassis is 1 or 2 wide and 1 to 4 long; a bed is 1 to 3 wide and 1 to 4 long. Two rules join them. A bed is as wide
as its chassis or one unit wider: narrower would leave the wheels standing out beside the load, and 3 on 1 would hang a
whole square past each wheel and tip. And it is at most one unit longer than its chassis; it may be shorter, which leaves
bare frame behind it. `lorry_layout` refuses the rest.

COLOURS AND MATERIALS. Each piece declares the parts it has, by the same ids all through the kit, and Etch swaps them on
request: `?colour.paint=red` on a cab, `?material.deck=oak&material.frame=aluminium` on a bed, with `&texture=512` for the
material's own surface. A piece refuses a part it does not have, so `finish(stem, wanted)` picks out what to ask of each.
UVs are in metres and the deck's grain runs along X, so a surface keeps its size and runs on from square to square.

    paint, cream, stripe        the cab, as on the van (stripe is also every wheel's hub)
    chassis                     frame, axles, tail, outriggers, and the bit of frame behind the cab
    deck, gridline              the squares
    frame                       the bed's steel: its rim, bearers, posts and headboard frame
    sides                       what fills the sides and the headboard

Moves: the cabs and chassis-axle-W `drive` (as the van's wheels, and no wheel here needs playing backwards);
bed-side-drop `drop` (0.9 s: the node `board` falls outwards and hangs; play it backwards to shut it).
"""

from __future__ import annotations

import math
import sys
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
from freight_depot import (
    ROAD,
    SKINS,
    TYRE,
    Maker,
    Model,
    Quat,
    _above,
    _Cab,
    _grained,
    _grid_edge,
    _sheet,
    _spin,
    _wheel,
    armchair,
    box2,
    emboss,
    lying,
    oval,
    rounded,
    stroke,
)
from strata_python.model3d.builder import MeshBuilder, Vec2, Vec3

EDGE = 0.08  # how far a side stands out from the squares
UNDER = -0.09  # the underside of the bed, where it lies on the chassis; a wheel's top is a centimetre lower
RAIL = (
    0.32  # a chassis rail's middle, in from the chassis' side: the same for both widths, so what hangs on it fits both
)
RAIL_LOW = -0.23
BACK = -0.18  # the back of the cab: the headboard and a gap stand between it and the load
HEAD = 1.02  # the headboard, a little lower than the lowest cab's roof
AXLE = ROAD + TYRE
AXLES: dict[int, tuple[float, ...]] = {1: (0.5,), 2: (0.55,), 3: (0.6,), 4: (0.45, 1.05)}  # in from the chassis' end


# ---- the cab ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Style:
    """What makes one cab differ from another: its side view, and what is set into it."""

    # The outline from the bottom of the back, forwards, up and over: x, y, radius. A radius is at least the shell's own
    # `ROUND`, and half as much again at a sharp corner, or the rounded sides fold over themselves.
    corners: tuple[tuple[float, float, float], ...]
    waist: float  # the paint changes here, and the windscreen stands on it
    screen: tuple[float, float]
    wheel: float
    grille: tuple[float, float, int]  # from, to, bars
    window: tuple[tuple[float, float, float], ...]
    doors: tuple[float, float]
    lamp: float  # the headlights' height
    badge: float


CABS: dict[str, Style] = {
    # The van's own face.
    "round": Style(
        ((BACK, -0.30, 0.0), (-1.42, -0.30, 0.16), (-1.48, 0.05, 0.2), (-1.42, 0.40, 0.12), (-1.06, 1.07, 0.22), (BACK, 1.11, 0.0)),
        0.40, (0.49, 0.98), -1.07, (-0.06, 0.165, 4),
        ((-0.32, 0.50, 0.05), (-1.20, 0.50, 0.06), (-0.98, 0.92, 0.07), (-0.32, 0.94, 0.05)), (-0.29, -0.82), 0.08, -0.65,
    ),
    # Flat-faced and tall, all windscreen.
    "square": Style(
        ((BACK, -0.30, 0.0), (-1.38, -0.30, 0.16), (-1.42, 0.05, 0.12), (-1.40, 0.34, 0.12), (-1.30, 1.18, 0.18), (BACK, 1.22, 0.0)),
        0.30, (0.38, 1.03), -0.95, (0.02, 0.17, 3),
        ((-0.32, 0.42, 0.04), (-1.22, 0.42, 0.05), (-1.14, 1.02, 0.05), (-0.32, 1.04, 0.04)), (-0.29, -0.92), -0.08, -0.62,
    ),
    # A bonnet in front of a small cabin.
    "nose": Style(
        ((BACK, -0.30, 0.0), (-1.72, -0.30, 0.16), (-1.78, 0.05, 0.12), (-1.72, 0.29, 0.19), (-1.10, 0.43, 0.05), (-0.88, 1.04, 0.16), (BACK, 1.08, 0.0)),
        0.45, (0.53, 0.93), -1.36, (-0.12, 0.17, 6),
        ((-0.32, 0.53, 0.05), (-0.94, 0.53, 0.05), (-0.81, 0.90, 0.06), (-0.32, 0.91, 0.05)), (-0.29, -0.98), 0.07, -0.53,
    ),
}  # fmt: skip


class _Shell(_Cab):
    """The van cab's way of making a skin, over another side view."""

    def __init__(self, style: Style, half: float) -> None:
        self.CORNERS = style.corners  # type: ignore[assignment]  # the van's is a fixed six
        super().__init__(half)

    def height(self, y: float) -> float:
        # From the bottom of the front the line only ever rises, bonnet and roof included.
        front = self.line[:, 1] > self.line[0, 1] + 1e-3
        return float(np.interp(y, self.line[front, 1], self.length[front]))


def _cab(name: str, units: int) -> Maker:
    style = CABS[name]

    def make(m: Model) -> None:
        cab = _Shell(style, units / 2 + 0.03)
        w = cab.half
        ss, zs = cab.body(8 * units)  # fine enough that nothing laid on the bowed front sinks into it
        waist = cab.height(style.waist)
        ss = sorted({*ss, waist})
        cut = ss.index(waist)
        side = [cab.at(s, w)[:2] for s in ss]
        round_ = [*(cab.at(0.0, z) for z in zs), *(cab.at(ss[-1], z) for z in reversed(zs))]
        back = [(z, y) for _, y, z in round_]
        for skin, part, keep in (("paint", ss[: cut + 1], -1.0), ("cream", ss[cut:], 1.0)):
            _sheet(m.mesh(skin), [[cab.at(s, z) for z in zs] for s in part])
            for out in (-1.0, 1.0):
                pts: list[Vec3] = [(x, y, out * w) for x, y in _above(side, style.waist, keep)]
                m.mesh(skin).add_polygon(pts, normal=(0.0, 0.0, out))
            rear: list[Vec3] = [(BACK, y, z) for z, y in _above(back, style.waist, keep)]
            m.mesh(skin).add_polygon(rear, normal=(1.0, 0.0, 0.0))
        under = 0.010 if name == "nose" else 0.035  # on a bonnet, a wide line runs over its edge and down the side
        _sheet(m.mesh("stripe"), cab.patch(waist - under, waist + 0.035, -w, w, 0.004, zs=zs))
        m.box("stripe", (BACK - 0.01, style.waist - 0.034, -w + 0.02), (BACK + 0.004, style.waist + 0.036, w - 0.02))
        _screen(m, cab, style, units)
        _face(m, cab, style, name, units)
        for out in (-1.0, 1.0):
            _flank(m, cab, style, name, out)
        _badge(m, cab, style.badge)
        for z in (k * w for k in ((-0.6, 0.6) if units < 2 else (-0.7, -0.4, 0.4, 0.7))):  # none ahead of the badge
            x, y, _ = cab.at(cab.height(style.corners[-2][1]) + 0.06, z)
            m.mesh("amber").add_sphere((x, y + 0.004, z), 0.034, scale=(1.3, 0.8, 1.3), segments=10, rings=6)
        # The window behind the driver, over the headboard's boards.
        half = min(0.32 * units, w - 0.16)
        m.box("rubber", (BACK - 0.01, 0.55, -half), (BACK + 0.004, 0.90, half))
        m.box("glass", (BACK - 0.01, 0.57, -half + 0.02), (BACK + 0.008, 0.88, half - 0.02))
        # The frame comes out from under it to meet the chassis.
        _rails(m, units, style.wheel, 0.0)
        m.box("chassis", (style.wheel - 0.2, -0.42, -0.3 * units), (BACK + 0.02, -0.28, 0.3 * units))
        for z in (-1, 1):  # what the gap shows: a hose to the bed's brakes
            hose: list[Vec3] = [(BACK, 0.12, z * 0.1), (BACK + 0.05, 0.02, z * 0.12), (BACK + 0.08, -0.12, z * 0.11)]
            m.mesh("rubber").add_tube(hose, 0.012, segments=6)
        _spin(m, ["wheel.near", "wheel.far"])

    return make


def _badge(m: Model, cab: _Shell, x: float) -> None:
    """The firm's badge, leaned to the fall of the roof, or its ring would sink in at one side."""
    size, roof = 0.26, cab.line[:, 1] > cab.line[-1, 1] - 0.06
    ahead, behind = (
        float(np.interp(-at, -cab.line[roof, 0][::-1], cab.line[roof, 1][::-1])) for at in (x - size, x + size)
    )
    put = lying((x, 0.0, 0.0), 2 * size)

    def leaned(onto: MeshBuilder, made: MeshBuilder) -> None:
        flat = MeshBuilder()
        put(flat, made)
        fall = (behind - ahead) / (2 * size)
        flat.positions = [(px, py + (ahead + behind) / 2 + fall * (px - x), pz) for px, py, pz in flat.positions]
        onto.merge(flat)

    emboss(m, "body", armchair(), leaned)


def _screen(m: Model, cab: _Shell, style: Style, units: int) -> None:
    w = cab.half
    s0, s1 = (cab.height(y) for y in style.screen)
    side = 0.10 if style is CABS["square"] else 0.115
    for z0, z1 in [(-w + side, w - side)] if units < 2 else [(-w + side, -0.025), (0.025, w - side)]:
        _sheet(m.mesh("rubber"), cab.patch(s0 - 0.02, s1 + 0.02, z0 - 0.02, z1 + 0.02, 0.003, 0.07, 10))
        _sheet(m.mesh("glass"), cab.patch(s0, s1, z0, z1, 0.007, 0.055, 10))
        for k in (0.3, 0.75):
            z = z0 + (z1 - z0) * k
            a, b = cab.at(s0 + 0.01, z, 0.014), cab.at(s0 + (s1 - s0) * 0.45, z - 0.12, 0.014)
            m.mesh("rubber").add_capsule(a, b, 0.006, segments=4, rings=2)


def _face(m: Model, cab: _Shell, style: Style, name: str, units: int) -> None:
    w = cab.half
    low, high, bars = style.grille
    wide = (0.40 if name == "nose" else 0.62) * w
    around = cab.patch(cab.height(low - 0.04), cab.height(high + 0.045), -wide - 0.03, wide + 0.03, 0.004, 0.04, 8 * units)  # fmt: skip
    _sheet(m.mesh("chassis"), around)
    for k in range(bars):
        s = cab.height(low + (high - low) * k / (bars - 1))
        _sheet(m.mesh("chrome"), cab.patch(s - 0.012, s + 0.012, -wide, wide, 0.012, n=8 * units))
    if name == "square":  # lamps in one dark band with the grille's foot, and a visor over the glass
        for z0, z1 in ((-w + 0.09, -w + 0.33), (w - 0.33, w - 0.09)):
            s = cab.height(style.lamp)
            _sheet(m.mesh("chassis"), cab.patch(s - 0.055, s + 0.055, z0, z1, 0.004, 0.03, 4))
            inner, outer = (z0 + 0.018, z1 - 0.075) if z0 < 0 else (z0 + 0.075, z1 - 0.018)
            _sheet(m.mesh("headlight"), cab.patch(s - 0.037, s + 0.037, inner, outer, 0.012, 0.02, 4))
            a, b = (outer + 0.012, z1 - 0.015) if z0 < 0 else (z0 + 0.015, inner - 0.012)
            _sheet(m.mesh("amber"), cab.patch(s - 0.037, s + 0.037, a, b, 0.012, 0.012, 2))
        top = cab.height(style.screen[1] + 0.055)
        rows = [[(x - dx, y + dy, z) for dx, dy in ((0.0, 0.03), (0.13, -0.015), (0.13, -0.035), (0.0, 0.0))]
                for x, y, z in (cab.at(top, z, 0.0) for z in cab.zs(-w + 0.07, w - 0.07, 6 + 2 * units))]  # fmt: skip
        _slab(m, "paint", rows)
    else:
        for z in (-w + 0.17, w - 0.17):
            x, y, _ = cab.at(cab.height(style.lamp), z)
            m.mesh("chrome").add_cylinder((x, y, z), 0.088, 0.088, 0.05, segments=18, axis="x")
            m.mesh("headlight").add_sphere((x - 0.02, y, z), 0.074, scale=(0.55, 1, 1), segments=14, rings=8)
    if name == "nose":  # a bright line down the bonnet, and a cap at the end of it
        s0, s1 = cab.height(0.25), cab.height(0.425)
        _sheet(m.mesh("chrome"), cab.patch(s0, s1, -0.012, 0.012, 0.008, 0.006, 2))
        x, y, _ = cab.at(s0, 0.0)
        m.mesh("chrome").add_sphere((x, y + 0.012, 0.0), 0.024, segments=12, rings=8)
    line = [cab.at(cab.height(-0.2), z, 0.075) for z in cab.zs(-w + 0.03, w - 0.03, 6 + 2 * units)]
    bumper = "chrome" if name == "nose" else "cream"
    profile = [(0.03, -0.06), (0.03, 0.06), (0.0, 0.075), (-0.03, 0.06), (-0.03, -0.06), (0.0, -0.075), (0.03, -0.06)]
    _sheet(m.mesh(bumper), [[(x + dx, y + dy, z) for dx, dy in profile] for x, y, z in line])
    for x, y, z in (line[0], line[-1]):
        m.mesh(bumper).add_sphere((x, y, z), 0.03, scale=(1, 2.45, 1), segments=8, rings=6)


def _slab(m: Model, skin: str, rows: Sequence[Sequence[Vec3]]) -> None:
    """A bar whose outline changes along Z, with flat sides and shut ends."""
    mesh = m.mesh(skin)
    for a, b in pairwise(rows):
        for k in range(len(a)):
            n = (k + 1) % len(a)
            mesh.add_quad(a[k], a[n], b[n], b[k])
    mesh.add_polygon(list(rows[0]), normal=(0.0, 0.0, -1.0))
    mesh.add_polygon(list(rows[-1]), normal=(0.0, 0.0, 1.0))


def _flank(m: Model, cab: _Shell, style: Style, name: str, out: float) -> None:
    """One side of the cab: window, door, step, wheel and mirror."""
    w = cab.half

    def slab(skin: str, outline: Sequence[Vec2], a: float, b: float) -> None:
        low, high = sorted((out * (w + a), out * (w + b)))
        m.mesh(skin).add_extruded_xy(outline, low, high)

    window = rounded(style.window)
    slab("rubber", window, -0.01, 0.003)
    cx, cy = (sum(p[i] for p in style.window) / len(style.window) for i in (0, 1))
    slab("glass", [(cx + (x - cx) * 0.95, cy + (y - cy) * 0.91) for x, y in window], 0, 0.007)
    front = cab.at(cab.height(style.waist), w)[0]
    slab("stripe", box2(front, style.waist - 0.034, BACK - 0.004, style.waist + 0.036), -0.01, 0.004)
    for x in style.doors:
        slab("black", box2(x - 0.004, -0.02, x + 0.004, style.waist - 0.034), -0.01, 0.002)
    slab("chrome", box2(style.doors[1] + 0.06, style.waist - 0.13, style.doors[1] + 0.18, style.waist - 0.105, 0.01), 0.0, 0.03)  # fmt: skip
    slab("aluminium", box2(style.doors[1] + 0.12, -0.28, style.doors[0] - 0.02, -0.24), -0.04, 0.06)
    x, r = style.wheel, TYRE
    slab("black", oval(x, AXLE, r + 0.03, n=20, a=0, b=180), -0.01, 0.004)
    thick, reach = (0.10, 0.075) if name == "nose" else (0.075, 0.07)
    guard = [*oval(x, AXLE, r + thick, n=19, a=2, b=178), *reversed(oval(x, AXLE, r + 0.035, n=19, a=2, b=178))]
    slab("stripe", guard, -0.02, reach)
    node = "wheel.near" if out > 0 else "wheel.far"
    m.node(node, (x, AXLE, out * (w - 0.03)))
    _drum(m, x, out * (w - 0.03))
    _wheel(m, node, out)
    fx = style.window[1][0] + 0.03
    foot: Vec3 = (fx, style.window[1][1] + 0.11, out * (w - 0.02))
    head: Vec3 = (fx - 0.06, foot[1] + 0.12, out * (w + 0.13))
    m.mesh("black").add_capsule(foot, head, 0.011, segments=6, rings=2)
    m.box("paint", (head[0] - 0.03, foot[1] + 0.02, head[2] - 0.045), (head[0] + 0.015, foot[1] + 0.24, head[2] + 0.045), 0.01)  # fmt: skip
    m.box("chrome", (head[0] + 0.013, foot[1] + 0.035, head[2] - 0.036), (head[0] + 0.02, foot[1] + 0.225, head[2] + 0.036))  # fmt: skip
    if name == "nose":  # an exhaust up each side of the cabin's back, in the gap before the headboard
        z = out * (w - 0.10)
        pipe: list[Vec3] = [(BACK + 0.045, -0.2, z), (BACK + 0.045, 1.14, z), (BACK + 0.02, 1.21, z)]
        m.mesh("chrome").add_tube(pipe, 0.028, segments=10)
        m.mesh("black").add_cylinder((BACK + 0.045, 0.62, z), 0.036, 0.036, 0.5, segments=12)


def _drum(m: Model, x: float, z: float) -> None:
    """The brake behind a wheel, which shuts the hollow at its back."""
    inner = z - math.copysign(0.04, z)
    m.mesh("black").add_cylinder((x, AXLE, inner), 0.156, 0.156, 0.056, segments=20, axis="z")


# ---- the chassis -----------------------------------------------------------------------------------------------------


def _rails(m: Model, units: int, x0: float, x1: float) -> None:
    for side in (-1, 1):
        z = side * (units / 2 - RAIL)
        for y0, y1 in ((UNDER - 0.025, UNDER), (RAIL_LOW, RAIL_LOW + 0.025)):
            m.box("running gear", (x0, y0, z - 0.032), (x1, y1, z + 0.032))
        m.box("running gear", (x0, RAIL_LOW, z - 0.012), (x1, UNDER, z + 0.012))


def _frame(units: int) -> Maker:
    """One unit of ladder: two rails, a rung in the middle, and half of one at each end."""

    def make(m: Model) -> None:
        _rails(m, units, -0.5, 0.5)
        half = units / 2 - RAIL
        for x0, x1 in ((-0.5, -0.47), (-0.03, 0.03), (0.47, 0.5)):
            m.box("running gear", (x0, RAIL_LOW + 0.03, -half), (x1, UNDER - 0.03, half))
        for side in (-1, 1):  # rivets, on the web that shows
            for x in (-0.4, -0.1, 0.1, 0.4):
                m.mesh("steel").add_sphere((x, -0.16, side * (half + 0.013)), 0.011, segments=6, rings=4)
        m.mesh("rubber").add_cylinder((0, -0.14, half - 0.05), 0.012, 0.012, 1.0, segments=6, axis="x")

    return make


def _axle(units: int) -> Maker:
    """A driven axle on leaf springs, with its two wheels and their guards. It goes anywhere along the frame."""

    def make(m: Model) -> None:
        rail, wheel = units / 2 - RAIL, units / 2 - 0.045
        m.mesh("running gear").add_cylinder((0, AXLE, 0), 0.042, 0.042, 2 * wheel, segments=12, axis="z")
        m.mesh("running gear").add_sphere((0, AXLE, 0), 0.105, scale=(1, 1, 0.8), segments=14, rings=8)
        names: list[str] = []
        for side, name in ((1.0, "wheel.near"), (-1.0, "wheel.far")):
            for k in range(3):  # springs: each leaf shorter than the one above
                y, reach = RAIL_LOW - 0.045 - 0.014 * k, 0.33 - 0.09 * k
                leaf = stroke([(reach * t, y - 0.035 * (1 - t * t)) for t in (-1, -0.6, -0.2, 0.2, 0.6, 1)], 0.011)
                z0, z1 = sorted((side * (rail - 0.03), side * (rail + 0.03)))
                m.mesh("steel").add_extruded_xy(leaf, z0, z1)
            for x in (-0.33, 0.33):
                m.box("running gear", (x - 0.02, RAIL_LOW - 0.055, side * rail - 0.025), (x + 0.02, RAIL_LOW, side * rail + 0.025))  # fmt: skip
            # The bed is a centimetre over the tyre, so the guard is flat on top.
            arc = [(px, min(py, UNDER - 0.007)) for px, py in oval(0, AXLE, TYRE + 0.035, n=25, a=6, b=174)]
            low, high = sorted((side * (wheel - 0.11), side * (wheel + 0.085)))
            m.mesh("black").add_extruded_xy(stroke(arc, 0.012), low, high)
            m.node(name, (0.0, AXLE, side * wheel))
            _drum(m, 0.0, side * wheel)
            _wheel(m, name, side)
            names.append(name)
        _spin(m, names)

    return make


def _tail(units: int) -> Maker:
    """The chassis' end: a beam across it at bumper height, with the lamps."""

    def make(m: Model) -> None:
        half, rail = units / 2, units / 2 - RAIL
        m.box("running gear", (-0.028, RAIL_LOW - 0.004, -rail - 0.036), (0.006, UNDER - 0.004, rail + 0.036))
        for side in (-1, 1):
            z = side * rail
            m.box("running gear", (-0.05, -0.34, z - 0.03), (0.0, RAIL_LOW, z + 0.03))
            low, high = sorted((side * (half - 0.21), side * (half - 0.005)))
            m.box("black", (0.005, -0.355, low), (0.078, -0.225, high), 0.01)
            for skin, a, b in (("tail light", 0.02, 0.115), ("amber", 0.125, 0.195)):
                low, high = sorted((side * (half - a), side * (half - b)))
                m.box(skin, (0.07, -0.335, low), (0.088, -0.245, high), 0.008)
        m.box("aluminium", (0.0, -0.355, -half + 0.21), (0.06, -0.235, half - 0.21), 0.012)
        m.box("stripe", (0.055, -0.33, -0.17), (0.066, -0.26, 0.17), 0.004)  # its number plate, left blank
        m.mesh("steel").add_tube([(0.0, -0.18, -0.05), (0.06, -0.18, -0.03), (0.06, -0.18, 0.03), (0.0, -0.18, 0.05)], 0.012, segments=8)  # fmt: skip

    return make


def _tank(m: Model) -> None:
    """A fuel tank hung on the rail, its outer side a little inside z = 0."""
    y, z, r = -0.33, -0.15, 0.115
    m.mesh("aluminium").add_cylinder((0, y, z), r, r, 0.52, segments=24, axis="x")
    for side in (-1, 1):
        m.mesh("aluminium").add_sphere((side * 0.26, y, z), r, scale=(0.22, 1, 1), segments=24, rings=8)
        x = side * 0.16
        band = [*oval(z, y, r + 0.008, n=25, a=0, b=360)]
        m.mesh("black").add_extruded_zy(band, x - 0.018, x + 0.018)
        m.box("running gear", (x - 0.02, RAIL_LOW - 0.05, -0.32), (x + 0.02, RAIL_LOW + 0.03, z), 0.004)
    m.mesh("stripe").add_cylinder((-0.02, y + r + 0.012, z + 0.02), 0.032, 0.032, 0.03, segments=14)


def _box(m: Model) -> None:
    """A tool locker in the same place."""
    m.box("black", (-0.27, -0.45, -0.29), (0.27, -0.2, -0.04), 0.015)
    m.box("aluminium", (-0.25, -0.43, -0.045), (0.25, -0.22, -0.03), 0.008)
    m.box("steel", (-0.05, -0.29, -0.032), (0.05, -0.265, -0.018), 0.005)
    for x in (-0.19, 0.19):
        m.box("steel", (x - 0.03, -0.225, -0.036), (x + 0.03, -0.205, -0.022))
        m.box("running gear", (x - 0.02, -0.21, -0.32), (x + 0.02, UNDER - 0.03, -0.24))


def _outrigger(m: Model) -> None:
    """A tapered arm from the rail to the edge of a bed that is half a square wider at this side."""
    arm = [
        (-RAIL + 0.03, RAIL_LOW),
        (0.02, RAIL_LOW + 0.05),
        (0.49, UNDER - 0.035),
        (0.49, UNDER),
        (-RAIL + 0.03, UNDER),
    ]
    m.mesh("running gear").add_extruded_zy(arm, -0.012, 0.012)
    m.box("running gear", (-0.035, UNDER - 0.014, -RAIL + 0.03), (0.035, UNDER, 0.49))
    foot = [(-RAIL + 0.03, RAIL_LOW - 0.006), (0.02, RAIL_LOW + 0.044), (0.49, UNDER - 0.041), (0.49, UNDER - 0.029), (0.02, RAIL_LOW + 0.056), (-RAIL + 0.03, RAIL_LOW + 0.006)]  # fmt: skip
    m.mesh("running gear").add_extruded_zy(foot, -0.035, 0.035)


# ---- the bed ---------------------------------------------------------------------------------------------------------


def _bearers(m: Model, top: float) -> None:
    """What carries a square of deck: seen from the side, and all there is under an overhang."""
    for x in (-0.25, 0.25):
        m.box("bed frame", (x - 0.03, UNDER, -0.5), (x + 0.03, top, 0.5))
    for z in (-0.36, 0.36):
        m.box("bed frame", (-0.5, UNDER + 0.012, z - 0.025), (0.5, top, z + 0.025))


def _timber(seed: int) -> Maker:
    def make(m: Model) -> None:
        inner, boards = 0.486, 5  # inside the grid line, as the van's floor is; wider boards than its six
        wide = 2 * inner / boards
        _bearers(m, -0.035)
        m.box("black", (-0.5, -0.036, -0.5), (0.5, -0.03, 0.5))  # so that no light comes up between the boards
        for i in range(boards):
            z = -inner + (i + 0.5) * wide
            made = MeshBuilder()
            made.add_beveled_box((0, -0.0165, z), (2 * inner, 0.033, wide - 0.009), 0.005)
            _grained(made, "x", (seed * 0.31 + i * 0.43, seed * 0.19 + i * 0.27))
            m.mesh("deck wood").merge(made)
            for x in (-0.25, 0.25):  # bolts into the bearers
                for dz in (-0.05, 0.05):
                    _stud(m, x, z + dz)
        _grid_edge(m, "gridline")

    return make


def _stud(m: Model, x: float, z: float) -> None:
    m.mesh("steel").add_cylinder((x, 0.0004, z), 0.009, 0.008, 0.0016, segments=8)


def _plate(m: Model) -> None:
    """Steel tread plate. Its lozenges are shape and not picture, so another metal, or a baked surface, keeps them."""
    inner, n = 0.486, 9
    _bearers(m, -0.025)
    m.box("deck steel", (-inner, -0.02, -inner), (inner, -0.007, inner))
    m.box("bed frame", (-0.5, -0.032, -0.5), (0.5, -0.016, 0.5))
    mesh, step = m.mesh("deck steel"), 2 * inner / n
    for i in range(n):
        for j in range(n):
            x, z = -inner + (i + 0.5) * step, -inner + (j + 0.5) * step
            a = math.radians(45 if (i + j) % 2 else -45)
            long, short = 0.046, 0.014
            tips = [(long, 0.0), (0.0, short), (-long, 0.0), (0.0, -short)]
            foot: list[Vec3] = [(x + p * math.cos(a) - q * math.sin(a), -0.005, z + p * math.sin(a) + q * math.cos(a)) for p, q in tips]  # fmt: skip
            for k in range(4):
                p, q, top = foot[(k + 1) % 4], foot[k], (x, 0.0, z)
                mesh.add_triangle(p, q, top, uvs=((p[0], p[2]), (q[0], q[2]), (x, z)))
    _grid_edge(m, "gridline")


def _board(m: Model) -> None:
    """One smooth sheet a square, screwed down at its rim: the deck that shows another material best."""
    inner = 0.486
    _bearers(m, -0.035)
    made = MeshBuilder()
    made.add_beveled_box((0, -0.0175, 0), (2 * inner, 0.035, 2 * inner), 0.003)
    _grained(made, "x", (0.0, 0.0))
    m.mesh("deck ply").merge(made)
    for a in (-0.45, -0.15, 0.15, 0.45):
        for b in (-0.45, 0.45):
            _stud(m, a, b)
            if abs(a) < 0.4:
                _stud(m, b, a)
    _grid_edge(m, "gridline")


def _rim(m: Model) -> None:
    """The steel edge every bed has, level with its deck, with a rail to rope a load to."""
    outline = [(0.0, -0.10), (EDGE - 0.012, -0.10), (EDGE, -0.088), (EDGE, -0.012), (EDGE - 0.012, 0.0), (0.0, 0.0)]
    m.mesh("bed frame").add_extruded_zy(outline, -0.5, 0.5)


def _side_plain(m: Model) -> None:
    _rim(m)
    for x in (-0.25, 0.25):
        hook: list[Vec3] = [(x - 0.05, -0.10, 0.05), (x - 0.04, -0.135, 0.055), (x + 0.04, -0.135, 0.055), (x + 0.05, -0.10, 0.05)]  # fmt: skip
        m.mesh("steel").add_tube(hook, 0.008, segments=6)
    m.box("amber", (-0.035, -0.068, EDGE - 0.004), (0.035, -0.032, EDGE + 0.006), 0.004)


def _side_drop(m: Model) -> None:
    """A board on hinges. Its hinge line is the outer top edge of the rim, so that it hangs clear when it is down."""
    _rim(m)
    tall, y0, z0 = 0.32, 0.008, 0.006  # the board, from the hinge's own middle
    m.node("board", (0.0, 0.0, EDGE))
    face = [(-0.052, y0), (-z0, y0)]
    n = 4
    for k in range(n):  # pressed ribs along the outside
        a, b = y0 + (tall - y0) * k / n, y0 + (tall - y0) * (k + 1) / n
        face += [(-z0, a + 0.012), (-0.018, a + 0.022), (-0.018, b - 0.022), (-z0, b - 0.012)]
    face += [(-z0, tall), (-0.052, tall)]
    m.mesh("side paint", "board").add_extruded_zy(face, -0.497, 0.497)
    m.box("bed frame", (-0.5, tall - 0.004, -0.056), (0.5, tall + 0.018, 0.0), 0.005, "board")
    for x in (-0.33, 0.33):
        m.mesh("steel", "board").add_cylinder((x, 0.0, 0.0), 0.013, 0.013, 0.11, segments=10, axis="x")
        m.box("steel", (x - 0.022, 0.0, -0.008), (x + 0.022, 0.13, 0.004), 0.002, "board")
    for x in (-0.462, 0.462):  # half a latch's plate at each end: two boards side by side share a latch
        m.box("steel", (x - 0.03, tall - 0.11, -0.012), (x + 0.03, tall - 0.045, 0.004), 0.003, "board")
    m.mesh("steel", "board").add_tube([(-0.06, 0.245, -0.012), (-0.05, 0.245, 0.018), (0.05, 0.245, 0.018), (0.06, 0.245, -0.012)], 0.008, segments=6)  # fmt: skip
    times = [0.0, 0.12, 0.24, 0.36, 0.48, 0.56, 0.64, 0.72, 0.81, 0.9]
    turns: list[Quat] = []
    for degrees in (0, 9, 36, 82, 145, 180, 166, 180, 175, 180):
        a = math.radians(degrees) / 2
        turns.append((math.sin(a), 0.0, 0.0, math.cos(a)))
    m.move("drop", times, [("board", "rotation", turns)])


STAKE = 0.72


def _stake(m: Model, x: float, z: float) -> None:
    m.box("side wood", (x - 0.028, -0.06, z - 0.022), (x + 0.028, STAKE, z + 0.022), 0.006, grain="y")
    m.box("bed frame", (x - 0.042, -0.1, z - 0.026), (x + 0.042, 0.03, z + 0.034), 0.004)  # its pocket


def _side_stake(m: Model) -> None:
    _rim(m)
    for x in (-0.25, 0.25):
        _stake(m, x, 0.054)
    for k, y in enumerate((0.09, 0.29, 0.49)):
        made = MeshBuilder()
        made.add_beveled_box((0, y + 0.065, 0.016), (0.996, 0.13, 0.026), 0.006)
        _grained(made, "x", (0.41 * k, 0.29 * k))
        m.mesh("side wood").merge(made)
        for x in (-0.25, 0.25):
            m.mesh("steel").add_cylinder((x, y + 0.065, 0.078), 0.011, 0.011, 0.008, segments=8, axis="z")


def _side_kerb(m: Model) -> None:
    """A low lip that stops a wheel or a sliding crate, with rings to chain down to."""
    _rim(m)
    lip = rounded([(0.018, -0.005, 0), (EDGE, -0.005, 0), (EDGE, 0.05, 0.012), (EDGE - 0.018, 0.075, 0.012), (0.036, 0.075, 0.012), (0.018, 0.05, 0.012)], 3)  # fmt: skip
    m.mesh("side paint").add_extruded_zy(lip, -0.5, 0.5)
    for k in range(4):  # warning marks on the lip, seen from above
        x = -0.375 + 0.25 * k
        m.mesh("black").add_prism([(x - 0.07, 0.038), (x + 0.02, 0.038), (x + 0.07, 0.060), (x - 0.02, 0.060)], 0.075, 0.0762, cap_bottom=False)  # fmt: skip
    for x in (-0.25, 0.25):
        m.box("steel", (x - 0.03, -0.075, EDGE - 0.002), (x + 0.03, -0.03, EDGE + 0.004), 0.002)
        m.mesh("steel").add_torus((x, -0.075, EDGE + 0.008), 0.026, 0.006, major_segs=14, minor_segs=6, axis="z")


def _corner(style: str) -> Maker:
    """Where two sides meet: a square of `EDGE`, outwards to +X and +Z, the same along both, so that four turns do."""

    def make(m: Model) -> None:
        plan = rounded([(0, 0, 0), (EDGE, 0, 0), (EDGE, EDGE, 0.03), (0, EDGE, 0)], 5)
        m.mesh("bed frame").add_prism(plan, -0.10, 0.0)
        if style == "drop":
            m.mesh("bed frame").add_prism([(0.022 + x * 0.7, 0.022 + z * 0.7) for x, z in plan], 0.0, 0.352)
            m.mesh("steel").add_sphere((0.05, 0.352, 0.05), 0.022, scale=(1, 0.5, 1), segments=10, rings=6)
        elif style == "stake":
            post = [(0.004 + x * 0.88, 0.004 + z * 0.88) for x, z in plan]
            m.mesh("bed frame").add_prism(post, 0.0, STAKE + 0.012)
        elif style == "kerb":
            m.mesh("side paint").add_prism(plan, -0.005, 0.075)

    return make


def _head(kind: str) -> Maker:
    """A metre of headboard, made like a side: its face to the load on z = 0."""

    def make(m: Model) -> None:
        _rim(m)
        for x0, x1 in ((-0.5, -0.475), (0.475, 0.5)):
            m.box("bed frame", (x0, 0.0, 0.02), (x1, HEAD - 0.03, 0.065))
        m.mesh("bed frame").add_cylinder((0, HEAD - 0.03, 0.042), 0.03, 0.03, 1.0, segments=12, axis="x")
        if kind == "boards":
            for k in range(4):
                made = MeshBuilder()
                made.add_beveled_box((0, 0.075 + 0.135 * k, 0.024), (0.95, 0.128, 0.028), 0.005)
                _grained(made, "x", (0.37 * k, 0.23 * k))
                m.mesh("side wood").merge(made)
            m.box("bed frame", (-0.5, 0.548, 0.015), (0.5, 0.575, 0.065), 0.004)
            bars, y0 = [-0.3, -0.1, 0.1, 0.3], 0.57
        elif kind == "panel":
            outline = [(0.03, 0.0), (0.046, 0.0), (0.046, 0.53), (0.03, 0.53)]
            m.mesh("side paint").add_extruded_zy(outline, -0.476, 0.476)
            for x in (-0.3, 0.0, 0.3):
                for low, high in ((0.012, 0.032), (0.044, 0.062)):
                    m.box("side paint", (x - 0.1, 0.06, low), (x + 0.1, 0.47, high), 0.009)
            m.box("bed frame", (-0.5, 0.525, 0.015), (0.5, 0.552, 0.065), 0.004)
            bars, y0 = [-0.3, -0.1, 0.1, 0.3], 0.55
        else:  # bars from top to bottom, crossed twice
            for y in (0.34, 0.67):
                m.box("bed frame", (-0.5, y - 0.018, 0.028), (0.5, y + 0.018, 0.056), 0.004)
            bars, y0 = [-0.32, -0.16, 0.0, 0.16, 0.32], 0.0
        for x in bars:
            m.mesh("bed frame").add_cylinder((x, (y0 + HEAD - 0.03) / 2, 0.042), 0.012, 0.012, HEAD - 0.03 - y0, segments=8)  # fmt: skip

    return make


def _post(m: Model) -> None:
    """The headboard's end, outwards to -X and both ways alike in Z, so one piece does for both sides."""
    e = EDGE + 0.004  # it laps over the rims that meet in it, so no two faces lie in one plane
    plan = rounded([(-e, -e, 0.02), (0.0, -e, 0.02), (0.0, e, 0.02), (-e, e, 0.02)], 3)
    m.mesh("bed frame").add_prism(plan, -0.104, 0.003)
    m.mesh("bed frame").add_cylinder((-0.042, HEAD / 2, 0.0), 0.034, 0.034, HEAD, segments=14)
    m.mesh("bed frame").add_sphere((-0.042, HEAD, 0.0), 0.034, scale=(1, 0.6, 1), segments=14, rings=6)
    for y in (0.42, 0.88):
        m.mesh("steel").add_cylinder((-0.042, y, 0.0), 0.039, 0.039, 0.02, segments=14)


# ---- the list --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Bed:
    """A kind of flatbed: its sides, and the deck and headboard it has unless others are asked for."""

    deck: str
    head: str


BEDS: dict[str, Bed] = {
    "plain": Bed("timber", "boards"),
    "drop": Bed("ply", "panel"),
    "stake": Bed("timber", "boards"),
    "kerb": Bed("chequer", "bars"),
}
DECKS: dict[str, tuple[str, ...]] = {
    "timber": ("lorry-bed-deck-timber", "lorry-bed-deck-timber-b", "lorry-bed-deck-timber-c"),
    "ply": ("lorry-bed-deck-ply",),
    "chequer": ("lorry-bed-deck-chequer",),
}
SIDES: dict[str, Maker] = {"plain": _side_plain, "drop": _side_drop, "stake": _side_stake, "kerb": _side_kerb}

LORRY: dict[str, tuple[Maker, str]] = {
    **{f"lorry-cab-{s}-{w}": (_cab(s, w), "animated") for s in CABS for w in (1, 2)},
    **{f"lorry-chassis-frame-{w}": (_frame(w), "tile") for w in (1, 2)},
    **{f"lorry-chassis-axle-{w}": (_axle(w), "animated") for w in (1, 2)},
    **{f"lorry-chassis-tail-{w}": (_tail(w), "tile") for w in (1, 2)},
    "lorry-chassis-tank": (_tank, "tile"),
    "lorry-chassis-box": (_box, "tile"),
    "lorry-chassis-outrigger": (_outrigger, "tile"),
    **{stem: (_timber(i), "tile") for i, stem in enumerate(DECKS["timber"])},
    "lorry-bed-deck-ply": (_board, "tile"),
    "lorry-bed-deck-chequer": (_plate, "tile"),
    **{f"lorry-bed-side-{s}": (make, "tile animated" if s == "drop" else "tile") for s, make in SIDES.items()},
    **{f"lorry-bed-corner-{s}": (_corner(s), "tile") for s in SIDES},
    **{f"lorry-bed-head-{k}": (_head(k), "tile") for k in ("boards", "panel", "bars")},
    "lorry-bed-post": (_post, "tile"),
}

# A part's id, and the materials it changes. A wood is painted from a picture, so its patch is the whole of it.
PAINTED: dict[str, tuple[str, ...]] = {
    "paint": ("paint", "mark"),
    "deck": ("deck wood", "deck ply", "deck steel"),
    "sides": ("side wood", "side paint"),
    "cream": ("cream",),
    "stripe": ("stripe", "hub"),
    "chassis": ("running gear",),
    "frame": ("bed frame",),
    "gridline": ("gridline",),
}

Placed = tuple[str, Vec3, float]


def sizes() -> list[tuple[int, int, int, int]]:
    """Every size there is: the chassis' length and width, and the bed's."""
    return [
        (length, width, columns, rows)
        for length in range(1, 5)
        for width in (1, 2)
        for columns in range(1, min(4, length + 1) + 1)
        for rows in (width, width + 1)
    ]


def lorry_layout(
    length: int,
    width: int,
    columns: int,
    rows: int,
    *,
    style: str = "plain",
    cab: str = "round",
    deck: str | None = None,
    lifted: Collection[str] = (),
) -> list[Placed]:
    """Every piece of a lorry: its stem, where it goes, and its turn about Y in degrees.

    The chassis is `length` by `width` units and the bed `columns` by `rows` squares, centred on (0, 0, 0). `style` is the
    bed's sides (`BEDS`), `deck` another deck than the style's own. `lifted` names sides ("near", "far", "rear") that are
    taken off, down to the rim: from above, a tall near side would hide the squares behind it."""
    if not (1 <= length <= 4 and 1 <= width <= 2):
        raise ValueError(f"A lorry's chassis is 1 to 4 units long and 1 or 2 wide; not {length} by {width}.")
    if not (1 <= columns <= 4 and 1 <= rows <= 3):
        raise ValueError(f"A lorry's bed is 1 to 4 squares long and 1 to 3 wide; not {columns} by {rows}.")
    if rows not in (width, width + 1):
        raise ValueError(f"A bed is as wide as its chassis or one square wider; not {rows} on {width}.")
    if columns > length + 1:
        raise ValueError(f"A bed is at most one square longer than its chassis; not {columns} on {length}.")
    for asked, known in ((style, BEDS), (cab, CABS), (deck or "timber", DECKS)):
        if asked not in known:
            raise ValueError(f"There is no {asked!r}; there are {', '.join(known)}.")
    if unknown := set(lifted) - {"near", "far", "rear"}:
        raise ValueError(f"A side is near, far or rear; not {', '.join(sorted(unknown))}.")
    front, side, edge = -columns / 2, width / 2, rows / 2
    end = front + length
    wheels = [end - back for back in AXLES[length]]
    out: list[Placed] = [(f"lorry-cab-{cab}-{width}", (front, 0.0, 0.0), 0.0)]
    out += [(f"lorry-chassis-frame-{width}", (front + i + 0.5, 0.0, 0.0), 0.0) for i in range(length)]
    out += [(f"lorry-chassis-axle-{width}", (x, 0.0, 0.0), 0.0) for x in wheels]
    out.append((f"lorry-chassis-tail-{width}", (end, 0.0, 0.0), 0.0))
    for i in range(length - len(wheels)):  # the units ahead of the wheels have room for something at their sides
        x = front + i + 0.5
        near, far = ("tank", "box") if i % 2 == 0 else ("box", "tank")
        out += [(f"lorry-chassis-{near}", (x, 0.0, side), 0.0), (f"lorry-chassis-{far}", (x, 0.0, -side), 180.0)]
    if rows > width:
        for x in _arms(front, columns, end):
            if all(abs(x - w) > TYRE + 0.09 for w in wheels):
                out += [("lorry-chassis-outrigger", (x, 0.0, s * side), 0.0 if s > 0 else 180.0) for s in (1, -1)]
    cuts = DECKS[deck or BEDS[style].deck]
    xs = [c - (columns - 1) / 2 for c in range(columns)]
    zs = [r - (rows - 1) / 2 for r in range(rows)]
    out += [(cuts[(c + 2 * r) % len(cuts)], (x, 0.0, z), 0.0) for c, x in enumerate(xs) for r, z in enumerate(zs)]
    made = {s: "lorry-bed-side-" + ("plain" if s in lifted else style) for s in ("near", "far", "rear")}
    for x in xs:
        out += [(made["near"], (x, 0.0, edge), 0.0), (made["far"], (x, 0.0, -edge), 180.0)]
    for z in zs:
        out += [(made["rear"], (-front, 0.0, z), 90.0), (f"lorry-bed-head-{BEDS[style].head}", (front, 0.0, z), -90.0)]
    out += [(f"lorry-bed-corner-{style}", (-front, 0.0, s * edge), 0.0 if s > 0 else 90.0) for s in (1, -1)]
    out += [("lorry-bed-post", (front, 0.0, s * edge), 0.0) for s in (1, -1)]
    return out


def _arms(front: float, columns: int, end: float) -> list[float]:
    """Where a wide bed is held: between its squares, and just inside each end of the chassis it is held by."""
    inside = [min(max(front + k, front + 0.06), end - 0.06, front + columns - 0.06) for k in range(columns + 1)]
    return sorted(set(inside))


def finish(stem: str, wanted: Mapping[str, str]) -> dict[str, str]:
    """What to ask Etch for this piece, out of what is wanted of the whole lorry: `{"colour.paint": "red",
    "material.deck": "oak"}` asks nothing of an axle, which has neither part."""
    have = {part["id"] for part in _PARTS[stem]}
    return {ask: value for ask, value in wanted.items() if ask.partition(".")[2] in have}


def _made(stem: str) -> Model:
    m = Model(seed=7)
    LORRY[stem][0](m)
    return m


def _parts(stem: str) -> list[dict[str, Any]]:
    scene = _made(stem).scene
    out: list[dict[str, Any]] = []
    for part, materials in PAINTED.items():
        here = [n for n in materials if scene.has_material(n)]
        if here:
            skin = SKINS[here[0]]
            entry = {"id": part, "default": skin.colour, "any_colour": True, "materials": here}
            if not skin.tinted:
                entry["swatches"] = [[0.0, 0.0, 1.0, 1.0]]
            out.append(entry)
    if out:
        out[0]["main"] = True
    return out


_PARTS: dict[str, list[dict[str, Any]]] = {stem: _parts(stem) for stem in LORRY}
ENTRIES: list[dict[str, Any]] = [
    {
        "name": "freight shift",
        "variant": stem,
        "file": f"freight-{stem}",
        "category": "vehicle",
        "tags": f"freight lorry {tags}",
        "parts": _PARTS[stem],
    }
    for stem, (_, tags) in LORRY.items()
]


def build(file_stem: str, path: Path) -> int:
    """Writes the model `freight-lorry-<piece>` to `path` and returns how many triangles it has."""
    return _made(file_stem.removeprefix("freight-")).write(path)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for made in ENTRIES:
        to = folder / f"{made['file']}.glb"
        triangles = build(made["file"], to)
        print(f"{made['file']:36} {triangles:6} tris {to.stat().st_size / 1024:6.0f} KB")
