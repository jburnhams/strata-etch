"""Models and scenes drawn in the looks of `strata_python.model3d.looks` (lamplit, pencil, halftone...).

A look is drawn on the graphics card, never inside a request: a request names what it wants (`Ask`); if the files are
not there a job joins `render_jobs` and the answer says so. Two workers in the server, each with a process of its own at
low priority, so that a big render on request never holds up the small stills. All frames of a move are drawn in one job
with room left for every one of them, so they line up. Files are named by everything that shapes them, the look's
version and
strata-python's included (a release can change the pictures), in the cache folder, which is a cache."""

import functools
import gc
import gzip
import hashlib
import io
import json
import math
import os
import threading
import time
from dataclasses import asdict, dataclass
from importlib import metadata, resources
from typing import Any, Literal, cast

from PIL import Image
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel
from strata_python.files import write_bytes_atomic
from strata_python.model3d import detail as levels
from strata_python.model3d import gltf, still
from strata_python.model3d import looks as library_looks
from strata_python.model3d.looks import scene as scenes_3d
from strata_python.tasks.queue import Job, Queue, Worker

from etch import settings
from etch.models import RENDER_JOBS, Model
from etch.solid import library

STILL, RENDER = "still", "render"  # job kinds: one worker each
SIZE, MAX_SIZE = 512, 1024  # a still asked for by URL
RENDER_SIZES = (1024, 2048, 4096)  # a render a person asks for
MAX_FRAMES = 24
MAX_WAITING = 400  # more than this and a new ask is turned away, so a loop of asks cannot fill the disk
RETRY_FAILED_AFTER_S = 3600.0
IDLE_S = 20.0  # a renderer unused this long is dropped, and its graphics memory with it
CLASH = "drawn-"  # before a look's name where Etch already has a still of that name (`thumbs.Look`)
SCENE_MARKS = 0.6  # brush marks in a scene, whose things are smaller in the picture than one model alone
_OWN = ("standard", "realistic", "toon", "flat")
LIBRARY = metadata.version("strata-python")


def still_name(name: str) -> str:
    """What `?look=` calls one of the library's looks."""
    return CLASH + name if name in _OWN else name


def look_of(value: str) -> library_looks.Look:
    """The library's look that `?look=value` asks for. ValueError for none."""
    name = value.removeprefix(CLASH)
    if name not in library_looks.names() or still_name(name) != value:
        raise ValueError(f"There is no look called {value}.")
    return library_looks.load(name)


class CreditInfo(ApiModel):
    by: str
    licence: str
    source: str


class LookInfo(ApiModel):
    name: str  # the library's, and its files' (`/api/v1/looks/files/{name}.json`)
    still: str  # what `still.png?look=` calls it
    title: str
    about: str
    collection: str
    ground: tuple[float, float, float]  # sRGB, 0 to 1
    version: int
    numbers: dict[str, float | list[float]]
    credit: CreditInfo | None = None


class Collection(ApiModel):
    name: str
    looks: list[LookInfo]


class Looks(ApiModel):
    collections: list[Collection]
    files: str  # every look's files in one, under a name made from what is in it: a browser keeps it for good


@functools.cache
def bundle_name() -> str:
    return hashlib.sha256(library_looks.bundle().encode()).hexdigest()[:32]


@functools.cache
def bundle_gzipped() -> bytes:
    return gzip.compress(library_looks.bundle().encode(), 9, mtime=0)


def listing() -> Looks:
    found: dict[str, list[LookInfo]] = {}
    for name in library_looks.names():
        x = library_looks.load(name)
        found.setdefault(x.collection, []).append(
            LookInfo(
                name=x.name,
                still=still_name(x.name),
                title=x.title,
                about=x.about,
                collection=x.collection,
                ground=x.ground,
                version=x.version,
                numbers={k: list(v) if isinstance(v, tuple) else v for k, v in x.numbers.items()},
                credit=CreditInfo(by=x.credit.by, licence=x.credit.licence, source=x.credit.source)
                if x.credit
                else None,
            )
        )
    return Looks(
        collections=[Collection(name=k, looks=v) for k, v in found.items()],
        files=f"/api/v1/looks/bundle/{bundle_name()}.json",
    )


# ---- the scenes to try looks on: data beside this file, their models looked up by number


class SceneInfo(ApiModel):
    name: str
    title: str
    missing: list[str]  # things left out because this library does not have their model


class SceneList(ApiModel):
    scenes: list[SceneInfo]


def _scene_data() -> list[dict[str, Any]]:
    return cast("list[dict[str, Any]]", json.loads((resources.files(__package__) / "scenes.json").read_text("utf-8")))


def scene_layout(name: str) -> dict[str, Any]:
    """The scene called `name` as `scenes.json` has it. KeyError for none."""
    for one in _scene_data():
        if one["name"] == name:
            return one
    raise KeyError(f"There is no scene called {name}.")


def _held(db: Session, one: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """The scene's things this library has, each with its file's hash, and the names of those it has not."""
    have: list[dict[str, Any]] = []
    missing: list[str] = []
    for thing in one["things"]:
        row = db.get(Model, thing["model"])
        if row is None or not os.path.isfile(settings.model_files().path(row.sha256, ".glb")):
            missing.append(thing["name"])
        else:
            have.append({**thing, "sha256": row.sha256})
    return have, missing


def scene_list(db: Session) -> SceneList:
    return SceneList(
        scenes=[SceneInfo(name=s["name"], title=s["title"], missing=_held(db, s)[1]) for s in _scene_data()]
    )


# ---- what is asked for


@dataclass(frozen=True)
class Ask:
    """Everything that shapes the pictures. `frames` 0 is one still, at `at` seconds into `action` (or at rest). A scene
    is named in `scene`, with the models it is made of in `things`; a model alone in `sha256`."""

    look: str  # the library's name
    size: int
    sha256: str = ""
    yaw: float = still.YAW
    pitch: float = still.PITCH
    action: str = ""
    at: float = 0.0
    frames: int = 0
    level: str = "full"
    ground: bool = False  # on the look's ground; cut out when not
    scene: str = ""
    things: tuple[tuple[str, str], ...] = ()  # (name, sha256) of each model in the scene

    @property
    def key(self) -> str:
        said: dict[str, Any] = {**asdict(self), "version": library_looks.load(self.look).version, "library": LIBRARY}
        if self.scene:
            said["layout"] = scene_layout(self.scene)
        return hashlib.sha256(json.dumps(said, sort_keys=True).encode()).hexdigest()[:32]


def _clips(sha256: str, level: str) -> dict[str, float]:
    with open(library.glb_path(sha256, cast("levels.Level", level)), "rb") as f:
        return dict(gltf.Glb(f.read()).clips)


def _angles(yaw: float | None, pitch: float | None) -> tuple[float, float]:
    yaw = still.YAW if yaw is None else yaw
    pitch = still.PITCH if pitch is None else pitch
    if not (math.isfinite(yaw) and -89 <= pitch <= 89):
        raise ValueError("The yaw must be a number, and the pitch from -89 to 89 degrees.")
    return round(yaw % 360, 1), round(pitch, 1)


def _moment(sha256: str, level: str, action: str, at: float) -> float:
    if not action:
        if at:
            raise ValueError("A time is within a move: name its action.")
        return 0.0
    clips = _clips(sha256, level)
    if action not in clips:
        has = ", ".join(clips) or "none"
        raise ValueError(f"The model has no action {action!r}; it has: {has}.")
    if not 0 <= at <= clips[action]:
        raise ValueError(f"{action!r} lasts {clips[action]:.2f} seconds; not {at}.")
    return round(at, 3)


def ask(
    sha256: str,
    look: str,
    size: int | None = None,
    yaw: float | None = None,
    pitch: float | None = None,
    action: str = "",
    at: float = 0.0,
    frames: int = 0,
    level: str = "full",
    ground: bool = False,
    render: bool = False,
) -> Ask:
    """A checked `Ask` for a model, `look` as `?look=` names it. ValueError, saying why, for one that cannot be drawn."""
    name = look_of(look).name
    size = SIZE if size is None else size
    if render and size not in RENDER_SIZES:
        raise ValueError(f"A render is {', '.join(map(str, RENDER_SIZES))} pixels; not {size}.")
    if not render and not library.MIN_SIZE <= size <= MAX_SIZE:
        raise ValueError(f"A {look} picture is {library.MIN_SIZE} to {MAX_SIZE} pixels; not {size}.")
    if not 0 <= frames <= MAX_FRAMES:
        raise ValueError(f"A move is drawn in 1 to {MAX_FRAMES} frames; not {frames}.")
    if frames and (not action or at):
        raise ValueError("Frames are of a move: name its action, and no time.")
    yaw, pitch = _angles(yaw, pitch)
    at = _moment(sha256, level, action, at)
    return Ask(name, size, sha256, yaw, pitch, action, at, frames, level, ground)


def scene_ask(db: Session, scene: str, look: str, size: int | None = None) -> Ask:
    name = look_of(look).name
    size = SIZE if size is None else size
    if not library.MIN_SIZE <= size <= max(RENDER_SIZES[:2]):
        raise ValueError(f"A scene is drawn from {library.MIN_SIZE} to {RENDER_SIZES[1]} pixels; not {size}.")
    have, _ = _held(db, scene_layout(scene))
    things = tuple((t["name"], t["sha256"]) for t in have)
    return Ask(name, size, ground=True, scene=scene, things=things)


# ---- the arrays a look draws, as a browser is sent them too


def _glb(sha256: str, level: str = "full") -> bytes:
    with open(library.glb_path(sha256, cast("levels.Level", level)), "rb") as f:
        return f.read()


def _model_scene(a: Ask, moves: bool = False) -> scenes_3d.Scene:
    """The model alone, seen from the ask's angle. For a move's frames, room is left for every one of them."""
    glb = _glb(a.sha256, a.level)
    camera = scenes_3d.Camera(a.yaw, a.pitch)
    return scenes_3d.prepare([scenes_3d.Thing(glb, clip=a.action or None, time=a.at)], camera=camera, moves=moves)


def _frame_scenes(a: Ask) -> list[scenes_3d.Scene]:
    glb = _glb(a.sha256, a.level)
    seconds = _clips(a.sha256, a.level)[a.action]
    every = [scenes_3d.Thing(glb, clip=a.action, time=seconds * n / a.frames) for n in range(a.frames)]
    camera = scenes_3d.Camera(a.yaw, a.pitch)
    return [scenes_3d.prepare([thing], camera=camera, fit=every) for thing in every]


def _named_scene(a: Ask, moves: bool = False) -> scenes_3d.Scene:
    one = scene_layout(a.scene)
    held = dict(a.things)
    things = [
        scenes_3d.Thing(
            _glb(held[t["name"]]),
            at=(t["at"][0], 0, t["at"][1]),
            tall=t.get("tall"),
            turn=t.get("turn", 0),
            clip=t.get("clip"),
            time=t.get("time", 0),
            in_place=t.get("as_is", False),
        )
        for t in one["things"]
        if t["name"] in held
    ]
    slabs = [
        scenes_3d.Slab(tuple(s["low"]), tuple(s["high"]), tuple(s["colour"]), tuple(s.get("marks", (0.5, 0.5, 0.5))))
        for s in one["slabs"]
    ]
    yaw, pitch, away = one["camera"]
    return scenes_3d.prepare(
        things,
        slabs,
        scenes_3d.Camera(yaw, pitch, away),
        fit_slabs=one.get("fit") == "all",
        marks=one.get("marks", SCENE_MARKS),
        moves=moves,
    )


def _folder() -> str:
    return os.path.join(settings.cache_dir(), "looks")


def still_scene(a: Ask) -> scenes_3d.Scene:
    """The scene with nothing moving: the light copy, to show first or small."""
    return _named_scene(a) if a.scene else _model_scene(a)


def for_browser(a: Ask) -> scenes_3d.Scene:
    """The scene with its things' moves, for a browser to play in any look. Without them where they hold more bones
    than can move together."""
    make = _named_scene if a.scene else _model_scene
    try:
        return make(a, moves=True)
    except ValueError:
        return make(a)


def painted_scene(glb: bytes, moves: bool) -> scenes_3d.Scene:
    """A model's repainted file, which no hash in the library names, seen and moving as `for_browser` has a model."""
    thing, camera = scenes_3d.Thing(glb), scenes_3d.Camera(still.YAW, still.PITCH)
    try:
        return scenes_3d.prepare([thing], camera=camera, moves=moves)
    except ValueError:
        return scenes_3d.prepare([thing], camera=camera)


PREPARING = threading.Lock()  # a browser asks for both files at once (`solid/ahead.py`): one of the two makes them


# ---- the queue and the drawing


def frame_path(a: Ask, n: int = 0) -> str:
    return os.path.join(_folder(), f"{a.key}-{n}.png")


def sheet_path(a: Ask) -> str:
    return os.path.join(_folder(), f"{a.key}-sheet.png")


def _wanted(a: Ask) -> list[str]:
    return [*(frame_path(a, n) for n in range(a.frames or 1)), *([sheet_path(a)] if a.frames else [])]


def drawn(a: Ask) -> bool:
    return all(os.path.isfile(p) for p in _wanted(a))


class Drawing(ApiModel):
    """A picture that is not drawn yet."""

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


class Render(ApiModel):
    """Where a render on request has got to."""

    state: Literal["none", "queued", "working", "done", "failed"]
    size: int
    reason: str = ""  # why it failed
    smaller: int | None = None  # a size to try instead, after a failure


def sheet(a: Ask) -> Sheet:
    columns = math.ceil(math.sqrt(a.frames))
    return Sheet(
        action=a.action,
        seconds=_clips(a.sha256, a.level)[a.action],
        frames=a.frames,
        columns=columns,
        rows=math.ceil(a.frames / columns),
        size=a.size,
    )


def queue(engine: Engine, kind: str = STILL) -> Queue:
    # A render that did not fit on the card would not fit a minute later: it is told, not tried again.
    return Queue(engine, RENDER_JOBS, retries=0 if kind == RENDER else 2)


def _last(jobs: Queue, key: str) -> Any:
    return next(iter(jobs.page(domain=key, limit=1).items), None)


def _enqueue(jobs: Queue, kind: str, a: Ask) -> int:
    if jobs.counts().get("queued", 0) >= MAX_WAITING:
        raise ValueError("Too many pictures are waiting to be drawn; try again later.")
    timeout = 300 + 60 * a.frames + (1200 * (a.size / MAX_SIZE) if kind == RENDER else 0)
    return jobs.enqueue(kind, asdict(a), domain=a.key, dedupe=True, timeout_s=timeout)


def ready_or_queued(engine: Engine, a: Ask) -> Drawing | None:
    """None when the files are there to serve; else the job that will draw them, added if none is waiting. ValueError
    when it failed lately, with why."""
    if drawn(a):
        return None
    jobs = queue(engine)
    last = _last(jobs, a.key)
    if last is not None and last.state in ("queued", "running"):
        return Drawing(state="queued" if last.state == "queued" else "drawing", job=int(last.id))
    failed_at = last.finished_at if last is not None and last.state == "failed" else None
    if last is not None and failed_at is not None and time.time() - failed_at.timestamp() < RETRY_FAILED_AFTER_S:
        raise ValueError(f"This could not be drawn: {last.error}")
    return Drawing(state="queued", job=_enqueue(jobs, STILL, a))


def render_state(engine: Engine, a: Ask) -> Render:
    if drawn(a):
        return Render(state="done", size=a.size)
    last = _last(queue(engine, RENDER), a.key)
    if last is None or last.state not in ("queued", "running", "failed"):
        return Render(state="none", size=a.size)
    if last.state == "failed":
        below = [s for s in RENDER_SIZES if s < a.size]
        reason = str(last.error or "It could not be drawn.").removeprefix("CannotDraw: ")
        return Render(state="failed", size=a.size, reason=reason, smaller=below[-1] if below else None)
    return Render(state="queued" if last.state == "queued" else "working", size=a.size)


def render(engine: Engine, a: Ask) -> Render:
    """Ask for a render: queued unless it is drawn or already on its way. Asking again after a failure tries again."""
    state = render_state(engine, a)
    if state.state in ("none", "failed"):
        _enqueue(queue(engine, RENDER), RENDER, a)
        return Render(state="queued", size=a.size)
    return state


class _Renderer:
    """One renderer for a worker's process, kept while there is work and dropped when idle."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._held: Any = None
        self._timer: threading.Timer | None = None

    def pictures(self, a: Ask, scenes: list[scenes_3d.Scene]) -> list[bytes]:
        from strata_python.model3d.looks import draw  # wgpu is loaded only by the process that draws

        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._held = self._held or draw.Renderer()
            look = library_looks.load(a.look)
            try:
                return [self._held.draw(look, one, a.size, ground=look.ground if a.ground else None) for one in scenes]
            except draw.CannotDraw as e:
                self._held = None
                gc.collect()
                if "memory" in str(e).lower():
                    raise draw.CannotDraw(
                        f"The graphics card did not have room for {a.size} pixels just now; try a smaller size."
                    ) from e
                raise
            finally:
                self._timer = threading.Timer(IDLE_S, self.drop)
                self._timer.daemon = True
                self._timer.start()

    def drop(self) -> None:
        with self._lock:
            self._held = None
            gc.collect()


RENDERER = _Renderer()


def draw(a: Ask) -> None:
    """Draw and keep what `a` asks for. The sheet is written last."""
    scenes = [_named_scene(a)] if a.scene else _frame_scenes(a) if a.frames else [_model_scene(a)]
    pictures = RENDERER.pictures(a, scenes)
    for n, png in enumerate(pictures):
        write_bytes_atomic(frame_path(a, n), png)
    if a.frames:
        said = sheet(a)
        whole = Image.new("RGBA", (said.columns * a.size, said.rows * a.size))
        for n, png in enumerate(pictures):
            with Image.open(io.BytesIO(png)) as frame:
                whole.paste(frame, ((n % said.columns) * a.size, (n // said.columns) * a.size))
        out = io.BytesIO()
        whole.save(out, "PNG")
        write_bytes_atomic(sheet_path(a), out.getvalue())


def run_job(job: Job) -> dict[str, Any]:
    """The workers' handler (a module-level function: it runs in the worker's own process)."""
    options = dict(job.options)
    options["things"] = tuple((str(n), str(s)) for n, s in options.get("things", []))
    a = Ask(**options)
    draw(a)
    return {"pictures": a.frames or 1}


def workers(engine: Engine) -> list[Worker]:
    return [
        Worker(queue(engine, kind), {kind: run_job}, concurrency=1, poll_s=1.0, lower_priority=True)
        for kind in (STILL, RENDER)
    ]
