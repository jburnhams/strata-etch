"""Pure-Python 30-bone standing animal skeleton shared by `makers/animals.py` and unit tests (zero `bpy`/`numpy`).

Axes are Blender's: Z up, front faces -Y, left is +X. `export_yup=True` maps Blender `-Y` to glTF `+Z`.
Includes 3 carry attachment sockets: `carry.L` (left palm), `carry.R` (right palm), and `carry.two` (two-handed in front
of the torso, clearing the belly by `carry_depth`).
"""

from __future__ import annotations

Vec3 = tuple[float, float, float]
BoneSpec = tuple[str | None, Vec3, Vec3]

CARRY_BONES: tuple[str, ...] = ("carry.L", "carry.R", "carry.two")


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _flip(a: Vec3, x_sign: float) -> Vec3:
    return (a[0] * x_sign, a[1], a[2])


def frame(
    hip: float = 0.60,
    hip_w: float = 0.10,
    chest: float = 1.0,
    shoulder_w: float = 0.20,
    neck: float = 1.12,
    head: float = 1.24,
    arm: float = 0.40,
    knee_out: float = 0.0,
    tail: Vec3 = (0.0, 0.16, 0.0),
    ear: Vec3 = (0.16, 0.02, 0.18),
    eye: Vec3 = (0.075, -0.13, 0.15),
    jaw: Vec3 = (0.0, -0.06, 0.02),
    drop: float = 0.72,
    skull: float = 1.0,
    carry_depth: float = 0.22,
) -> dict[str, BoneSpec]:
    """The 30-bone skeleton every standing animal shares (27 base bones + `carry.L`, `carry.R`, `carry.two`)."""
    ear_s = _mul(ear, skull)
    eye_s = _mul(eye, skull)
    jaw_s = _mul(jaw, skull)
    hang = arm * drop
    out = arm * (1.0 - drop * drop) ** 0.5
    tail_base = (0.0, 0.10, hip + 0.06)
    head_pos = (0.0, 0.0, head)
    carry_two_pos = (0.0, -carry_depth, (hip + chest) * 0.5 + 0.04)

    b: dict[str, BoneSpec] = {
        "root": (None, (0.0, 0.0, 0.0), (0.0, 0.0, 0.1)),
        "hips": ("root", (0.0, 0.0, hip + 0.04), (0.0, 0.0, hip + (chest - hip) * 0.4)),
        "spine": ("hips", (0.0, 0.0, hip + (chest - hip) * 0.4), (0.0, 0.0, hip + (chest - hip) * 0.72)),
        "chest": ("spine", (0.0, 0.0, hip + (chest - hip) * 0.72), (0.0, 0.0, neck)),
        "neck": ("chest", (0.0, 0.0, neck), head_pos),
        "head": ("neck", head_pos, (0.0, 0.0, head + 0.2)),
        "jaw": ("head", _add(head_pos, jaw_s), _add((0.0, -0.14, head), jaw_s)),
        "tail1": ("hips", tail_base, _add(tail_base, _mul(tail, 0.5))),
        "tail2": ("tail1", _add(tail_base, _mul(tail, 0.5)), _add(tail_base, tail)),
        "carry.two": ("chest", carry_two_pos, _add(carry_two_pos, (0.0, -0.08, 0.0))),
    }
    for side, x in (("L", 1.0), ("R", -1.0)):
        sh = _flip((shoulder_w, 0.0, chest), x)
        el = _add(sh, _flip((out * 0.5, 0.01, -hang * 0.5), x))
        wr = _add(sh, _flip((out, 0.0, -hang), x))
        kn = _flip((hip_w + knee_out, -0.012, hip * 0.52), x)
        an = _flip((hip_w, 0.015, 0.075), x)
        ear_h = _add(head_pos, _flip(ear_s, x))
        eye_h = _add(head_pos, _flip(eye_s, x))
        brow_h = _add((0.0, -0.012, head + 0.036 * skull), _flip(eye_s, x))
        carry_h = _add(wr, _flip((0.05, -0.04, -0.05), x))
        b |= {
            f"upperarm.{side}": ("chest", sh, el),
            f"forearm.{side}": (f"upperarm.{side}", el, wr),
            f"hand.{side}": (f"forearm.{side}", wr, _add(wr, _flip((0.05, 0.0, -0.07), x))),
            f"carry.{side}": (f"hand.{side}", carry_h, _add(carry_h, (0.0, -0.08, 0.0))),
            f"thigh.{side}": ("hips", _flip((hip_w, 0.0, hip), x), kn),
            f"shin.{side}": (f"thigh.{side}", kn, an),
            f"foot.{side}": (f"shin.{side}", an, _add(an, (0.0, -0.12, -0.04))),
            f"ear.{side}": ("head", ear_h, _add(head_pos, _flip((ear_s[0] + 0.1, ear_s[1], ear_s[2]), x))),
            f"lid.{side}": ("head", eye_h, _add((0.0, -0.06, head), _flip(eye_s, x))),
            f"brow.{side}": ("head", brow_h, _add(brow_h, (0.05, 0.0, 0.0))),
        }
    return b
