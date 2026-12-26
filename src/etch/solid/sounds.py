"""3D model facade over `etch.sounds`: keeps the `etch models sound` commands, `ModelDetail.sounds`, and Quake 2
export `takes()` working unchanged while all sounds live in the shared `sounds` library."""

import io
import wave
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel
from strata_python.model3d import animation, gltf, sound

from etch import animation_media
from etch import sounds as library
from etch.models import Model


class SoundOut(ApiModel):
    """One sound of a model's thing. Its file is at `/api/sounds/{id}.wav`."""

    id: int
    action: str
    at: float
    clip: str  # this model's movement it goes with, by its name in the file; empty when the model has none for it
    source: str
    licence: str


def add(db: Session, model_id: int, action: str, data: bytes, source: str, licence: str, at: float = 0) -> int:
    """Keep `data` as an approved concept-wide sound for model `model_id`'s thing and return its id."""
    m = _model(db, model_id)
    row = library.add(db, m.concept_id, action, data, source, licence, at=at, status="approved")
    return row.id


def remove(db: Session, sound_id: int) -> None:
    """Forget a sound. The file stays: another sound may be the same bytes."""
    library.remove(db, sound_id)


def path(db: Session, sound_id: int) -> str:
    """The sound's file. KeyError (a 404) when there is no such sound or its file was not restored."""
    return library.path(db, sound_id)


def of_model(db: Session, model_id: int, clips: list[str]) -> list[SoundOut]:
    """The approved sounds of the model (specific overrides plus concept-wide), each matched to a clip."""
    out: list[SoundOut] = []
    for s in library.for_asset(db, model_id):
        if s.action == animation_media.ACTION:  # what animations play when a thing hits something, not a movement
            continue
        chosen = s.clip
        if not chosen:
            chosen = _clip(s.action, clips)
        out.append(SoundOut(id=s.id, action=s.action, at=s.at, clip=chosen, source=s.source, licence=s.licence))
    return out


def _clip(action: str, clips: list[str]) -> str:
    """The movement a sound goes with, or "" for none. strata-python knows other words for the movements a game asks for;
    any other sound (a beep, a splash) goes only with a movement of its own name."""
    if action in animation.WORDS:
        found = animation.clip_for(action, clips, {})
        return "" if found is None else clips[found]
    return next((clip for clip in clips if clip.split("|")[-1].lower() == action), "")


def takes(db: Session, model_id: int) -> dict[str, list[bytes]]:
    """Each action's approved sounds as WAVs for an export (model-specific overrides replace concept-wide per action).

    A game starts one sound when the movement starts, so the moments of a movement are mixed into each take, each after
    its time, the way `ModelViewer` plays them: sounds with the same time are alternatives, taken in turn."""
    rows = [s for s in library.for_asset(db, model_id) if s.action != animation_media.ACTION]
    has_specific = {s.action for s in rows if s.asset_id == model_id}
    moments: dict[str, dict[float, list[bytes]]] = {}
    for s in sorted(rows, key=lambda x: (x.action, x.id)):
        if s.action in has_specific and s.asset_id is None:
            continue
        moments.setdefault(s.action, {}).setdefault(s.at, []).append(Path(path(db, s.id)).read_bytes())
    return {
        action: [
            _mix([(at, takes[i % len(takes)]) for at, takes in sorted(by_time.items())])
            for i in range(max(map(len, by_time.values())))
        ]
        for action, by_time in moments.items()
    }


def _mix(parts: list[tuple[float, bytes]]) -> bytes:
    """One WAV of each sound starting at its time. A lone sound at the start is its own bytes."""
    if len(parts) == 1 and parts[0][0] == 0:
        return parts[0][1]
    placed = [(round(at * sound.RATE), sound.resample(*sound.read(data))) for at, data in parts]
    mixed = np.zeros(max(start + len(samples) for start, samples in placed))
    for start, samples in placed:
        mixed[start : start + len(samples)] += samples
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sound.RATE)
        w.writeframes(np.clip(np.round(mixed * 32767), -32768, 32767).astype("<i2").tobytes())
    return out.getvalue()


def clip_names(glb: str) -> list[str]:
    """The movements in a model's file, in its order; none when the file cannot be read."""
    try:
        doc: dict[str, Any] = gltf.split_glb(Path(glb).read_bytes())[0]
        return [str(a.get("name", "")) for a in doc.get("animations", [])]
    except (OSError, gltf.ModelError):
        return []


def _model(db: Session, model_id: int) -> Model:
    found = db.get(Model, model_id)
    if found is None:
        raise KeyError(f"There is no model {model_id}.")
    return found
