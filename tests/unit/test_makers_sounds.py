"""Unit tests for the procedural animal and shop Foley sound synthesizer (`makers/sounds.py`)."""

import importlib.util
import io
import sys
import wave
from pathlib import Path

MAKERS_DIR = Path(__file__).resolve().parents[2] / "makers"


def _load_sounds():
    spec = importlib.util.spec_from_file_location("makers_sounds", MAKERS_DIR / "sounds.py")
    assert spec
    assert spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["makers_sounds"] = mod
    spec.loader.exec_module(mod)
    return mod


# Actions verified against `strata-taxonomy`'s `sound-actions` list.
EXPECTED_ACTIONS = {
    "bell",
    "call",
    "cheer",
    "chew",
    "crackle",
    "creak",
    "croak",
    "gasp",
    "giggle",
    "groan",
    "grunt",
    "pop",
    "sigh",
    "snore",
    "squeak",
    "stir",
    "tap",
    "yawn",
}


def test_all_generated_sounds_are_valid_non_silent_wavs_with_known_actions() -> None:
    sounds_mod = _load_sounds()
    specs = sounds_mod.all_specs()
    assert len(specs) >= 70
    for name, action, data in specs:
        assert action in EXPECTED_ACTIONS, (name, action)
        with wave.open(io.BytesIO(data), "rb") as wav:
            assert wav.getnchannels() == 1
            assert wav.getsampwidth() == 2
            assert wav.getframerate() == sounds_mod.RATE
            frames = wav.readframes(wav.getnframes())
            assert wav.getnframes() > 1000, (name, action)
            assert any(byte != 0 for byte in frames), (name, action)
