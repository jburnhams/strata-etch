"""What an animation sounds like, and the video of it.

A thing's impact sound is one generated take, kept by what the thing is (`sounds`, action "impact") and made through
strata-models' `sound-effect` role. Every hit plays that one take: a weaker hit is quieter, duller and a touch higher,
since changing takes between hits sounds like a different object."""

import hashlib
import io
import json
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from strata_python import media
from strata_python.clients import models
from strata_python.contracts import ApiModel
from strata_python.model3d import sound
from strata_python.svg.render import render_svg_to_png

from etch import animation, cache, settings
from etch import sounds as library
from etch.library import FONTS
from etch.models import Asset, Sound

APP = "etch"
ACTION = "impact"
ROLE = "sound-effect"
RATE = 44100
FPS = 60
TAKE_S = 0.6  # of each hit, after its attack


class ImpactSound(ApiModel):
    id: int
    source: str
    licence: str


def generate(db: Session, asset_id: int, prompt: str, seed: int = 1) -> ImpactSound:
    """Makes the sound this asset's thing gives when it hits something. The newest one is the one played.

    strata_python.clients.models.Unavailable when the service is down, RuntimeError when the job fails."""
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise KeyError(f"There is no asset {asset_id}.")
    if not prompt.strip():
        raise ValueError("Say what the sound is.")
    queued = models.submit(ROLE, {"prompt": prompt.strip(), "seconds": 1.0, "seed": seed}, app=APP, priority="high")
    job = models.wait_job(int(queued["id"]))
    if job["status"] != "done":
        raise animation.AnimationFailed(f"The sound was not made: {job.get('error') or job['status']}")
    data = Path(job["result"]["path"]).read_bytes()
    return keep(db, asset.concept_id, data, f"{job.get('model') or ROLE}, seed {seed}: {prompt.strip()}"[:300])


def keep(db: Session, concept_id: int, data: bytes, source: str, licence: str = "generated") -> ImpactSound:
    samples, rate = sound.read(data)  # refuse now what could not be mixed later
    sha = settings.sound_files().put(data, ".wav")
    found = db.scalars(
        select(Sound).where(Sound.concept_id == concept_id, Sound.action == ACTION, Sound.sha256 == sha)
    ).first()
    if found is not None and found.id != getattr(_latest(db, concept_id), "id", None):
        # Made again after another take: it is the one wanted now, and the newest row is the one played.
        db.delete(found)
        db.flush()
        found = None
    if found is None:
        # Not through `sounds.add`: "impact" is not one of the taxonomy's sound actions (it has thud, bounce and so on).
        row = Sound(
            concept_id=concept_id,
            action=ACTION,
            at=0,
            sha256=sha,
            duration_s=round(len(samples) / rate, 4),
            origin="generated",
            source=source,
            licence=licence,
            status="approved",
        )
        db.add(row)
        try:
            db.commit()
            found = row
        except IntegrityError:  # the same take was kept by someone else meanwhile
            db.rollback()
            found = db.scalars(
                select(Sound).where(Sound.concept_id == concept_id, Sound.action == ACTION, Sound.sha256 == sha)
            ).one()
    return ImpactSound(id=found.id, source=found.source, licence=found.licence)


def _latest(db: Session, concept_id: int) -> Sound | None:
    query = select(Sound).where(Sound.concept_id == concept_id, Sound.action == ACTION, Sound.status != "rejected")
    return db.scalars(query.order_by(Sound.id.desc())).first()


def _hit(samples: NDArray[np.float64]) -> NDArray[np.float64]:
    """The take from just before its attack, at full level, faded out."""
    peak = float(np.abs(samples).max()) or 1.0
    start = max(0, int(np.argmax(np.abs(samples) > 0.2 * peak)) - int(0.004 * RATE))
    hit = samples[start : start + int(TAKE_S * RATE)] / peak
    tail = min(len(hit), int(0.08 * RATE))
    hit[len(hit) - tail :] *= np.linspace(1, 0, tail)
    return hit


def soundtrack(motion: animation.Motion, take: bytes) -> bytes:
    """A mono WAV as long as the animation, with the take at each impact, as strong as the impact."""
    samples, rate = sound.read(take)
    base = _hit(sound.resample(samples, rate, RATE))
    length = int(motion.duration * RATE)
    mixed = np.zeros(length + len(base))
    hardest = max((h.speed for h in motion.impacts), default=1.0)
    spectrum = np.fft.rfft(base)
    frequencies = np.fft.rfftfreq(len(base), 1 / RATE)
    for hit in motion.impacts:
        strength = hit.speed / hardest
        dulled = np.fft.irfft(spectrum / np.sqrt(1 + (frequencies / (1500 + 9000 * strength**2)) ** 2), len(base))
        higher = 1 + 0.08 * (1 - strength)
        played = np.interp(np.arange(0, len(dulled) - 1, higher), np.arange(len(dulled)), dulled)
        start = int(hit.t * RATE)
        end = min(len(mixed), start + len(played))
        mixed[start:end] += played[: end - start] * 0.9 * strength**1.3
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(mixed[:length], -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()


# One video is drawn at a time, so that previews cannot take the whole server and two asks for one do not draw it twice.
_RENDERING = threading.Lock()


def video(db: Session, animation_id: int, fps: int = FPS) -> Path:
    """The animation as an MP4 at the stage's size (twice it takes four times as long to draw), with its thing's impact sound if it has one. Kept until
    the drawing, the motion or the sound changes, or it has gone unused for a month or its room is needed (`cache.py`)."""
    made = animation.get(db, animation_id)
    drawing = animation.drawing_of(db, made.picture_id)
    asset = db.get_one(Asset, made.picture_id)
    take = _latest(db, asset.concept_id)
    key = json.dumps([drawing, made.model_dump(mode="json", exclude={"status"}), take and take.sha256, fps])
    folder = Path(settings.cache_dir())
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"animation-{hashlib.sha256(key.encode()).hexdigest()[:24]}.mp4"
    with _RENDERING:
        if not out.is_file():
            _render(out, drawing, made, library.path(db, take.id) if take else None, fps)
        cache.used(str(out))
    return out


def _render(out: Path, drawing: str, made: animation.AnimationOut, take: str | None, fps: int) -> None:
    folder = out.parent
    with tempfile.TemporaryDirectory(dir=folder) as work:
        audio: list[str] = []
        if take is not None:
            track = Path(work) / "sound.wav"
            track.write_bytes(soundtrack(made.motion, Path(take).read_bytes()))
            audio = ["-i", str(track), "-c:a", "aac", "-b:a", "160k"]
        frames = Path(work) / "frames"
        frames.mkdir()
        stills = animation.stills(drawing, made.scene, made.physics, made.rig, made.motion, fps)
        for n, frame in enumerate(stills):
            (frames / f"{n:05d}.png").write_bytes(
                render_svg_to_png(frame, width=made.scene.width if made.rig.radius else 512, font_files=FONTS)
            )
        part = Path(work) / "video.mp4"
        try:
            ffmpeg = media.tool("ffmpeg")
        except (FileNotFoundError, RuntimeError) as e:
            raise animation.AnimationFailed(f"A video needs ffmpeg: {e}") from e
        done = subprocess.run(  # noqa: S603 - our own files and flags
            [ffmpeg, "-v", "error", "-framerate", str(fps), "-i", str(frames / "%05d.png"), *audio,
             "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
             "-movflags", "+faststart", str(part)],
            capture_output=True, text=True, timeout=300, check=False,
        )  # fmt: skip
        if done.returncode:
            raise animation.AnimationFailed(f"ffmpeg failed: {done.stderr.strip()[:500]}")
        part.replace(out)
