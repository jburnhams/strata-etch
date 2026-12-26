"""What a picture has besides its drawing, for narrowing the library: parts that move, colours that can be changed, an
animation, a sound, physics. Rejected work does not count."""

from collections.abc import Callable, Mapping
from typing import Any, Literal

from sqlalchemy import ColumnElement, Select, func, not_, or_, select
from sqlalchemy.orm import Session

from etch.models import Animation, PartTags, PhysicsLink, Picture, Sound

Answer = Literal["yes", "no"]


def _moving(db: Session) -> ColumnElement[bool]:
    # The newest set that was not rejected, read here because JSON is queried differently by each database.
    newest = select(func.max(PartTags.id)).where(PartTags.status != "rejected").group_by(PartTags.asset_id)
    rows = db.execute(select(PartTags.asset_id, PartTags.tags).where(PartTags.id.in_(newest)))
    still = ("body", "attached", "still")
    return Picture.id.in_([i for i, said in rows if any(p["moves"] not in still for p in said["parts"])])


def _sound(_: Session) -> ColumnElement[bool]:
    heard = Sound.status != "rejected"
    return or_(
        Picture.id.in_(select(Sound.asset_id).where(heard, Sound.asset_id.is_not(None))),
        Picture.concept_id.in_(select(Sound.concept_id).where(heard, Sound.asset_id.is_(None))),
    )


FEATURES: dict[str, Callable[[Session], ColumnElement[bool]]] = {
    "moving": _moving,
    "recolour": lambda _: Picture.parts.is_not(None),
    "animated": lambda _: Picture.id.in_(select(Animation.asset_id).where(Animation.status != "rejected")),
    "sound": _sound,
    "physics": lambda _: Picture.id.in_(select(PhysicsLink.asset_id)),
}


def narrow[T: tuple[Any, ...]](db: Session, stmt: Select[T], having: Mapping[str, Answer | None]) -> Select[T]:
    for name, answer in having.items():
        if answer is not None:
            test = FEATURES[name](db)
            stmt = stmt.where(test if answer == "yes" else not_(test))
    return stmt
