"""The shared 36 skeletal moves every standing animal knows. Pure Python (`math` + `dataclasses` only, zero `bpy`).

Each move is a function of normalized time `t` in `[0, 1]` returning `{bone: (nod, lean, turn, ...)}`; an animal's
`Manner` scales stride, bounce, sway, wings, hopping, and girth clearance.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

TAU = 2 * math.pi


@dataclass
class Manner:
    stride: float = 26  # degrees the legs swing
    bounce: float = 0.03  # how far the body rises in a step, metres
    sway: float = 4  # side to side
    arms: float = 1.0  # how widely it gestures
    head: float = 1.0
    tail: float = 1.0
    pace: float = 1.0  # quicker is more
    hang: float = 20  # extra degrees the arms hang down at rest
    wings: bool = False  # arms that lift sideways, not forward
    hop: bool = False  # goes in hops, both feet at once
    ear: float = 1.0
    girth: float = 0  # degrees a bent arm swings further out and forward, to go round a big belly


def s(t: float, times: float = 1, late: float = 0.0) -> float:
    return math.sin(TAU * (t * times - late))


def bump(t: float, a: float, b: float, c: float, d: float) -> float:
    """0, smoothly up between `a` and `b`, 1, and smoothly down between `c` and `d`."""

    def ease(x: float) -> float:
        x = min(max(x, 0.0), 1.0)
        return x * x * (3 - 2 * x)

    return ease((t - a) / max(b - a, 1e-6)) * (1 - ease((t - c) / max(d - c, 1e-6)))


def pose(
    m: Manner,
    arms: tuple[tuple[float, float, float], tuple[float, float, float]] = ((0, 0, 0), (0, 0, 0)),
    elbows: tuple[float, float] = (0, 0),
    lids: float = 0.0,
    brows: float = 0.0,
    jaw: float = 0.0,
    **more: tuple[float, ...],
) -> dict[str, tuple[float, ...]]:
    """One pose from its left and right halves. `arms` are `(forward, out, twist)`, elbows bend forward."""
    out: dict[str, tuple[float, ...]] = {}
    for side, sign, (fore, wide, twist), elbow in zip("LR", (1, -1), arms, elbows, strict=True):
        if m.wings:
            fore, wide, elbow = fore * 0.45, wide + abs(fore) * 0.55, elbow * 0.25
        round_it = m.girth * min(elbow / 90, 1)
        fore, wide, twist = fore + round_it, wide + round_it * 0.6, twist - round_it * 0.4
        out[f"upperarm.{side}"] = (-fore, -sign * (wide - m.hang), 0)
        out[f"forearm.{side}"] = (-elbow, 0, -sign * elbow / 90 * (40 + twist))
        out[f"hand.{side}"] = (-elbow * 0.15, 0, 0)
        out[f"lid.{side}"] = (lids, 0, 0)
        out[f"brow.{side}"] = (0, sign * brows, 0, 0, 0, max(-brows, 0) * 0.0006 + max(brows, 0) * 0.0003)
    out["jaw"] = (jaw, 0, 0)
    out.update(more)
    return out


def ears(m: Manner, t: float, a: float, times: float = 2) -> dict[str, tuple[float, ...]]:
    return {
        f"ear.{side}": (0, sign * a * m.ear * s(t, times, late), 0) for side, sign, late in (("L", 1, 0), ("R", -1, 0.15))
    }


def tail(m: Manner, a: float, b: float = 0.0) -> dict[str, tuple[float, ...]]:
    return {"tail1": (0, 0, a * m.tail), "tail2": (0, 0, (a * 0.7 + b) * m.tail)}


def blink(t: float, *at: float) -> float:
    return 78 if any(a < t < a + 0.045 for a in at) else 0


def moves(m: Manner) -> dict[str, tuple[object, ...]]:
    """All 36 skeletal moves: 10 shared Potion Shop moves, 10 theatre/action moves, 6 carry/shop moves, and 10 expressive resident moves."""

    # --- 10 original Potion Shop moves ---
    def idle(t: float) -> dict[str, tuple[float, ...]]:
        b = s(t, 2)
        look = bump(t, 0.35, 0.42, 0.6, 0.68)
        return pose(
            m,
            ((2 * b, 1.5 * b, 0), (-2 * b, 1.5 * b, 0)),
            (8 + b, 8 - b),
            blink(t, 0.2, 0.62, 0.7),
            0,
            0,
            chest=(1.2 * b, 0, 0),
            spine=(0, 1.2 * s(t), 0),
            hips=(0, 0, 0, 0.006 * s(t), 0, 0),
            neck=(0, 0, 14 * look * m.head),
            head=(-1.5 * b, 5 * look * m.head, 14 * look * m.head),
            **tail(m, 12 * s(t, 3)),
            **ears(m, t, 4 + 10 * look, 3),
        )

    def walk(t: float) -> dict[str, tuple[float, ...]]:
        a = s(t)
        lift = [max(0.0, math.cos(TAU * t)), max(0.0, -math.cos(TAU * t))]
        if m.hop:
            up = max(0.0, s(t)) ** 0.8
            legs = {
                f"{b}.{side}": n
                for side in "LR"
                for b, n in (
                    ("thigh", (-34 * (1 - up) - 6, 0, 0)),
                    ("shin", (58 * (1 - up) + 6, 0, 0)),
                    ("foot", (-24 * (1 - up) + 30 * up, 0, 0)),
                )
            }
            return pose(
                m,
                ((30 * up - 12, 14 * up, 0), (30 * up - 12, 14 * up, 0)),
                (25, 25),
                blink(t, 0.9),
                0,
                0,
                root=(0, 0, 0, 0, 0, 0.17 * up),
                hips=(0, 0, 0, 0, 0, -0.055 * (1 - up)),
                spine=(8 * (1 - up), 0, 0),
                head=(-8 * (1 - up) + 5 * up, 0, 0),
                **legs,
                **tail(m, 5 * a),
                **ears(m, t, 9, 1),
            )
        k = m.stride
        legs = {
            "thigh.L": (-k * a, 0, 0),
            "thigh.R": (k * a, 0, 0),
            "shin.L": (6 + k * 1.5 * lift[0], 0, 0),
            "shin.R": (6 + k * 1.5 * lift[1], 0, 0),
            "foot.L": (k * a - 6 - k * 1.1 * lift[0] * 0.6, 0, 0),
            "foot.R": (-k * a - 6 - k * 1.1 * lift[1] * 0.6, 0, 0),
        }
        return pose(
            m,
            ((-k * 0.9 * a * m.arms, 2, 0), (k * 0.9 * a * m.arms, 2, 0)),
            (16 - 12 * a, 16 + 12 * a),
            blink(t, 0.4),
            0,
            0,
            hips=(3, m.sway * math.cos(TAU * t), 6 * a, 0, 0, m.bounce * (abs(math.cos(TAU * t)) - 0.6)),
            chest=(0, -m.sway * 0.8 * math.cos(TAU * t), -9 * a),
            head=(-2 + 2.5 * s(t, 2) * m.head, -m.sway * 0.4 * math.cos(TAU * t), 3 * a),
            **legs,
            **tail(m, 14 * s(t, 1, 0.1), 4),
            **ears(m, t, 7, 2),
        )

    def talk(t: float) -> dict[str, tuple[float, ...]]:
        beat = abs(s(t, 3.5)) * (0.55 + 0.45 * abs(s(t, 1, 0.1)))
        a, b = bump(t, 0.05, 0.18, 0.42, 0.55), bump(t, 0.5, 0.62, 0.85, 0.97)
        w = m.arms
        return pose(
            m,
            ((42 * a * w + 5 * s(t, 3), 16 * a * w, 0), (46 * b * w - 5 * s(t, 3), 18 * b * w, 0)),
            (12 + 58 * a, 12 + 62 * b),
            blink(t, 0.3, 0.75),
            7 * (a - b),
            20 * beat,
            chest=(3 * (a + b), 3 * (b - a), 5 * (b - a)),
            head=((4 * s(t, 3.0) - 2) * m.head, 6 * (a - b) * m.head, 7 * (b - a) * m.head),
            **tail(m, 12 * s(t, 2)),
            **ears(m, t, 6, 2),
        )

    def laugh(t: float) -> dict[str, tuple[float, ...]]:
        shake = s(t, 6)
        back = bump(t, 0.0, 0.2, 0.7, 1.0)
        return pose(
            m,
            ((22 * back, 4, 48 * back), (22 * back, 4, 48 * back)),
            (18 + 72 * back + 5 * shake, 18 + 72 * back - 5 * shake),
            62 * back,
            -12 * back,
            26 * back * (0.75 + 0.25 * shake),
            hips=(0, 0, 0, 0, 0, 0.012 * abs(shake) * back),
            spine=(-9 * back, 0, 0),
            chest=((-7 + 2.5 * shake) * back, 0, 0),
            neck=(-6 * back, 0, 0),
            head=((-14 + 4 * shake) * back * m.head, 5 * s(t, 1) * back, 0),
            **tail(m, 22 * s(t, 5) * back),
            **ears(m, t, 14 * back, 6),
        )

    def startled(t: float) -> dict[str, tuple[float, ...]]:
        jump_up = bump(t, 0.05, 0.16, 0.2, 0.36)
        stiff = bump(t, 0.03, 0.12, 0.72, 1.0)
        tremble = s(t, 14) * stiff
        return pose(
            m,
            ((30 * stiff, 58 * stiff * m.arms, 0), (30 * stiff, 58 * stiff * m.arms, 0)),
            (10 + 40 * stiff + 3 * tremble, 10 + 40 * stiff - 3 * tremble),
            -14 * stiff,
            -16 * stiff,
            24 * stiff,
            root=(0, 0, 0, 0, 0, 0.11 * jump_up),
            chest=(-8 * stiff, 0, 0),
            neck=(-5 * stiff, 0, 0),
            head=(-7 * stiff, 1.2 * tremble, 0),
            **{
                f"{b}.{side}": n
                for side, sign in (("L", 1), ("R", -1))
                for b, n in (
                    ("thigh", (-9 * stiff, -8 * sign * stiff, 0)),
                    ("shin", (16 * stiff, 0, 0)),
                    ("foot", (-7 * stiff, 8 * sign * stiff, 0)),
                )
            },
            tail1=(-40 * stiff, 0, 0),
            tail2=(-15 * stiff, 0, 0),
            **{f"ear.{side}": (0, -sign * 32 * stiff * m.ear, 0) for side, sign in (("L", 1), ("R", -1))},
        )

    def drink(t: float) -> dict[str, tuple[float, ...]]:
        up = bump(t, 0.05, 0.25, 0.72, 0.9)
        gulp = max(0.0, s(t, 7)) * bump(t, 0.28, 0.34, 0.66, 0.72)
        return pose(
            m,
            ((58 * up, 14 * up, 32 * up), (0, 3, 0)),
            (10 + 112 * up, 14),
            55 * up,
            0,
            20 * up,
            chest=(-5 * up, 0, 0),
            neck=(-9 * up - 4 * gulp, 0, 0),
            head=((-20 * up + 5 * gulp) * m.head, 0, 0),
            **tail(m, 10 * s(t, 3)),
            **ears(m, t, 5, 3),
        )

    def pleased(t: float) -> dict[str, tuple[float, ...]]:
        up = bump(t, 0.0, 0.15, 0.85, 1.0)
        hop = abs(s(t, 2)) * up
        return pose(
            m,
            ((130 * up * m.arms, 24 * up, 0), (130 * up * m.arms, 24 * up, 0)),
            (10 + 22 * up, 10 + 22 * up),
            30 * up,
            -12 * up,
            22 * up,
            root=(0, 0, 0, 0, 0, 0.09 * hop),
            hips=(0, 6 * s(t, 1) * up, 0),
            chest=(-6 * up, -6 * s(t, 1) * up, 0),
            head=(-8 * up, 7 * s(t, 1) * up * m.head, 0),
            **{
                f"{b}.{side}": n
                for side in "LR"
                for b, n in (
                    ("thigh", (-14 * (up - hop), 0, 0)),
                    ("shin", (28 * (up - hop), 0, 0)),
                    ("foot", (-14 * (up - hop) + 22 * hop, 0, 0)),
                )
            },
            **tail(m, 26 * s(t, 4)),
            **ears(m, t, 14, 4),
        )

    def grumpy(t: float) -> dict[str, tuple[float, ...]]:
        tap = max(0.0, s(t, 4))
        return pose(
            m,
            ((26, 6, 62), (32, 6, 62)),
            (88, 88),
            26 + blink(t, 0.5),
            17,
            0,
            chest=(3 + 1.2 * s(t, 1), 0, 0),
            spine=(0, 3, 0),
            head=(7, -5 * m.head, (-9 + 4 * bump(t, 0.4, 0.45, 0.6, 0.65)) * m.head),
            **{"foot.R": (-15 * tap, 0, 0)},
            **tail(m, 20 * s(t, 1)),
            **{f"ear.{side}": (0, sign * 16 * m.ear, 0) for side, sign in (("L", 1), ("R", -1))},
        )

    def shiver(t: float) -> dict[str, tuple[float, ...]]:
        q = s(t, 8)
        return pose(
            m,
            ((34, 0, 60), (34, 0, 60)),
            (104 + 2 * q, 96 - 2 * q),
            24,
            -14,
            7 + 6 * abs(q),
            hips=(0, 0, 0, 0.004 * q, 0, -0.02),
            spine=(7, 0, 0),
            chest=(9, 1.4 * q, 1.5 * q),
            neck=(4, 0, 0),
            head=(6, 2 * q, 0),
            **{
                f"{b}.{side}": n
                for side, sign in (("L", 1), ("R", -1))
                for b, n in (
                    ("thigh", (-13, 5 * sign, 0)),
                    ("shin", (26 + 2 * q * sign, 0, 0)),
                    ("foot", (-13, -5 * sign, 0)),
                )
            },
            **tail(m, 5 * q),
            **ears(m, t, 5, 8),
        )

    def float_(t: float) -> dict[str, tuple[float, ...]]:
        a, b = s(t), s(t, 1, 0.25)
        return pose(
            m,
            ((40 + 10 * a, 55 + 8 * b, 0), (28 - 10 * a, 62 - 8 * b, 0)),
            (22 + 8 * b, 26 - 8 * b),
            blink(t, 0.3, 0.8),
            -10,
            6 + 4 * b,
            root=(8 * a, 7 * b, 0, 0, 0, 0.12 + 0.035 * a),
            chest=(-4, 0, 0),
            head=(-4 + 4 * b, -5 * a, 0),
            **{
                "thigh.L": (-22 + 13 * a, -7, 0),
                "thigh.R": (-6 - 13 * a, 7, 0),
                "shin.L": (30 - 12 * a, 0, 0),
                "shin.R": (34 + 12 * a, 0, 0),
                "foot.L": (24, 0, 0),
                "foot.R": (24, 0, 0),
            },
            **tail(m, 16 * a),
            **ears(m, t, 12, 1),
        )

    # --- 10 new theatre/action moves ---
    def jump(t: float) -> dict[str, tuple[float, ...]]:
        crouch = bump(t, 0.0, 0.15, 0.18, 0.28)
        air = bump(t, 0.2, 0.45, 0.58, 0.82)
        land = bump(t, 0.78, 0.88, 0.9, 1.0)
        dip = crouch + land * 0.7
        return pose(
            m,
            ((120 * air * m.arms - 25 * dip, 26 * air, 0), (120 * air * m.arms - 25 * dip, 26 * air, 0)),
            (18 + 20 * dip, 18 + 20 * dip),
            blink(t, 0.88),
            -10 * air,
            18 * air,
            root=(0, 0, 0, 0, 0, 0.22 * air - 0.04 * dip),
            spine=(12 * dip - 8 * air, 0, 0),
            chest=(-6 * air + 6 * dip, 0, 0),
            head=(-10 * air + 8 * dip, 0, 0),
            **{
                f"{b}.{side}": n
                for side in "LR"
                for b, n in (
                    ("thigh", (-32 * dip + 14 * air, 0, 0)),
                    ("shin", (56 * dip + 28 * air, 0, 0)),
                    ("foot", (-24 * dip + 22 * air, 0, 0)),
                )
            },
            **tail(m, 18 * s(t, 2)),
            **ears(m, t, 18 * air, 1),
        )

    def dance(t: float) -> dict[str, tuple[float, ...]]:
        w = s(t, 2)
        c = math.cos(TAU * t * 2)
        bounce = abs(s(t, 2))
        return pose(
            m,
            ((65 + 48 * w * m.arms, 28 + 16 * c, 12 * w), (65 - 48 * w * m.arms, 28 - 16 * c, -12 * w)),
            (48 - 22 * w, 48 + 22 * w),
            blink(t, 0.5),
            -8 * bounce,
            14 * bounce,
            hips=(4, 12 * w, 18 * c, 0.03 * w, 0, 0.04 * bounce),
            spine=(-4, -8 * w, -10 * c),
            chest=(-6, -8 * w, -16 * c),
            head=(6 * c, 12 * w * m.head, 12 * c),
            **{
                "thigh.L": (-16 * max(0.0, w), -6 * w, 0),
                "thigh.R": (-16 * max(0.0, -w), 6 * w, 0),
                "shin.L": (24 * max(0.0, w) + 6, 0, 0),
                "shin.R": (24 * max(0.0, -w) + 6, 0, 0),
            },
            **tail(m, 28 * s(t, 2)),
            **ears(m, t, 16, 2),
        )

    def sleep(t: float) -> dict[str, tuple[float, ...]]:
        breathe = s(t, 1)
        return pose(
            m,
            ((12, 8, 12), (12, 8, 12)),
            (32, 32),
            76,
            4,
            6 + 4 * max(0.0, breathe),
            hips=(0, 0, 0, 0, 0, -0.02),
            spine=(10 + 3 * breathe, 2 * breathe, 0),
            chest=(12 + 4 * breathe, 0, 0),
            neck=(14 + 3 * breathe, 4 * breathe, 0),
            head=(22 + 5 * breathe, 10 * m.head, 0),
            **tail(m, 4 * breathe),
            **ears(m, t, -14, 1),
        )

    def sit(t: float) -> dict[str, tuple[float, ...]]:
        b = s(t, 1)
        return pose(
            m,
            ((24, 12, 20), (24, 12, 20)),
            (58, 58),
            blink(t, 0.35),
            0,
            0,
            hips=(0, 0, 0, 0, 0, -0.14),
            spine=(6 + 2 * b, 0, 0),
            chest=(2 * b, 0, 0),
            head=(-4 + 4 * b * m.head, 6 * b, 0),
            **{
                f"{b_name}.{side}": n
                for side in "LR"
                for b_name, n in (
                    ("thigh", (-78, 8 if side == "L" else -8, 0)),
                    ("shin", (76, 0, 0)),
                    ("foot", (4, 0, 0)),
                )
            },
            **tail(m, 14 * b),
            **ears(m, t, 8, 2),
        )

    def eat(t: float) -> dict[str, tuple[float, ...]]:
        lift = bump(t, 0.08, 0.28, 0.72, 0.92)
        chew = abs(s(t, 5)) * bump(t, 0.26, 0.34, 0.76, 0.86)
        return pose(
            m,
            ((28 * lift, 10 * lift, 16 * lift), (72 * lift, 12 * lift, 42 * lift)),
            (28, 20 + 96 * lift),
            18 * lift + blink(t, 0.6),
            -6 * lift,
            26 * chew,
            chest=(6 * lift, 0, -4 * lift),
            neck=(8 * lift + 4 * chew, 0, 0),
            head=((14 * lift - 6 * chew) * m.head, 0, 0),
            **tail(m, 18 * s(t, 3)),
            **ears(m, t, 8, 3),
        )

    def sad(t: float) -> dict[str, tuple[float, ...]]:
        sigh = s(t, 1)
        return pose(
            m,
            ((8, -4, 18), (8, -4, 18)),
            (28, 28),
            34 + blink(t, 0.5),
            -18,
            4,
            hips=(0, 0, 0, 0, 0, -0.02),
            spine=(12 + 3 * sigh, 0, 0),
            chest=(10 + 3 * sigh, 0, 0),
            neck=(14, 0, 0),
            head=(22 + 4 * sigh, 8 * sigh * m.head, 0),
            **tail(m, -10 + 4 * sigh),
            **{f"ear.{side}": (0, -sign * 26 * m.ear, 0) for side, sign in (("L", 1), ("R", -1))},
        )

    def bow(t: float) -> dict[str, tuple[float, ...]]:
        down = bump(t, 0.08, 0.35, 0.65, 0.92)
        return pose(
            m,
            ((12 * down, 42 * down * m.arms, 0), (-8 * down, 38 * down * m.arms, 24 * down)),
            (16 + 24 * down, 16 + 38 * down),
            38 * down,
            -8 * down,
            10 * down,
            hips=(10 * down, 0, 0, 0, 0, -0.03 * down),
            spine=(26 * down, 0, 0),
            chest=(24 * down, 0, 0),
            neck=(10 * down, 0, 0),
            head=(18 * down * m.head, 0, 0),
            **tail(m, 16 * s(t, 2) * down),
            **ears(m, t, 12 * down, 1),
        )

    def shrug(t: float) -> dict[str, tuple[float, ...]]:
        up = bump(t, 0.1, 0.28, 0.72, 0.92)
        return pose(
            m,
            ((18 * up, 48 * up * m.arms, -14 * up), (18 * up, 48 * up * m.arms, -14 * up)),
            (16 + 76 * up, 16 + 76 * up),
            blink(t, 0.5),
            -16 * up,
            10 * up,
            chest=(-6 * up, 4 * s(t, 2) * up, 0),
            head=(-4 * up, 16 * up * m.head, 10 * s(t, 2) * up),
            **tail(m, 8 * s(t, 2)),
            **ears(m, t, 14 * up, 2),
        )

    def drop(t: float) -> dict[str, tuple[float, ...]]:
        reach = bump(t, 0.05, 0.28, 0.55, 0.78)
        let_go = bump(t, 0.42, 0.58, 0.85, 1.0)
        return pose(
            m,
            ((54 * reach, 18 * reach, 0), (88 * reach - 20 * let_go, 26 * let_go, 0)),
            (22, 34 * reach + 12 * let_go),
            blink(t, 0.7),
            -12 * let_go,
            16 * let_go,
            spine=(10 * reach, 0, 0),
            chest=(8 * reach, 0, 0),
            head=(18 * reach - 6 * let_go, 0, 0),
            **tail(m, 12 * s(t, 2)),
            **ears(m, t, 10, 2),
        )

    def wear(t: float) -> dict[str, tuple[float, ...]]:
        lift = bump(t, 0.08, 0.35, 0.7, 0.94)
        admire = bump(t, 0.65, 0.8, 0.92, 1.0)
        return pose(
            m,
            ((24 * lift, 18 * lift, 0), (142 * lift * m.arms, 28 * lift, 22 * lift)),
            (18, 22 + 54 * lift),
            blink(t, 0.8),
            -10 * admire,
            12 * admire,
            chest=(-6 * lift, 0, -6 * lift),
            head=(-10 * admire, 10 * admire * m.head, 12 * admire),
            **tail(m, 20 * s(t, 3)),
            **ears(m, t, 12, 2),
        )

    # --- 6 carry & shop moves ---
    def carry_walk(t: float) -> dict[str, tuple[float, ...]]:
        a = s(t)
        lift = [max(0.0, math.cos(TAU * t)), max(0.0, -math.cos(TAU * t))]
        bob = 3 * s(t, 2)
        if m.hop:
            up = max(0.0, s(t)) ** 0.8
            legs = {
                f"{b}.{side}": n
                for side in "LR"
                for b, n in (
                    ("thigh", (-34 * (1 - up) - 6, 0, 0)),
                    ("shin", (58 * (1 - up) + 6, 0, 0)),
                    ("foot", (-24 * (1 - up) + 30 * up, 0, 0)),
                )
            }
            return pose(
                m,
                ((48 + 4 * up, 8, 22), (48 + 4 * up, 8, 22)),
                (72 + 4 * up, 72 + 4 * up),
                blink(t, 0.85),
                -4,
                0,
                root=(0, 0, 0, 0, 0, 0.16 * up),
                hips=(0, 0, 0, 0, 0, -0.05 * (1 - up)),
                spine=(6 * (1 - up), 0, 0),
                head=(-6 * (1 - up) + 4 * up, 0, 0),
                **legs,
                **tail(m, 10 * a),
                **ears(m, t, 10, 1),
            )
        k = m.stride
        legs = {
            "thigh.L": (-k * a, 0, 0),
            "thigh.R": (k * a, 0, 0),
            "shin.L": (6 + k * 1.45 * lift[0], 0, 0),
            "shin.R": (6 + k * 1.45 * lift[1], 0, 0),
            "foot.L": (k * a - 6 - k * 1.05 * lift[0] * 0.6, 0, 0),
            "foot.R": (-k * a - 6 - k * 1.05 * lift[1] * 0.6, 0, 0),
        }
        return pose(
            m,
            ((48 + bob, 8, 22), (48 + bob, 8, 22)),
            (72 - bob, 72 - bob),
            blink(t, 0.42),
            -4,
            0,
            hips=(2, m.sway * math.cos(TAU * t), 4 * a, 0, 0, m.bounce * (abs(math.cos(TAU * t)) - 0.6)),
            chest=(-2, -m.sway * 0.6 * math.cos(TAU * t), -5 * a),
            head=(-3 + 2.5 * bob * m.head, -m.sway * 0.3 * math.cos(TAU * t), 2 * a),
            **legs,
            **tail(m, 14 * s(t, 1, 0.1), 4),
            **ears(m, t, 8, 2),
        )

    def carry_idle(t: float) -> dict[str, tuple[float, ...]]:
        b = s(t, 2)
        look = bump(t, 0.32, 0.42, 0.62, 0.72)
        return pose(
            m,
            ((48 + 2.5 * b, 8, 22), (48 + 2.5 * b, 8, 22)),
            (72 - 1.5 * b, 72 - 1.5 * b),
            blink(t, 0.18, 0.68),
            -4,
            0,
            chest=(1.5 * b, 0, 0),
            spine=(0, 1.4 * s(t), 0),
            hips=(0, 0, 0, 0.005 * s(t), 0, 0),
            neck=(0, 0, 8 * look * m.head),
            head=(-2.5 * b, 4 * look * m.head, 10 * look * m.head),
            **tail(m, 14 * s(t, 3)),
            **ears(m, t, 5 + 9 * look, 3),
        )

    def hold_walk(t: float) -> dict[str, tuple[float, ...]]:
        a = s(t)
        lift = [max(0.0, math.cos(TAU * t)), max(0.0, -math.cos(TAU * t))]
        if m.hop:
            up = max(0.0, s(t)) ** 0.8
            legs = {
                f"{b}.{side}": n
                for side in "LR"
                for b, n in (
                    ("thigh", (-34 * (1 - up) - 6, 0, 0)),
                    ("shin", (58 * (1 - up) + 6, 0, 0)),
                    ("foot", (-24 * (1 - up) + 30 * up, 0, 0)),
                )
            }
            return pose(
                m,
                ((30 * up - 12, 14 * up, 0), (42 + 4 * up, 6, 8)),
                (25, 62 + 4 * up),
                blink(t, 0.88),
                0,
                0,
                root=(0, 0, 0, 0, 0, 0.16 * up),
                hips=(0, 0, 0, 0, 0, -0.05 * (1 - up)),
                spine=(8 * (1 - up), 0, 0),
                head=(-8 * (1 - up) + 5 * up, 0, 0),
                **legs,
                **tail(m, 8 * a),
                **ears(m, t, 9, 1),
            )
        k = m.stride
        legs = {
            "thigh.L": (-k * a, 0, 0),
            "thigh.R": (k * a, 0, 0),
            "shin.L": (6 + k * 1.5 * lift[0], 0, 0),
            "shin.R": (6 + k * 1.5 * lift[1], 0, 0),
            "foot.L": (k * a - 6 - k * 1.1 * lift[0] * 0.6, 0, 0),
            "foot.R": (-k * a - 6 - k * 1.1 * lift[1] * 0.6, 0, 0),
        }
        return pose(
            m,
            ((-k * 0.9 * a * m.arms, 2, 0), (42 + 4 * s(t, 2), 6, 8)),
            (16 - 12 * a, 62 + 3 * s(t, 2)),
            blink(t, 0.4),
            0,
            0,
            hips=(3, m.sway * math.cos(TAU * t), 6 * a, 0, 0, m.bounce * (abs(math.cos(TAU * t)) - 0.6)),
            chest=(0, -m.sway * 0.8 * math.cos(TAU * t), -8 * a),
            head=(-2 + 2.5 * s(t, 2) * m.head, -m.sway * 0.4 * math.cos(TAU * t), 3 * a),
            **legs,
            **tail(m, 14 * s(t, 1, 0.1), 4),
            **ears(m, t, 7, 2),
        )

    def impatient(t: float) -> dict[str, tuple[float, ...]]:
        tap = max(0.0, s(t, 5))
        look = bump(t, 0.25, 0.35, 0.55, 0.65)
        glance = bump(t, 0.7, 0.78, 0.9, 0.98)
        return pose(
            m,
            ((28, 12, 58), (34, 12, 58)),
            (92, 92),
            24 + blink(t, 0.45),
            19,
            0,
            chest=(3 + 1.5 * s(t, 2), 0, 0),
            spine=(1, 3.5 * s(t, 1), 0),
            head=(10 * glance - 2, -6 * m.head, (-12 + 24 * look) * m.head),
            **{"foot.R": (-20 * tap, 0, 0)},
            **tail(m, 22 * s(t, 2)),
            **ears(m, t, 14, 3),
        )

    def peer(t: float) -> dict[str, tuple[float, ...]]:
        scan = s(t, 1)
        lean = bump(t, 0.05, 0.2, 0.8, 0.95)
        return pose(
            m,
            ((14 * lean, 16 * lean, 0), (104 * lean, 22 * lean, 26 * lean)),
            (22, 108 * lean),
            16 + blink(t, 0.55),
            14,
            2,
            spine=(12 * lean, 0, 6 * scan),
            chest=(10 * lean, 0, 12 * scan),
            head=(-6 * lean, 6 * scan * m.head, 26 * scan * m.head),
            **tail(m, -8 + 6 * scan),
            **ears(m, t, 10, 2),
        )

    def serve(t: float) -> dict[str, tuple[float, ...]]:
        present = bump(t, 0.1, 0.35, 0.65, 0.9)
        nod = s(t, 2) * present
        return pose(
            m,
            ((56 * present + 10, 18 * present, -12 * present), (56 * present + 10, 18 * present, -12 * present)),
            (28 + 18 * (1 - present), 28 + 18 * (1 - present)),
            18 * present + blink(t, 0.75),
            -10 * present,
            14 * present,
            chest=(6 * present, 0, 0),
            head=((8 * nod + 4 * present) * m.head, 5 * s(t, 1) * m.head, 0),
            **tail(m, 18 * s(t, 3)),
            **ears(m, t, 10, 2),
        )

    # --- 10 expressive resident moves (Batch, Bramble, Wick, and town cast) ---
    def knead(t: float) -> dict[str, tuple[float, ...]]:
        press = 0.5 - 0.5 * math.cos(TAU * 2 * t)
        shift = s(t, 1)
        return pose(
            m,
            ((52 + 20 * press, 10 - 6 * shift, -16), (52 + 20 * press, 10 + 6 * shift, -16)),
            (46 - 24 * press, 46 - 24 * press),
            12 + blink(t, 0.5),
            -6,
            4,
            hips=(4 * press, 2.5 * shift, 0, 0, 0, -0.015 * press),
            spine=(12 + 8 * press, 0, 4 * shift),
            chest=(10 + 6 * press, 0, 6 * shift),
            head=(14 - 4 * press, 3 * shift * m.head, 4 * shift * m.head),
            **tail(m, 10 * shift),
            **ears(m, t, 6, 2),
        )

    def nudge(t: float) -> dict[str, tuple[float, ...]]:
        reach = bump(t, 0.12, 0.28, 0.48, 0.62)
        nod = bump(t, 0.68, 0.78, 0.88, 0.96)
        return pose(
            m,
            ((12, 10, 0), (54 * reach + 12, 10, -18 * reach)),
            (22, 34 * (1 - reach) + 14),
            blink(t, 0.82),
            6 * reach,
            0,
            spine=(6 * reach, 0, -4 * reach),
            chest=(6 * reach, 0, -6 * reach),
            head=((10 * nod + 4 * reach) * m.head, -4 * reach * m.head, -6 * reach * m.head),
            **tail(m, 10 * s(t, 2)),
            **ears(m, t, 8 * reach, 2),
        )

    def doze(t: float) -> dict[str, tuple[float, ...]]:
        # Asleep on their feet: slowly tips forward, then snaps upright and blinks.
        dip = (t / 0.72) ** 2 if t < 0.72 else max(0.0, 1.0 - (t - 0.72) / 0.10)
        snort = bump(t, 0.72, 0.78, 0.84, 0.92)
        return pose(
            m,
            ((12 + 10 * dip, 6, 0), (12 + 10 * dip, 6, 0)),
            (22, 22),
            68 * (1 - snort) + 10,
            -10 * (1 - snort) + 14 * snort,
            10 * dip,
            spine=(12 * dip - 4 * snort, 0, 0),
            chest=(10 * dip - 4 * snort, 0, 0),
            head=(24 * dip - 14 * snort, 4 * s(t, 1) * m.head, 0),
            **tail(m, 4 * s(t, 1)),
            **ears(m, t, 5 + 12 * snort, 2),
        )

    def count_rows(t: float) -> dict[str, tuple[float, ...]]:
        sweep = s(t, 2)
        step_row = bump(t, 0.45, 0.52, 0.93, 1.0)
        return pose(
            m,
            ((10, 10, 0), (54 + 8 * step_row, 8 - 18 * sweep, -20)),
            (20, 32 - 10 * step_row),
            blink(t, 0.48),
            -4,
            8 * abs(sweep),
            chest=(4, 0, -10 * sweep),
            head=(12 * m.head, 3 * sweep * m.head, -14 * sweep * m.head),
            **tail(m, 10 * sweep),
            **ears(m, t, 8, 2),
        )

    def stir(t: float) -> dict[str, tuple[float, ...]]:
        a = s(t, 2)
        b = math.cos(TAU * 2 * t)
        return pose(
            m,
            ((38, 12, -20), (58 + 12 * b, 14 + 14 * a, -22 + 10 * a)),
            (62, 52 + 16 * b),
            blink(t, 0.35),
            -4,
            6,
            spine=(8, 2.5 * a, 6 * a),
            chest=(8, 2.0 * a, 10 * a),
            head=(10 * m.head, 3 * a * m.head, 8 * a * m.head),
            **tail(m, 14 * a),
            **ears(m, t, 7, 2),
        )

    def wave(t: float) -> dict[str, tuple[float, ...]]:
        raise_ = bump(t, 0.05, 0.18, 0.82, 0.95)
        wag = s(t, 4) * raise_
        return pose(
            m,
            ((8, 8, 0), (128 * raise_, 28 * raise_ + 22 * wag, -14 * raise_)),
            (18, 26 + 22 * abs(wag)),
            blink(t, 0.55),
            -12 * raise_,
            16 * raise_,
            hips=(0, 3 * wag, 0),
            chest=(-4 * raise_, -4 * wag, 6 * raise_),
            head=(-4 * raise_, 8 * wag * m.head, 6 * raise_ * m.head),
            **tail(m, 20 * s(t, 3)),
            **ears(m, t, 12 * raise_, 3),
        )

    def yawn(t: float) -> dict[str, tuple[float, ...]]:
        open_ = bump(t, 0.18, 0.36, 0.66, 0.84)
        return pose(
            m,
            ((118 * open_ + 8, 24 * open_, -10 * open_), (118 * open_ + 8, 24 * open_, -10 * open_)),
            (16, 16),
            74 * open_ + 10,
            -10 * open_,
            38 * open_,
            spine=(-12 * open_, 0, 0),
            chest=(-10 * open_, 0, 0),
            head=(-18 * open_, 0, 0),
            **tail(m, -10 * open_),
            **ears(m, t, 14 * open_, 1),
        )

    def clap(t: float) -> dict[str, tuple[float, ...]]:
        beat = 0.5 - 0.5 * math.cos(TAU * 4 * t)
        return pose(
            m,
            ((58, 24 - 22 * beat, -24 * beat), (58, 24 - 22 * beat, -24 * beat)),
            (58 + 14 * beat, 58 + 14 * beat),
            blink(t, 0.5),
            -12,
            18,
            hips=(0, 0, 0, 0, 0, 0.015 * beat),
            chest=(-4 * beat, 0, 0),
            head=(-3 * beat, 5 * s(t, 2) * m.head, 0),
            **tail(m, 22 * s(t, 4)),
            **ears(m, t, 12, 4),
        )

    def read(t: float) -> dict[str, tuple[float, ...]]:
        scan = s(t, 2)
        flip = bump(t, 0.72, 0.80, 0.86, 0.94)
        return pose(
            m,
            ((48, 12, -20), (48 + 10 * flip, 12 + 12 * flip, -20)),
            (66, 66 - 14 * flip),
            10 + blink(t, 0.42),
            6,
            0,
            chest=(6, 0, 0),
            head=(18 * m.head, 2 * scan * m.head, 12 * scan * m.head),
            **tail(m, 6 * s(t, 1)),
            **ears(m, t, 6, 2),
        )

    def cheer(t: float) -> dict[str, tuple[float, ...]]:
        pump = 0.5 + 0.5 * s(t, 3)
        hop = abs(s(t, 3))
        return pose(
            m,
            ((138 + 18 * pump, 26, -8), (138 + 18 * pump, 26, -8)),
            (14, 14),
            blink(t, 0.65),
            -16,
            26,
            hips=(0, 0, 0, 0, 0, 0.05 * hop),
            spine=(-6 * pump, 0, 0),
            chest=(-8 * pump, 0, 0),
            head=(-10 * pump, 5 * s(t, 2) * m.head, 0),
            **{
                "thigh.L": (-14 * hop, 0, 0),
                "thigh.R": (-14 * hop, 0, 0),
                "shin.L": (22 * hop, 0, 0),
                "shin.R": (22 * hop, 0, 0),
            },
            **tail(m, 26 * s(t, 3)),
            **ears(m, t, 16, 3),
        )

    p = m.pace
    return {
        "idle": (4 / p, idle, True),
        "walk": (1 / p, walk, True),
        "talk": (2.5 / p, talk, True),
        "laugh": (2 / p, laugh, True),
        "startled": (1.5, startled, False),
        "drink": (2.5, drink, False),
        "pleased": (2 / p, pleased, False),
        "grumpy": (2.5 / p, grumpy, True),
        "shiver": (1, shiver, True, 24),
        "float": (3, float_, True),
        "jump": (1.2 / p, jump, False),
        "dance": (2.0 / p, dance, True),
        "sleep": (3.2 / p, sleep, True),
        "sit": (2.4 / p, sit, True),
        "eat": (2.0 / p, eat, False),
        "sad": (2.8 / p, sad, True),
        "bow": (1.6 / p, bow, False),
        "shrug": (1.6 / p, shrug, False),
        "drop": (1.6 / p, drop, False),
        "wear": (1.8 / p, wear, False),
        "carry_walk": (1.0 / p, carry_walk, True),
        "carry_idle": (3.0 / p, carry_idle, True),
        "hold_walk": (1.0 / p, hold_walk, True),
        "impatient": (2.2 / p, impatient, True),
        "peer": (2.8 / p, peer, True),
        "serve": (2.0 / p, serve, True),
        "knead": (1.8 / p, knead, True),
        "nudge": (1.8 / p, nudge, False),
        "doze": (3.4 / p, doze, True),
        "count_rows": (2.4 / p, count_rows, True),
        "stir": (2.0 / p, stir, True),
        "wave": (1.8 / p, wave, False),
        "yawn": (2.6 / p, yawn, False),
        "clap": (1.6 / p, clap, True),
        "read": (3.2 / p, read, True),
        "cheer": (1.8 / p, cheer, True),
    }
