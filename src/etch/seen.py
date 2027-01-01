"""What can be seen in a picture, as a vision model of strata-models says it, for apps that lay pictures side by side.

The picture for "dig" is a puppy digging, so beside a dog it is a second right answer to "which is the dog?" (the owner,
2027-01-01). Nothing said so: a concept says what a picture is for, and its description is written from the name alone.
So the model is shown the drawing and not told the name, and what it names is kept with the picture (`Shows.things`).
The role is asked for, not a model id, and its default runs on the owner's own machine. The words are machine-made and
may be wrong either way; a person's answer (`etch shows ID --thing dog`) is never asked about again."""

import tempfile
from pathlib import Path
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import models
from strata_python.contracts import ApiModel

from etch import library
from etch.assets import PICTURES
from etch.models import Concept, Picture

ROLE = "vision-language"
SIZE = 384  # pixels: enough to tell a fox from a dog, and quick
MOST = 6  # a scene of more is a list of its background
_LONGEST = 30  # characters: a name, not a description
_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"things": {"type": "array", "items": {"type": "string"}, "maxItems": MOST}},
    "required": ["things"],
    "additionalProperties": False,
}
PROMPT = (
    "This is a picture from a children's book. Which animals, people, foods and objects could a four-year-old point to "
    "in it and name? List the main one first, then any other that is drawn large enough to notice. Give each its plain "
    "everyday name in the singular, and a second common name for it as another entry when a child may say either (dog, "
    "puppy). Leave out parts of a thing (leg, tail, wheel), clothes being worn, colours, actions and the background. "
    f"At most {MOST}. Reply with only JSON."
)


class SeenResult(ApiModel):
    """What `build` did: pictures looked at now, ones the model gave nothing usable for, and approved ones left."""

    looked: int
    skipped: int
    remaining: int


def tidy(said: object) -> list[str] | None:
    """The names in an answer, each once, as a word list writes them; None when it is not an answer, or names things
    and none of them can be used."""
    things = cast("dict[str, object]", said).get("things") if isinstance(said, dict) else None
    if not isinstance(things, list):
        return None
    out: list[str] = []
    for thing in cast("list[object]", things):
        name = " ".join(str(thing).lower().split()).strip(" .")
        for article in ("a ", "an ", "the ", "some "):
            name = name.removeprefix(article)
        if name and len(name) <= _LONGEST and name not in out:
            out.append(name)
    return out[:MOST] if out or not things else None


def _look(svg: str, folder: str) -> list[str] | None:
    path = Path(folder) / "picture.png"
    path.write_bytes(library.render(svg, SIZE))
    answer = models.Answer.from_json(
        models.ask(
            PROMPT,
            app="etch",
            role=ROLE,
            priority="low",
            image=str(path),
            schema=_SCHEMA,
            max_tokens=200,
            temperature=0.0,
        )
    )
    return tidy(answer.json)


def build(db: Session, *, limit: int | None = None) -> SeenResult:
    """Look at each approved picture nobody has looked at, `limit` at most, newest first: a picture just approved is
    the one an app is about to show. Kept one by one, so a run that stops goes on from there. One the model gives no
    answer for is tried again next time. strata_python.clients.models.Unavailable when the service is down."""
    todo = [
        p.id
        for p in db.scalars(select(Picture).where(Picture.status == "approved").order_by(Picture.id.desc()))
        if "things" not in (p.shows or {})
    ]
    looked = skipped = 0
    with tempfile.TemporaryDirectory(prefix="etch-seen-") as folder:
        for picture_id in todo[: None if limit is None else max(limit, 0)]:
            svg = db.get_one(Picture, picture_id).svg
            db.commit()  # the model may be queued for minutes, and Postgres ends a transaction left idle
            things = _look(svg, folder)
            if things is None:
                skipped += 1
                continue
            picture, _ = PICTURES.locked(db, picture_id)  # a person may have recorded a fact while the model looked
            picture.shows = {"things": things} | (picture.shows or {})
            db.commit()
            looked += 1
    return SeenResult(looked=looked, skipped=skipped, remaining=len(todo) - looked)


def named(db: Session) -> list[tuple[int, str, list[str]]]:
    """Each picture's id, its concept's name and what was seen in it, for a person to read through."""
    rows = db.execute(
        select(Picture, Concept)
        .join(Concept, Picture.concept_id == Concept.id)
        .where(Picture.status == "approved")
        .order_by(Picture.id)
    )
    return [(p.id, c.name, p.shows["things"]) for p, c in rows if p.shows and "things" in p.shows]
