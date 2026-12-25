"""What a shared list of words has that no approved picture shows. The words are strata-taxonomy's (`words.py`)."""

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.store import NOT_NAMES
from strata_python.clients.taxonomy import WordList
from strata_python.clients.taxonomy import missing as items_missing
from strata_python.contracts import ApiModel

from etch.models import Concept, Picture

KEY_CONCEPTS = "key-concepts"  # strata-taxonomy's list of what a picture or model library should be able to show


class MissingItem(ApiModel):
    word: str
    group: str
    level: int  # 1 for the words young children meet most, 3 for the least; 0 when the list does not say
    meaning: str
    definition: str


class MissingResult(ApiModel):
    word_list: str
    version: str
    wanted: int
    missing: list[MissingItem]


def missing(db: Session, wanted: WordList, *, group: str = "", level: int = 0) -> MissingResult:
    """What is on the list that no approved picture shows, in the list's order; `level` leaves out the rarer words.
    Compared by meaning first, so an `ewe` answers for a sheep, and nothing here is changed."""
    items = [
        i
        for i in wanted.items
        if (not group or i.fields.get("group") == group) and (not level or int(i.fields.get("level", 0)) <= level)
    ]
    shown = select(Picture.concept_id).where(Picture.status == "approved")
    held = [c.said for c in db.scalars(select(Concept).where(Concept.id.in_(shown)))]
    names: dict[str, str | None] = {}
    for c in held:
        names |= {n.text.lower(): c.meaning or None for n in c.names if n.source not in NOT_NAMES}
    for c in held:  # after the other names, since a concept's own name wins over another's alias
        names |= {n.lower(): c.meaning or None for n in (c.plural, c.heading, c.name) if n}
    gaps = items_missing(items, meanings={c.meaning for c in held if c.meaning}, names=names)
    return MissingResult(
        word_list=wanted.name,
        version=wanted.version,
        wanted=len(items),
        missing=[
            MissingItem(
                word=i.label,
                group=i.fields.get("group", ""),
                level=int(i.fields.get("level", 0)),
                meaning=i.meaning or "",
                definition=wanted.meanings[i.meaning].definition if i.meaning and i.meaning in wanted.meanings else "",
            )
            for i in gaps
        ],
    )
