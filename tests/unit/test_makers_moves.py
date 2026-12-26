"""Unit tests for the pure-Python skeletal animation library (`makers/moves.py`)."""

import importlib.util
import math
import sys
from pathlib import Path

import pytest

MOVES_PATH = Path(__file__).resolve().parents[2] / "makers" / "moves.py"
_SPEC = importlib.util.spec_from_file_location("makers_moves", MOVES_PATH)
assert _SPEC
assert _SPEC.loader
moves_mod = importlib.util.module_from_spec(_SPEC)
sys.modules["makers_moves"] = moves_mod
_SPEC.loader.exec_module(moves_mod)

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
}


@pytest.mark.parametrize(
    "manner_kwargs",
    [
        {},
        {"hop": True},
        {"wings": True},
        {"girth": 35},
    ],
)
def test_all_twenty_moves_produce_finite_motion(manner_kwargs: dict[str, object]):
    manner = moves_mod.Manner(**manner_kwargs)
    clips = moves_mod.moves(manner)
    assert set(clips) == EXPECTED_MOVES

    for name, spec in clips.items():
        seconds, pose_fn = spec[0], spec[1]
        assert seconds > 0, name
        min_angle: dict[str, list[float]] = {}
        max_angle: dict[str, list[float]] = {}
        for i in range(17):
            t = i / 16
            pose = pose_fn(t)
            for bone, values in pose.items():
                assert all(math.isfinite(float(v)) for v in values), (name, bone, values)
                if bone.endswith("*"):
                    continue
                angles = [float(v) for v in values[:3]]
                if bone not in min_angle:
                    min_angle[bone] = list(angles)
                    max_angle[bone] = list(angles)
                else:
                    for j, val in enumerate(angles):
                        min_angle[bone][j] = min(min_angle[bone][j], val)
                        max_angle[bone][j] = max(max_angle[bone][j], val)
        max_span = max(abs(max_angle[b][j] - min_angle[b][j]) for b in min_angle for j in range(3))
        max_abs = max(abs(v) for b in max_angle for v in (*min_angle[b], *max_angle[b]))
        assert max_span >= 5.0 or max_abs >= 5.0, (name, max_span, max_abs)
