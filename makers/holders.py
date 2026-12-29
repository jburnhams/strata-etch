"""A cage and a glass case as kits of small pieces, so one set of models makes every size and nothing is stretched.

Where the pieces go, and each one's own 0, are in `etch.solid.kit_layouts`; Etch puts them together, with a model inside,
at `/api/v1/kits/cage/model.glb` and `/api/v1/kits/glass-case/model.glb`. Sizes are whole metres: 1 to 4 long, 1 to 3 wide
and 1 to 3 high, the squares cargo stands on. The surfaces and the `Model` are the van's (`freight_depot`).

Pieces that meet end to end have no ends: `_run` leaves them open, since an end is either against the next metre or in the
plane of the side round the corner, where it would show through. The foot and cap over a corner stand 2 mm outside the
footprint, so that no two faces lie in one plane.

Parts to recolour or make of another material (`colour.<part>`, `material.<part>`), the same ids all through a kit:

    cage        paint (base, posts, rim and door frame), bars, floor, straw
    glass case  wood (the base), metal (posts, rim and plate), lining (what things stand on), glass

Moves: the cage's doors `open` (1.2 s, to a little past a right angle; play it backwards to shut). A door two metres tall
is two pieces on one hinge line, and they turn as one.
"""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from typing import Any

from freight_depot import SKINS, Maker, Model, Quat, _grained
from strata_python.model3d.builder import MeshBuilder, Vec3

from etch.solid import compose
from etch.solid.kit_layouts import CAGE_FLOOR, CASE_FLOOR, case_layout

LINE = 0.020  # how far in from the footprint the middle of a bar or a pane is
ROUND = 0.010  # a bar's radius
STEP = 1 / 6  # from bar to bar: too close for a figure.s head to pass
OUT = 0.002  # how far a corner's foot and cap stand outside the footprint


def _run(m: Model, skin: str, low: Vec3, high: Vec3, along: int, bevel: float) -> None:
    """A bar of four sides and bevelled corners, running the whole of axis `along` and open at both ends."""
    u, v = [((1, 2), (2, 0), (0, 1))[along][k] for k in (0, 1)]
    u0, u1, v0, v1, b = low[u], high[u], low[v], high[v], bevel
    ring = [
        (u0 + b, v0),
        (u1 - b, v0),
        (u1, v0 + b),
        (u1, v1 - b),
        (u1 - b, v1),
        (u0 + b, v1),
        (u0, v1 - b),
        (u0, v0 + b),
    ]

    def at(k: int, end: float) -> Vec3:
        out = [0.0, 0.0, 0.0]
        out[along], out[u], out[v] = end, *ring[k % 8]
        return (out[0], out[1], out[2])

    made = MeshBuilder()
    for k in range(8):
        a, z = low[along], high[along]
        made.add_quad(at(k, z), at(k, a), at(k + 1, a), at(k + 1, z))
    if SKINS[skin].program == "wood_grain":
        _grained(made, "xyz"[along], (0.37 * low[1], 1.7 * high[1]))
    m.mesh(skin).merge(made)


# ---- the cage --------------------------------------------------------------------------------------------------------


def _bar(m: Model, a: Vec3, b: Vec3, r: float = ROUND, node: str = "body", skin: str = "cage bars") -> None:
    """An open tube: both ends are always inside something."""
    axis = max(range(3), key=lambda i: abs(b[i] - a[i]))
    middle: Vec3 = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2)
    m.mesh(skin, node).add_cylinder(
        middle,
        r,
        r,
        abs(b[axis] - a[axis]),
        segments=8,
        axis="xyz"[axis],
        cap_bottom=False,
        cap_top=False,
    )


def _cage_floor(m: Model) -> None:
    m.mesh("cage paint").add_box((0, 0.04, 0), (1.0, 0.04, 1.0), faces=("ny",))
    boards = 5
    for k in range(boards):
        z = -0.5 + (k + 0.5) / boards
        made = MeshBuilder()  # with no ends: they would show through the base at the footprint
        made.add_box((0, CAGE_FLOOR - 0.01, z), (1.0, 0.02, 1 / boards - 0.006), faces=("py", "pz", "nz"))
        _grained(made, "x", (0.37 * k, 0.21 * k))
        m.mesh("cage floor").merge(made)
    m.mesh("cage bars").add_box((0, CAGE_FLOOR - 0.02, 0), (1.0, 0.01, 1.0), faces=("py",))  # dark between the boards
    some = random.Random(4)  # noqa: S311 - the same straw every time
    for _ in range(46):  # flat enough that nothing standing here is wading in it
        x, z, a = some.uniform(-0.4, 0.4), some.uniform(-0.4, 0.4), some.uniform(0, math.pi)
        long, y = some.uniform(0.05, 0.10), CAGE_FLOOR + some.uniform(0.001, 0.006)
        dx, dz, ex, ez = math.cos(a) * long, math.sin(a) * long, -math.sin(a) * 0.004, math.cos(a) * 0.004
        tip = some.uniform(0.0, 0.012)
        m.mesh("straw").add_quad(
            (x - dx - ex, y, z - dz - ez), (x - dx + ex, y, z - dz + ez),
            (x + dx + ex, y + tip, z + dz + ez), (x + dx - ex, y + tip, z + dz - ez),
        )  # fmt: skip


def _cage_edge(m: Model) -> None:
    _run(m, "cage paint", (-0.5, 0.0, -0.055), (0.5, CAGE_FLOOR + 0.012, 0.0), 0, 0.006)


def _cage_foot(m: Model) -> None:
    m.box("cage paint", (-0.075, 0.0, -0.075), (OUT, CAGE_FLOOR + 0.02, OUT), 0.006)


def _cage_post(m: Model) -> None:
    _run(m, "cage paint", (-0.046, 0.0, -0.046), (0.0, 1.0, 0.0), 1, 0.005)


def _cage_cap(m: Model) -> None:
    m.box("cage paint", (-0.056, -0.056, -0.056), (OUT, OUT, OUT), 0.006)


def _cage_rim(m: Model) -> None:
    _run(m, "cage paint", (-0.5, -0.045, -0.042), (0.5, 0.0, 0.0), 0, 0.005)


def _cage_wall(m: Model) -> None:
    for k in range(6):
        x = -0.5 + (k + 0.5) * STEP
        _bar(m, (x, 0.0, -LINE), (x, 1.0, -LINE))
    # Flat, and through the bars' middles, where a bar standing against it would be seen to float.
    _run(m, "cage bars", (-0.5, 0.485, -LINE - 0.012), (0.5, 0.515, -LINE + 0.012), 0, 0.003)


def _cage_roof(m: Model) -> None:
    for k in range(6):
        x = -0.5 + (k + 0.5) * STEP
        _bar(m, (x, -LINE, -0.5), (x, -LINE, 0.5))
    _run(m, "cage bars", (-0.5, -LINE - 0.012, -0.015), (0.5, -LINE + 0.012, 0.015), 0, 0.003)


def _cage_door(kind: str) -> Maker:
    """A storey of door in its frame, a metre wide. It fills the space from the base, or the storey under it, to the rim."""

    def make(m: Model) -> None:
        low = 0.0 if kind == "top" else CAGE_FLOOR + 0.02
        high = 1.0 if kind == "low" else 0.945
        for side in (-1, 1):  # the frame it shuts against
            x0, x1 = sorted((side * 0.4985, side * 0.465))  # just inside a corner post
            _run(m, "cage paint", (x0, 0.0, -LINE - 0.016), (x1, 1.0, -LINE + 0.016), 1, 0.003)
        hinge: Vec3 = (-0.452, 0.0, -LINE)
        m.node("door", hinge)
        wide = 0.904
        at = -LINE - hinge[2]
        for x0, x1 in ((0.0, 0.034), (wide - 0.034, wide)):
            m.box("cage paint", (x0, low + 0.004, at - 0.013), (x1, high - (0.004 if kind != "low" else 0), at + 0.013), 0.003, "door")  # fmt: skip
        rails = {"whole": (low, high - 0.04), "low": (low,), "top": (high - 0.04,)}[kind]
        for y in rails:
            m.box("cage paint", (0.03, y + 0.004, at - 0.011), (wide - 0.03, y + 0.036, at + 0.011), 0.003, "door")
        for k in range(1, 6):
            x = wide * k / 6
            _bar(m, (x, low + (0.02 if kind != "top" else 0), at), (x, high - (0.02 if kind != "low" else 0), at), node="door")  # fmt: skip
        m.box("cage bars", (0.02, 0.485, at - 0.009), (wide - 0.02, 0.515, at + 0.009), 0.003, "door")
        for y in (0.28, 0.76):  # hinges
            m.mesh("cage bars").add_cylinder((hinge[0] - 0.006, y, -0.009), 0.009, 0.009, 0.09, segments=8)
        if kind != "top":  # the bolt, and the padlock hanging from it
            y = 0.62 if kind == "whole" else 0.86
            m.box("cage bars", (wide - 0.12, y, at + 0.010), (wide + 0.012, y + 0.028, at + 0.019), 0.003, "door")
            m.box("brass", (wide - 0.085, y - 0.062, at + 0.006), (wide - 0.035, y - 0.012, at + 0.019), 0.004, "door")
            m.mesh("steel", "door").add_torus((wide - 0.06, y - 0.010, at + 0.013), 0.015, 0.004, major_segs=12, minor_segs=6, axis="z")  # fmt: skip
        _swing(m)

    return make


def _swing(m: Model) -> None:
    times = [0.0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9, 1.05, 1.2]
    turns: list[Quat] = []
    for degrees in (0, -6, -24, -52, -80, -100, -108, -104, -105):  # outwards, by the hinge at its left
        a = math.radians(degrees) / 2
        turns.append((0.0, math.sin(a), 0.0, math.cos(a)))
    m.move("open", times, [("door", "rotation", turns)])


# ---- the glass case --------------------------------------------------------------------------------------------------


def _case_floor(m: Model) -> None:
    m.mesh("case wood").add_box((0, 0.03, 0), (1.0, 0.04, 1.0), faces=("ny",))
    m.mesh("case lining").add_box((0, CASE_FLOOR - 0.015, 0), (1.0, 0.03, 1.0), faces=("py",))


def _case_edge(m: Model) -> None:
    _run(m, "case wood", (-0.5, 0.0, -0.07), (0.5, 0.058, 0.0), 0, 0.005)
    _run(m, "case wood", (-0.5, 0.050, -0.06), (0.5, 0.070, -0.006), 0, 0.001)  # a groove between the two
    _run(m, "case wood", (-0.5, 0.062, -0.06), (0.5, CASE_FLOOR + 0.008, 0.0), 0, 0.004)


def _case_foot(m: Model) -> None:
    m.box("case wood", (-0.078, 0.0, -0.078), (OUT, 0.068, OUT), 0.006)
    m.box("case metal", (-0.064, 0.060, -0.064), (OUT / 2, CASE_FLOOR + 0.014, OUT / 2), 0.004)


def _case_post(m: Model) -> None:
    _run(m, "case metal", (-0.034, 0.0, -0.034), (0.0, 1.0, 0.0), 1, 0.004)


def _case_cap(m: Model) -> None:
    m.box("case metal", (-0.044, -0.036, -0.044), (OUT, OUT, OUT), 0.005)


def _case_rim(m: Model) -> None:
    _run(m, "case metal", (-0.5, -0.030, -0.034), (0.5, 0.0, 0.0), 0, 0.004)


def _pane(m: Model, corners: tuple[Vec3, Vec3, Vec3, Vec3]) -> None:
    # One face, seen from both sides: two would each darken what is behind them.
    m.mesh("case glass").add_quad(*corners)


def _case_wall(m: Model) -> None:
    _pane(m, ((-0.5, 0, -LINE), (0.5, 0, -LINE), (0.5, 1, -LINE), (-0.5, 1, -LINE)))
    z = -LINE + 0.002
    for x, y, long, wide in ((-0.20, 0.60, 0.26, 0.030), (-0.10, 0.60, 0.17, 0.012)):  # what says it is glass
        m.mesh("glint").add_quad((x, y, z), (x + wide, y, z), (x + wide + long, y + long, z), (x + long, y + long, z))


def _case_roof(m: Model) -> None:
    _pane(m, ((-0.5, -LINE, 0.5), (0.5, -LINE, 0.5), (0.5, -LINE, -0.5), (-0.5, -LINE, -0.5)))
    y = -LINE + 0.002
    for x, z, long, wide in ((-0.10, 0.12, 0.24, 0.028), (0.0, 0.12, 0.15, 0.011)):
        m.mesh("glint").add_quad((x, y, z), (x + wide, y, z), (x + wide + long, y, z - long), (x + long, y, z - long))


def _case_plate(m: Model) -> None:
    m.box("case metal", (-0.13, 0.010, -0.010), (0.13, 0.048, 0.002), 0.002)
    for x in (-0.115, 0.115):
        m.mesh("steel").add_sphere((x, 0.029, 0.0015), 0.004, scale=(1, 1, 0.4), segments=8, rings=4)


# ---- the list --------------------------------------------------------------------------------------------------------

PIECES: dict[str, tuple[Maker, str]] = {
    "cage-floor": (_cage_floor, "tile"),
    "cage-edge": (_cage_edge, "tile"),
    "cage-foot": (_cage_foot, "tile"),
    "cage-post": (_cage_post, "tile"),
    "cage-cap": (_cage_cap, "tile"),
    "cage-rim": (_cage_rim, "tile"),
    "cage-wall": (_cage_wall, "tile"),
    "cage-roof": (_cage_roof, "tile"),
    **{f"cage-door-{k}": (_cage_door(k), "tile animated") for k in ("whole", "low", "top")},
    "glass-case-floor": (_case_floor, "tile"),
    "glass-case-edge": (_case_edge, "tile"),
    "glass-case-foot": (_case_foot, "tile"),
    "glass-case-post": (_case_post, "tile"),
    "glass-case-cap": (_case_cap, "tile"),
    "glass-case-rim": (_case_rim, "tile"),
    "glass-case-wall": (_case_wall, "tile"),
    "glass-case-roof": (_case_roof, "tile"),
    "glass-case-plate": (_case_plate, "tile"),
}
WHOLE = "glass-case"  # every name in a pack needs one plain model; the packs already have a plain cage

PAINTED: dict[str, tuple[str, ...]] = {
    "paint": ("cage paint",),
    "bars": ("cage bars",),
    "floor": ("cage floor",),
    "straw": ("straw",),
    "wood": ("case wood",),
    "metal": ("case metal",),
    "lining": ("case lining",),
    "glass": ("case glass",),
}


def _made(stem: str) -> Model:
    m = Model(seed=7)
    PIECES[stem][0](m)
    return m


def _parts(used: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for part, materials in PAINTED.items():
        if materials[0] in used:
            skin = SKINS[materials[0]]
            entry = {"id": part, "default": skin.colour, "any_colour": True, "materials": list(materials)}
            if not skin.tinted:
                entry["swatches"] = [[0.0, 0.0, 1.0, 1.0]]
            out.append(entry)
    if out:
        out[0]["main"] = True
    return out


def _entry(stem: str, tags: str, used: set[str]) -> dict[str, Any]:
    name = "cage" if stem.startswith("cage-") else "glass case"
    variant = stem.removeprefix(name.replace(" ", "-")).removeprefix("-")
    entry: dict[str, Any] = {"name": name, "file": stem, "category": "home", "tags": f"holder {tags}".strip()}
    if variant:
        entry["variant"] = variant
    if parts := _parts(used):
        entry["parts"] = parts
    return entry


def entries() -> list[dict[str, Any]]:
    used = {stem: set(_made(stem).scene.material_names) for stem in PIECES}
    every = set[str]().union(*(u for stem, u in used.items() if stem.startswith(WHOLE)))
    return [_entry(WHOLE, "", every), *(_entry(stem, tags, used[stem]) for stem, (_, tags) in PIECES.items())]


def build(stem: str, path: Path) -> int:
    """Writes one model to `path` and returns how many triangles it has."""
    if stem != WHOLE:
        return _made(stem).write(path)
    laid = case_layout(1, 1, 1)
    glbs: dict[str, bytes] = {}
    for piece in laid:
        if piece.stem not in glbs:
            _made(piece.stem).write(path)
            glbs[piece.stem] = path.read_bytes()
    whole = compose.compose(glbs, [compose.Placed(p.stem, p.stem, p.at, p.turn) for p in laid], WHOLE)
    path.write_bytes(whole)
    return compose.gltf.Glb(whole).triangles


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for made in entries():
        to = folder / f"{made['file']}.glb"
        print(f"{made['file']:24} {build(made['file'], to):6} tris {to.stat().st_size / 1024:6.0f} KB")
