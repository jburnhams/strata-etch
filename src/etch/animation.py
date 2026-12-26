"""Pictures that move. Three things are kept apart, because each is shared differently:

- physics (`PhysicsBody`): how a thing behaves, linked to any number of its assets;
- a rig (`Rig`): where that body is in one picture's drawing, and which shapes stay with the light;
- an animation: one rigged picture in a `Scene`, run once in Rapier 2D (`web/render/bake.ts`, under node) and kept as
  keyframes and impact events, so nothing that plays it needs a physics engine. Sound and video are
`animation_media`'s.

The stored picture is never changed: the animated SVG is composed from it when asked for. Two things are baked: a round body falling,
bouncing and rolling on a flat floor, and part of a drawing swinging from one hinge."""

import bisect
import datetime
import json
import math
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from pathlib import Path
from xml.sax.saxutils import quoteattr

from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch.models import Animation, AnimationDecision, Asset, Physics, PhysicsLink, Picture

BAKER = Path(__file__).resolve().parent / "coded_render" / "bake.mjs"
ENGINE = "rapier2d-deterministic 0.21"
SVG = "http://www.w3.org/2000/svg"
TIMEOUT_S = 60
HOLD_S = 1.2  # the rest at the end before it starts again
STATUSES = ("candidate", "approved", "rejected")


class AnimationFailed(RuntimeError):
    """A tool or service an animation needs is missing or failed: node, ffmpeg or strata-models."""


class Squash(ApiModel):
    """How far it flattens on impact. Laid over the simulation, which is rigid."""

    per_metre_per_second: float = Field(default=0.085, ge=0, le=1)
    max: float = Field(default=0.3, ge=0, le=0.6)
    seconds: float = Field(default=0.13, gt=0, le=0.5)


class PhysicsBody(ApiModel):
    radius: float | None = Field(default=None, gt=0.005, le=5, description="metres, of a round thing")
    length: float | None = Field(default=None, gt=0.05, le=50, description="metres from the pivot, of a hanging thing")
    mass: float = Field(gt=0, le=1000, description="kilograms")
    width: float | None = Field(
        default=None, gt=0, le=200, description="metres across the real thing, to scale a scene"
    )
    lift: float = Field(default=0, ge=0, le=2, description="upward pull as a share of its weight: over 1 it rises")
    friction: float = Field(default=0.6, ge=0, le=2)
    restitution: float = Field(default=0.8, ge=0, le=1, description="bounciness")
    linear_damping: float = Field(default=0.4, ge=0, le=10)
    angular_damping: float = Field(default=0.8, ge=0, le=10)
    squash: Squash | None = None


class Hinge(ApiModel):
    """Where part of a drawing hangs from, in the drawing's units, and which top-level shapes hang there."""

    x: float
    y: float
    moving: list[int | str] = Field(min_length=1, max_length=200)
    depth: bool = Field(
        default=False,
        description="it swings towards and away from the viewer (a swing seen from the front), not across the picture",
    )


class Rig(ApiModel):
    """How a drawing moves: either a whole round body (`x`, `y`, `radius`: its circle in the drawing's own units) or a
    `hinge`. A shape is named by a top-level shape's `id`, or its place among the top-level shapes counting from 0 (`-1`
    is the last). `fixed` shapes of a round body do not turn or squash with it, being lit from one side."""

    x: float = 0
    y: float = 0
    radius: float | None = Field(default=None, gt=0)
    fixed: list[int | str] = Field(default_factory=list[int | str], max_length=50)
    hinge: Hinge | None = None

    @model_validator(mode="after")
    def _one_way(self) -> "Rig":
        if (self.radius is None) == (self.hinge is None):
            raise ValueError("A rig has either a radius or a hinge.")
        return self


class Scene(ApiModel):
    """The stage in pixels and how the thing is thrown onto it, in metres from the left edge and up from the floor."""

    width: int = Field(default=900, ge=64, le=1920)
    height: int = Field(default=600, ge=64, le=1920)
    floor: int = Field(default=540, ge=1, description="pixels from the top")
    pixels_per_metre: float = Field(default=360, gt=1, le=5000)
    gravity: float = Field(default=9.81, gt=0, le=100)
    seconds: float = Field(default=10, gt=0, le=20, description="the most to simulate; it stops sooner once still")
    x: float = 0.25
    y: float = 1.25
    vx: float = 0.55
    vy: float = 0
    spin: float = -1
    angle: float = Field(default=35, ge=-80, le=80, description="degrees a hanging thing is let go from")
    background: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    ground: str = Field(default="#e8eef4", pattern=r"^#[0-9a-fA-F]{6}$")


class Impact(ApiModel):
    t: float
    speed: float
    seconds: float
    squash: float


class Motion(ApiModel):
    duration: float
    keys: list[tuple[float, float, float, float]]  # t seconds, x and y pixels, angle degrees clockwise
    impacts: list[Impact]


class AnimationIn(ApiModel):
    picture_id: int
    name: str = Field(min_length=1, max_length=120)
    scene: Scene = Field(default_factory=lambda: Scene())


class AnimationOut(ApiModel):
    """Its drawing is at `/api/animations/{id}/svg`."""

    id: int
    picture_id: int
    name: str
    status: str
    engine: str
    scene: Scene
    physics: PhysicsBody
    rig: Rig
    motion: Motion
    created: datetime.datetime


def _picture(db: Session, picture_id: int) -> Picture:
    found = db.get(Picture, picture_id)
    if found is None:
        raise KeyError(f"There is no picture {picture_id}.")
    return found


def set_physics(db: Session, asset_id: int, body: PhysicsBody) -> PhysicsBody:
    """Says how an asset behaves. Assets that shared its old record keep that one."""
    if db.get(Asset, asset_id) is None:
        raise KeyError(f"There is no asset {asset_id}.")
    record = Physics(body=body.model_dump(mode="json"))
    db.add(record)
    db.flush()
    db.merge(PhysicsLink(asset_id=asset_id, physics_id=record.id))
    db.commit()
    return body


def physics_of(db: Session, asset_id: int) -> PhysicsBody:
    """The asset's own record, else the newest one of another asset of the same thing."""
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise KeyError(f"There is no asset {asset_id}.")
    body = db.scalars(
        select(Physics.body)
        .join(PhysicsLink, PhysicsLink.physics_id == Physics.id)
        .join(Asset, Asset.id == PhysicsLink.asset_id)
        .where(Asset.concept_id == asset.concept_id)
        .order_by((Asset.id == asset_id).desc(), Physics.id.desc())
    ).first()
    if body is None:
        raise KeyError(f"Nothing says how asset {asset_id} moves: set its physics first.")
    return PhysicsBody.model_validate(body)


def _shapes(svg: str) -> tuple[list[ET.Element], list[ET.Element]]:
    """The drawing's definitions, and its top-level shapes without the background."""
    root = ET.fromstring(svg)  # noqa: S314 - a drawing this library stored
    definitions = {f"{{{SVG}}}{tag}" for tag in ("defs", "style", "title", "desc", "metadata")}
    return (
        [e for e in root if e.tag in definitions],
        [e for e in root if e.tag not in definitions and e.get("data-bg") is None],
    )


def _split(shapes: list[ET.Element], fixed: list[int | str]) -> tuple[list[ET.Element], list[ET.Element]]:
    still: set[int] = set()
    for name in fixed:
        if isinstance(name, int):
            if not -len(shapes) <= name < len(shapes):
                raise ValueError(f"The drawing has {len(shapes)} shapes, so there is no shape {name}.")
            still.add(name % len(shapes))
        else:
            found = [i for i, e in enumerate(shapes) if e.get("id") == name]
            if not found:
                raise ValueError(f"The drawing has no top-level shape with the id {name!r}.")
            still.update(found)
    return [e for i, e in enumerate(shapes) if i not in still], [e for i, e in enumerate(shapes) if i in still]


def set_rig(db: Session, picture_id: int, rig: Rig) -> Rig:
    picture = _picture(db, picture_id)
    _split(_shapes(picture.svg)[1], rig.hinge.moving if rig.hinge else rig.fixed)
    picture.rig = rig.model_dump(mode="json")
    db.commit()
    return rig


def bake(scene: Scene, body: PhysicsBody) -> Motion:
    node = os.environ.get("ETCH_NODE") or shutil.which("node")
    if not node:
        raise AnimationFailed("Animating needs Node: install it, or set ETCH_NODE to the node program.")
    if not BAKER.is_file():
        raise AnimationFailed("The physics baker is not built: cd web && npm ci && npm run build:render")
    give = body.squash
    ask = {
        "scene": {
            **{k: getattr(scene, k) for k in ("floor", "gravity", "seconds", "x", "y", "vx", "vy", "spin", "angle")},
            "pixelsPerMetre": scene.pixels_per_metre,
        },
        "physics": {
            **{k: getattr(body, k) for k in ("radius", "length", "mass", "friction", "restitution")},
            "linearDamping": body.linear_damping,
            "angularDamping": body.angular_damping,
            "squash": give
            and {"perMetrePerSecond": give.per_metre_per_second, "max": give.max, "seconds": give.seconds},
        },
    }
    done = subprocess.run(  # noqa: S603 - our own script, the request goes in on stdin
        [node, str(BAKER)],
        input=json.dumps(ask),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=TIMEOUT_S,
        check=False,
    )
    if done.returncode:
        raise AnimationFailed(f"The physics baker failed: {done.stderr.strip()[:500]}")
    made = json.loads(done.stdout)
    return Motion(duration=round(made["keys"][-1][0] + HOLD_S, 3), keys=made["keys"], impacts=made["impacts"])


def _out(row: Animation) -> AnimationOut:
    return AnimationOut(
        id=row.id,
        picture_id=row.asset_id,
        name=row.name,
        status=row.status,
        engine=row.engine,
        scene=Scene.model_validate(row.scene),
        physics=PhysicsBody.model_validate(row.physics),
        rig=Rig.model_validate(row.rig),
        motion=Motion.model_validate(row.motion),
        created=row.created,
    )


def create(db: Session, ask: AnimationIn) -> AnimationOut:
    """Bakes a picture's motion and keeps it as a candidate to approve."""
    picture = _picture(db, ask.picture_id)
    if picture.rig is None:
        raise ValueError(f"Picture {picture.id} has no rig: set one first.")
    body = physics_of(db, picture.id)
    rig = Rig.model_validate(picture.rig)
    if rig.hinge and body.length is None:
        raise ValueError("A hinged picture's physics needs a length, from the pivot to its weight.")
    if not rig.hinge and body.radius is None:
        raise ValueError("A round body's physics needs a radius.")
    # Only what this way of moving uses, so the baker cannot take the other.
    body = body.model_copy(update={"radius": None} if rig.hinge else {"length": None})
    row = Animation(
        asset_id=picture.id,
        name=ask.name,
        scene=ask.scene.model_dump(mode="json"),
        physics=body.model_dump(mode="json"),
        rig=picture.rig,
        motion=bake(ask.scene, body).model_dump(mode="json"),
        engine=ENGINE,
    )
    db.add(row)
    db.commit()
    return _out(row)


def _row(db: Session, animation_id: int) -> Animation:
    found = db.get(Animation, animation_id)
    if found is None:
        raise KeyError(f"There is no animation {animation_id}.")
    return found


def get(db: Session, animation_id: int) -> AnimationOut:
    return _out(_row(db, animation_id))


def every(db: Session, picture_id: int | None = None) -> list[AnimationOut]:
    """Newest first."""
    query = select(Animation).order_by(Animation.id.desc())
    if picture_id is not None:
        query = query.where(Animation.asset_id == picture_id)
    return [_out(row) for row in db.scalars(query)]


def set_status(db: Session, animation_id: int, status: str, note: str = "") -> AnimationOut:
    if status not in STATUSES:
        raise ValueError(f"A status is one of {', '.join(STATUSES)}.")
    row = _row(db, animation_id)
    if row.status != status:
        row.status = status
        db.add(AnimationDecision(animation_id=row.id, status=status, note=note))
        db.commit()
    return _out(row)


def drawing_of(db: Session, picture_id: int) -> str:
    return _picture(db, picture_id).svg


def svg(db: Session, animation_id: int) -> str:
    """The animation as one SVG that moves by itself (CSS keyframes), also when shown as an `<img>`."""
    row = _row(db, animation_id)
    out = _out(row)
    return compose(_picture(db, row.asset_id).svg, out.scene, out.physics, out.rig, out.motion)


_OWN = ("viewBox", "width", "height", "id", "version", "preserveAspectRatio", "x", "y")


def _inherited(drawing: str) -> str:
    """The attributes on the drawing's root that its shapes take from it (fill, stroke, font), to put round them again."""
    root = ET.fromstring(drawing)  # noqa: S314 - a drawing this library stored
    return "".join(f" {k}={quoteattr(v)}" for k, v in root.attrib.items() if k not in _OWN and not k.startswith("{"))


def _text(elements: list[ET.Element]) -> str:
    return "".join(ET.tostring(e, encoding="unicode").replace(f' xmlns="{SVG}"', "").strip() for e in elements)


class _Art:
    """A rigged drawing cut up for one stage: what moves, what stays with the light, and where they go."""

    def __init__(self, drawing: str, scene: Scene, body: PhysicsBody, rig: Rig) -> None:
        ET.register_namespace("", SVG)
        definitions, shapes = _shapes(drawing)
        moving, lit = _split(shapes, rig.fixed)
        self.definitions, self.moving, self.lit = _text(definitions), _text(moving), _text(lit)
        assert body.radius is not None  # noqa: S101 - a round body: `create` saw to it
        assert rig.radius is not None  # noqa: S101
        self.radius = body.radius * scene.pixels_per_metre
        self.place = f"scale({self.radius / rig.radius:.5f}) translate({-rig.x:g} {-rig.y:g})"
        self.inherited = _inherited(drawing)
        self.scene = scene

    def shade(self, y: float) -> tuple[float, float]:
        """The shadow's size and darkness for a body at height `y` pixels."""
        high = max(0.0, self.scene.floor - y - self.radius) / self.scene.floor
        return 1 - 0.6 * high, 0.3 * (1 - 0.8 * high)

    def document(self, style: str, shadow: str, move: str, give: str, turn: str) -> str:
        """The stage, with the attributes (`id="..."` or `transform="..."`) of each moving group."""
        scene, r = self.scene, self.radius
        return (
            f'<svg xmlns="{SVG}" viewBox="0 0 {scene.width} {scene.height}" width="{scene.width}" height="{scene.height}">'
            f"{style}{self.definitions}"
            f'<rect width="{scene.width}" height="{scene.height}" fill="{scene.background}"/>'
            f'<rect y="{scene.floor}" width="{scene.width}" height="{max(0, scene.height - scene.floor)}" fill="{scene.ground}"/>'
            f'<ellipse {shadow} rx="{r * 0.9:.1f}" ry="{r * 0.16:.1f}" fill="#000000"/>'
            f'<g {move}><g {give}><g {turn}><g transform="{self.place}"><g{self.inherited}>{self.moving}</g></g></g>'
            f'<g transform="{self.place}"><g{self.inherited}>{self.lit}</g></g></g></g></svg>'
        )


def _squash(motion: Motion) -> list[tuple[float, float]]:
    """(time, how flat) through the whole animation: each impact presses, releases, stretches a little and settles."""
    out = [(0.0, 0.0)]
    for n, hit in enumerate(motion.impacts):
        until = motion.impacts[n + 1].t if n + 1 < len(motion.impacts) else motion.duration
        for at, amount in (
            (hit.t, 0.0),
            (hit.t + hit.seconds / 2, hit.squash),
            (hit.t + hit.seconds, 0.0),
            (hit.t + hit.seconds + 0.07, -0.3 * hit.squash),
            (hit.t + hit.seconds + 0.15, 0.0),
        ):
            if at < until:
                out.append((at, amount))
    return [*out, (motion.duration, 0.0)]


def _at(rows: list[tuple[float, ...]], t: float) -> list[float]:
    """The values at time `t`, straight lines between rows of (time, value...), as CSS plays them."""
    n = bisect.bisect_right([r[0] for r in rows], t)
    if n == 0 or n == len(rows):
        return list(rows[min(n, len(rows) - 1)][1:])
    a, z = rows[n - 1], rows[n]
    u = (t - a[0]) / (z[0] - a[0])
    return [p + u * (q - p) for p, q in zip(a[1:], z[1:], strict=True)]


def still(art: _Art, motion: Motion, squash: list[tuple[float, float]], t: float) -> str:
    """The stage at one moment, as a plain SVG: what a video frame is drawn from."""
    x, y, angle = _at(list(motion.keys), t)
    (amount,) = _at(list(squash), t)
    size, dark = art.shade(y)
    r = art.radius
    return art.document(
        "",
        f'transform="translate({x:.2f} {art.scene.floor}) scale({size:.3f})" opacity="{dark:.3f}"',
        f'transform="translate({x:.2f} {y:.2f})"',
        f'transform="translate(0 {r:.2f}) scale({1 + amount * 0.8:.3f} {1 - amount:.3f}) translate(0 {-r:.2f})"',
        f'transform="rotate({angle:.2f})"',
    )


def stills(drawing: str, scene: Scene, body: PhysicsBody, rig: Rig, motion: Motion, fps: int) -> Iterator[str]:
    if rig.hinge:
        for n in range(int(motion.duration * fps)):
            (angle,) = _at([(k[0], k[3]) for k in motion.keys], n / fps)
            yield _hung(drawing, rig.hinge, _swung(rig.hinge, angle))
        return
    art, squash = _Art(drawing, scene, body, rig), _squash(motion)
    for n in range(int(motion.duration * fps)):
        yield still(art, motion, squash, n / fps)


def _swung(hinge: Hinge, angle: float) -> str:
    """The SVG transform of a hanging part at `angle` degrees. Towards the viewer it is seen as shorter and, on the near
    side, a little bigger."""
    if not hinge.depth:
        move = f"rotate({angle:.2f})"
    else:
        a = math.radians(angle)
        near = 1 + 0.18 * math.sin(a)
        move = f"scale({near:.4f} {near * math.cos(a):.4f})"
    return f"translate({hinge.x:g} {hinge.y:g}) {move} translate({-hinge.x:g} {-hinge.y:g})"


def _hung(drawing: str, hinge: Hinge, transform: str, style: str = "") -> str:
    """The drawing itself with its hanging shapes, in their place in the drawing order, under `transform`."""
    ET.register_namespace("", SVG)
    root = ET.fromstring(drawing)  # noqa: S314 - a drawing this library stored
    _, shapes = _shapes(drawing)
    moving = {ET.tostring(e) for e in _split(shapes, hinge.moving)[1]}
    for n, shape in enumerate(list(root)):
        if ET.tostring(shape) in moving:
            group = ET.Element(f"{{{SVG}}}g", {"class": "etch-hung"} | ({"transform": transform} if transform else {}))
            root.remove(shape)
            group.append(shape)
            root.insert(n, group)
    text = ET.tostring(root, encoding="unicode")
    head = text.index(">") + 1
    return text[:head] + style + text[head:]


def compose(drawing: str, scene: Scene, body: PhysicsBody, rig: Rig, motion: Motion) -> str:
    if rig.hinge:
        h = rig.hinge

        # CSS turns about the pivot with `transform-origin`, so each key is only the turn or the foreshortening.
        def rule(angle: float) -> str:
            if not h.depth:
                return f"transform:rotate({angle}deg)"
            a = math.radians(angle)
            near = 1 + 0.18 * math.sin(a)
            return f"transform:scale({near:.4f},{near * math.cos(a):.4f})"

        total = motion.duration
        steps = "".join(f"{100 * k[0] / total:.3f}%{{{rule(k[3])}}}" for k in motion.keys)
        css = (
            f".etch-hung{{transform-origin:{h.x:g}px {h.y:g}px;animation:etch-swing {total}s linear infinite}}"
            f"@keyframes etch-swing{{{steps}100%{{{rule(motion.keys[-1][3])}}}}}"
            "@media (prefers-reduced-motion:reduce){.etch-hung{animation:none}}"
        )
        return _hung(drawing, h, "", f"<style>{css}</style>")
    art = _Art(drawing, scene, body, rig)
    total = motion.duration
    last = motion.keys[-1]

    def move(k: tuple[float, float, float, float]) -> str:
        return f"transform:translate({k[1]}px,{k[2]}px)"

    def turn(k: tuple[float, float, float, float]) -> str:
        return f"transform:rotate({k[3]}deg)"

    def shade(k: tuple[float, float, float, float]) -> str:
        size, dark = art.shade(k[2])
        return f"transform:translate({k[1]}px,{scene.floor}px) scale({size:.3f});opacity:{dark:.3f}"

    def give(amount: float) -> str:
        return (
            f"transform:translate(0px,{art.radius:.2f}px) scale({1 + amount * 0.8:.3f},{1 - amount:.3f})"
            f" translate(0px,{-art.radius:.2f}px)"
        )

    def rows(rule: Callable[[tuple[float, float, float, float]], str]) -> list[tuple[float, str]]:
        return [(k[0], rule(k)) for k in motion.keys] + [(total, rule(last))]

    frames = {
        "move": rows(move),
        "turn": rows(turn),
        "shade": rows(shade),
        "give": [(t, give(a)) for t, a in _squash(motion)],
    }
    at_rest = {"move": move(last), "turn": turn(last), "shade": shade(last), "give": give(0)}
    names = ",".join(f"#etch-{n}" for n in frames)
    css = "".join(
        f"#etch-{n}{{{at_rest[n]};animation:etch-{n} {total}s linear infinite}}"
        f"@keyframes etch-{n}{{{''.join(f'{100 * t / total:.3f}%{{{rule}}}' for t, rule in steps)}}}"
        for n, steps in frames.items()
    )
    css += f"@media (prefers-reduced-motion:reduce){{{names}{{animation:none}}}}"
    return art.document(
        f"<style>{css}</style>", 'id="etch-shade"', 'id="etch-move"', 'id="etch-give"', 'id="etch-turn"'
    )
