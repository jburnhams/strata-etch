"""Pictures that move. Three things are kept apart, because each is shared differently:

- physics (`PhysicsBody`): how a thing behaves, linked to any number of its assets;
- a rig (`Rig`): where that body is in one picture's drawing, and which shapes stay with the light;
- an animation: one rigged picture in a `Scene`, run once in Rapier 2D (`web/render/bake.ts`, under node) and kept as
  keyframes and impact events, so nothing that plays it needs a physics engine.

The stored picture is never changed: the animated SVG is composed from it when asked for. Only one round body falling,
bouncing and rolling on a flat floor is baked today; joints and other shapes are not."""

import datetime
import json
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from pydantic import Field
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


class Squash(ApiModel):
    """How far it flattens on impact. Laid over the simulation, which is rigid."""

    per_metre_per_second: float = Field(default=0.085, ge=0, le=1)
    max: float = Field(default=0.3, ge=0, le=0.6)
    seconds: float = Field(default=0.13, gt=0, le=0.5)


class PhysicsBody(ApiModel):
    radius: float = Field(gt=0.005, le=5, description="metres")
    mass: float = Field(gt=0, le=1000, description="kilograms")
    friction: float = Field(default=0.6, ge=0, le=2)
    restitution: float = Field(default=0.8, ge=0, le=1, description="bounciness")
    linear_damping: float = Field(default=0.4, ge=0, le=10)
    angular_damping: float = Field(default=0.8, ge=0, le=10)
    squash: Squash | None = None


class Rig(ApiModel):
    """The body's circle in the drawing's own units, and the shapes that must not turn or squash with it being lit from
    one side: a top-level shape's `id`, or its place among the top-level shapes counting from 0 (`-1` is the last)."""

    x: float
    y: float
    radius: float = Field(gt=0)
    fixed: list[int | str] = Field(default_factory=list[int | str], max_length=50)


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
    _split(_shapes(picture.svg)[1], rig.fixed)
    picture.rig = rig.model_dump(mode="json")
    db.commit()
    return rig


def bake(scene: Scene, body: PhysicsBody) -> Motion:
    node = os.environ.get("ETCH_NODE") or shutil.which("node")
    if not node:
        raise RuntimeError("Animating needs Node: install it, or set ETCH_NODE to the node program.")
    if not BAKER.is_file():
        raise RuntimeError("The physics baker is not built: cd web && npm ci && npm run build:render")
    give = body.squash
    ask = {
        "scene": {
            **{k: getattr(scene, k) for k in ("floor", "gravity", "seconds", "x", "y", "vx", "vy", "spin")},
            "pixelsPerMetre": scene.pixels_per_metre,
        },
        "physics": {
            **{k: getattr(body, k) for k in ("radius", "mass", "friction", "restitution")},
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
        raise RuntimeError(f"The physics baker failed: {done.stderr.strip()[:500]}")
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


def svg(db: Session, animation_id: int) -> str:
    """The animation as one SVG that moves by itself (CSS keyframes), also when shown as an `<img>`."""
    row = _row(db, animation_id)
    out = _out(row)
    return compose(_picture(db, row.asset_id).svg, out.scene, out.physics, out.rig, out.motion)


def compose(drawing: str, scene: Scene, body: PhysicsBody, rig: Rig, motion: Motion) -> str:
    ET.register_namespace("", SVG)
    definitions, shapes = _shapes(drawing)
    moving, lit = _split(shapes, rig.fixed)

    def text(elements: list[ET.Element]) -> str:
        return "".join(ET.tostring(e, encoding="unicode").replace(f' xmlns="{SVG}"', "").strip() for e in elements)

    radius = body.radius * scene.pixels_per_metre
    scale = radius / rig.radius
    place = f"scale({scale:.5f}) translate({-rig.x:g} {-rig.y:g})"
    total = motion.duration
    last = motion.keys[-1]

    def percent(t: float) -> str:
        return f"{100 * t / total:.3f}%"

    def move(k: tuple[float, float, float, float]) -> str:
        return f"transform:translate({k[1]}px,{k[2]}px)"

    def turn(k: tuple[float, float, float, float]) -> str:
        return f"transform:rotate({k[3]}deg)"

    def shade(k: tuple[float, float, float, float]) -> str:
        high = max(0.0, scene.floor - k[2] - radius) / scene.floor
        return f"transform:translate({k[1]}px,{scene.floor}px) scale({1 - 0.6 * high:.3f});opacity:{0.3 * (1 - 0.8 * high):.3f}"

    def give(amount: float) -> str:
        return (
            f"transform:translate(0px,{radius:.2f}px) scale({1 + amount * 0.8:.3f},{1 - amount:.3f})"
            f" translate(0px,{-radius:.2f}px)"
        )

    squash = [(0.0, 0.0)]
    for n, hit in enumerate(motion.impacts):
        until = motion.impacts[n + 1].t if n + 1 < len(motion.impacts) else total
        for at, amount in (
            (hit.t, 0.0),
            (hit.t + hit.seconds / 2, hit.squash),
            (hit.t + hit.seconds, 0.0),
            (hit.t + hit.seconds + 0.07, -0.3 * hit.squash),
            (hit.t + hit.seconds + 0.15, 0.0),
        ):
            if at < until:
                squash.append((at, amount))
    squash.append((total, 0.0))

    frames = {
        "move": [(percent(k[0]), move(k)) for k in motion.keys] + [("100%", move(last))],
        "turn": [(percent(k[0]), turn(k)) for k in motion.keys] + [("100%", turn(last))],
        "shade": [(percent(k[0]), shade(k)) for k in motion.keys] + [("100%", shade(last))],
        "give": [(percent(t), give(a)) for t, a in squash],
    }
    at_rest = {"move": move(last), "turn": turn(last), "shade": shade(last), "give": give(0)}
    names = ",".join(f"#etch-{n}" for n in frames)
    style = "".join(
        f"#etch-{n}{{{at_rest[n]};animation:etch-{n} {total}s linear infinite}}"
        f"@keyframes etch-{n}{{{''.join(f'{at}{{{rule}}}' for at, rule in rows)}}}"
        for n, rows in frames.items()
    )
    style += f"@media (prefers-reduced-motion:reduce){{{names}{{animation:none}}}}"
    inherited = ET.fromstring(drawing)  # noqa: S314 - a drawing this library stored
    font = inherited.get("font-family")
    family = f' font-family="{font}"' if font else ""
    return (
        f'<svg xmlns="{SVG}" viewBox="0 0 {scene.width} {scene.height}" width="{scene.width}" height="{scene.height}"{family}>'
        f"<style>{style}</style>{text(definitions)}"
        f'<rect width="{scene.width}" height="{scene.height}" fill="{scene.background}"/>'
        f'<rect y="{scene.floor}" width="{scene.width}" height="{max(0, scene.height - scene.floor)}" fill="{scene.ground}"/>'
        f'<ellipse id="etch-shade" rx="{radius * 0.9:.1f}" ry="{radius * 0.16:.1f}" fill="#000000"/>'
        f'<g id="etch-move"><g id="etch-give"><g id="etch-turn"><g transform="{place}">{text(moving)}</g></g>'
        f'<g transform="{place}">{text(lit)}</g></g></g></svg>'
    )
