"""Everything waiting for a person's approval, one queue for each kind of thing. A new kind is one `Kind` added to
`KINDS`: how many wait, the next few, and what approving or rejecting one does. The review screen draws any kind from
`ReviewItem` alone, so a kind whose preview is a picture, a model or a sound needs no web change."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel, Page

from etch import animation, library, materials, sounds, tags, verdicts
from etch.materials import MaterialLook
from etch.models import Animation, Concept, Model, Pack, PartTags, Picture, Sound
from etch.solid import library as solid

Preview = Literal["image", "model", "audio", "material"]
Action = Literal["approve", "reject"]


class ReviewKind(ApiModel):
    kind: str
    label: str
    waiting: int


class ReviewItem(ApiModel):
    id: int
    title: str
    detail: str
    preview: Preview
    src: str  # an API path: the picture or animation, the model's file, or the sound
    link: str  # the screen with everything about it


class ReviewIn(ApiModel):
    action: Action
    note: str = ""
    reason: verdicts.Reason = ""


@dataclass(frozen=True)
class Kind:
    label: str
    waiting: Callable[[Session], int]
    queue: Callable[[Session, int, int], list[ReviewItem]]  # ids above the first number, oldest first
    decide: Callable[[Session, int, ReviewIn], object]


def _name(db: Session, concept_id: int) -> str:
    concept = db.get(Concept, concept_id)
    return concept.name if concept else "unnamed"


def _picture_name(db: Session, picture_id: int) -> str:
    picture = db.get(Picture, picture_id)
    return _name(db, picture.concept_id) if picture else "unnamed"


# The newest set of a picture's parts is the one in question: a person's change is saved as a new set, and the one it
# replaced no longer waits for anything.
def _newest_tags():
    return PartTags.id.in_(select(func.max(PartTags.id)).group_by(PartTags.asset_id))


def _tags_waiting(db: Session) -> int:
    return db.scalar(select(func.count(PartTags.id)).where(_newest_tags(), PartTags.status == "candidate")) or 0


def _moves(row: PartTags) -> str:
    moving = [p for p in tags.Tags.model_validate(row.tags).parts if p.moves not in ("body", "attached", "still")]
    said = ", ".join(f"{p.name} ({p.moves})" for p in moving)
    return f"{said or 'Nothing moves'}. Proposed by {row.source}."


def _tags_queue(db: Session, after: int, limit: int) -> list[ReviewItem]:
    query = select(PartTags).where(_newest_tags(), PartTags.status == "candidate", PartTags.id > after)
    return [
        ReviewItem(
            id=row.id,
            title=_picture_name(db, row.asset_id),
            detail=_moves(row),
            preview="image",
            src=f"/api/tags/{row.id}/svg",
            link=f"/pictures/{row.asset_id}/parts",
        )
        for row in db.scalars(query.order_by(PartTags.id).limit(limit))
    ]


def _tags_decide(db: Session, tags_id: int, ask: ReviewIn) -> object:
    return tags.set_status(db, tags_id, "approved" if ask.action == "approve" else "rejected", ask.note)


def _animations_waiting(db: Session) -> int:
    return db.scalar(select(func.count(Animation.id)).where(Animation.status == "candidate")) or 0


def _animations_queue(db: Session, after: int, limit: int) -> list[ReviewItem]:
    query = select(Animation).where(Animation.status == "candidate", Animation.id > after)
    return [
        ReviewItem(
            id=row.id,
            title=row.name,
            detail=f"{_picture_name(db, row.asset_id)}, moved by {row.engine}.",
            preview="image",
            src=f"/api/animations/{row.id}/svg",
            link=f"/pictures/{row.asset_id}",
        )
        for row in db.scalars(query.order_by(Animation.id).limit(limit))
    ]


def _animations_decide(db: Session, animation_id: int, ask: ReviewIn) -> object:
    return animation.set_status(db, animation_id, "approved" if ask.action == "approve" else "rejected", ask.note)


def _models_waiting(db: Session) -> int:
    return db.scalar(select(func.count(Model.id)).where(Model.status == "candidate")) or 0


def _models_queue(db: Session, after: int, limit: int) -> list[ReviewItem]:
    query = (
        select(Model, Pack).join(Pack, Pack.id == Model.pack_id).where(Model.status == "candidate", Model.id > after)
    )
    return [
        ReviewItem(
            id=m.id,
            title=" ".join(filter(None, (_name(db, m.concept_id), m.tags))),
            detail=f"{p.title} by {m.author}.",
            preview="model",
            src=f"/api/models/{m.id}/model.glb",
            link=f"/models/{m.id}",
        )
        for m, p in db.execute(query.order_by(Model.id).limit(limit))
    ]


def _models_decide(db: Session, model_id: int, ask: ReviewIn) -> object:
    return solid.decide(db, model_id, ask.action, ask.note)


def _sounds_waiting(db: Session) -> int:
    return db.scalar(select(func.count(Sound.id)).where(Sound.status == "candidate")) or 0


def _sounds_queue(db: Session, after: int, limit: int) -> list[ReviewItem]:
    query = select(Sound).where(Sound.status == "candidate", Sound.id > after)
    return [
        ReviewItem(
            id=s.id,
            title=f"{_name(db, s.concept_id)}: {s.action}",
            detail=f"{s.source} ({s.licence})",
            preview="audio",
            src=f"/api/sounds/{s.id}.wav",
            link=f"/sounds/{s.id}",
        )
        for s in db.scalars(query.order_by(Sound.id).limit(limit))
    ]


def _sounds_decide(db: Session, sound_id: int, ask: ReviewIn) -> object:
    if ask.action == "approve":
        return sounds.approve(db, sound_id, ask.note)
    return sounds.reject(db, sound_id, ask.reason, ask.note)


def _materials_waiting(db: Session) -> int:
    return db.scalar(select(func.count(MaterialLook.id)).where(MaterialLook.status == "candidate")) or 0


def _materials_queue(db: Session, after: int, limit: int) -> list[ReviewItem]:
    waiting = sorted((o for o in materials.listed(db, "candidate") if o.id > after), key=lambda o: o.id)
    return [
        ReviewItem(
            id=o.id,
            title=o.variant or o.name,
            detail=f"{o.family}: {o.colour}, metal {o.metallic:g}, roughness {o.roughness:g}"
            f"{', textured' if o.textured else ''}.",
            preview="material",
            src=f"/api/materials/{o.id}/swatch.glb",
            link=f"/materials/{o.id}",
        )
        for o in waiting[:limit]
    ]


def _materials_decide(db: Session, look_id: int, ask: ReviewIn) -> object:
    return materials.set_status(db, look_id, "approved" if ask.action == "approve" else "rejected")


# Pictures are reviewed on their own panel (the brief, the check, the drawing run), so only the count is read here.
def _pictures_waiting(db: Session) -> int:
    return db.scalar(select(func.count(Picture.id)).where(Picture.status == "candidate")) or 0


def _pictures_queue(db: Session, after: int, limit: int) -> list[ReviewItem]:
    query = select(Picture).where(Picture.status == "candidate", Picture.id > after)
    return [
        ReviewItem(
            id=p.id,
            title=_name(db, p.concept_id),
            detail=p.source_ref,
            preview="image",
            src=f"/api/pictures/{p.id}/svg",
            link=f"/pictures/{p.id}",
        )
        for p in db.scalars(query.order_by(Picture.id).limit(limit))
    ]


def _pictures_decide(db: Session, picture_id: int, ask: ReviewIn) -> object:
    if ask.action == "approve":
        return library.set_status(db, picture_id, "approved")
    return library.reject_picture(db, picture_id, ask.note, ask.reason)


KINDS: dict[str, Kind] = {
    "pictures": Kind("Pictures", _pictures_waiting, _pictures_queue, _pictures_decide),
    "parts": Kind("Moving parts", _tags_waiting, _tags_queue, _tags_decide),
    "animations": Kind("Animations", _animations_waiting, _animations_queue, _animations_decide),
    "models": Kind("3D models", _models_waiting, _models_queue, _models_decide),
    "materials": Kind("Materials", _materials_waiting, _materials_queue, _materials_decide),
    "sounds": Kind("Sounds", _sounds_waiting, _sounds_queue, _sounds_decide),
}


def _kind(name: str) -> Kind:
    if name not in KINDS:
        raise KeyError(f"Nothing called {name!r} is reviewed here.")
    return KINDS[name]


def kinds(db: Session) -> list[ReviewKind]:
    return [ReviewKind(kind=name, label=k.label, waiting=k.waiting(db)) for name, k in KINDS.items()]


def queue(db: Session, name: str, after: int | None, limit: int) -> Page[ReviewItem]:
    found = _kind(name).queue(db, after or 0, limit + 1)
    more = len(found) > limit
    return Page[ReviewItem](items=found[:limit], next=str(found[limit - 1].id) if more else None)


def decide(db: Session, name: str, item_id: int, ask: ReviewIn) -> None:
    _kind(name).decide(db, item_id, ask)
