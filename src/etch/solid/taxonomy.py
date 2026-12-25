"""What the shared list of key concepts has that no model here shows. The words are strata-taxonomy's (`library.py`)."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.store import NOT_NAMES
from strata_python.clients.taxonomy import ListItem, WordList
from strata_python.clients.taxonomy import missing as items_missing

from etch.models import Concept, Model
from etch.solid.library import MODELS

KEY_CONCEPTS = "key-concepts"  # strata-taxonomy's list of what a picture or model library should be able to show
NOT_SOLID = ("actions", "describing", "weather")  # its groups that no single model could show


def missing(db: Session, wanted: WordList, groups: Sequence[str] = ()) -> tuple[int, tuple[ListItem, ...]]:
    """How many things on the list a model could show, and those that no approved model does. Compared by meaning first.
    With `groups`, only those."""
    of = [i.fields.get("group", "") for i in wanted.items]
    items = [i for i, g in zip(wanted.items, of, strict=True) if (g in groups if groups else g not in NOT_SOLID)]
    shown = select(Concept).where(Concept.id.in_(select(Model.concept_id).where(Model.status == "approved")))
    held = [MODELS.of(row) for row in db.scalars(shown)]
    names: dict[str, str | None] = {}
    for c in held:
        names |= {n.text.lower(): c.meaning or None for n in c.names if n.source not in NOT_NAMES}
    names |= {c.name.lower(): c.meaning or None for c in held}  # its own name wins over another's alias
    return len(items), items_missing(items, meanings={c.meaning for c in held if c.meaning}, names=names)
