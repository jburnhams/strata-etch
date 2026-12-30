"""What a viewer needs to draw a model or scene, prepared before anyone asks.

Everything starts from the data (the GLB files and `scenes.json`) and is expanded here into files a browser takes as they
are: each scene and each model at the levels of detail a browser is given (`DETAILS`), each file with a gzipped copy made once.
The full model never leaves the server: it is what the server's own drawings are made from. A file is named by everything it is made from, so it never changes under its URL and a browser
keeps it for good; a change makes a new name. A small "current" file says which name serves each thing now, so the old one
is served while the new one is made.

Making them is background work in a queue of its own (`prepare_jobs`), one at a time at low priority. It is not in
`/api/jobs` on purpose: it can run for hours and nothing is lost by restarting in the middle, so it must not hold a
restart back."""

import gzip
import hashlib
import json
import os
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from functools import partial
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel
from strata_python.files import write_bytes_atomic
from strata_python.model3d.looks import light
from strata_python.model3d.looks import scene as scenes_3d
from strata_python.tasks.queue import Job, Queue, Worker

from etch import cache, materials, settings, textures
from etch.models import PREPARE_JOBS, MaterialLook, Model
from etch.solid import looks

# The levels a browser is given, by strata-python's names (`looks.light.DETAILS` says what each keeps). `full`, the
# third, is what the server draws from and is never sent.
Detail = Literal["light", "medium"]
DETAILS: tuple[Detail, ...] = ("light", "medium")  # light first: it is what a page shows first
FILES = ("scene.json", "scene.bin")
KIND = "prepare"
BALL = "ball"  # a material's ball, drawn ahead for the materials and review pages
MADE = 1  # raise it when what Etch puts in these files changes; strata-python's version is in the name already
SHOWN = ("approved", "candidate")  # models made ahead; any other is made when it is first looked at
SWEEP_S = 300.0  # how soon an added or changed model is noticed
KEEP_S = 6 * 3600.0  # a file nothing points to stays this long after its last use, for a page that holds its address
FORGET_S = 7 * 86400.0  # finished jobs go after a week, and so a failed one is tried again then


@dataclass(frozen=True)
class Target:
    """A thing to look at: a scene by its name, or a model by its file's hash."""

    name: str  # "scene-shop" or "model-<sha256>"
    ask: looks.Ask


class Viewed(ApiModel):
    """Where a viewer reads one scene or model from: medium detail, and a light copy standing still. Paths under the
    server's root."""

    scene: str
    data: str
    light_scene: str
    light_data: str


class SceneViewed(looks.SceneInfo):
    viewed: Viewed


class Scenes(ApiModel):
    scenes: list[SceneViewed]


def of_model(sha256: str) -> Target:
    return Target(f"model-{sha256}", looks.ask(sha256, "lamplit"))


def of_scene(db: Session, name: str) -> Target:
    return Target(f"scene-{name}", looks.scene_ask(db, name, "lamplit"))


def key(a: looks.Ask, detail: Detail) -> str:
    """The name of what `a` shows at `detail` (its look and size do not matter)."""
    shape = asdict(a) | {"look": "", "size": 0, "ground": False, "library": looks.LIBRARY, "made": MADE}
    shape |= {"level": detail, "light": light.VERSION}
    if a.scene:
        shape["layout"] = looks.scene_layout(a.scene)
    return hashlib.sha256(json.dumps(shape, sort_keys=True).encode()).hexdigest()[:32]


def folder() -> str:
    return os.path.join(settings.cache_dir(), "looks", "ahead")


def path(name: str, file: str) -> str:
    return os.path.join(folder(), f"{name}-{file}")


def _pointer(target: Target, detail: Detail) -> str:
    return os.path.join(folder(), "current", f"{target.name}-{detail}")


def _pointed(target: Target, detail: Detail) -> str | None:
    """What `target`'s pointer says, whether or not those files are still there."""
    try:
        with open(_pointer(target, detail), encoding="ascii") as f:
            return f.read().strip()
    except FileNotFoundError:
        return None


def pointed_names() -> set[str]:
    """The names every pointer says: what serves something now, or did until it was removed for room."""
    pointers = os.path.join(folder(), "current")
    names: set[str] = set()
    for one in os.scandir(pointers) if os.path.isdir(pointers) else ():
        try:
            with open(one.path, encoding="ascii") as f:
                names.add(f.read().strip())
        except FileNotFoundError:  # replaced or dropped meanwhile: the others still count
            continue
    return names


def _whole(name: str) -> bool:
    return all(os.path.isfile(path(name, f)) for f in FILES)


def current(target: Target, detail: Detail) -> str | None:
    """The name serving `target` now, which may be an older one than `key` says; None when nothing is made yet."""
    name = _pointed(target, detail)
    return name if name and _whole(name) else None


def make(a: looks.Ask, detail: Detail) -> str:
    """Make the files for `a` at `detail` unless they are there. Their name."""
    return _write(key(a, detail), detail, lambda: looks.still_scene(a) if detail == "light" else looks.for_browser(a))


def _write(name: str, detail: Detail, whole: Callable[[], scenes_3d.Scene]) -> str:
    with looks.PREPARING:
        if not _whole(name):
            made = light.detailed(whole(), detail)
            for file, data in (("scene.bin", made.data), ("scene.json", made.json().encode())):
                # The gzipped copy first: once the plain file is there the pair counts as whole.
                write_bytes_atomic(path(name, file) + ".gz", gzip.compress(data, 6, mtime=0))
                write_bytes_atomic(path(name, file), data)
    for file in FILES:  # asked for again: not the next to go
        cache.used(path(name, file))
    return name


def painted(glb: bytes) -> Viewed:
    """Where to read a repainted file from. There are too many choices to make ahead, so it is made as it is asked
    for, named by what it is made from; `tidy` drops it `KEEP_S` after its last use."""
    of = {"glb": hashlib.sha256(glb).hexdigest(), "library": looks.LIBRARY, "made": MADE, "light": light.VERSION}
    urls: dict[Detail, tuple[str, str]] = {}
    for detail in DETAILS:
        name = hashlib.sha256(json.dumps(of | {"level": detail}, sort_keys=True).encode()).hexdigest()[:32]
        _write(name, detail, partial(looks.painted_scene, glb, detail != "light"))
        urls[detail] = (f"/api/v1/looks/ahead/{name}/scene.json", f"/api/v1/looks/ahead/{name}/scene.bin")
    return _viewed(urls)


def _viewed(urls: dict[Detail, tuple[str, str]]) -> Viewed:
    scene, data = urls["medium"]
    light_scene, light_data = urls["light"]
    return Viewed(scene=scene, data=data, light_scene=light_scene, light_data=light_data)


def build(target: Target, detail: Detail) -> str:
    """Make `target` at `detail`, and serve it from now on. Its files' name."""
    name = make(target.ask, detail)
    write_bytes_atomic(_pointer(target, detail), name.encode("ascii"))
    return name


def queue(engine: Engine) -> Queue:
    return Queue(engine, PREPARE_JOBS)


def _ask_for(jobs: Queue, target: Target, detail: Detail, name: str) -> None:
    """Queue `target`, unless it waits already or has failed (tried again once the failure is forgotten)."""
    domain = f"{target.name}-{detail}:{name}"
    last = next(iter(jobs.page(domain=domain, limit=1).items), None)
    if last is not None and last.state in ("queued", "running", "failed"):
        return
    # Scenes before models, and light before full: what a page shows first is made first.
    priority = 2 * target.name.startswith("scene-") + (detail == "light")
    options = {"name": target.name, "ask": asdict(target.ask), "detail": detail}
    jobs.enqueue(KIND, options, domain=domain, dedupe=True, priority=priority, timeout_s=900)


def viewed(engine: Engine, target: Target, by_name: str) -> Viewed:
    """Where to read `target` from now, queueing whatever is out of date. `by_name` is the address that makes it on
    request, used where nothing is made yet."""
    jobs = queue(engine)
    urls: dict[Detail, tuple[str, str]] = {}
    for detail in DETAILS:
        wanted, name = key(target.ask, detail), current(target, detail)
        if name != wanted:
            _ask_for(jobs, target, detail, wanted)
        if name:
            for file in FILES:
                cache.used(path(name, file))
            urls[detail] = (f"/api/v1/looks/ahead/{name}/scene.json", f"/api/v1/looks/ahead/{name}/scene.bin")
        else:
            query = "?detail=light" if detail == "light" else ""
            urls[detail] = (f"{by_name}/scene.json{query}", f"{by_name}/scene.bin{query}")
    return _viewed(urls)


def scenes(db: Session) -> Scenes:
    engine = db.get_bind()
    assert isinstance(engine, Engine)  # noqa: S101 - a session here is bound to its engine
    return Scenes(
        scenes=[
            SceneViewed(
                name=s.name,
                title=s.title,
                missing=s.missing,
                viewed=viewed(engine, of_scene(db, s.name), f"/api/v1/scenes/{s.name}"),
            )
            for s in looks.scene_list(db).scenes
        ]
    )


def _targets(db: Session) -> Iterator[Target]:
    for scene in looks.scene_list(db).scenes:
        yield of_scene(db, scene.name)
    for sha in db.scalars(select(Model.sha256).where(Model.status.in_(SHOWN)).distinct()).all():
        if os.path.isfile(settings.model_files().path(sha, ".glb")):
            yield of_model(sha)


def sweep(engine: Engine) -> int:
    """Clear what is stale from the cache, queue what has not been made yet or has changed since, then tidy. What was
    made and then removed to keep the cache to its size is not made again until it is looked at. How many were queued or
    already waiting."""
    jobs = queue(engine)
    jobs.prune(older_than_s=FORGET_S)
    stale = 0
    cache.trim()
    with Session(engine) as db:
        for target in _targets(db):
            for detail in DETAILS:
                wanted = key(target.ask, detail)
                made = current(target, detail)
                # A pointer to files that have gone says they were made and removed for room; nothing is new about them
                # unless what they would be made from has changed. Scenes are few and every page shows them.
                dropped = made is None and _pointed(target, detail) == wanted
                if made != wanted and (not dropped or target.name.startswith("scene-")):
                    _ask_for(jobs, target, detail, wanted)
                    stale += 1
        stale += _sweep_balls(db, jobs)
        known = {f"scene-{s.name}" for s in looks.scene_list(db).scenes}
        known |= {f"model-{sha}" for sha in db.scalars(select(Model.sha256).distinct()).all()}
        shown = {f"model-{sha}" for sha in db.scalars(select(Model.sha256).where(Model.status.in_(SHOWN))).all()}
    tidy(known, {n for n in known if n.startswith("scene-")} | shown)
    return stale


def _sweep_balls(db: Session, jobs: Queue) -> int:
    """Queue the balls not drawn yet, for every look a person may be shown. A surface this machine cannot bake is left."""
    asked = 0
    for look in db.scalars(select(MaterialLook).where(MaterialLook.status != "rejected")):
        of = materials.surfaced(look)
        path = materials.picture_path(of)
        if os.path.isfile(path) or not materials.can_draw(of):
            continue
        domain = os.path.basename(path)
        last = next(iter(jobs.page(domain=domain, limit=1).items), None)
        if last is None or last.state not in ("queued", "running", "failed"):
            # A large Infinigen surface on a CPU takes minutes.
            jobs.enqueue(BALL, asdict(of), domain=domain, dedupe=True, timeout_s=2 * textures.TIMEOUT)
        asked += 1
    return asked


def run_ball(job: Job) -> dict[str, Any]:
    of = materials.Surfaced(**job.options)
    # Warm WebGPU scene files before publishing the PNG so sweeps never skip a look whose scene bake failed.
    painted(materials.swatch_glb_of(of))
    return {"path": materials.draw_ball(of)}


def tidy(known: set[str], shown: set[str]) -> None:
    """Remove what nothing points to any more, among the files made here and nowhere else. A pointer goes when its thing
    has, or when it is a superseded or rejected model that nobody has looked at lately."""
    pointers = os.path.join(folder(), "current")
    used: set[str] = set()
    for one in os.scandir(pointers) if os.path.isdir(pointers) else ():
        target = one.name.rsplit("-", 1)[0]
        if target not in known:
            os.unlink(one.path)
            continue
        with open(one.path, encoding="ascii") as f:
            name = f.read().strip()
        if target not in shown and (not _whole(name) or os.stat(path(name, FILES[1])).st_mtime < time.time() - KEEP_S):
            os.unlink(one.path)
            continue
        used.add(name)
    old = time.time() - KEEP_S
    for one in os.scandir(folder()) if os.path.isdir(folder()) else ():
        if one.is_file() and one.name.split("-", 1)[0] not in used and one.stat().st_mtime < old:
            os.unlink(one.path)


def run_job(job: Job) -> dict[str, Any]:
    """The worker's handler (a module-level function: it runs in the worker's own process)."""
    options = dict(job.options["ask"])
    options["things"] = tuple((str(n), str(s)) for n, s in options.get("things", []))
    return {"key": build(Target(job.options["name"], looks.Ask(**options)), job.options["detail"])}


def worker(engine: Engine) -> Worker:
    return Worker(queue(engine), {KIND: run_job, BALL: run_ball}, concurrency=1, poll_s=2.0, lower_priority=True)
