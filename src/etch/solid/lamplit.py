"""The lamplit look: a model painted to sit in a hand-painted, lamplit scene (`strata_python.model3d.painted`).

A picture takes Blender seconds and a move about a minute, so nothing is drawn inside a request. A request names what it
wants (`Ask`); if the files are not there a job joins `render_jobs` and the answer says so. One worker in the server,
in a process of its own at low priority, draws them in turn. All frames of a move are one `painted.draw`, so they share
a camera and line up, and they are kept both singly and as one sheet. Files are named by everything that shapes them,
`painted.VERSION` included, in the stills folder, which is a cache."""

import hashlib
import io
import json
import math
import os
import time
from dataclasses import asdict, dataclass
from typing import Any, Literal, cast

from PIL import Image
from sqlalchemy.engine import Engine
from strata_python.contracts import ApiModel
from strata_python.files import write_bytes_atomic
from strata_python.model3d import detail as levels
from strata_python.model3d import gltf, painted, still
from strata_python.tasks.queue import Job, Queue, Worker

from etch import settings
from etch.models import RENDER_JOBS
from etch.solid import library

KIND = "lamplit"
SIZE, MAX_SIZE = 512, painted.SIZE
MAX_FRAMES = 24
MAX_WAITING = 200  # more than this and a new ask is turned away, so a loop of asks cannot fill the disk
RETRY_FAILED_AFTER_S = 3600.0


@dataclass(frozen=True)
class Ask:
    """Everything that shapes the pictures. `frames` 0 is one still, at `at` seconds into `action` (or at rest)."""

    sha256: str
    size: int
    yaw: float
    pitch: float
    action: str = ""
    at: float = 0.0
    frames: int = 0
    level: str = "full"

    @property
    def key(self) -> str:
        said = json.dumps({**asdict(self), "version": painted.VERSION}, sort_keys=True)
        return hashlib.sha256(said.encode()).hexdigest()[:32]


class Drawing(ApiModel):
    """A lamplit picture that is not drawn yet."""

    state: Literal["queued", "drawing"]
    job: int


class Sheet(ApiModel):
    """The frames of a move, once drawn: `sheet.png` holds them left to right, top to bottom, `columns` across."""

    action: str
    seconds: float  # the whole move; frame n is at n * seconds / frames
    frames: int
    columns: int
    rows: int
    size: int  # each frame's side in pixels


def ask(
    sha256: str,
    size: int | None = None,
    yaw: float | None = None,
    pitch: float | None = None,
    action: str = "",
    at: float = 0.0,
    frames: int = 0,
    level: levels.Level = "full",
) -> Ask:
    """A checked `Ask`. ValueError, saying why, for one that cannot be drawn."""
    size = SIZE if size is None else size
    yaw = still.YAW if yaw is None else yaw
    pitch = still.PITCH if pitch is None else pitch
    if not library.MIN_SIZE <= size <= MAX_SIZE:
        raise ValueError(f"A lamplit picture is {library.MIN_SIZE} to {MAX_SIZE} pixels; not {size}.")
    if not (math.isfinite(yaw) and -89 <= pitch <= 89):
        raise ValueError("The yaw must be a number, and the pitch from -89 to 89 degrees.")
    if not 0 <= frames <= MAX_FRAMES:
        raise ValueError(f"A move is drawn in 1 to {MAX_FRAMES} frames; not {frames}.")
    if frames and (not action or at):
        raise ValueError("Frames are of a move: name its action, and no time.")
    if action:
        clips = dict(_clips(sha256, level))
        if action not in clips:
            has = ", ".join(clips) or "none"
            raise ValueError(f"The model has no action {action!r}; it has: {has}.")
        if not 0 <= at <= clips[action]:
            raise ValueError(f"{action!r} lasts {clips[action]:.2f} seconds; not {at}.")
    elif at:
        raise ValueError("A time is within a move: name its action.")
    return Ask(sha256, size, round(yaw % 360, 1), round(pitch, 1), action, round(at, 3), frames, level)


def _clips(sha256: str, level: levels.Level) -> list[tuple[str, float]]:
    with open(library.glb_path(sha256, level), "rb") as f:
        return gltf.Glb(f.read()).clips


def _folder() -> str:
    return os.path.join(settings.stills(), "lamplit")


def frame_path(a: Ask, n: int = 0) -> str:
    return os.path.join(_folder(), f"{a.key}-{n}.png")


def sheet_path(a: Ask) -> str:
    return os.path.join(_folder(), f"{a.key}-sheet.png")


def _wanted(a: Ask) -> list[str]:
    return [*(frame_path(a, n) for n in range(a.frames or 1)), *([sheet_path(a)] if a.frames else [])]


def sheet(a: Ask) -> Sheet:
    columns = math.ceil(math.sqrt(a.frames))
    return Sheet(
        action=a.action,
        seconds=dict(_clips(a.sha256, cast("levels.Level", a.level)))[a.action],
        frames=a.frames,
        columns=columns,
        rows=math.ceil(a.frames / columns),
        size=a.size,
    )


def queue(engine: Engine) -> Queue:
    return Queue(engine, RENDER_JOBS, retries=2)


def ready_or_queued(engine: Engine, a: Ask) -> Drawing | None:
    """None when the files are there to serve; else the job that will draw them, added if none is waiting. ValueError
    when it failed lately, with why, or cannot be drawn here."""
    if all(os.path.isfile(p) for p in _wanted(a)):
        return None
    if not settings.blender_python():
        raise ValueError("Lamplit pictures need Blender: a Python that has bpy (ETCH_BLENDER_PYTHON).")
    jobs = queue(engine)
    last = next(iter(jobs.page(domain=a.key, limit=1).items), None)
    if last is not None and last.state in ("queued", "running"):
        return Drawing(state="queued" if last.state == "queued" else "drawing", job=int(last.id))
    failed_at = last.finished_at if last is not None and last.state == "failed" else None
    if last is not None and failed_at is not None and time.time() - failed_at.timestamp() < RETRY_FAILED_AFTER_S:
        raise ValueError(f"This could not be drawn: {last.error}")
    if jobs.counts().get("queued", 0) >= MAX_WAITING:
        raise ValueError("Too many pictures are waiting to be drawn; try again later.")
    job = jobs.enqueue(KIND, asdict(a), domain=a.key, dedupe=True, timeout_s=900 + 150 * a.frames)
    return Drawing(state="queued", job=job)


def shots(a: Ask) -> list[painted.Shot]:
    if not a.frames:
        return [painted.Shot(a.action or None, a.at)]
    seconds = dict(_clips(a.sha256, cast("levels.Level", a.level)))[a.action]
    return [painted.Shot(a.action, seconds * n / a.frames) for n in range(a.frames)]


def draw(a: Ask) -> None:
    """Draw and keep what `a` asks for. The sheet is written last."""
    pictures = painted.draw(
        library.glb_path(a.sha256, cast("levels.Level", a.level)),
        settings.blender_python(),
        a.size,
        still.camera(a.yaw, a.pitch),
        shots(a),
    )
    for n, png in enumerate(pictures):
        write_bytes_atomic(frame_path(a, n), png)
    if a.frames:
        described = sheet(a)
        whole = Image.new("RGBA", (described.columns * a.size, described.rows * a.size))
        for n, png in enumerate(pictures):
            with Image.open(io.BytesIO(png)) as frame:
                whole.paste(frame, ((n % described.columns) * a.size, (n // described.columns) * a.size))
        out = io.BytesIO()
        whole.save(out, "PNG")
        write_bytes_atomic(sheet_path(a), out.getvalue())


def run_job(job: Job) -> dict[str, Any]:
    """The worker's handler (a module-level function: it runs in the job's own process)."""
    a = Ask(**job.options)
    draw(a)
    return {"pictures": a.frames or 1}


def worker(engine: Engine) -> Worker:
    return Worker(queue(engine), {KIND: run_job}, concurrency=1, poll_s=2.0, lower_priority=True)
