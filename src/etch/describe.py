"""A one-line description of each concept, written by a model of strata-models' `free` group.

strata-models' `picture-match` eval matched names to concepts on text that included such a description (two other names
and one plain sentence on what the picture shows), and it is what made the name match usable; so Etch stores one per
concept and embeds it with the rest of the concept's text (`embeddings.concept_text`). The group, not a model id, is
asked for, so whichever free model is up answers. The wording is machine-written and not checked by a person."""

import json
import re
from typing import cast

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import models
from strata_python.contracts import ApiModel

from etch.embeddings import APP
from etch.models import Concept
from etch.words import VOCABULARY

GROUP = "free"
BATCH = 40
MAX_DESCRIPTION = 300


class DescribeResult(ApiModel):
    """What `build` did: concepts given a description now, concepts the model gave nothing usable for, and concepts
    still without one afterwards."""

    described: int
    skipped: int
    remaining: int


def _label(c: Concept) -> str:
    return c.heading or c.name


def _prompt(concepts: list[Concept]) -> str:
    return (
        "For each picture name below, write one plain sentence describing what a picture of it shows, without using "
        "the name itself. Describe only the thing: its shape, parts and colours, with no scenery, setting, holder or "
        "action the name does not include. Reply with only JSON: an object keyed by the exact name, each value a string.\n\n"
    ) + "\n".join(f"- {_label(c)}" for c in concepts)


def _parse(text: str) -> dict[str, str]:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        data: object = json.loads(m.group(0))
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    found = cast("dict[object, object]", data)
    return {str(k): " ".join(v.split()) for k, v in found.items() if isinstance(v, str) and v.strip()}


def build(db: Session, *, everything: bool = False, limit: int | None = None) -> DescribeResult:
    """Describe the concepts that have no description yet (all of them with `everything`), `limit` at most.
    A concept the model leaves out, or answers with something over `MAX_DESCRIPTION` characters, stays without one
    and is tried again next time. strata_python.clients.models.Unavailable when the service is down."""
    todo = [c for c in db.scalars(select(Concept).order_by(Concept.id)) if everything or not c.description]
    if limit is not None:
        todo = todo[: max(limit, 0)]
    described = skipped = 0
    for i in range(0, len(todo), BATCH):
        batch = todo[i : i + BATCH]
        answer = models.ChatAnswer.from_json(
            models.chat(
                [{"role": "user", "content": _prompt(batch)}], APP, model=GROUP, max_tokens=6000, priority="low"
            )
        )
        got = _parse(answer.text)
        for c in batch:
            text = got.get(_label(c), "")
            if text and len(text) <= MAX_DESCRIPTION:
                VOCABULARY.learn(VOCABULARY.client.change_concept(c.said.id, description=text))
                described += 1
            else:
                skipped += 1
        db.commit()
    remaining = len([1 for c in db.scalars(select(Concept)) if not c.description])
    return DescribeResult(described=described, skipped=skipped, remaining=remaining)
