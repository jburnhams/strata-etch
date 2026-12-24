"""Etch's pictures as a library of assets: finding one by name, searching, and deciding are strata-python's
(`strata_python.assets`), shared with strata-threedee's 3D models, so the same word means the same thing in both. Change the
rules there. What is Etch's own is here: a picture is in a look, and strata-agent hears what a person made of its drawing."""

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.store import AssetLibrary

from etch import settings
from etch.models import Concept, ConceptAlias, Look, Picture, PictureDecision


def _tell_agent(db: Session, picture: Picture, decision: PictureDecision) -> None:
    from etch import verdicts  # late: it reaches the drawing code, which finds pictures by name through this module

    verdicts.note(db, picture, decision)


# One picture is approved per concept, look and set of tags.
PICTURES = AssetLibrary(
    Concept,
    ConceptAlias,
    Picture,
    PictureDecision,
    noun="picture",
    slot=(Picture.look_id, Picture.tags),
    on_decision=_tell_agent,
)


def by_look(db: Session, look: str | None) -> tuple[Callable[[Picture], bool], Callable[[Picture], bool]]:
    """What `PICTURES.best` and `find` prefer: a picture in the look asked for, and later one in the default look."""
    ids = {name: i for i, name in db.execute(select(Look.id, Look.name))}
    asked, default = ids.get(look or ""), ids.get(settings.default_look())
    return lambda p: p.look_id == asked, lambda p: p.look_id == default


def resolve_concept(db: Session, name: str) -> Concept | None:
    """The concept a descriptive name means: by heading, name, plural or another name, never by a search word."""
    found = PICTURES.named(db, name)
    return found[0] if found else None
