"""Unit tests for the pure-Python skeletal rig and animation library (`makers/rig.py`, `makers/moves.py`)."""

import importlib.util
import math
import sys
from pathlib import Path

import pytest

MAKERS_DIR = Path(__file__).resolve().parents[2] / "makers"


def _load(name: str):
    path = MAKERS_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"makers_{name}", path)
    assert spec
    assert spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"makers_{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


moves_mod = _load("moves")
rig_mod = _load("rig")

EXPECTED_MOVES = {
    "idle",
    "walk",
    "talk",
    "laugh",
    "startled",
    "drink",
    "pleased",
    "grumpy",
    "shiver",
    "float",
    "jump",
    "dance",
    "sleep",
    "sit",
    "eat",
    "sad",
    "bow",
    "shrug",
    "drop",
    "wear",
    "carry_walk",
    "carry_idle",
    "hold_walk",
    "impatient",
    "peer",
    "serve",
    "knead",
    "nudge",
    "doze",
    "count_rows",
    "stir",
    "wave",
    "yawn",
    "clap",
    "read",
    "cheer",
}


def test_frame_has_30_bones_with_carry_sockets() -> None:
    bones = rig_mod.frame(carry_depth=0.31)
    assert len(bones) == 30
    assert set(rig_mod.CARRY_BONES).issubset(bones)
    assert bones["carry.L"][0] == "hand.L"
    assert bones["carry.R"][0] == "hand.R"
    assert bones["carry.two"][0] == "chest"
    assert bones["carry.two"][1][1] == pytest.approx(-0.31)
    for name, (parent, head, tail) in bones.items():
        if parent is not None:
            assert parent in bones, name
        assert all(math.isfinite(val) for val in (*head, *tail)), name


@pytest.mark.parametrize(
    "manner_kwargs",
    [
        {},
        {"hop": True},
        {"wings": True},
        {"girth": 35},
    ],
)
def test_all_thirty_six_moves_produce_finite_motion(manner_kwargs: dict[str, object]):
    manner = moves_mod.Manner(**manner_kwargs)
    valid_bones = set(rig_mod.frame())
    clips = moves_mod.moves(manner)
    assert set(clips) == EXPECTED_MOVES

    for name, spec in clips.items():
        seconds, pose_fn, loop = spec[0], spec[1], spec[2]
        assert seconds > 0, name
        if loop:
            p0 = pose_fn(0.0)
            p1 = pose_fn(1.0)
            assert set(p0) == set(p1), (name, set(p0) ^ set(p1))
            for bone in p0:
                assert all(
                    math.isclose(float(a), float(b), abs_tol=1e-6) for a, b in zip(p0[bone], p1[bone], strict=True)
                ), (
                    name,
                    bone,
                    p0[bone],
                    p1[bone],
                )
        min_angle: dict[str, list[float]] = {}
        max_angle: dict[str, list[float]] = {}
        for i in range(25):
            t = i / 24
            pose = pose_fn(t)
            for bone, values in pose.items():
                assert bone in valid_bones, (name, bone)
                assert all(math.isfinite(float(v)) for v in values), (name, bone, values)
                angles = [float(v) for v in values[:3]]
                if bone not in min_angle:
                    min_angle[bone] = list(angles)
                    max_angle[bone] = list(angles)
                else:
                    for j, val in enumerate(angles):
                        min_angle[bone][j] = min(min_angle[bone][j], val)
                        max_angle[bone][j] = max(max_angle[bone][j], val)
        max_span = max(abs(max_angle[b][j] - min_angle[b][j]) for b in min_angle for j in range(3))
        floor = (
            9.0
            if name in {"knead", "nudge", "doze", "count_rows", "stir", "wave", "yawn", "clap", "read", "cheer"}
            else 5.0
        )
        assert max_span >= floor, (name, max_span)
