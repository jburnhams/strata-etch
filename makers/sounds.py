"""Procedural CC0 sound synthesizer for town residents and shop Foley (pure NumPy + stdlib `wave`, deterministic seed).

Outputs 32 kHz mono 16-bit PCM WAV bytes for actions in `strata-taxonomy`'s `sound-actions` list.
Run directly to write files and optionally import into Etch:
    uv run --with numpy python makers/sounds.py --out /tmp/etch-sounds
"""

from __future__ import annotations

import argparse
import io
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

RATE = 32_000


@dataclass(frozen=True)
class Timbre:
    """Base vocal pitch (Hz), harmonic richness, and brightness for one animal species."""

    pitch: float
    breath: float = 0.04
    vowels: tuple[str, ...] = ("ah", "oh")
    vibrato: float = 5.5


ANIMAL_TIMBRES: dict[str, Timbre] = {
    "badger": Timbre(pitch=148, breath=0.05, vowels=("oh", "mm"), vibrato=4.2),
    "toad": Timbre(pitch=128, breath=0.06, vowels=("oh", "oo"), vibrato=7.5),
    "goat": Timbre(pitch=310, breath=0.05, vowels=("eh", "ah"), vibrato=14.0),
    "fox": Timbre(pitch=395, breath=0.05, vowels=("eh", "oo"), vibrato=6.0),
    "hedgehog": Timbre(pitch=520, breath=0.04, vowels=("eh", "ah"), vibrato=7.0),
    "penguin": Timbre(pitch=355, breath=0.04, vowels=("oh", "eh"), vibrato=8.5),
    "owl": Timbre(pitch=265, breath=0.07, vowels=("oo", "oh"), vibrato=4.0),
    "frog": Timbre(pitch=205, breath=0.05, vowels=("oh", "ah"), vibrato=10.0),
    "cow": Timbre(pitch=142, breath=0.05, vowels=("mm", "oh"), vibrato=3.5),
    "bear": Timbre(pitch=108, breath=0.07, vowels=("oh", "oo"), vibrato=3.0),
    "dragon": Timbre(pitch=120, breath=0.09, vowels=("ah", "oh"), vibrato=5.0),
    "duck": Timbre(pitch=420, breath=0.06, vowels=("ah", "eh"), vibrato=12.0),
    "cat": Timbre(pitch=440, breath=0.04, vowels=("eh", "oo"), vibrato=5.5),
    "rabbit": Timbre(pitch=540, breath=0.03, vowels=("eh", "oo"), vibrato=6.5),
    "otter": Timbre(pitch=365, breath=0.04, vowels=("oo", "ah"), vibrato=7.0),
}

_VOWELS: dict[str, tuple[float, float, float]] = {
    "ah": (800, 1250, 2700),
    "oh": (480, 850, 2500),
    "eh": (580, 1850, 2600),
    "oo": (330, 750, 2300),
    "mm": (260, 1100, 2200),
}

REGULAR_ACTIONS: tuple[str, ...] = ("giggle", "yawn", "gasp", "groan", "cheer")
EXTRA_ANIMAL_ACTIONS: dict[str, tuple[str, ...]] = {
    "badger": ("grunt", "giggle", "yawn", "snore", "chew", "sigh"),
    "toad": ("croak", "giggle", "yawn", "snore", "sigh", "gasp"),
    "otter": (*REGULAR_ACTIONS, "call"),
    "rabbit": (*REGULAR_ACTIONS, "squeak"),
}
SHOP_FOLEY: dict[str, tuple[str, ...]] = {
    "bakery": ("bell", "creak", "crackle", "tap"),
    "potion shop": ("stir", "pop"),
}


def _span(seconds: float) -> np.ndarray:
    return np.arange(max(1, int(seconds * RATE))) / RATE


def _tone(hz: float | np.ndarray, seconds: float, shape: str = "sine") -> np.ndarray:
    t = _span(seconds)
    turn = 2 * np.pi * np.cumsum(np.broadcast_to(hz, t.shape)) / RATE
    if shape == "sine":
        return np.sin(turn)
    if shape == "saw":
        return sum(np.sin(k * turn) / k for k in range(1, 12)) * 0.6
    return sum(np.sin(k * turn) / k for k in (1, 3, 5, 7))


def _noise(rng: np.random.Generator, seconds: float, low: float = 0.0, high: float = RATE / 2) -> np.ndarray:
    n = max(1, int(seconds * RATE))
    spec = np.fft.rfft(rng.standard_normal(n))
    hz = np.fft.rfftfreq(n, 1 / RATE)
    spec *= 1 / (1 + (hz / max(high, 1.0)) ** 6)
    if low > 0:
        spec *= 1 - 1 / (1 + (hz / max(low, 1e-6)) ** 6)
    out = np.fft.irfft(spec, n)
    peak = float(np.abs(out).max())
    return out / peak if peak > 1e-9 else out


def _fade(data: np.ndarray, rise: float = 0.008, curve: float = 4.5) -> np.ndarray:
    t = np.linspace(0.0, len(data) / RATE, len(data))
    up = np.clip(t / max(rise, 1e-5), 0.0, 1.0)
    down = np.exp(-curve * t / max(t[-1], 1e-5))
    return data * up * down


def _join(*parts: tuple[float, np.ndarray, float]) -> np.ndarray:
    total = max(int(at * RATE) + len(arr) for at, arr, _ in parts)
    out = np.zeros(total)
    for at, arr, gain in parts:
        start = int(at * RATE)
        out[start : start + len(arr)] += arr * gain
    return out


def _curve(seconds: float, *points: tuple[float, float]) -> np.ndarray:
    t = np.linspace(0.0, 1.0, max(1, int(seconds * RATE)))
    return np.interp(t, [p[0] for p in points], [p[1] for p in points])


def _voice(
    rng: np.random.Generator,
    hz: float | np.ndarray,
    seconds: float,
    vowels: tuple[str, ...],
    breath: float,
    vibrato: float,
) -> np.ndarray:
    t = _span(seconds)
    n = len(t)
    pitch = np.broadcast_to(hz, (n,)) * (1 + 0.018 * np.sin(2 * np.pi * vibrato * t))
    throat = _tone(pitch, seconds, "saw") + _noise(rng, seconds, 300, 4600) * breath
    spec = np.fft.rfft(throat)
    f = np.fft.rfftfreq(n, 1 / RATE)
    out = np.zeros(n)
    steps = np.linspace(0.0, len(vowels) - 1, n) if len(vowels) > 1 else np.zeros(n)
    for idx, vowel in enumerate(vowels):
        weight = np.clip(1.0 - np.abs(steps - idx), 0.0, 1.0)
        mouth = sum(
            g / (1 + ((f - c * 1.15) / (95 + c * 0.05)) ** 2)
            for c, g in zip(_VOWELS[vowel], (1.0, 0.55, 0.25), strict=True)
        )
        out += np.fft.irfft(spec * mouth, n) * weight
    peak = float(np.abs(out).max())
    return out / peak if peak > 1e-9 else out


def _to_wav(samples: np.ndarray) -> bytes:
    peak = float(np.abs(samples).max())
    norm = samples * (0.86 / peak) if peak > 1e-9 else samples
    pcm = np.clip(np.round(norm * 32767), -32768, 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(pcm.tobytes())
    return buf.getvalue()


def _seed_for(name: str, action: str) -> int:
    return sum((idx + 1) * ord(ch) for idx, ch in enumerate(f"{name}:{action}")) % (2**31)


def synth_animal(name: str, action: str) -> bytes:
    """Synthesize a deterministic WAV for `name` + `action`."""
    tb = ANIMAL_TIMBRES[name]
    rng = np.random.default_rng(_seed_for(name, action))
    p = tb.pitch
    if action == "giggle":
        syllables = [
            (
                0.00 + k * 0.13,
                _fade(
                    _voice(
                        rng,
                        _curve(0.11, (0, p * (1.1 + 0.08 * k)), (1, p * (1.35 + 0.08 * k))),
                        0.11,
                        ("eh", "ah"),
                        tb.breath,
                        tb.vibrato,
                    ),
                    0.006,
                    4.0,
                ),
                0.9 - 0.12 * k,
            )
            for k in range(3)
        ]
        return _to_wav(_join(*syllables))
    if action == "yawn":
        hz = _curve(0.85, (0, p * 0.95), (0.35, p * 1.48), (0.7, p * 1.15), (1, p * 0.62))
        return _to_wav(_fade(_voice(rng, hz, 0.85, ("oh", "ah", "oo"), tb.breath + 0.08, 2.5), 0.08, 2.8))
    if action == "gasp":
        breath = _fade(_noise(rng, 0.24, 600, 4200), 0.012, 3.8)
        pip = _fade(
            _voice(rng, _curve(0.18, (0, p * 1.1), (1, p * 1.85)), 0.18, ("ah", "oh"), tb.breath, 4.0), 0.008, 4.5
        )
        return _to_wav(_join((0.0, breath, 0.55), (0.04, pip, 0.85)))
    if action == "groan":
        hz = _curve(0.58, (0, p * 0.98), (0.5, p * 0.80), (1, p * 0.66))
        return _to_wav(_fade(_voice(rng, hz, 0.58, ("oh", "mm"), tb.breath + 0.04, 3.2), 0.03, 2.5))
    if action == "grunt":
        hz = _curve(0.24, (0, p * 1.05), (1, p * 0.72))
        return _to_wav(_fade(_voice(rng, hz, 0.24, ("oh", "mm"), tb.breath + 0.06, 4.5), 0.01, 4.2))
    if action == "cheer":
        a = _fade(
            _voice(rng, _curve(0.20, (0, p * 1.05), (1, p * 1.42)), 0.20, ("eh", "ah"), tb.breath, tb.vibrato),
            0.01,
            3.5,
        )
        b = _fade(
            _voice(
                rng,
                _curve(0.32, (0, p * 1.32), (0.6, p * 1.72), (1, p * 1.55)),
                0.32,
                ("ah", "eh"),
                tb.breath,
                tb.vibrato,
            ),
            0.01,
            3.0,
        )
        return _to_wav(_join((0.0, a, 0.78), (0.21, b, 1.0)))
    if action == "snore":
        inhale = _fade(_noise(rng, 0.42, 180, 1400) * (0.6 + 0.4 * _tone(26, 0.42)), 0.07, 2.5)
        whistle = _fade(
            _voice(rng, _curve(0.32, (0, p * 0.7), (1, p * 0.58)), 0.32, ("oo", "mm"), 0.14, 18.0), 0.05, 3.2
        )
        return _to_wav(_join((0.0, inhale, 0.75), (0.48, whistle, 0.65)))
    if action == "chew":
        crunches = [
            (
                k * 0.19,
                _fade(_noise(rng, 0.12, 300, 3200), 0.008, 6.5) * 0.6
                + _fade(_voice(rng, p * 0.9, 0.12, ("mm", "ah"), 0.08, 4.0), 0.01, 6.0) * 0.4,
                0.9,
            )
            for k in range(3)
        ]
        return _to_wav(_join(*crunches))
    if action == "sigh":
        exhale = _fade(_noise(rng, 0.55, 350, 2800), 0.06, 3.2)
        hum = _fade(_voice(rng, _curve(0.45, (0, p * 1.15), (1, p * 0.75)), 0.45, ("ah", "oo"), 0.12, 2.5), 0.05, 3.5)
        return _to_wav(_join((0.0, exhale, 0.55), (0.02, hum, 0.55)))
    if action == "croak":
        pulses = [
            (
                k * 0.16,
                _fade(
                    _voice(rng, _curve(0.14, (0, p * 0.9), (1, p * 0.72)), 0.14, ("oh", "ah"), 0.08, 22.0), 0.008, 5.0
                ),
                1.0 - 0.15 * k,
            )
            for k in range(2)
        ]
        return _to_wav(_join(*pulses))
    if action == "call":
        hz = _curve(0.32, (0, p * 1.05), (0.35, p * 1.55), (0.7, p * 1.25), (1, p * 1.48))
        return _to_wav(_fade(_voice(rng, hz, 0.32, tb.vowels, tb.breath, tb.vibrato), 0.015, 3.2))
    if action == "squeak":
        hz = _curve(0.16, (0, p * 1.25), (0.5, p * 1.75), (1, p * 1.15))
        return _to_wav(_fade(_voice(rng, hz, 0.16, ("eh", "oo"), 0.02, 8.0), 0.006, 4.5))
    raise ValueError(f"Unsupported animal sound action: {action!r}")


def synth_shop(name: str, action: str) -> bytes:
    """Synthesize deterministic shop Foley WAVs for `bakery` and `potion shop`."""
    rng = np.random.default_rng(_seed_for(name, action))
    if action == "bell":
        t = _span(0.95)
        ring = sum(
            g * np.sin(2 * np.pi * 1046.5 * k * t) * np.exp(-(2.5 + k * 1.4) * t)
            for k, g in ((1, 1.0), (2.76, 0.48), (5.4, 0.22), (8.9, 0.1))
        )
        return _to_wav(ring)
    if action == "creak":
        hz = _curve(0.48, (0, 210), (0.35, 340), (0.7, 260), (1, 180))
        creak = _tone(hz, 0.48, "saw") * (0.55 + 0.45 * _tone(19, 0.48))
        return _to_wav(_fade(creak, 0.02, 2.8))
    if action == "crackle":
        hits = [
            (float(at), _fade(_noise(rng, 0.04, 1400, 7500), 0.002, 9.0), float(rng.uniform(0.45, 1.0)))
            for at in np.linspace(0.02, 0.68, 9)
        ]
        bed = _fade(_noise(rng, 0.78, 120, 650), 0.05, 1.8)
        return _to_wav(_join((0.0, bed, 0.28), *hits))
    if action == "tap":
        t = _span(0.11)
        body = np.sin(2 * np.pi * 520 * t) * np.exp(-32 * t)
        click = _fade(_noise(rng, 0.05, 800, 4000), 0.002, 11.0)
        return _to_wav(_join((0.0, body, 1.0), (0.0, click, 0.4)))
    if action == "stir":
        swirls = [
            (
                k * 0.26,
                _join(
                    (0.0, _fade(_noise(rng, 0.22, 420, 2200), 0.05, 3.0), 0.55),
                    (0.02, _fade(_tone(_curve(0.14, (0, 240 + 40 * k), (1, 460 + 50 * k)), 0.14), 0.01, 6.0), 0.45),
                ),
                0.85,
            )
            for k in range(3)
        ]
        return _to_wav(_join(*swirls))
    if action == "pop":
        pop = _fade(_tone(_curve(0.14, (0, 220), (0.35, 680), (1, 310)), 0.14), 0.004, 6.5)
        return _to_wav(pop)
    raise ValueError(f"Unsupported shop sound action: {action!r}")


def all_specs() -> list[tuple[str, str, bytes]]:
    """Return `(concept_name, action, wav_bytes)` for all generated animal and shop sounds."""
    specs: list[tuple[str, str, bytes]] = []
    for animal in ANIMAL_TIMBRES:
        actions = EXTRA_ANIMAL_ACTIONS.get(animal, REGULAR_ACTIONS)
        for action in actions:
            specs.append((animal, action, synth_animal(animal, action)))
    for shop, actions in SHOP_FOLEY.items():
        for action in actions:
            specs.append((shop, action, synth_shop(shop, action)))
    return specs


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate procedural animal and shop Foley WAVs.")
    parser.add_argument("--out", type=Path, required=True, help="Output directory for WAV files.")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name, action, wav_bytes in all_specs():
        slug = name.replace(" ", "-")
        target = args.out / f"{slug}__{action}.wav"
        target.write_bytes(wav_bytes)
        print(f"MADE {target.name} ({len(wav_bytes)} bytes)")


if __name__ == "__main__":
    main()
