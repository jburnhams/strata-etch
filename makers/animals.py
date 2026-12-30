"""Shared procedural standing animal rigs (10 Potion Shop animals + Batch, Captain Edd, and 5 town regulars).

Every animal shares the same 30-bone skeleton (`makers/rig.py`, including `carry.L`, `carry.R`, and `carry.two` sockets)
and 36 moves (`makers/moves.py`).
- `headgear=False` (default): bare-headed standing character (`variant="standing"`, or plain for `toad`).
- `headgear=True`: town/shopper outfit variant (`variant="shopper"`).
"""

from __future__ import annotations

import numpy as np

from moves import Manner, moves
from rig import frame as _rig_frame
from sculpt import Part, both, build, chain, curve, disc, egg, grown, limb, surface, v

EYES = {"white": "F6EFDC", "pupil": "17110D", "spark": "FFFDF6", "mouth": "4A1518", "tongue": "C4615A"}

HEADGEAR_ANIMALS = (
    "goat",
    "frog",
    "toad",
    "owl",
    "penguin",
    "hedgehog",
    "bear",
    "cow",
    "fox",
    "dragon",
    "badger",
    "otter",
    "duck",
    "cat",
    "rabbit",
)
EXTRA_ANIMALS = ("duck", "cat", "elephant", "rabbit", "squirrel", "badger", "otter")
ALL_ANIMALS = ("goat", "frog", "toad", "owl", "penguin", "hedgehog", "bear", "cow", "fox", "dragon", *EXTRA_ANIMALS)


def frame(**kwargs):
    """The 30-bone skeleton every standing animal shares, wrapped as numpy arrays for sculpting."""
    return {name: (parent, v(*head), v(*tail)) for name, (parent, head, tail) in _rig_frame(**kwargs).items()}


def at(bones, name, end=False):
    return bones[name][2 if end else 1]


def eyes(b, r, skin, look=(0.0, -0.1), brow=None, lid_open=52, flat=0.9):
    c = at(b, "lid.L")
    pupil = c + v(look[0] * r, -r * 0.72, look[1] * r)
    spark = pupil + v(-r * 0.16, -r * 0.24, r * 0.18)
    tip = np.radians(lid_open)
    normal = v(0, np.sin(tip), np.cos(tip))
    parts = [
        Part("white", both([egg("head", c, (r, r * flat, r))]), 0.002, detail=0.6, rough=0.35),
        Part("pupil", both([egg("head", pupil, (r * 0.42, r * 0.3, r * 0.46))]), 0.002, detail=0.45, rough=0.2),
        Part("spark", both([egg("head", spark, (r * 0.14, r * 0.10, r * 0.14))]), 0.001, detail=0.35, rough=0.1),
        Part(
            skin,
            [egg("lid.L", c, (r * 1.1, r * flat * 1.12, r * 1.1))],
            0.002,
            keep=lambda p: -((p - c) @ normal),
            detail=0.6,
        ),
        Part(
            skin,
            [egg("lid.R", c * v(-1, 1, 1), (r * 1.1, r * flat * 1.12, r * 1.1))],
            0.002,
            keep=lambda p: -((p - c * v(-1, 1, 1)) @ normal),
            detail=0.6,
        ),
    ]
    if brow:
        a = at(b, "brow.L")
        parts.append(
            Part(
                brow,
                both(
                    [
                        limb(
                            "brow.L",
                            a + v(-r * 0.8, -0.005, 0.010),
                            a + v(r * 0.1, -0.012, 0.012),
                            r * 0.2,
                            r * 0.27,
                        ),
                        limb(
                            "brow.L",
                            a + v(r * 0.1, -0.012, 0.012),
                            a + v(r * 0.95, 0.008, -0.006),
                            r * 0.27,
                            r * 0.12,
                        ),
                    ]
                ),
                0.006,
                detail=0.5,
            )
        )
    return parts


def arm(b, r0, r1, side="L"):
    sh, el, wr = at(b, f"upperarm.{side}"), at(b, f"forearm.{side}"), at(b, f"hand.{side}")
    return [limb(f"upperarm.{side}", sh, el, r0, (r0 + r1) / 2), limb(f"forearm.{side}", el, wr, (r0 + r1) / 2, r1)]


def mitten(b, r):
    wr = at(b, "hand.L")
    d = v(0.55, 0, -0.83)
    palm = wr + d * r * 1.0
    shapes = [egg("hand.L", palm, (r * 0.95, r * 0.8, r * 1.15), (0, -33, 0))]
    for i in (-1, 0, 1):
        root = palm + d * r * 0.7 + v(0, i * r * 0.55, 0)
        shapes.append(limb("hand.L", root, root + d * r * 1.15 + v(-0.012, i * r * 0.18, -0.004), r * 0.40, r * 0.34))
    shapes.append(limb("hand.L", palm + v(-0.2 * r, -r * 0.6, 0), palm + v(-0.25 * r, -r * 1.5, -r * 0.55), r * 0.40, r * 0.32))
    return both(shapes)


def leg(b, r0, r1, r2):
    h, k, a = at(b, "thigh.L"), at(b, "shin.L"), at(b, "foot.L")
    return both([limb("thigh.L", h, k, r0, r1), limb("shin.L", k, a + v(0, 0, 0.02), r1, r2)])


def torso(b, belly, chest, belly_y=0.0):
    h, c = at(b, "hips"), at(b, "chest")
    return [
        egg("hips", h + v(0, belly_y, 0.05), belly),
        egg("spine", (h + c) / 2 + v(0, belly_y, 0.05), (np.array(belly) + chest) / 2 * v(0.97, 0.97, 0.8)),
        egg("chest", c + v(0, 0, 0.06), chest),
    ]


def waistcoat(b, body, colour, shirt, low, high, vee=0.10, arm_hole=0.085, button="brass", grow=0.022, collar=0.105, k=1.0):
    sh = at(b, "upperarm.L")

    def outside(p):
        front = np.clip(-p[..., 1] / (0.12 * k), 0, 1)
        dip = 0.05 * k * front * np.clip(1 - np.abs(np.abs(p[..., 0]) / k - 0.055) / 0.055, 0, 1)
        neck = vee * 1.35 - np.abs(p[..., 0])
        bottom = high - 0.24 * k
        wedge = np.minimum((p[..., 2] - bottom) * (vee / 0.24 / k) - np.abs(p[..., 0]), np.minimum(-p[..., 1], neck + 1))
        return np.max([low - dip - p[..., 2], p[..., 2] - high, wedge], axis=0)

    parts = [
        Part(shirt, body, 0.05, grow * 0.45, keep=lambda p: np.maximum(low + 0.03 - p[..., 2], p[..., 2] - high - 0.012)),
        Part(
            colour,
            body,
            0.05,
            grow,
            cut=both([egg("chest", sh + v(0.03, 0, -0.02), (arm_hole * 0.8, arm_hole * 1.15, arm_hole * 1.35))]),
            keep=outside,
            detail=1.6,
        ),
    ]
    shapes = []
    for i in range(3):
        z = high - (0.275 + i * 0.066) * k
        shapes.append(disc("spine" if i else "chest", (0, surface(parts[1], 0, z) - 0.003, z), 0.017 * k, 0.010, (90, 0, 0), 0.005))
    parts.append(Part(button, shapes, 0.001, detail=0.4, rough=0.4))
    if collar:
        ring_pts = [
            (np.sin(a) * collar, 0.012 - np.cos(a) * collar * 0.95, high - 0.025 * k * np.cos(a))
            for a in np.linspace(0.32, 2 * np.pi - 0.32, 11)
        ]
        tips = [
            limb(
                "chest",
                v(x * 0.04 * k, -collar * 0.95, high - 0.022 * k),
                v(x * 0.075 * k, surface(parts[1], x * 0.075 * k, high - 0.105 * k) - 0.012, high - 0.105 * k),
                0.024 * k,
                0.009 * k,
            )
            for x in (-1, 1)
        ]
        parts.append(Part(shirt, [*chain("chest", [v(*p) for p in ring_pts], [0.022 * k] * 11), *tips], 0.012))
    return parts


def ring(bone, at_pt, wide, deep, thick, n=14, tilt=0.0):
    points = [at_pt + v(np.sin(a) * wide, -np.cos(a) * deep, -np.cos(a) * tilt) for a in np.linspace(0, 2 * np.pi, n)]
    return chain(bone, points, [thick] * n)


def rims(b, r, thick):
    c = at(b, "lid.L") + v(0, -r * 0.95, 0)
    loop = [c + v(np.cos(a) * r * 1.12, 0, np.sin(a) * r * 1.12) for a in np.linspace(0, 2 * np.pi, 15)]
    inner = c - v(r * 1.12, 0, 0)
    return [
        Part("rim", both(chain("head", loop, [thick] * 15)), 0.002, detail=0.8, rough=0.3),
        Part("rim", [limb("head", inner, inner * v(-1, 1, 1), thick)], 0.002, detail=0.4, rough=0.3),
    ]


def feet(b, size, toes=3, long=1.0, spread=0.7):
    a = at(b, "foot.L")
    heel = v(a[0], a[1], size * 0.45)
    shapes = [egg("foot.L", heel + v(0, -size * 0.4, 0), (size * 0.72, size, size * 0.45))]
    for i in range(toes):
        x = (i - (toes - 1) / 2) * spread * size
        shapes.append(
            limb(
                "foot.L",
                heel + v(x * 0.6, -size * 0.8, -size * 0.1),
                heel + v(x * 1.3, -size * (1.2 + 0.6 * long), -size * 0.18),
                size * 0.3,
                size * 0.25,
            )
        )
    return both(shapes)


def fingers(b, r, tip=0.0):
    wr, d = at(b, "hand.L"), v(0.45, 0, -0.89)
    shapes = [egg("hand.L", wr + d * r * 0.6, (r * 0.8, r * 0.75, r * 0.9))]
    for i in (-1, 0, 1):
        end = wr + d * r * (2.5 - 0.3 * abs(i)) + v(0, i * r * 1.0, 0)
        shapes += [limb("hand.L", wr + d * r * 0.8 + v(0, i * r * 0.4, 0), end, r * 0.34, r * 0.26), egg("hand.L", end, (tip or r * 0.26,) * 3)]
    return both(shapes)


def blade(b, wide, thick, feathers=0, over=1.12):
    sh, wr = at(b, "upperarm.L"), at(b, "hand.L")
    d = (wr - sh) / np.linalg.norm(wr - sh)
    long, slope = np.linalg.norm(wr - sh) * over, -np.degrees(np.arctan2(d[0], -d[2]))
    shapes = [
        egg("upperarm.L", sh + d * long * 0.27, (thick, wide, long * 0.36), (0, slope, 0)),
        egg("forearm.L", sh + d * long * 0.66, (thick * 0.8, wide * 0.85, long * 0.36), (0, slope, 0)),
    ]
    for i in range(feathers):
        y = (i / max(feathers - 1, 1) - 0.5) * 2
        root = sh + d * long * 0.75 + v(0, y * wide * 0.5, 0)
        shapes.append(
            limb("hand.L", root, root + d * long * (0.42 - 0.08 * y) + v(0, y * wide * 0.45, 0), thick * 0.9, thick * 0.55)
        )
    return shapes


def shoes(b, size):
    a = at(b, "foot.L")
    return both(
        [
            egg("foot.L", v(a[0], a[1] - size * 0.35, size * 0.42), (size * 0.62, size, size * 0.46)),
            limb("foot.L", a, v(a[0], a[1], size * 0.45), size * 0.5, size * 0.55),
        ]
    )


def scarf(b, wide, thick, z=0.0, long=0.24):
    n = at(b, "neck") + v(0, 0, z)
    front = n + v(wide * 0.35, -wide * 1.05, -0.01)
    tip = front + v(0.03, -0.045, -long)
    return [
        Part("scarf", ring("chest", n, wide, wide, thick, tilt=0.02), 0.01, detail=1.2),
        Part(
            "scarf",
            [
                limb("chest", front, front + v(0.02, -0.05, -long * 0.5), thick * 0.9, thick),
                limb("chest", front + v(0.02, -0.05, -long * 0.5), tip, thick, thick * 1.15),
                *(
                    limb("chest", tip + v(dx, 0, 0), tip + v(dx, -0.004, -0.035), thick * 0.22, thick * 0.14)
                    for dx in (-thick * 0.65, 0.0, thick * 0.65)
                ),
            ],
            0.01,
        ),
    ]


def goat(headgear: bool = False):
    shape = {
        "hip": 0.56,
        "hip_w": 0.10,
        "chest": 0.98,
        "shoulder_w": 0.175,
        "neck": 1.10,
        "head": 1.20,
        "arm": 0.43,
        "ear": (0.085, 0.02, 0.125),
        "eye": (0.056, -0.098, 0.135),
        "jaw": (0, -0.09, 0.035),
        "tail": (0, 0.13, 0.05),
    }
    big = 1.42
    one, b = frame(**shape), frame(**shape, skull=big)
    h = at(b, "head")
    body = torso(b, (0.125, 0.115, 0.14), (0.125, 0.10, 0.14))
    skull = [
        egg("head", h + v(0, 0, 0.115), (0.092, 0.105, 0.098)),
        limb("head", h + v(0, -0.07, 0.085), h + v(0, -0.225, 0.028), 0.066, 0.041),
        egg("head", h + v(0, -0.238, 0.026), (0.046, 0.036, 0.034)),
    ]
    face = [
        Part("fur", [limb("neck", h - v(0, 0, 0.02), h + v(0, 0, 0.08), 0.052, 0.06), *skull], 0.018, detail=1.5),
        Part(
            "fur",
            [
                limb("jaw", h + v(0, -0.09, 0.022), h + v(0, -0.206, -0.010), 0.042, 0.026),
                egg("jaw", h + v(0, -0.216, -0.011), (0.034, 0.028, 0.017)),
            ],
            0.008,
        ),
        Part("mouth", [limb("head", h + v(0, -0.10, 0.03), h + v(0, -0.212, 0.006), 0.036, 0.024)], 0.004, detail=0.5),
        Part(
            "horn",
            both(
                chain(
                    "head",
                    curve(h + v(0.05, 0.0, 0.185), (0.018, 0.015, 0.055), (0.03, 0.04, 0.045), (0.045, 0.045, 0.012), (0.042, 0.03, -0.025), (0.03, 0.01, -0.03)),
                    [0.031, 0.030, 0.026, 0.020, 0.013, 0.005],
                )
            ),
            0.006,
            detail=1.2,
        ),
        Part("fur", both([egg("ear.L", at(one, "ear.L") + v(0.055, 0.01, -0.01), (0.078, 0.016, 0.033), (0, 14, 0))]), 0.004, detail=0.8),
        Part("pink", both([egg("ear.L", at(one, "ear.L") + v(0.062, -0.004, -0.012), (0.055, 0.010, 0.020), (0, 14, 0))]), 0.004, detail=0.6),
        Part(
            "shade",
            [
                limb("jaw", h + v(x, -0.19 + y, -0.022), h + v(x * 1.6, -0.195 + y, z), 0.017, 0.003)
                for x, y, z in ((0, 0, -0.105), (0.013, 0.012, -0.075), (-0.013, 0.012, -0.082))
            ],
            0.008,
            detail=0.8,
        ),
        Part("pupil", both([egg("head", h + v(0.020, -0.268, 0.040), (0.009, 0.006, 0.006), (0, 25, 0))]), 0.001, detail=0.35),
        Part(
            "fur",
            [
                egg("head", h + v(x, -0.075 + y, 0.205 + z), (0.022, 0.038, 0.017), (28, 0, x * 500))
                for x, y, z in ((0, 0, 0), (0.026, 0.012, -0.003), (-0.024, 0.01, -0.002), (0.004, 0.03, 0.008))
            ],
            0.004,
            detail=0.8,
        ),
        *eyes(one, 0.036, "fur", (0.12, -0.12), "hoof"),
    ]
    if headgear:
        face += [
            Part(
                "hat",
                [
                    disc("head", h + v(-0.004, 0.03, 0.213), 0.098, 0.008, (-14, 6, 0), 0.007),
                    egg("head", h + v(-0.008, 0.038, 0.245), (0.066, 0.07, 0.068), (-14, 6, 0)),
                ],
                0.006,
                detail=1.2,
            ),
            Part("band", [disc("head", h + v(-0.006, 0.036, 0.231), 0.0715, 0.012, (-14, 6, 0), 0.004)], 0.002, detail=0.8),
        ]
    parts = [
        Part(
            "fur",
            [
                *body,
                limb("neck", at(b, "neck") - v(0, 0, 0.06), h + v(0, -0.01, 0.06), 0.068, 0.07),
                limb("chest", at(b, "neck") - v(0, 0, 0.1), at(b, "neck"), 0.072, 0.068),
            ],
            0.03,
            detail=1.4,
        ),
        Part("fur", leg(b, 0.082, 0.058, 0.046), 0.02, detail=1.2),
        Part("fur", mitten(b, 0.05), 0.007, detail=1.5),
        Part(
            "shade",
            [
                *chain(["tail1", "tail2"], [at(b, "tail1"), at(b, "tail2"), at(b, "tail2", True)], [0.03, 0.045, 0.012]),
                limb("tail2", at(b, "tail2"), at(b, "tail2", True) + v(0, 0, -0.06), 0.035, 0.008),
            ],
            0.012,
        ),
        Part(
            "hoof",
            both(
                [
                    egg("foot.L", at(b, "foot.L") + v(0, -0.035, -0.032), (0.06, 0.10, 0.045)),
                    limb("foot.L", at(b, "foot.L"), at(b, "foot.L") + v(0, 0.012, -0.03), 0.052, 0.054),
                ]
            ),
            0.012,
            keep=lambda p: -p[..., 2],
            rough=0.45,
        ),
        Part("shirt", both(arm(b, 0.062, 0.05)), 0.02, 0.004, detail=1.6),
        Part("shirt", both([disc("forearm.L", at(b, "hand.L") + v(-0.008, 0, 0.014), 0.060, 0.02, (0, 146, 0), 0.009)]), 0.004, detail=0.7),
        *waistcoat(b, body, "waistcoat", "shirt", 0.60, 1.10, collar=0.098),
        *grown(face, h, big),
    ]
    palette = {
        **EYES,
        "fur": "EBD3AA",
        "shade": "B79C78",
        "pink": "C99A86",
        "horn": "B07A3C",
        "hoof": "2E211B",
        "shirt": "B9772F",
        "waistcoat": "7A3F1C",
        "brass": "D2A24C",
        "hat": "3A231B",
        "band": "17100E",
    }
    return b, parts, palette, Manner(stride=26, head=1.1, tail=1.3)


def frog(headgear: bool = False):
    b = frame(
        hip=0.46,
        hip_w=0.085,
        chest=0.80,
        shoulder_w=0.125,
        neck=0.88,
        head=0.92,
        arm=0.40,
        knee_out=0.075,
        tail=(0, 0.02, 0),
        ear=(0.12, 0, 0.1),
        eye=(0.098, -0.095, 0.180),
        jaw=(0, 0.02, 0.03),
        drop=0.76,
        carry_depth=0.20,
    )
    h = at(b, "head")
    body = torso(b, (0.115, 0.105, 0.12), (0.115, 0.09, 0.11))
    parts = [
        Part("skin", [*body, limb("neck", at(b, "neck") - v(0, 0, 0.06), h + v(0, 0, 0.03), 0.08, 0.08)], 0.03),
        Part("skin", leg(b, 0.062, 0.042, 0.032), 0.02),
        Part("skin", feet(b, 0.075, 3, 1.5, 1.1), 0.012),
        Part("skin", fingers(b, 0.036, 0.017), 0.008, detail=1.3),
        Part(
            "skin",
            [
                egg("head", h + v(0, -0.04, 0.10), (0.185, 0.155, 0.075)),
                egg("head", h + v(0.098, -0.05, 0.155), (0.062, 0.06, 0.06)),
                egg("head", h + v(-0.098, -0.05, 0.155), (0.062, 0.06, 0.06)),
            ],
            0.03,
            detail=1.3,
        ),
        Part("belly", [egg("jaw", h + v(0, -0.04, 0.035), (0.176, 0.145, 0.05)), egg("jaw", h + v(0, -0.06, 0.0), (0.11, 0.09, 0.05))], 0.03),
        Part("mouth", [egg("head", h + v(0, -0.043, 0.062), (0.178, 0.148, 0.022))], 0.002),
        Part("pupil", both([egg("head", h + v(0.022, -0.186, 0.118), (0.007, 0.005, 0.005))]), 0.001, detail=0.35),
        *eyes(b, 0.052, "skin", (0.05, 0.0), None, 62),
        Part("shirt", both(arm(b, 0.05, 0.04)), 0.02, 0.004, detail=1.3),
        *waistcoat(b, body, "waistcoat", "shirt", 0.47, 0.88, collar=0.085, k=0.8, vee=0.085),
        Part("tie", both([limb("chest", v(0.01, -0.12, 0.855), v(0.06, -0.125, 0.86), 0.014, 0.032)]), 0.004, detail=0.7),
    ]
    palette = {**EYES, "white": "F2D98A", "skin": "6E8B3A", "belly": "D9CE93", "shirt": "E2CFA0", "waistcoat": "5B2B3A", "brass": "D2A24C", "tie": "B4442C"}
    return b, parts, palette, Manner(stride=34, bounce=0.05, hop=True, arms=1.15)


def toad(headgear: bool = False):
    b = frame(
        hip=0.20,
        hip_w=0.13,
        chest=0.46,
        shoulder_w=0.22,
        neck=0.55,
        head=0.57,
        arm=0.33,
        knee_out=0.05,
        tail=(0, 0.02, 0),
        ear=(0.15, 0, 0.1),
        eye=(0.128, -0.150, 0.200),
        jaw=(0, 0.02, 0.02),
        drop=0.7,
        carry_depth=0.32,
    )
    h = at(b, "head")
    body = torso(b, (0.235, 0.20, 0.17), (0.215, 0.17, 0.15), -0.02)
    rng = np.random.default_rng(4)
    warts = []
    for _ in range(26):
        a, up = rng.uniform(-1.9, 1.9), rng.uniform(0.0, 1.2)
        warts.append(
            egg(
                "head",
                h + v(np.sin(a) * np.cos(up) * 0.235, -0.03 + np.cos(a) * np.cos(up) * 0.18, 0.10 + np.sin(up) * 0.088),
                (rng.uniform(0.010, 0.020),) * 3,
            )
        )
    parts = [
        Part("skin", [*body, limb("neck", at(b, "neck") - v(0, 0, 0.08), h, 0.16, 0.16)], 0.04),
        Part("belly", body, 0.04, 0.004, keep=lambda p: np.maximum(p[..., 1] + 0.09, np.abs(p[..., 0]) - 0.17)),
        Part("skin", leg(b, 0.10, 0.075, 0.055), 0.03),
        Part("skin", feet(b, 0.10, 3, 0.8, 0.9), 0.015),
        Part("skin", both(arm(b, 0.075, 0.05)), 0.02),
        Part("skin", fingers(b, 0.046, 0.02), 0.012),
        Part(
            "skin",
            [
                egg("head", h + v(0, -0.04, 0.11), (0.245, 0.195, 0.09)),
                egg("head", h + v(0.128, -0.09, 0.175), (0.062, 0.055, 0.055)),
                egg("head", h + v(-0.128, -0.09, 0.175), (0.062, 0.055, 0.055)),
            ],
            0.03,
            detail=1.3,
        ),
        Part(
            "belly",
            [
                egg("jaw", h + v(0, -0.045, 0.03), (0.236, 0.185, 0.055)),
                egg("jaw", h + v(0, -0.07, -0.02), (0.17, 0.13, 0.06)),
            ],
            0.04,
        ),
        Part("mouth", [egg("head", h + v(0, -0.045, 0.062), (0.237, 0.187, 0.020))], 0.002),
        Part("wart", warts, 0.003, detail=1.8),
        *eyes(b, 0.056, "skin", (0.0, -0.15), "brow", 30),
        Part(
            "shawl",
            [
                *body,
                *(
                    limb("chest", at(b, "chest") + v(0, 0, 0.03), at(b, "upperarm.L") * v(x, 1, 1), 0.12, 0.085)
                    for x in (1, -1)
                ),
            ],
            0.05,
            0.03,
            keep=lambda p: np.maximum(
                0.40 + 0.35 * np.abs(p[..., 0]) - 0.35 * np.clip(-p[..., 1], 0, 0.2) - p[..., 2], p[..., 2] - 0.60
            ),
            detail=1.4,
        ),
        Part(
            "shawl",
            [
                egg("chest", v(x * 0.048, -0.228 + 0.04 * abs(x), 0.415 + 0.018 * abs(x)), (0.024, 0.018, 0.020))
                for x in (-3, -2, -1, 0, 1, 2, 3)
            ],
            0.004,
            detail=0.8,
        ),
        Part("brass", [egg("chest", v(0, -0.245, 0.505), (0.030, 0.015, 0.030))], 0.002, detail=0.4, rough=0.3),
    ]
    if headgear:
        parts.append(Part("gem", [egg("chest", v(0, -0.258, 0.505), (0.018, 0.011, 0.018))], 0.001, detail=0.35, rough=0.15))
    palette = {
        **EYES,
        "white": "E9B54A",
        "skin": "7C6238",
        "belly": "CBB07A",
        "wart": "96723A",
        "brow": "5C4626",
        "shawl": "6B3550",
        "brass": "D2A24C",
        "gem": "B47CEB",
    }
    return b, parts, palette, Manner(stride=20, bounce=0.02, sway=9, girth=38, arms=0.8, head=0.7, pace=0.8, hang=6)


def owl(headgear: bool = False):
    b = frame(
        hip=0.20,
        hip_w=0.085,
        chest=0.60,
        shoulder_w=0.20,
        neck=0.72,
        head=0.76,
        arm=0.44,
        tail=(0, 0.12, -0.10),
        ear=(0.13, -0.02, 0.24),
        eye=(0.082, -0.165, 0.115),
        jaw=(0, -0.17, 0.055),
        drop=0.9,
        carry_depth=0.29,
    )
    h = at(b, "head")
    body = torso(b, (0.20, 0.175, 0.19), (0.205, 0.17, 0.19), -0.01)
    front = lambda x, z: surface(Part("down", body, 0.05, 0.006), x, z)
    flecks = [
        limb("spine" if row else "chest", v(x, front(x, z), z), v(x, front(x, z - 0.022), z - 0.022), 0.011, 0.005)
        for row in range(5)
        for x in np.arange(-(2 + row % 2) / 2, (3 + row % 2) / 2) * 0.062
        for z in [0.62 - row * 0.068]
    ]
    parts = [
        Part("feather", body, 0.05, detail=1.2),
        Part("down", body, 0.05, 0.006, keep=lambda p: np.maximum(p[..., 1] + 0.10, np.abs(p[..., 0]) - 0.145)),
        Part("feather", flecks, 0.001, detail=1.6),
        Part("wing", both(blade(b, 0.125, 0.034, 4)), 0.014, detail=1.5),
        Part("wing", chain(["tail1", "tail2"], [at(b, "tail1"), at(b, "tail2"), at(b, "tail2", True)], [0.07, 0.065, 0.035]), 0.02),
        Part("beak", both([limb("shin.L", at(b, "thigh.L"), at(b, "foot.L"), 0.026, 0.022)]), 0.004, detail=0.6),
        Part("beak", feet(b, 0.055, 3, 1.4, 1.2), 0.006),
        Part("feather", [egg("head", h + v(0, -0.01, 0.12), (0.205, 0.175, 0.15))], 0.03),
        Part("feather", both([limb("ear.L", h + v(0.10, -0.05, 0.215), h + v(0.165, -0.05, 0.315), 0.040, 0.007)]), 0.01, detail=0.7),
        Part("down", both([egg("head", h + v(0.078, -0.128, 0.11), (0.098, 0.045, 0.105), (0, 0, 14))]), 0.01),
        Part("beak", [limb("head", h + v(0, -0.17, 0.095), h + v(0, -0.232, 0.042), 0.028, 0.006)], 0.004, detail=0.7),
        Part("mouth", [limb("jaw", h + v(0, -0.165, 0.052), h + v(0, -0.205, 0.040), 0.018, 0.008)], 0.004, detail=0.5),
        *eyes(b, 0.058, "wing", (-0.12, 0.0), "wing", 60),
    ]
    if headgear:
        parts += [
            *rims(b, 0.072, 0.0065),
            Part(
                "cap",
                chain("head", curve(h + v(0, 0.0, 0.215), (0, 0.015, 0.075), (-0.03, 0.03, 0.065), (-0.075, 0.03, 0.02), (-0.075, 0.01, -0.05), (-0.03, 0, -0.07)), [0.145, 0.105, 0.07, 0.045, 0.028, 0.018]),
                0.03,
                keep=lambda p: h[2] + 0.215 - p[..., 2],
                detail=1.2,
            ),
            Part("trim", [*ring("head", h + v(0, -0.005, 0.222), 0.150, 0.140, 0.024), egg("head", h + v(-0.215, 0.085, 0.255), (0.034,) * 3)], 0.006, detail=1.2),
        ]
    palette = {**EYES, "white": "F0B93E", "feather": "8A5A30", "down": "E8D3A4", "wing": "5E3A20", "beak": "C98A2E", "rim": "2B1D14", "cap": "3E5474", "trim": "D9C08A"}
    return b, parts, palette, Manner(stride=16, bounce=0.02, sway=6, wings=True, head=0.9, hang=0)


def penguin(headgear: bool = False):
    b = frame(
        hip=0.16,
        hip_w=0.08,
        chest=0.66,
        shoulder_w=0.185,
        neck=0.80,
        head=0.84,
        arm=0.42,
        tail=(0, 0.12, -0.05),
        ear=(0.12, 0, 0.1),
        eye=(0.062, -0.142, 0.122),
        jaw=(0, -0.11, 0.065),
        drop=0.93,
        carry_depth=0.30,
    )
    h = at(b, "head")
    body = [*torso(b, (0.195, 0.18, 0.21), (0.16, 0.145, 0.19), -0.01), limb("neck", at(b, "neck") - v(0, 0, 0.1), h + v(0, 0, 0.05), 0.12, 0.11)]
    head = [egg("head", h + v(0, -0.01, 0.10), (0.135, 0.135, 0.13))]
    parts = [
        Part("coat", body, 0.06, detail=1.2),
        Part("front", body, 0.06, 0.005, keep=lambda p: np.maximum(np.maximum(p[..., 1] + 0.07, np.abs(p[..., 0]) - 0.135), p[..., 2] - 0.80)),
        Part("coat", both(blade(b, 0.078, 0.026)), 0.02),
        Part("coat", [limb("tail1", at(b, "tail1"), at(b, "tail2", True), 0.07, 0.02)], 0.01),
        Part("beak", feet(b, 0.085, 3, 0.9, 1.0), 0.015),
        Part("beak", both([limb("shin.L", at(b, "thigh.L"), at(b, "foot.L"), 0.04, 0.034)]), 0.004, detail=0.5),
        Part("coat", head, 0.02),
        Part("front", [egg("head", h + v(x * 0.060, -0.075, 0.095), (0.068, 0.076, 0.085)) for x in (1, -1)], 0.02),
        Part("beak", [limb("head", h + v(0, -0.125, 0.092), h + v(0, -0.255, 0.070), 0.036, 0.010)], 0.004, detail=0.8),
        Part("beak", [limb("jaw", h + v(0, -0.125, 0.068), h + v(0, -0.228, 0.055), 0.026, 0.007)], 0.004, detail=0.7),
        *eyes(b, 0.034, "coat", (0.05, 0.0), None, 66),
        *scarf(b, 0.128, 0.034, 0.02, 0.26),
    ]
    if headgear:
        parts += [
            Part("scarf", [egg("head", h + v(0, 0.01, 0.20), (0.105, 0.105, 0.085))], 0.005, keep=lambda p: h[2] + 0.195 - p[..., 2]),
            Part("trim", [*ring("head", h + v(0, 0.01, 0.200), 0.104, 0.104, 0.020), egg("head", h + v(0, 0.015, 0.31), (0.036,) * 3)], 0.004),
        ]
    palette = {**EYES, "coat": "2C2E38", "front": "EADFC4", "beak": "D08428", "scarf": "2F6E78", "trim": "E0A63C"}
    return b, parts, palette, Manner(stride=13, bounce=0.015, sway=11, wings=True, hang=0, pace=1.2)


def hedgehog(headgear: bool = False):
    b = frame(
        hip=0.20,
        hip_w=0.08,
        chest=0.46,
        shoulder_w=0.13,
        neck=0.55,
        head=0.57,
        arm=0.27,
        tail=(0, 0.02, 0),
        ear=(0.115, -0.03, 0.17),
        eye=(0.058, -0.112, 0.125),
        jaw=(0, -0.09, 0.04),
        drop=0.72,
        carry_depth=0.23,
    )
    h = at(b, "head")
    body = torso(b, (0.145, 0.125, 0.13), (0.125, 0.105, 0.12))
    rng = np.random.default_rng(2)
    spines = []
    for centre, size, bone, count in (
        (h + v(0, 0.02, 0.10), v(0.145, 0.135, 0.135), "head", 90),
        (at(b, "chest") + v(0, 0.02, -0.02), v(0.15, 0.125, 0.19), "spine", 80),
    ):
        for i in range(count):
            z = 1 - 2 * (i + 0.5) / count
            a = i * 2.39996 + rng.uniform(-0.15, 0.15)
            d = v(np.cos(a) * (1 - z * z) ** 0.5, np.sin(a) * (1 - z * z) ** 0.5, z)
            if d[1] < (0.02 if bone == "spine" else -0.32 + 0.9 * max(0.35 - d[2], 0)):
                continue
            root = centre + d * size * 0.85
            way = d + v(0, 0.35, -0.15)
            spines.append(limb(bone, root, root + way / np.linalg.norm(way) * rng.uniform(0.095, 0.135), 0.023, 0.003))
    parts = [
        Part("fur", [*body, limb("neck", at(b, "neck") - v(0, 0, 0.06), h + v(0, 0, 0.05), 0.09, 0.09)], 0.03),
        Part("spine", spines, 0.004, detail=2.6),
        Part("fur", leg(b, 0.062, 0.05, 0.042), 0.02),
        Part("boot", shoes(b, 0.085), 0.012, rough=0.45),
        Part("fur", mitten(b, 0.034), 0.006, detail=1.2),
        Part("fur", [egg("head", h + v(0, -0.01, 0.10), (0.125, 0.12, 0.115)), limb("head", h + v(0, -0.08, 0.075), h + v(0, -0.205, 0.075), 0.066, 0.022)], 0.03, detail=1.2),
        Part("pupil", [egg("head", h + v(0, -0.232, 0.084), (0.022, 0.019, 0.018))], 0.002, detail=0.4, rough=0.25),
        Part("fur", [limb("jaw", h + v(0, -0.09, 0.03), h + v(0, -0.165, 0.040), 0.034, 0.014)], 0.006, detail=0.7),
        Part("mouth", [limb("head", h + v(0, -0.095, 0.036), h + v(0, -0.168, 0.048), 0.030, 0.013)], 0.004, detail=0.5),
        Part("fur", both([egg("ear.L", h + v(0.115, -0.03, 0.18), (0.036, 0.017, 0.038))]), 0.004, detail=0.6),
        *eyes(b, 0.031, "fur", (0.05, 0.05), "spine", 60),
        Part("jacket", both(arm(b, 0.052, 0.042)), 0.02, 0.004, detail=1.2),
        *waistcoat(b, body, "jacket", "shirt", 0.22, 0.545, collar=0.09, k=0.72, vee=0.075, arm_hole=0.035),
        *scarf(b, 0.098, 0.024, 0.005, 0.15),
    ]
    palette = {**EYES, "fur": "D9B585", "spine": "4A3222", "boot": "7A2E22", "jacket": "3F5A45", "shirt": "E2CFA0", "brass": "D2A24C", "scarf": "C98A2E"}
    return b, parts, palette, Manner(stride=30, bounce=0.02, sway=5, girth=34, pace=1.4, arms=1.1)


def bear(headgear: bool = False):
    b = frame(
        hip=0.50,
        hip_w=0.15,
        chest=1.08,
        shoulder_w=0.30,
        neck=1.26,
        head=1.32,
        arm=0.58,
        tail=(0, 0.07, 0.02),
        ear=(0.135, 0.02, 0.235),
        eye=(0.062, -0.158, 0.155),
        jaw=(0, -0.12, 0.035),
        drop=0.8,
        carry_depth=0.35,
    )
    h = at(b, "head")
    body = torso(b, (0.275, 0.24, 0.24), (0.27, 0.205, 0.22), -0.02)
    parts = [
        Part("fur", [*body, limb("neck", at(b, "neck") - v(0, 0, 0.12), h + v(0, 0, 0.06), 0.16, 0.14)], 0.06, detail=1.2),
        Part("fur", leg(b, 0.14, 0.115, 0.10), 0.04),
        Part("fur", feet(b, 0.135, 4, 0.2, 0.42), 0.02),
        Part("fur", mitten(b, 0.082), 0.014, detail=1.3),
        Part("fur", [egg("tail1", at(b, "tail1") + v(0, 0.12, 0.03), (0.06, 0.06, 0.055))], 0.01, detail=0.5),
        Part("fur", [egg("head", h + v(0, 0, 0.13), (0.175, 0.165, 0.15))], 0.03, detail=1.1),
        Part("fur", both([egg("ear.L", h + v(0.135, 0.02, 0.255), (0.056, 0.028, 0.056))]), 0.005, detail=0.6),
        Part("muzzle", both([egg("ear.L", h + v(0.135, -0.004, 0.253), (0.035, 0.013, 0.035))]), 0.005, detail=0.5),
        Part("muzzle", [egg("head", h + v(0, -0.165, 0.092), (0.085, 0.085, 0.056))], 0.01),
        Part("muzzle", [egg("jaw", h + v(0, -0.155, 0.040), (0.068, 0.070, 0.030))], 0.01),
        Part("mouth", [egg("head", h + v(0, -0.155, 0.058), (0.066, 0.070, 0.022))], 0.004, detail=0.6),
        Part("pupil", [egg("head", h + v(0, -0.246, 0.118), (0.036, 0.022, 0.024))], 0.002, detail=0.5, rough=0.25),
        *eyes(b, 0.030, "fur", (0.0, 0.0), "dark", 55),
        Part("jumper", body, 0.06, 0.020, keep=lambda p: np.maximum(0.80 - 0.10 * np.clip(-p[..., 1] / 0.2, 0, 1) * -1 - p[..., 2], p[..., 2] - 1.27), detail=1.4),
        Part("stripe", body, 0.06, 0.026, keep=lambda p: np.maximum(np.minimum(np.abs(p[..., 2] - 1.12), np.abs(p[..., 2] - 0.985)) - 0.026, -1), detail=1.4),
        Part("jumper", both(arm(b, 0.115, 0.082)), 0.03, 0.010, detail=1.2),
        Part("stripe", ring("chest", at(b, "neck") + v(0, -0.005, 0.0), 0.165, 0.155, 0.034), 0.01),
    ]
    if headgear:
        parts.append(
            Part(
                "hat",
                [
                    egg("head", h + v(0.035, 0.005, 0.288), (0.125, 0.120, 0.036), (-4, 14, 0)),
                    limb("head", h + v(0.045, 0.005, 0.315), h + v(0.055, 0.005, 0.345), 0.009, 0.007),
                ],
                0.006,
            )
        )
    palette = {**EYES, "fur": "6E4526", "muzzle": "C49A62", "dark": "2E1C12", "jumper": "B5832E", "stripe": "7C3226", "hat": "4C5A34"}
    return b, parts, palette, Manner(stride=20, bounce=0.03, sway=7, pace=0.8, arms=0.9, head=0.8)


def cow(headgear: bool = False):
    b = frame(
        hip=0.52,
        hip_w=0.125,
        chest=1.02,
        shoulder_w=0.225,
        neck=1.17,
        head=1.24,
        arm=0.48,
        tail=(0, 0.10, -0.30),
        ear=(0.13, 0.02, 0.19),
        eye=(0.088, -0.115, 0.185),
        jaw=(0, -0.10, 0.02),
        drop=0.78,
        carry_depth=0.31,
    )
    h = at(b, "head")
    body = [*torso(b, (0.21, 0.185, 0.20), (0.185, 0.15, 0.18), -0.02), limb("neck", at(b, "neck") - v(0, 0, 0.1), h + v(0, 0, 0.06), 0.105, 0.10)]
    skull = [egg("head", h + v(0, 0, 0.155), (0.13, 0.12, 0.125)), limb("head", h + v(0, -0.06, 0.12), h + v(0, -0.17, 0.065), 0.095, 0.075)]

    def blot(*spots):
        return lambda p: np.min([np.linalg.norm((p - v(*c)) / v(*r), axis=-1) - 1 for c, r in spots], axis=0) * 0.08

    parts = [
        Part("hide", body, 0.05, detail=1.2),
        Part("hide", leg(b, 0.105, 0.078, 0.06), 0.03),
        Part("blot", leg(b, 0.105, 0.078, 0.06), 0.03, 0.005, keep=lambda p: np.abs(p[..., 2] - 0.30 - 0.3 * p[..., 1]) - 0.075),
        Part("hoof", shoes(b, 0.12), 0.015, rough=0.45),
        Part("hide", both(arm(b, 0.074, 0.056)), 0.02),
        Part("blot", both(arm(b, 0.074, 0.056)), 0.02, 0.005, keep=lambda p: np.linalg.norm((p - at(b, "forearm.L") * v(np.sign(p[..., :1].mean()), 1, 1)) / v(0.1, 0.1, 0.09), axis=-1) * 0.08 - 0.08),
        Part("hide", mitten(b, 0.056), 0.01, detail=1.2),
        Part("hide", skull, 0.04, detail=1.2),
        Part("blot", skull, 0.04, 0.005, keep=blot((h + v(0.10, -0.08, 0.20), (0.085, 0.13, 0.10)), (h + v(-0.13, 0.05, 0.12), (0.08, 0.1, 0.09))), detail=1.2),
        Part("nose", [egg("head", h + v(0, -0.205, 0.065), (0.112, 0.075, 0.066))], 0.01),
        Part("nose", [egg("jaw", h + v(0, -0.165, 0.005), (0.080, 0.075, 0.028))], 0.01),
        Part("mouth", [egg("head", h + v(0, -0.17, 0.022), (0.082, 0.078, 0.022))], 0.004, detail=0.6),
        Part("mouth", both([egg("head", h + v(0.048, -0.273, 0.082), (0.017, 0.010, 0.013), (0, 25, 0))]), 0.001, detail=0.35),
        Part("blot", both([egg("ear.L", h + v(0.21, 0.02, 0.175), (0.085, 0.020, 0.040), (0, 18, 0))]), 0.004, detail=0.8),
        Part("nose", both([egg("ear.L", h + v(0.215, 0.003, 0.172), (0.060, 0.012, 0.025), (0, 18, 0))]), 0.004, detail=0.6),
        Part("horn", both(chain("head", curve(h + v(0.095, 0.01, 0.255), (0.035, 0, 0.02), (0.022, 0, 0.035), (0.0, 0, 0.032)), [0.024, 0.021, 0.014, 0.005])), 0.004, detail=0.7),
        *eyes(b, 0.043, "hide", (0.0, -0.05), None, 58),
        Part("pupil", both([limb("lid.L", at(b, "lid.L") + v(x * 0.02, -0.038, 0.034), at(b, "lid.L") + v(0.012 + x * 0.034, -0.070, 0.046), 0.005, 0.002) for x in (-0.6, 0.4, 1.4)]), 0.001, detail=0.8),
        Part("tail", chain(["tail1", "tail2"], [at(b, "tail1") + v(0, 0.06, 0.05), at(b, "tail2") + v(0, 0.06, 0), at(b, "tail2", True)], [0.02, 0.016, 0.014]), 0.005, detail=1.2),
        Part("blot", [egg("tail2", at(b, "tail2", True) + v(0, 0, -0.03), (0.035, 0.035, 0.065))], 0.005, detail=0.6),
        Part("apron", body, 0.05, 0.020, keep=lambda p: np.max([p[..., 1] + 0.03, np.abs(p[..., 0]) - 0.13 - 0.35 * np.clip(0.92 - p[..., 2], 0, 0.2), 0.50 - p[..., 2], p[..., 2] - 1.06], axis=0), detail=1.4),
        Part("band", [*ring("hips", v(0, -0.025, 0.80), 0.232, 0.212, 0.018, 24)], 0.004, detail=1.4),
        Part("band", ring("chest", at(b, "neck") + v(0, 0, 0.005), 0.118, 0.118, 0.016, tilt=0.03), 0.004),
        Part("brass", [disc("chest", at(b, "neck") + v(0, -0.150, -0.075), 0.046, 0.036, (0, 0, 0), 0.012, 0.026), egg("chest", at(b, "neck") + v(0, -0.150, -0.118), (0.014,) * 3)], 0.003, detail=0.7, rough=0.3),
    ]
    if headgear:
        parts += [
            Part("straw", [disc("head", h + v(0, 0.01, 0.280), 0.175, 0.007, (-8, 0, 0), 0.006), disc("head", h + v(0, 0.015, 0.315), 0.092, 0.038, (-8, 0, 0), 0.016, 0.080)], 0.006, detail=1.4),
            Part("band", [disc("head", h + v(0, 0.012, 0.297), 0.095, 0.010, (-8, 0, 0), 0.004)], 0.002),
            Part("petal", [egg("head", h + v(0.055 + 0.022 * np.cos(a), -0.085, 0.318 + 0.022 * np.sin(a)), (0.014, 0.009, 0.014)) for a in np.arange(5) * 2 * np.pi / 5], 0.002, detail=0.7),
            Part("brass", [egg("head", h + v(0.055, -0.092, 0.318), (0.011,) * 3)], 0.001, detail=0.3),
        ]
    palette = {**EYES, "hide": "EDE0C4", "blot": "4A2C1E", "hoof": "2B1F1A", "nose": "C98A78", "horn": "D8BE8A", "tail": "EDE0C4", "apron": "5D7A78", "band": "7E2F2A", "brass": "D2A24C", "straw": "D9AE55", "petal": "E9D8E0"}
    return b, parts, palette, Manner(stride=22, bounce=0.025, sway=7, pace=0.9, tail=1.2)


def fox(headgear: bool = False):
    b = frame(
        hip=0.60,
        hip_w=0.075,
        chest=0.98,
        shoulder_w=0.145,
        neck=1.10,
        head=1.17,
        arm=0.42,
        tail=(0, 0.34, 0.06),
        ear=(0.075, 0.02, 0.20),
        eye=(0.062, -0.105, 0.125),
        jaw=(0, -0.10, 0.03),
        drop=0.78,
        carry_depth=0.21,
    )
    h = at(b, "head")
    body = [*torso(b, (0.105, 0.095, 0.13), (0.11, 0.088, 0.14)), limb("neck", at(b, "neck") - v(0, 0, 0.08), h + v(0, 0, 0.05), 0.056, 0.058)]
    skull = [egg("head", h + v(0, 0, 0.11), (0.122, 0.105, 0.095)), limb("head", h + v(0, -0.07, 0.085), h + v(0, -0.245, 0.048), 0.062, 0.020)]
    t1, t2, t3 = at(b, "tail1"), at(b, "tail2"), at(b, "tail2", True)
    brush = [limb("tail1", t1, t2, 0.03, 0.075), limb("tail2", t2, t3, 0.078, 0.085), limb("tail2", t3, t3 + v(0, 0.09, 0.05), 0.085, 0.010)]
    parts = [
        Part("fur", body, 0.03, detail=1.2),
        Part("sock", leg(b, 0.062, 0.044, 0.032), 0.02),
        Part("sock", both([egg("foot.L", v(b["foot.L"][1][0], -0.03, 0.036), (0.046, 0.090, 0.036)), limb("foot.L", at(b, "foot.L") + v(0, 0, 0.03), at(b, "foot.L") - v(0, 0, 0.03), 0.032, 0.034)]), 0.015),
        Part("sock", mitten(b, 0.041), 0.006, detail=1.3),
        Part("fur", brush, 0.03, detail=1.2),
        Part("ruff", brush, 0.03, 0.005, keep=lambda p: t3[1] - 0.01 - p[..., 1] + 0.012 * np.sin(p[..., 2] * 160), detail=1.2),
        Part("fur", skull, 0.025, detail=1.3),
        Part("ruff", [*skull, *(limb("head", h + v(x * 0.08, -0.03, 0.075), h + v(x * 0.165, 0.0, 0.045), 0.045, 0.006) for x in (1, -1))], 0.025, 0.004, keep=lambda p: p[..., 2] - h[2] - 0.078 + 0.10 * np.clip(-p[..., 1] - 0.05, 0, 1), detail=1.3),
        Part("ruff", [limb("jaw", h + v(0, -0.09, 0.022), h + v(0, -0.205, 0.022), 0.034, 0.012)], 0.006, detail=0.7),
        Part("mouth", [limb("head", h + v(0, -0.09, 0.030), h + v(0, -0.21, 0.034), 0.030, 0.011)], 0.004, detail=0.5),
        Part("pupil", [egg("head", h + v(0, -0.264, 0.056), (0.019, 0.015, 0.015))], 0.002, detail=0.4, rough=0.25),
        Part("fur", both([limb("ear.L", h + v(0.072, 0.02, 0.175), h + v(0.115, 0.02, 0.33), 0.052, 0.007)]), 0.004, detail=0.8),
        Part("sock", both([limb("ear.L", h + v(0.073, -0.022, 0.185), h + v(0.110, 0.008, 0.295), 0.030, 0.006)]), 0.004, detail=0.7),
        *eyes(b, 0.031, "fur", (-0.15, 0.0), "sock", 38),
        Part("coat", both(arm(b, 0.055, 0.044)), 0.02, 0.004, detail=1.3),
        Part("shirt", body, 0.03, 0.010, keep=lambda p: np.maximum(0.56 - p[..., 2], p[..., 2] - 1.09)),
        Part("coat", [*body, limb("hips", v(0, 0.02, 0.60), v(0, 0.035, 0.34), 0.115, 0.165)], 0.05, 0.022, cut=[limb("hips", v(0, 0.02, 0.58), v(0, 0.03, 0.10), 0.112, 0.165)], keep=lambda p: np.max([0.30 - p[..., 2], p[..., 2] - 1.10, np.minimum(0.022 + 0.09 * np.clip(p[..., 2] - 0.78, 0, 1) + 0.10 * np.clip(0.62 - p[..., 2], 0, 1) - np.abs(p[..., 0]), -p[..., 1])], axis=0), detail=1.8),
        Part("shirt", [egg("chest", v(x, -0.115 - 0.01 * i, 1.055 - 0.045 * i), (0.034 + 0.008 * i, 0.018, 0.026)) for i in range(3) for x in (-0.014, 0.014)], 0.006, detail=0.9),
        Part("coat", ring("chest", at(b, "neck") + v(0, 0.012, 0.0), 0.082, 0.080, 0.021, tilt=0.02), 0.006),
        Part("brass", both([disc("hips", v(0.055, -0.128, z), 0.012, 0.008, (90, 0, 0), 0.003) for z in (0.72, 0.655)]), 0.001, detail=0.5, rough=0.3),
    ]
    palette = {**EYES, "white": "F1D27A", "fur": "C0602A", "ruff": "EFE0C2", "sock": "2B1C18", "coat": "33485A", "shirt": "EFE3C8", "brass": "D2A24C"}
    return b, parts, palette, Manner(stride=30, bounce=0.02, sway=3, arms=1.25, tail=1.6)


def dragon(headgear: bool = False):
    b = frame(
        hip=0.40,
        hip_w=0.13,
        chest=0.84,
        shoulder_w=0.18,
        neck=0.98,
        head=1.24,
        arm=0.36,
        tail=(0, 0.52, -0.26),
        ear=(0.12, 0.03, 0.15),
        eye=(0.080, -0.098, 0.178),
        jaw=(0, -0.08, 0.02),
        drop=0.68,
        carry_depth=0.33,
    )
    h, n = at(b, "head"), at(b, "neck")
    trunk = torso(b, (0.215, 0.20, 0.20), (0.16, 0.135, 0.17), -0.03)
    body = [*trunk, limb("chest", n - v(0, -0.01, 0.10), n, 0.105, 0.085), limb("neck", n, h + v(0, 0, 0.05), 0.085, 0.072)]
    t1, t2, t3 = at(b, "tail1"), at(b, "tail2"), at(b, "tail2", True)
    tail = [limb("tail1", t1 - v(0, 0.02, 0), t2, 0.135, 0.075), limb("tail2", t2, t3, 0.075, 0.028), limb("tail2", t3, t3 + v(0, 0.12, 0.05), 0.028, 0.012)]
    crest = [
        limb(bone, p, p + d * v(0, 1, 1), r, 0.005)
        for bone, p, d, r in (
            ("head", h + v(0, 0.075, 0.19), v(0, 0.05, 0.055), 0.024),
            ("neck", h + v(0, 0.075, 0.05), v(0, 0.065, 0.03), 0.025),
            ("neck", n + v(0, 0.075, 0.12), v(0, 0.075, 0.03), 0.028),
            ("chest", n + v(0, 0.10, -0.03), v(0, 0.08, 0.03), 0.032),
            ("chest", v(0, 0.13, 0.80), v(0, 0.09, 0.03), 0.034),
            ("spine", v(0, 0.165, 0.64), v(0, 0.09, 0.035), 0.034),
            ("tail1", t1 + v(0, 0.12, 0.09), v(0, 0.06, 0.075), 0.032),
            ("tail2", t2 + v(0, 0.02, 0.06), v(0, 0.045, 0.065), 0.026),
            ("tail2", t2 * 0.4 + t3 * 0.6 + v(0, 0, 0.035), v(0, 0.035, 0.05), 0.020),
        )
    ]
    root = v(0.075, 0.12, 0.92)
    parts = [
        Part("scale", body, 0.05, detail=1.3),
        Part("belly", body, 0.05, 0.006, keep=lambda p: np.maximum(np.maximum(p[..., 1] + 0.055, np.abs(p[..., 0]) - 0.125), 0.004 - np.abs((p[..., 2] % 0.062) - 0.031)), detail=1.6),
        Part("scale", tail, 0.04, detail=1.2),
        Part("crest", [*crest, *(limb("tail2", t3 + v(0, 0.11, 0.045), t3 + v(x, 0.17, 0.09), 0.02, 0.008) for x in (-0.06, 0, 0.06))], 0.004, detail=2.0),
        Part("scale", leg(b, 0.125, 0.085, 0.068), 0.03),
        Part("scale", feet(b, 0.115, 3, 0.5, 0.75), 0.02),
        Part("scale", both(arm(b, 0.062, 0.046)), 0.02),
        Part("scale", mitten(b, 0.047), 0.009, detail=1.2),
        Part("scale", [egg("head", h + v(0, 0.0, 0.115), (0.115, 0.115, 0.095)), limb("head", h + v(0, -0.07, 0.09), h + v(0, -0.225, 0.062), 0.078, 0.060), *(egg("head", h + v(x * 0.038, -0.250, 0.110), (0.030, 0.034, 0.026)) for x in (1, -1))], 0.025, detail=1.3),
        Part("mouth", both([egg("head", h + v(0.042, -0.281, 0.116), (0.012, 0.009, 0.012))]), 0.001, detail=0.35),
        Part("belly", [limb("jaw", h + v(0, -0.07, 0.022), h + v(0, -0.225, 0.002), 0.056, 0.042)], 0.008),
        Part("mouth", [limb("head", h + v(0, -0.07, 0.040), h + v(0, -0.225, 0.022), 0.056, 0.042)], 0.004, detail=0.6),
        Part("crest", both(chain("head", curve(h + v(0.062, 0.045, 0.185), (0.016, 0.035, 0.045), (0.010, 0.035, 0.040), (0.0, 0.015, 0.040)), [0.024, 0.019, 0.012, 0.004])), 0.004, detail=0.7),
        Part("crest", both([limb("ear.L", h + v(0.105, 0.03, 0.125), h + v(0.205, 0.075, 0.165 + 0.04 * i), 0.018, 0.005) for i in (-1, 0, 1)]), 0.030, detail=0.8),
        *eyes(b, 0.048, "scale", (0.05, 0.0), "crest", 62),
        Part("wing", both([limb("chest", root, root + v(0.10, 0.05, 0.14), 0.022, 0.014), *(limb("chest", root + v(0.10, 0.05, 0.14) * k, root + v(0.10, 0.05, 0.14) + v(*e), 0.013, 0.004) for k, e in ((1.0, (0.16, 0.05, 0.02)), (0.9, (0.15, 0.06, -0.08)), (0.6, (0.09, 0.06, -0.16))))]), 0.04, detail=1.6),
        *scarf(b, 0.108, 0.034, 0.02, 0.30),
    ]
    palette = {**EYES, "white": "F3E3A0", "scale": "4F7A6C", "belly": "D8BC7C", "crest": "B5552E", "wing": "8C4030", "scarf": "8E3B4E"}
    return b, parts, palette, Manner(stride=22, bounce=0.03, sway=7, tail=0.8, pace=0.95)


# --- 4 new standing animals ---


def duck(headgear: bool = False):
    b = frame(
        hip=0.22,
        hip_w=0.09,
        chest=0.58,
        shoulder_w=0.175,
        neck=0.72,
        head=0.78,
        arm=0.36,
        tail=(0, 0.16, 0.05),
        ear=(0.10, 0, 0.14),
        eye=(0.064, -0.125, 0.135),
        jaw=(0, -0.10, 0.055),
        drop=0.88,
        carry_depth=0.30,
    )
    h = at(b, "head")
    body = [
        *torso(b, (0.185, 0.19, 0.18), (0.15, 0.15, 0.16), -0.01),
        limb("neck", at(b, "neck") - v(0, 0, 0.08), h + v(0, 0, 0.04), 0.085, 0.075),
    ]
    parts = [
        Part("feathers", body, 0.05, detail=1.2),
        Part("belly", body, 0.05, 0.005, keep=lambda p: np.maximum(p[..., 1] + 0.06, np.abs(p[..., 0]) - 0.13)),
        Part("wing", both(blade(b, 0.09, 0.03, 3)), 0.016, detail=1.3),
        Part("feathers", [limb("tail1", at(b, "tail1"), at(b, "tail2", True) + v(0, 0.04, 0.06), 0.075, 0.016)], 0.015),
        Part("beak", both([limb("shin.L", at(b, "thigh.L"), at(b, "foot.L"), 0.032, 0.025)]), 0.004, detail=0.6),
        Part("beak", feet(b, 0.085, 3, 1.35, 0.95), 0.012),
        Part("feathers", [egg("head", h + v(0, -0.01, 0.105), (0.13, 0.13, 0.125))], 0.025),
        Part("feathers", [limb("head", h + v(0, 0.02, 0.21), h + v(0, 0.06, 0.28), 0.028, 0.008)], 0.008, detail=0.7),
        Part("beak", [egg("head", h + v(0, -0.17, 0.085), (0.078, 0.105, 0.028))], 0.01, detail=1.0),
        Part("beak", [egg("jaw", h + v(0, -0.155, 0.052), (0.064, 0.088, 0.020))], 0.008, detail=0.8),
        Part("mouth", [egg("head", h + v(0, -0.145, 0.068), (0.056, 0.072, 0.012))], 0.002, detail=0.5),
        *eyes(b, 0.033, "feathers", (0.05, 0.0), None, 62),
        Part("vest", body, 0.05, 0.018, keep=lambda p: np.maximum(0.36 - p[..., 2], p[..., 2] - 0.68), detail=1.3),
        Part(
            "buttons",
            [disc("chest", v(0, -0.185, z), 0.016, 0.008, (90, 0, 0), 0.004) for z in (0.58, 0.49)],
            0.001,
            detail=0.4,
            rough=0.35,
        ),
    ]
    if headgear:
        # Mabel's ribboned pond bonnet.
        parts += [
            Part(
                "bonnet",
                [egg("head", h + v(0, 0.015, 0.195), (0.145, 0.125, 0.068))],
                0.006,
                keep=lambda p: h[2] + 0.18 - p[..., 2],
                detail=1.1,
            ),
            Part("bonnet", [disc("head", h + v(0, -0.04, 0.192), 0.148, 0.009, (-18, 0, 0), 0.005)], 0.004, detail=0.9),
            Part("ribbon", ring("head", h + v(0, 0.012, 0.205), 0.132, 0.118, 0.018), 0.004, detail=0.8),
        ]
    palette = {
        **EYES,
        "feathers": "FFD23F",
        "belly": "FFF2B2",
        "wing": "E5B320",
        "beak": "F07C24",
        "vest": "3A6D8C",
        "buttons": "D2A24C",
        "bonnet": "F4EFE2",
        "ribbon": "B84B5B",
    }
    return b, parts, palette, Manner(stride=18, bounce=0.025, sway=9, wings=True, hang=0, pace=1.1)


def cat(headgear: bool = False):
    b = frame(
        hip=0.44,
        hip_w=0.085,
        chest=0.82,
        shoulder_w=0.145,
        neck=0.94,
        head=1.0,
        arm=0.36,
        tail=(0, 0.30, 0.24),
        ear=(0.08, 0.0, 0.19),
        eye=(0.062, -0.112, 0.115),
        jaw=(0, -0.09, 0.03),
        drop=0.76,
    )
    h = at(b, "head")
    body = [
        *torso(b, (0.125, 0.11, 0.14), (0.115, 0.095, 0.13)),
        limb("neck", at(b, "neck") - v(0, 0, 0.06), h + v(0, 0, 0.04), 0.062, 0.06),
    ]
    t1, t2, t3 = at(b, "tail1"), at(b, "tail2"), at(b, "tail2", True)
    parts = [
        Part("fur", body, 0.035, detail=1.2),
        Part("fur", leg(b, 0.068, 0.048, 0.036), 0.02),
        Part("ruff", feet(b, 0.068, 3, 0.45, 0.55), 0.01),
        Part("fur", both(arm(b, 0.056, 0.044)), 0.02),
        Part("ruff", mitten(b, 0.042), 0.006, detail=1.2),
        Part(
            "fur",
            chain(["tail1", "tail2"], [t1, t2, t3, t3 + v(0, 0.08, 0.12)], [0.038, 0.034, 0.030, 0.024]),
            0.015,
            detail=1.2,
        ),
        Part(
            "fur",
            [
                egg("head", h + v(0, -0.01, 0.105), (0.14, 0.125, 0.118)),
                egg("head", h + v(0, -0.115, 0.065), (0.068, 0.052, 0.042)),
            ],
            0.025,
            detail=1.2,
        ),
        Part("ruff", [egg("head", h + v(0, -0.128, 0.058), (0.056, 0.042, 0.032))], 0.01),
        Part("ruff", [limb("jaw", h + v(0, -0.08, 0.025), h + v(0, -0.145, 0.024), 0.032, 0.018)], 0.006, detail=0.7),
        Part(
            "mouth", [limb("head", h + v(0, -0.085, 0.032), h + v(0, -0.145, 0.032), 0.024, 0.014)], 0.003, detail=0.5
        ),
        Part("nose", [egg("head", h + v(0, -0.168, 0.072), (0.022, 0.014, 0.016))], 0.002, detail=0.4, rough=0.35),
        Part(
            "fur",
            both([limb("ear.L", h + v(0.072, 0.01, 0.18), h + v(0.115, 0.01, 0.305), 0.048, 0.009)]),
            0.005,
            detail=0.8,
        ),
        Part(
            "nose",
            both([limb("ear.L", h + v(0.074, -0.018, 0.19), h + v(0.108, -0.005, 0.275), 0.026, 0.006)]),
            0.004,
            detail=0.6,
        ),
        Part(
            "stripe",
            body,
            0.035,
            0.006,
            keep=lambda p: np.maximum(np.abs((p[..., 2] % 0.09) - 0.045) - 0.014, -p[..., 1] - 0.02),
            detail=1.2,
        ),
        *eyes(b, 0.034, "fur", (0.0, 0.0), "stripe", 56),
        Part("cardigan", body, 0.035, 0.018, keep=lambda p: np.maximum(0.46 - p[..., 2], p[..., 2] - 0.90), detail=1.3),
    ]
    if headgear:
        # Velvet's theatrical plum cape with brass clasp.
        parts += [
            Part(
                "cape",
                [limb("chest", v(0, 0.04, 0.90), v(0, 0.14, 0.36), 0.165, 0.245)],
                0.025,
                keep=lambda p: -p[..., 1] - 0.02,
                detail=1.3,
            ),
            Part("cape", ring("chest", at(b, "neck") + v(0, 0.0, -0.01), 0.112, 0.108, 0.020), 0.005, detail=0.9),
            Part("brass", [egg("chest", v(0, -0.118, 0.895), (0.022, 0.012, 0.022))], 0.002, detail=0.4, rough=0.3),
        ]
    palette = {
        **EYES,
        "fur": "E5883E",
        "stripe": "B5561E",
        "ruff": "F7E2C0",
        "nose": "E28D8D",
        "cardigan": "5C4B78",
        "cape": "6F233F",
        "brass": "D2A24C",
    }
    return b, parts, palette, Manner(stride=28, bounce=0.025, sway=5, arms=1.1, tail=1.5, pace=1.1)


def elephant(headgear: bool = False):
    b = frame(
        hip=0.52,
        hip_w=0.16,
        chest=1.10,
        shoulder_w=0.32,
        neck=1.28,
        head=1.36,
        arm=0.54,
        tail=(0, 0.14, -0.18),
        ear=(0.18, 0.05, 0.16),
        eye=(0.088, -0.155, 0.155),
        jaw=(0, -0.11, 0.03),
        drop=0.82,
        carry_depth=0.38,
    )
    h = at(b, "head")
    body = torso(b, (0.29, 0.27, 0.25), (0.28, 0.23, 0.23), -0.02)
    trunk = chain("head", curve(h + v(0, -0.17, 0.11), (0, -0.11, -0.03), (0, -0.08, -0.13), (0, -0.02, -0.14), (0, 0.06, -0.05)), [0.072, 0.060, 0.048, 0.038, 0.030])
    parts = [
        Part("skin", [*body, limb("neck", at(b, "neck") - v(0, 0, 0.12), h + v(0, 0, 0.05), 0.17, 0.15)], 0.06, detail=1.2),
        Part("skin", leg(b, 0.145, 0.125, 0.118), 0.04),
        Part("toenail", both([egg("foot.L", at(b, "foot.L") + v(x, -0.095, -0.042), (0.028, 0.022, 0.022)) for x in (-0.055, 0.0, 0.055)]), 0.004, detail=0.6),
        Part("skin", both(arm(b, 0.112, 0.092)), 0.03),
        Part("skin", mitten(b, 0.078), 0.014, detail=1.2),
        Part("skin", chain(["tail1", "tail2"], [at(b, "tail1"), at(b, "tail2"), at(b, "tail2", True)], [0.028, 0.020, 0.016]), 0.008),
        Part("skin", [egg("head", h + v(0, 0, 0.145), (0.195, 0.185, 0.175)), *trunk], 0.035, detail=1.3),
        Part("skin", both([egg("ear.L", h + v(0.245, 0.04, 0.14), (0.165, 0.032, 0.185), (0, -18, 12))]), 0.012, detail=1.1),
        Part("ear_inner", both([egg("ear.L", h + v(0.242, 0.012, 0.135), (0.125, 0.018, 0.14), (0, -18, 12))]), 0.008, detail=0.8),
        Part("tusk", both(chain("head", curve(h + v(0.082, -0.16, 0.055), (0.02, -0.08, -0.02), (0.02, -0.07, 0.04)), [0.024, 0.018, 0.006])), 0.004, detail=0.7, rough=0.35),
        Part("mouth", [egg("jaw", h + v(0, -0.13, 0.03), (0.068, 0.058, 0.025))], 0.004, detail=0.5),
        *eyes(b, 0.032, "skin", (0.0, 0.0), None, 58),
        Part("tunic", body, 0.06, 0.022, keep=lambda p: np.maximum(0.68 - p[..., 2], p[..., 2] - 1.24), detail=1.3),
    ]
    palette = {**EYES, "skin": "879BB0", "ear_inner": "C9A3A8", "tusk": "F5EFDF", "toenail": "D9D1C2", "tunic": "7C4B3A"}
    return b, parts, palette, Manner(stride=18, bounce=0.015, sway=7, girth=32, arms=0.85, head=0.75, pace=0.75)


def rabbit(headgear: bool = False):
    b = frame(
        hip=0.44,
        hip_w=0.09,
        chest=0.82,
        shoulder_w=0.145,
        neck=0.95,
        head=1.02,
        arm=0.34,
        tail=(0, 0.10, 0.02),
        ear=(0.068, 0.01, 0.19),
        eye=(0.062, -0.112, 0.118),
        jaw=(0, -0.09, 0.03),
        drop=0.75,
        carry_depth=0.24,
    )
    h = at(b, "head")
    body = torso(b, (0.14, 0.13, 0.15), (0.118, 0.105, 0.135))
    parts = [
        Part(
            "fur",
            [*body, limb("neck", at(b, "neck") - v(0, 0, 0.06), h + v(0, 0, 0.04), 0.065, 0.062)],
            0.04,
            detail=1.2,
        ),
        Part("belly", body, 0.04, 0.005, keep=lambda p: np.maximum(p[..., 1] + 0.05, np.abs(p[..., 0]) - 0.10)),
        Part("fur", leg(b, 0.088, 0.056, 0.044), 0.025),
        Part("fur", feet(b, 0.095, 3, 1.35, 0.65), 0.014),
        Part("fur", both(arm(b, 0.052, 0.040)), 0.02),
        Part("fur", mitten(b, 0.038), 0.006, detail=1.2),
        Part("belly", [egg("tail1", at(b, "tail1") + v(0, 0.09, 0.03), (0.072, 0.072, 0.070))], 0.01, detail=0.6),
        Part(
            "fur",
            [
                egg("head", h + v(0, -0.01, 0.11), (0.132, 0.128, 0.122)),
                egg("head", h + v(0, -0.118, 0.068), (0.062, 0.052, 0.040)),
            ],
            0.025,
            detail=1.2,
        ),
        Part("nose", [egg("head", h + v(0, -0.168, 0.078), (0.020, 0.014, 0.015))], 0.002, detail=0.4, rough=0.35),
        Part("mouth", [egg("jaw", h + v(0, -0.125, 0.034), (0.038, 0.032, 0.016))], 0.003, detail=0.5),
        Part(
            "fur", both([egg("ear.L", h + v(0.062, 0.01, 0.34), (0.038, 0.020, 0.165), (0, -8, 0))]), 0.008, detail=1.0
        ),
        Part(
            "inner",
            both([egg("ear.L", h + v(0.062, -0.008, 0.335), (0.024, 0.010, 0.130), (0, -8, 0))]),
            0.006,
            detail=0.7,
        ),
        *eyes(b, 0.034, "fur", (0.0, 0.0), None, 58),
        *waistcoat(b, body, "waistcoat", "shirt", 0.45, 0.88, collar=0.085, k=0.8, vee=0.08),
    ]
    if headgear:
        # Wick's peaked navy lamplighter cap with brass badge (tucked neatly between the ears).
        parts += [
            Part(
                "cap",
                [egg("head", h + v(0, 0.0, 0.215), (0.095, 0.118, 0.056))],
                0.005,
                keep=lambda p: h[2] + 0.205 - p[..., 2],
                detail=1.1,
            ),
            Part("cap", [egg("head", h + v(0, -0.105, 0.205), (0.088, 0.058, 0.012), (10, 0, 0))], 0.004, detail=0.9),
            Part(
                "brass",
                [disc("head", h + v(0, -0.108, 0.238), 0.018, 0.008, (90, 0, 0), 0.003)],
                0.001,
                detail=0.4,
                rough=0.3,
            ),
        ]
    palette = {
        **EYES,
        "fur": "E8DCD0",
        "inner": "D9A4A6",
        "belly": "FAF6F2",
        "nose": "D87A86",
        "waistcoat": "4A6B53",
        "shirt": "F0E6D2",
        "brass": "D2A24C",
        "cap": "263B59",
    }
    return b, parts, palette, Manner(stride=32, bounce=0.05, hop=True, arms=1.1, ear=1.5, pace=1.15)


def squirrel(headgear: bool = False):
    """Hazel, the explorer of the Treasure Maze: a red squirrel with a map satchel. Her brush stands up behind her, so
    which way she faces reads from above."""
    b = frame(
        hip=0.30,
        hip_w=0.085,
        chest=0.62,
        shoulder_w=0.135,
        neck=0.72,
        head=0.77,
        arm=0.29,
        tail=(0, 0.26, 0.30),
        ear=(0.098, 0.01, 0.22),
        eye=(0.064, -0.122, 0.128),
        jaw=(0, -0.095, 0.035),
        drop=0.73,
        carry_depth=0.22,
    )
    h = at(b, "head")
    body = [*torso(b, (0.125, 0.115, 0.125), (0.108, 0.095, 0.12)), limb("neck", at(b, "neck") - v(0, 0, 0.06), h + v(0, 0, 0.05), 0.066, 0.068)]
    skull = [
        egg("head", h + v(0, 0.0, 0.12), (0.145, 0.128, 0.128)),
        *(egg("head", h + v(x * 0.068, -0.075, 0.072), (0.068, 0.056, 0.050)) for x in (1, -1)),
        egg("head", h + v(0, -0.125, 0.085), (0.056, 0.052, 0.042)),
    ]
    t1, t2, t3 = at(b, "tail1"), at(b, "tail2"), at(b, "tail2", True)
    brush = [
        limb("tail1", t1, t2, 0.045, 0.110),
        limb("tail2", t2, t3, 0.112, 0.135),
        limb("tail2", t3, t3 + v(0, -0.02, 0.17), 0.138, 0.100),
        limb("tail2", t3 + v(0, -0.02, 0.17), t3 + v(0, -0.15, 0.20), 0.098, 0.030),
    ]
    ears = both([limb("ear.L", h + v(0.092, 0.01, 0.215), h + v(0.118, 0.012, 0.315), 0.040, 0.014)])
    parts = [
        Part("fur", body, 0.035, detail=1.2),
        Part("belly", body, 0.035, 0.005, keep=lambda p: np.maximum(p[..., 1] + 0.05, np.abs(p[..., 0]) - 0.085)),
        Part("fur", leg(b, 0.072, 0.048, 0.038), 0.022),
        Part("fur", feet(b, 0.082, 3, 1.3, 0.65), 0.012),
        Part("fur", both(arm(b, 0.046, 0.036)), 0.02),
        Part("fur", mitten(b, 0.034), 0.006, detail=1.2),
        Part("fur", brush, 0.04, detail=1.3),
        Part("tip", brush, 0.04, 0.005, keep=lambda p: t3[2] + 0.13 - p[..., 2] + 0.018 * np.sin(p[..., 0] * 120), detail=1.3),
        Part("fur", skull, 0.028, detail=1.3),
        Part("belly", skull, 0.028, 0.004, keep=lambda p: np.maximum(p[..., 2] - h[2] - 0.088, p[..., 1] + 0.055), detail=1.3),
        Part("nose", [egg("head", h + v(0, -0.180, 0.100), (0.020, 0.015, 0.015))], 0.002, detail=0.4, rough=0.35),
        Part("mouth", [egg("jaw", h + v(0, -0.135, 0.046), (0.030, 0.028, 0.014))], 0.003, detail=0.5),
        Part("white", [egg("head", h + v(x * 0.009, -0.170, 0.055), (0.008, 0.006, 0.017)) for x in (1, -1)], 0.001, detail=0.35, rough=0.3),
        Part("fur", ears, 0.004, detail=0.7),
        Part("tip", both([limb("ear.L", h + v(0.114, 0.012, 0.300), h + v(0.136, 0.014, 0.385), 0.020, 0.002)]), 0.003, detail=0.5),
        Part("inner", both([limb("ear.L", h + v(0.094, -0.022, 0.222), h + v(0.114, -0.010, 0.295), 0.022, 0.006)]), 0.003, detail=0.6),
        *eyes(b, 0.040, "fur", (0.0, 0.02), None, 64),
        *scarf(b, 0.092, 0.024, 0.0, 0.13),
        # The satchel for her maps, on a strap over one shoulder.
        Part("satchel", [egg("hips", v(-0.152, -0.02, 0.37), (0.045, 0.082, 0.070))], 0.006, detail=0.9, rough=0.55),
        Part("satchel", chain("chest", [v(-0.150, -0.03, 0.42), v(-0.060, -0.128, 0.52), v(0.085, -0.075, 0.66)], [0.014, 0.014, 0.014]), 0.006, detail=0.7, rough=0.55),
        Part("brass", [disc("hips", v(-0.197, -0.03, 0.375), 0.015, 0.008, (0, 90, 0), 0.003)], 0.001, detail=0.45, rough=0.3),
    ]
    palette = {**EYES, "fur": "B4532A", "belly": "F2E2C6", "tip": "7A2E18", "inner": "E3A08A", "nose": "5A2A24", "scarf": "3E7D5A", "satchel": "8A5A2C", "brass": "D2A24C"}
    return b, parts, palette, Manner(stride=32, bounce=0.045, hop=True, arms=1.2, tail=1.5, ear=1.4, pace=1.2)


def badger(headgear: bool = False):
    """Batch, the night-shift baker: broad low badger with white face stripes, soft hat, cream apron, spoon, and flour."""
    b = frame(
        hip=0.34,
        hip_w=0.125,
        chest=0.78,
        shoulder_w=0.225,
        neck=0.90,
        head=0.96,
        arm=0.38,
        tail=(0, 0.14, -0.04),
        ear=(0.12, 0.02, 0.21),
        eye=(0.068, -0.156, 0.142),
        jaw=(0, -0.11, 0.04),
        drop=0.74,
        carry_depth=0.28,
    )
    h = at(b, "head")
    body = [
        *torso(b, (0.215, 0.195, 0.19), (0.20, 0.175, 0.18), -0.02),
        limb("neck", at(b, "neck") - v(0, 0, 0.08), h + v(0, 0, 0.05), 0.12, 0.11),
    ]
    skull = [
        egg("head", h + v(0, -0.01, 0.125), (0.165, 0.155, 0.135)),
        limb("head", h + v(0, -0.09, 0.095), h + v(0, -0.22, 0.065), 0.072, 0.048),
    ]
    parts = [
        Part("coat", body, 0.05, detail=1.2),
        Part("stripe", leg(b, 0.105, 0.080, 0.065), 0.025),
        Part("stripe", feet(b, 0.105, 4, 0.55, 0.45), 0.015),
        Part("coat", both(arm(b, 0.082, 0.066)), 0.022),
        Part("stripe", mitten(b, 0.064), 0.010, detail=1.2),
        Part("stripe", [limb("tail1", at(b, "tail1"), at(b, "tail2", True), 0.062, 0.032)], 0.014),
        Part("face", skull, 0.03, detail=1.3),
        # Signature two bold continuous black badger stripes curving from snout over eyes into ears.
        Part(
            "stripe",
            both(
                [
                    limb("head", h + v(0.058, -0.150, 0.095), h + v(0.072, -0.118, 0.195), 0.030, 0.038),
                    limb("head", h + v(0.072, -0.118, 0.195), h + v(0.102, -0.008, 0.238), 0.038, 0.042),
                ]
            ),
            0.006,
            detail=1.0,
        ),
        Part("face", [limb("jaw", h + v(0, -0.10, 0.035), h + v(0, -0.195, 0.038), 0.046, 0.028)], 0.008, detail=0.8),
        Part("mouth", [limb("head", h + v(0, -0.105, 0.044), h + v(0, -0.20, 0.048), 0.038, 0.022)], 0.004, detail=0.5),
        Part("pupil", [egg("head", h + v(0, -0.252, 0.082), (0.034, 0.026, 0.024))], 0.002, detail=0.45, rough=0.25),
        Part("stripe", both([egg("ear.L", h + v(0.125, 0.02, 0.235), (0.044, 0.022, 0.044))]), 0.004, detail=0.6),
        Part("face", both([egg("ear.L", h + v(0.130, 0.008, 0.256), (0.028, 0.016, 0.024))]), 0.003, detail=0.5),
        *eyes(b, 0.036, "face", (0.0, 0.0), "stripe", 56),
        Part(
            "apron",
            body,
            0.05,
            0.022,
            keep=lambda p: np.max(
                [
                    p[..., 1] + 0.02,
                    np.abs(p[..., 0]) - 0.145 - 0.25 * np.clip(0.75 - p[..., 2], 0, 0.25),
                    0.34 - p[..., 2],
                    p[..., 2] - 0.86,
                ],
                axis=0,
            ),
            detail=1.4,
        ),
        Part("apron", ring("hips", v(0, -0.02, 0.62), 0.236, 0.212, 0.018, 24), 0.004, detail=1.1),
    ]
    if headgear:
        parts += [
            # Soft tilted baker's hat.
            Part("hat", [disc("head", h + v(0.01, 0.01, 0.255), 0.118, 0.036, (-6, 10, 0), 0.010)], 0.006, detail=1.0),
            Part("hat", [egg("head", h + v(0.03, 0.01, 0.325), (0.148, 0.138, 0.075), (-6, 14, 0))], 0.010, detail=1.1),
            # Wooden spoon tucked in apron pocket & striped tea towel over shoulder.
            Part(
                "spoon",
                [
                    limb("hips", v(0.085, -0.222, 0.50), v(0.098, -0.232, 0.66), 0.010, 0.009),
                    egg("hips", v(0.102, -0.234, 0.69), (0.024, 0.010, 0.034)),
                ],
                0.003,
                detail=0.6,
            ),
            Part(
                "towel",
                [limb("chest", v(-0.145, -0.02, 0.87), v(-0.165, -0.195, 0.65), 0.048, 0.040)],
                0.006,
                detail=0.9,
            ),
            # Flour dusting on nose and front paws (own material so recolouring the hat leaves flour white).
            Part(
                "flour",
                [
                    egg("head", h + v(0, -0.242, 0.098), (0.020, 0.012, 0.014)),
                    *both([egg("hand.L", at(b, "hand.L") + v(0.035, -0.036, -0.058), (0.044, 0.026, 0.046))]),
                ],
                0.002,
                detail=0.45,
            ),
        ]
    palette = {
        **EYES,
        "coat": "70757E",
        "stripe": "26262B",
        "face": "F7F3E9",
        "apron": "F1E3C6",
        "hat": "FBF6EC",
        "flour": "FBF6EC",
        "spoon": "A87342",
        "towel": "B84B43",
    }
    return b, parts, palette, Manner(stride=20, bounce=0.02, sway=6, girth=34, arms=0.95, head=0.85, pace=0.9)


def otter(headgear: bool = False):
    """Captain Edd, the river ferry captain: sleek brown otter in Breton jersey and yellow oilskin sou'wester."""
    b = frame(
        hip=0.36,
        hip_w=0.10,
        chest=0.82,
        shoulder_w=0.175,
        neck=0.94,
        head=1.01,
        arm=0.36,
        tail=(0, 0.44, -0.18),
        ear=(0.11, 0.02, 0.17),
        eye=(0.062, -0.122, 0.125),
        jaw=(0, -0.10, 0.035),
        drop=0.76,
        carry_depth=0.25,
    )
    h = at(b, "head")
    body = [
        *torso(b, (0.16, 0.145, 0.16), (0.15, 0.13, 0.15)),
        limb("neck", at(b, "neck") - v(0, 0, 0.07), h + v(0, 0, 0.04), 0.095, 0.088),
    ]
    t1, t2, t3 = at(b, "tail1"), at(b, "tail2"), at(b, "tail2", True)
    parts = [
        Part("fur", body, 0.04, detail=1.2),
        Part("fur", leg(b, 0.082, 0.060, 0.048), 0.024),
        Part("fur", feet(b, 0.095, 3, 1.2, 0.7), 0.014),
        Part("fur", both(arm(b, 0.066, 0.052)), 0.02),
        Part("fur", mitten(b, 0.048), 0.008, detail=1.2),
        Part("fur", chain(["tail1", "tail2"], [t1, t2, t3], [0.095, 0.070, 0.032]), 0.025, detail=1.2),
        Part("fur", [egg("head", h + v(0, -0.01, 0.105), (0.148, 0.132, 0.115))], 0.028, detail=1.2),
        Part(
            "belly",
            [
                egg("head", h + v(0, -0.118, 0.068), (0.092, 0.068, 0.052)),
                egg("jaw", h + v(0, -0.108, 0.032), (0.066, 0.050, 0.026)),
            ],
            0.012,
            detail=1.0,
        ),
        Part("mouth", [egg("head", h + v(0, -0.115, 0.044), (0.060, 0.048, 0.016))], 0.003, detail=0.5),
        Part("pupil", [egg("head", h + v(0, -0.180, 0.082), (0.028, 0.018, 0.020))], 0.002, detail=0.45, rough=0.25),
        Part("fur", both([egg("ear.L", h + v(0.118, 0.02, 0.185), (0.030, 0.018, 0.030))]), 0.004, detail=0.6),
        *eyes(b, 0.031, "fur", (0.0, 0.0), None, 60),
        Part("jersey", body, 0.04, 0.018, keep=lambda p: np.maximum(0.42 - p[..., 2], p[..., 2] - 0.88), detail=1.4),
        Part(
            "belly",
            body,
            0.04,
            0.022,
            keep=lambda p: np.maximum(
                np.abs(((p[..., 2] - 0.46) % 0.12) - 0.06) - 0.018, np.maximum(0.44 - p[..., 2], p[..., 2] - 0.86)
            ),
            detail=1.3,
        ),
    ]
    if headgear:
        # Captain Edd's yellow oilskin sou'wester hat.
        parts += [
            Part(
                "hat",
                [disc("head", h + v(0, 0.035, 0.210), 0.175, 0.012, (-12, 0, 0), 0.008)],
                0.006,
                detail=1.2,
                rough=0.35,
            ),
            Part(
                "hat",
                [egg("head", h + v(0, 0.010, 0.258), (0.128, 0.122, 0.068), (-10, 0, 0))],
                0.008,
                keep=lambda p: h[2] + 0.205 - p[..., 2],
                detail=1.1,
                rough=0.35,
            ),
        ]
    palette = {**EYES, "fur": "6F4A2E", "belly": "E9D8B8", "jersey": "2A4763", "hat": "E5B02E"}
    return b, parts, palette, Manner(stride=22, bounce=0.025, sway=7, arms=1.05, tail=1.4, pace=1.05)


ANIMALS = {
    f.__name__: f
    for f in (
        goat,
        frog,
        toad,
        owl,
        penguin,
        hedgehog,
        bear,
        cow,
        fox,
        dragon,
        duck,
        cat,
        elephant,
        rabbit,
        squirrel,
        badger,
        otter,
    )
}

# Recolourable part declarations for each animal (`main` body + outfit + optional headgear).
_PARTS: dict[str, tuple[str, str, str | None]] = {
    "goat": ("fur", "waistcoat", "hat"),
    "frog": ("skin", "waistcoat", None),
    "toad": ("skin", "shawl", "gem"),
    "owl": ("feather", "wing", "cap"),
    "penguin": ("coat", "scarf", "trim"),
    "hedgehog": ("fur", "jacket", None),
    "bear": ("fur", "jumper", "hat"),
    "cow": ("hide", "apron", "straw"),
    "fox": ("fur", "coat", None),
    "dragon": ("scale", "wing", None),
    "duck": ("feathers", "vest", "bonnet"),
    "cat": ("fur", "cardigan", "cape"),
    "elephant": ("skin", "tunic", None),
    "rabbit": ("fur", "waistcoat", "cap"),
    "squirrel": ("fur", "scarf", None),
    "badger": ("coat", "apron", "hat"),
    "otter": ("fur", "jersey", "hat"),
}


def parts_of(name: str, headgear: bool = False) -> list[dict]:
    """Returns `strata_python.colours.Part` dicts matching the GLB material names exactly."""
    _, _, palette, _ = ANIMALS[name](headgear=headgear)
    main_mat, outfit_mat, hat_mat = _PARTS[name]
    out = [
        {
            "id": main_mat,
            "default": f"#{palette[main_mat].lower()}",
            "main": True,
            "any_colour": True,
            "materials": [main_mat],
        },
        {
            "id": outfit_mat,
            "default": f"#{palette[outfit_mat].lower()}",
            "any_colour": True,
            "materials": [outfit_mat],
        },
    ]
    if headgear and hat_mat is not None:
        out.append(
            {
                "id": hat_mat,
                "default": f"#{palette[hat_mat].lower()}",
                "any_colour": True,
                "materials": [hat_mat],
            }
        )
    return out


def build_animal(name: str, out, headgear: bool = False) -> int:
    bones, parts, palette, manner = ANIMALS[name](headgear=headgear)
    return build(bones, parts, palette, moves(manner), out)
