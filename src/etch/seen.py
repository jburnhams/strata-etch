"""What can be seen in a picture, as a vision model of strata-models says it, for apps that lay pictures side by side.

The picture for "dig" is a puppy digging, so beside a dog it is a second right answer to "which is the dog?" (the owner,
2027-01-01). Nothing said so: a concept says what a picture is for, and its description is written from the name alone.
So the model is shown the drawing and not told the name, and what it names is kept with the picture (`Shows.things`).
The model is named, unlike elsewhere: on 30 of these drawings (2027-01-01) Haiku named the main thing in 29, the role's
own local default in 6 and a larger local one in about two thirds.
Only a picture that is not for a noun is looked at (the owner, 2027-01-01): a dog's picture is of a dog, while an action
or a state has to be drawn on somebody. strata-taxonomy says which, by the concept's WordNet meaning. The words are machine-made and may be wrong either way; a person's answer (`etch shows ID --thing dog`) is never asked about again."""

import tempfile
from itertools import batched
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
MODEL = "claude-haiku-5-5-api"  # about a hundredth of a cent a picture
AT_ONCE = 100  # a low-priority call waits a minute or two in the batch queue, so many are asked together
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
    "This is a picture from a children's book. Which living things, foods and objects could a young child point to in "
    "it and name? Look carefully and name only what is really drawn. List the main one first, then any other that is "
    "drawn large enough to notice. Give each its plain everyday name in the singular, and add a second common name as "
    "another entry when a child may say either. Leave out parts of a thing, clothes being worn, colours, actions and "
    f"the background. At most {MOST}. Reply with only JSON."
)


class SeenResult(ApiModel):
    """What `build` did: pictures looked at now, ones the model gave nothing usable for, and approved ones left."""

    looked: int
    skipped: int
    remaining: int
    unknown: int  # approved pictures whose concept has no meaning in strata-taxonomy, so nobody can say: not looked at


def is_noun(meaning: str) -> bool | None:
    """Whether a WordNet meaning (`oewn-02141851-n`) is a noun's; None with no meaning."""
    return meaning.endswith("-n") if meaning else None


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


def _look(svgs: list[str], model: str, folder: str) -> list[list[str] | None]:
    """What is named in each drawing, in order; None for one with no usable answer."""
    items: list[dict[str, Any]] = []
    for n, svg in enumerate(svgs):
        path = Path(folder) / f"picture-{n}.png"
        path.write_bytes(library.render(svg, SIZE))
        # Room to think first: with 200 tokens the answer came back empty.
        items.append({"prompt": PROMPT, "image": str(path), "schema": _SCHEMA, "max_tokens": 1500, "temperature": 0.0})
    out: list[list[str] | None] = []
    for answer in models.run_many(ROLE, items, "etch", priority="low", model=model):
        out.append(None if isinstance(answer, models.JobFailed) else tidy(models.Answer.from_json(answer).json))
    return out


def _said(p: Picture) -> bool:
    return "things" in (p.shows or {})


def build(db: Session, *, limit: int | None = None, model: str = MODEL, every: bool = False) -> SeenResult:
    """Look at each approved picture that is not for a noun (`every`: of any) and nobody has looked at, `limit` at most, newest first: a picture just approved is
    the one an app is about to show. Kept `AT_ONCE` at a time, so a run that stops goes on from there. One the model
    gives no answer for is tried again next time. strata_python.clients.models.Unavailable when the service is down."""
    q = select(Picture, Concept).join(Concept, Picture.concept_id == Concept.id).where(Picture.status == "approved")
    unseen = [(p.id, is_noun(c.meaning)) for p, c in db.execute(q.order_by(Picture.id.desc())) if not _said(p)]
    todo = [picture_id for picture_id, noun in unseen if every or noun is False]
    unknown = 0 if every else sum(noun is None for _, noun in unseen)
    looked = skipped = 0
    for some in batched(todo[: None if limit is None else max(limit, 0)], AT_ONCE, strict=False):
        svgs = [db.get_one(Picture, picture_id).svg for picture_id in some]
        db.commit()  # the model may be queued for minutes, and Postgres ends a transaction left idle
        with tempfile.TemporaryDirectory(prefix="etch-seen-") as folder:
            answers = _look(svgs, model, folder)
        for picture_id, things in zip(some, answers, strict=True):
            if things is None:
                skipped += 1
                continue
            picture, _ = PICTURES.locked(db, picture_id)  # a person may have recorded a fact while the model looked
            picture.shows = {"things": things} | (picture.shows or {})
            db.commit()
            looked += 1
    return SeenResult(looked=looked, skipped=skipped, remaining=len(todo) - looked, unknown=unknown)


def unknown(db: Session) -> list[tuple[int, str]]:
    """Each approved picture's id and its concept's name where strata-taxonomy has no meaning for it, to add one."""
    q = select(Picture, Concept).join(Concept, Picture.concept_id == Concept.id).where(Picture.status == "approved")
    return [(p.id, c.name) for p, c in db.execute(q.order_by(Picture.id)) if is_noun(c.meaning) is None]


def named(db: Session) -> list[tuple[int, str, list[str]]]:
    """Each picture's id, its concept's name and what was seen in it, for a person to read through."""
    rows = db.execute(
        select(Picture, Concept)
        .join(Concept, Picture.concept_id == Concept.id)
        .where(Picture.status == "approved")
        .order_by(Picture.id)
    )
    return [(p.id, c.name, p.shows["things"]) for p, c in rows if p.shows and "things" in p.shows]
