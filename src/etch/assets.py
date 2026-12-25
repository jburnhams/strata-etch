"""Etch's pictures as a library of assets: finding one by name, searching, and deciding are strata-python's
(`strata_python.assets`), shared with strata-threedee's 3D models, so the same word means the same thing in both. Change the
rules there. What is Etch's own is here: a picture is in a look, and strata-agent hears what a person made of its drawing."""

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.referenced import ReferencedLibrary

from etch import settings
from etch.models import Concept, Look, Picture, PictureDecision
from etch.words import VOCABULARY


def _tell_agent(db: Session, picture: Picture, decision: PictureDecision) -> None:
    from etch import verdicts  # late: it reaches the drawing code, which finds pictures by name through this module

    verdicts.note(db, picture, decision)


# One picture is approved per concept, look and set of tags.
PICTURES = ReferencedLibrary(
    Concept,
    Picture,
    PictureDecision,
    VOCABULARY,
    noun="picture",
    slot=(Picture.look_id, Picture.tags),
    on_decision=_tell_agent,
)


def by_look(
    db: Session, look: str | None, fallback: str | None = None
) -> tuple[Callable[[Picture], bool], Callable[[Picture], bool]]:
    """What `PICTURES.best` and `find` prefer: a picture in the look asked for, and later one in `fallback`, or the default look."""
    ids = {name: i for i, name in db.execute(select(Look.id, Look.name))}
    asked, default = ids.get(look or ""), ids.get(fallback or settings.default_look())
    return lambda p: p.look_id == asked, lambda p: p.look_id == default


def resolve_concept(db: Session, name: str) -> Concept | None:
    """The concept a descriptive name means: by heading, name, plural or another name, never by a search word."""
    found = PICTURES.named(db, name)
    return found[0] if found else None


def concept_ids(db: Session, name: str) -> list[int]:
    """The ids of the rows a name means: more than one where two things Etch had were since found to be one."""
    found = PICTURES.named(db, name)
    return PICTURES.same(db, found[0]) if found else []
