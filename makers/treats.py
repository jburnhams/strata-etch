"""Hazel's treats: what is dug up at the end of the Treasure Maze. Big still models (about half a metre), each made of
many small solids so there is something to see close up. Lighter copies are the library's."""

from __future__ import annotations

import math

import bpy
import numpy as np

from sculpt import Part, chain, disc, egg, export_glb, limb, mesh, v

GOLDEN = 2.39996  # the turn between one seed and the next in a spiral


def _ring(n: int, radius: float, z: float, start: float = 0.0):
    for i in range(n):
        a = start + i / n * math.tau
        yield a, v(math.cos(a) * radius, math.sin(a) * radius, z)


def _nut(at, size: float, colour: str = "hazel") -> list[Part]:
    """A hazelnut: the shell, the pale patch it sat on and its point."""
    return [
        Part(colour, [egg("root", at, (size, size, size * 0.92))], 0.001, detail=0.55, rough=0.4),
        Part(
            "pale",
            [egg("root", at + v(0, 0, -size * 0.62), (size * 0.68, size * 0.68, size * 0.36))],
            0.001,
            detail=0.4,
        ),
        Part(
            "husk",
            [limb("root", at + v(0, 0, size * 0.8), at + v(0, 0, size * 1.14), size * 0.16, size * 0.02)],
            0.001,
            detail=0.3,
        ),
    ]


def _leaf(at, turn: float, long: float) -> list[Part]:
    way = v(math.cos(turn), math.sin(turn), 0.0)
    side = v(-way[1], way[0], 0.0)
    blade = [egg("root", at + way * long * 0.5, (long * 0.5, long * 0.26, long * 0.05), (0, 0, math.degrees(turn)))]
    veins = [limb("root", at, at + way * long * 0.95 + v(0, 0, long * 0.05), long * 0.025, long * 0.008)]
    veins += [
        limb(
            "root",
            at + way * long * t + v(0, 0, long * 0.04),
            at + way * long * (t + 0.18) + side * s * long * 0.17 + v(0, 0, long * 0.035),
            long * 0.012,
        )
        for t in (0.2, 0.4, 0.6)
        for s in (-1, 1)
    ]
    return [Part("leaf", blade, 0.002, detail=0.8), Part("vein", veins, 0.003, detail=0.7)]


def acorn() -> list[Part]:
    parts = [
        Part(
            "gold",
            [
                egg("root", v(0, 0, 0.19), (0.155, 0.155, 0.185)),
                limb("root", v(0, 0, 0.05), v(0, 0, 0.0), 0.040, 0.008),
            ],
            0.02,
            detail=2.0,
            rough=0.22,
        ),
        Part("cup", [egg("root", v(0, 0, 0.305), (0.175, 0.175, 0.095))], 0.01, detail=1.6),
    ]
    # The cup's scales, in rows laid over one another.
    for row, (z, radius, n) in enumerate(
        ((0.275, 0.170, 22), (0.310, 0.172, 22), (0.345, 0.150, 19), (0.375, 0.110, 14), (0.394, 0.060, 8))
    ):
        for _, at in _ring(n, radius, z, row * 0.17):
            parts.append(Part("scale", [egg("root", at, (0.023, 0.023, 0.020))], 0.001, detail=0.3))
    parts.append(
        Part(
            "stalk",
            chain("root", [v(0, 0, 0.39), v(0.012, 0, 0.45), v(0.05, 0, 0.49)], [0.024, 0.018, 0.015]),
            0.008,
            detail=0.8,
        )
    )
    for k in range(5):
        parts += _leaf(v(0, 0, 0.012), k / 5 * math.tau + 0.3, 0.25)
    return parts


def hazelnuts() -> list[Part]:
    """A hoard in a hollow stump."""
    wall = [egg("root", v(0, 0, 0.11), (0.235, 0.235, 0.20))]
    parts = [
        Part(
            "bark",
            wall,
            0.01,
            cut=[disc("root", v(0, 0, 0.30), 0.19, 0.19), disc("root", v(0, 0, -0.2), 0.4, 0.2)],
            detail=2.2,
        ),
        Part("wood", [disc("root", v(0, 0, 0.12), 0.195, 0.018)], 0.004, detail=1.2),
    ]
    for _, at in _ring(13, 0.228, 0.11):
        parts.append(
            Part(
                "ridge",
                [
                    limb(
                        "root",
                        at * v(1.02, 1.02, 0) + v(0, 0, 0.005),
                        at * v(0.93, 0.93, 1) + v(0, 0, 0.09),
                        0.022,
                        0.012,
                    )
                ],
                0.001,
                detail=0.6,
            )
        )
    for k in range(5):
        a = k / 5 * math.tau + 0.5
        parts.append(
            Part(
                "bark",
                chain(
                    "root",
                    [v(math.cos(a) * 0.19, math.sin(a) * 0.19, 0.05), v(math.cos(a) * 0.31, math.sin(a) * 0.31, 0.012)],
                    [0.045, 0.012],
                ),
                0.004,
                detail=0.7,
            )
        )
    rng = np.random.default_rng(4)
    for layer, (z, n, radius) in enumerate(
        (
            (0.175, 13, 0.135),
            (0.180, 6, 0.062),
            (0.230, 8, 0.095),
            (0.235, 3, 0.036),
            (0.292, 4, 0.047),
            (0.345, 1, 0.0),
        )
    ):
        for _, at in _ring(n, radius, z, layer * 0.6):
            parts += _nut(at + v(*rng.uniform(-0.008, 0.008, 3)), 0.047)
    for k in range(3):
        parts += _leaf(v(0.18 * math.cos(k * 2.3), 0.18 * math.sin(k * 2.3), 0.205), k * 2.3, 0.16)
    return parts


def pinecone() -> list[Part]:
    parts = [Part("core", [egg("root", v(0, 0, 0.23), (0.09, 0.09, 0.22))], 0.01, detail=1.0)]
    count = 120
    for i in range(count):
        t = i / (count - 1)
        a = i * GOLDEN
        out = v(math.cos(a), math.sin(a), 0.0)
        z = 0.045 + 0.40 * t
        radius = 0.155 * math.sin(math.pi * (0.16 + 0.80 * t)) ** 0.8
        tip = out * (radius + 0.035) + v(0, 0, z + 0.012 + 0.03 * t)
        parts.append(
            Part("scale", [limb("root", out * radius * 0.45 + v(0, 0, z), tip, 0.016, 0.026)], 0.001, detail=0.4)
        )
        parts.append(Part("tip", [egg("root", tip + out * 0.014, (0.014, 0.014, 0.011))], 0.001, detail=0.25))
    parts.append(Part("stalk", [limb("root", v(0, 0, 0.45), v(0.02, 0, 0.51), 0.022, 0.014)], 0.004, detail=0.5))
    return parts


def cake() -> list[Part]:
    """A walnut cake on a stand: two layers, cream between, icing that runs, walnut halves round the top."""
    parts = [
        Part(
            "plate",
            [
                disc("root", v(0, 0, 0.012), 0.13, 0.012, top=0.05),
                disc("root", v(0, 0, 0.06), 0.04, 0.045),
                disc("root", v(0, 0, 0.11), 0.29, 0.012),
            ],
            0.015,
            detail=2.0,
            rough=0.25,
        ),
        Part("sponge", [disc("root", v(0, 0, 0.170), 0.235, 0.048, soft=0.02)], 0.004, detail=1.8),
        Part("cream", [disc("root", v(0, 0, 0.226), 0.243, 0.011, soft=0.01)], 0.004, detail=1.8, rough=0.5),
        Part("sponge", [disc("root", v(0, 0, 0.280), 0.235, 0.046, soft=0.02)], 0.004, detail=1.8),
        Part("icing", [disc("root", v(0, 0, 0.332), 0.240, 0.014, soft=0.012)], 0.006, detail=1.8, rough=0.35),
    ]
    for i, (a, at) in enumerate(_ring(17, 0.232, 0.328)):
        drop = 0.035 + 0.045 * (0.5 + 0.5 * math.sin(i * 2.7))
        parts.append(
            Part(
                "icing",
                [limb("root", at, at * v(1.035, 1.035, 1) - v(0, 0, drop), 0.022, 0.016)],
                0.004,
                detail=0.5,
                rough=0.35,
            )
        )
    for a, at in _ring(10, 0.175, 0.362):
        for s in (-1, 1):
            across = v(-math.sin(a), math.cos(a), 0) * 0.016 * s
            folds = [
                egg("root", at + across + v(math.cos(a), math.sin(a), 0) * d, (0.020, 0.018, 0.022 - abs(d) * 0.2))
                for d in (-0.020, 0.0, 0.020)
            ]
            parts.append(Part("walnut", folds, 0.004, detail=0.7, rough=0.6))
    for _, at in _ring(10, 0.175, 0.350, math.tau / 20):
        parts.append(
            Part(
                "cream",
                [egg("root", at, (0.022, 0.022, 0.022)), limb("root", at, at + v(0, 0, 0.035), 0.014, 0.002)],
                0.008,
                detail=0.5,
                rough=0.5,
            )
        )
    parts += _nut(v(0, 0, 0.405), 0.062, "gold")
    for k in range(3):
        parts += _leaf(v(0, 0, 0.352), k * math.tau / 3, 0.13)
    return parts


def jam() -> list[Part]:
    parts = [
        Part("jam", [disc("root", v(0, 0, 0.165), 0.165, 0.165, soft=0.06)], 0.01, detail=2.0, rough=0.12),
        Part("jam", [disc("root", v(0, 0, 0.355), 0.115, 0.03, soft=0.015)], 0.008, detail=1.0, rough=0.12),
        Part("cloth", [egg("root", v(0, 0, 0.392), (0.150, 0.150, 0.048))], 0.006, detail=1.6),
        Part("label", [egg("root", v(0, -0.150, 0.165), (0.092, 0.024, 0.075))], 0.004, detail=1.0),
        Part(
            "twine",
            [
                limb("root", a, b, 0.009)
                for (_, a), (_, b) in zip(_ring(24, 0.128, 0.362), _ring(24, 0.128, 0.362, math.tau / 24), strict=True)
            ],
            0.003,
            detail=1.6,
        ),
        *_nut(v(0, -0.176, 0.165), 0.030),
    ]
    for i, (a, at) in enumerate(_ring(20, 0.148, 0.372)):
        parts.append(
            Part(
                "cloth" if i % 2 else "check",
                [
                    limb(
                        "root",
                        at * v(0.9, 0.9, 1) + v(0, 0, 0.012),
                        at * v(1.12, 1.12, 1) - v(0, 0, 0.035),
                        0.030,
                        0.016,
                    )
                ],
                0.002,
                detail=0.6,
            )
        )
    for at in (
        (0.21, -0.05, 0.035),
        (0.245, 0.03, 0.035),
        (0.205, 0.07, 0.035),
        (0.222, 0.012, 0.092),
        (-0.23, -0.02, 0.035),
        (-0.20, -0.09, 0.035),
    ):
        parts += [
            Part(
                "berry",
                [
                    egg(
                        "root",
                        v(*at) + v(math.cos(k * GOLDEN) * 0.019, math.sin(k * GOLDEN) * 0.019, (k - 3) * 0.006),
                        (0.020, 0.020, 0.020),
                    )
                ],
                0.001,
                detail=0.3,
                rough=0.25,
            )
            for k in range(8)
        ]
        parts += _leaf(v(*at) + v(0, 0, 0.03), at[1] * 20, 0.07)
    return parts


def toadstools() -> list[Part]:
    """A woven basket full of toadstools."""
    parts = [
        Part(
            "weave",
            [disc("root", v(0, 0, 0.10), 0.19, 0.095, top=0.245)],
            0.004,
            cut=[disc("root", v(0, 0, 0.22), 0.21, 0.09)],
            detail=1.8,
        )
    ]
    for row in range(7):
        z = 0.022 + row * 0.027
        radius = 0.194 + 0.055 * (z - 0.005) / 0.19
        for _, at in _ring(20, radius, z, (row % 2) * math.pi / 20):
            tangent = v(-at[1], at[0], 0) / radius * 0.024
            parts.append(Part("willow", [limb("root", at - tangent, at + tangent, 0.012)], 0.001, detail=0.3))
    handle = [v(0.235 * math.cos(a), 0, 0.19 + 0.24 * math.sin(a)) for a in np.linspace(0, math.pi, 14)]
    parts.append(Part("willow", chain("root", handle, [0.020] * 14), 0.006, detail=2.2))
    for x, y, z, r in (
        (0.0, 0.02, 0.33, 0.115),
        (-0.12, -0.06, 0.25, 0.085),
        (0.12, -0.05, 0.27, 0.090),
        (0.07, 0.11, 0.25, 0.072),
        (-0.09, 0.10, 0.24, 0.068),
        (0.0, -0.13, 0.23, 0.060),
    ):
        top = v(x, y, z)
        parts.append(
            Part("stem", [limb("root", v(x * 0.6, y * 0.6, 0.12), top, r * 0.36, r * 0.27)], 0.004, detail=0.7)
        )
        parts.append(
            Part(
                "cap",
                [egg("root", top, (r, r, r * 0.66))],
                0.004,
                cut=[disc("root", top - v(0, 0, r), r * 1.3, r * 0.92)],
                detail=1.0,
                rough=0.35,
            )
        )
        for i in range(9):
            a = i * GOLDEN
            d = math.sqrt((i + 0.5) / 9) * 0.82
            spot = top + v(math.cos(a) * r * d, math.sin(a) * r * d, r * 0.66 * math.sqrt(1 - d * d))
            parts.append(Part("pale", [egg("root", spot, (r * 0.11, r * 0.11, r * 0.07))], 0.001, detail=0.25))
    return parts


PALETTE = {
    "gold": "E9B230", "cup": "7A5128", "scale": "93622F", "stalk": "5C3C1E", "leaf": "4E8A38", "vein": "9CC46A",
    "hazel": "B0672B", "pale": "E7CFA6", "husk": "7E5A2C", "bark": "66452B", "wood": "C49A66", "ridge": "4B301D",
    "core": "5A3A22", "tip": "C08A55", "plate": "E8F0F2", "sponge": "D89A4E", "cream": "FFF3DC", "icing": "8A4A24",
    "walnut": "B98045", "jam": "8E1E3C", "cloth": "F4E9DA", "check": "C23B3B", "label": "FBF1D6", "twine": "B9925A",
    "berry": "6E1F5C", "weave": "8F6234", "willow": "C08A4A", "stem": "F2E8D5", "cap": "D2382C",
}  # fmt: skip
# Metal is what makes the golden things catch the light.
METAL = {"gold"}

TREATS = {f.__name__: f for f in (acorn, hazelnuts, pinecone, cake, jam, toadstools)}


def build_treat(name: str, out) -> int:
    """One still GLB, a mesh for each material."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    made: dict[str, list] = {}
    for i, part in enumerate(TREATS[name]()):
        made.setdefault(part.colour, []).append(mesh(part, f"{i:03d}-{part.colour}", PALETTE))
    total = 0
    for colour, objects in made.items():
        bpy.ops.object.select_all(action="DESELECT")
        for o in objects:
            o.vertex_groups.clear()
            o.select_set(True)
        bpy.context.view_layer.objects.active = objects[0]
        bpy.ops.object.join()
        joined = bpy.context.object
        joined.name = colour
        if colour in METAL:
            shade = joined.data.materials[0].node_tree.nodes["Principled BSDF"]
            shade.inputs["Metallic"].default_value = 0.7
        total += len(joined.data.polygons)
    export_glb(out)
    return total
