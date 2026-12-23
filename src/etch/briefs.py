"""Diagram briefs as Etch specs: strata-agent's diagram corpus (`docs/diagram-briefs/corpus`) and any other directory of
`DiagramBrief` JSON files become `diagram:<title>` concepts, each with its first `PictureSpec`, ready for `etch draw`.

A brief maps onto a spec like this: its elements, labels and canvas size carry over as they are; each relation becomes a
sentence ("nucleus is left of vacuole", the forms strata-agent also checks with code), each requirement a further sentence the
judge checks; the judge's own `spec.intent` is the alt text (else the title). The brief's palette and background are not
carried: the look supplies them. A brief that does not fit the bounds strata-agent accepts (40 elements, 40 labels, 80
relations in all, requirements counting as relations, and at least one) is left out and named, never trimmed."""

import json
from pathlib import Path
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch.models import PictureSpecRecord
from etch.specs import PictureSpec, named_concept, save_spec

MAX_ELEMENTS = 40
MAX_LABELS = 40
MAX_RELATIONS = 80
PHRASES = {
    "left_of": "is left of",
    "right_of": "is right of",
    "above": "is above",
    "below": "is below",
    "inside": "is inside",
    "overlaps": "overlaps",
    "apart": "does not touch",
    "same_row": "is level with (same row as)",
    "same_column": "is in line with (same column as)",
}


class BriefsResult(ApiModel):
    """Concepts given a spec now, concepts that already had one (left alone) and briefs left out, with why."""

    saved: list[str]
    already_there: list[str]
    skipped: list[str]


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _dicts(value: Any) -> list[dict[str, Any]]:
    return (
        [cast("dict[str, Any]", x) for x in cast("list[Any]", value) if isinstance(x, dict)]
        if isinstance(value, list)
        else []
    )


def _dict(value: Any) -> dict[str, Any]:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _strings(value: Any) -> list[str]:
    return [_text(x) for x in cast("list[Any]", value) if _text(x)] if isinstance(value, list) else []


def to_spec(brief: dict[str, Any]) -> PictureSpec:
    """The spec of one brief. ValueError saying why when it does not fit."""
    elements = [{"id": _text(e.get("id")), "what": _text(e.get("what"))} for e in _dicts(brief.get("elements"))]
    relations: list[str] = []
    for r in _dicts(brief.get("relations")):
        phrase = PHRASES.get(str(r.get("relation")))
        if phrase is None:
            raise ValueError(f"it has an unknown relation {r.get('relation')!r}")
        relations.append(f"{_text(r.get('a'))} {phrase} {_text(r.get('b'))}")
    relations += _strings(brief.get("requirements"))
    labels = _strings(brief.get("labels"))
    if not elements:
        raise ValueError("it has no elements")
    if not relations:
        raise ValueError("it has no relations or requirements")
    if len(elements) > MAX_ELEMENTS or len(labels) > MAX_LABELS or len(relations) > MAX_RELATIONS:
        raise ValueError(
            f"it is too big for Etch ({len(elements)} elements, {len(labels)} labels, {len(relations)} relations)"
        )
    intent = _text(_dict(brief.get("spec")).get("intent")) or _text(brief.get("title"))
    return PictureSpec(
        kind="diagram",
        elements=elements,
        relations=relations,
        labels=labels,
        canvas={"width": int(brief.get("width") or 800), "height": int(brief.get("height") or 600)},
        alt=intent,
    )


def import_briefs(db: Session, source: Path) -> BriefsResult:
    """Give every brief in a file or directory a `diagram:<title>` concept and its spec. A concept that already has a spec
    is left alone, so running it again changes nothing. FileNotFoundError / ValueError for an unusable `source`."""
    files = sorted(source.glob("*.json")) if source.is_dir() else [source]
    if not source.exists() or not files:
        raise FileNotFoundError(f"There are no brief files at {source}.")
    result = BriefsResult(saved=[], already_there=[], skipped=[])
    seen: set[str] = set()
    for f in files:
        try:
            raw: Any = json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            result.skipped.append(f"{f.name}: not JSON ({e})")
            continue
        brief = _dict(raw)
        if "elements" not in brief:  # the corpus's index.json is a list
            continue
        title = _text(brief.get("title")).lower()
        if not title:
            result.skipped.append(f"{f.name}: it has no title")
            continue
        name = f"diagram:{title}"
        if name in seen:
            result.skipped.append(f"{f.name}: another brief in this run already has the title {title!r}")
            continue
        seen.add(name)
        try:
            spec = to_spec(brief)
        except ValueError as e:
            result.skipped.append(f"{f.name}: {e}")
            continue
        concept = named_concept(db, name)
        if concept is not None and db.scalar(
            select(PictureSpecRecord.id).where(PictureSpecRecord.concept_id == concept.id)
        ):
            result.already_there.append(name)
            continue
        try:
            save_spec(db, name, spec)
        except ValueError as e:  # a name merged into another concept as one view of it
            result.skipped.append(f"{f.name}: {e}")
            continue
        result.saved.append(name)
    return result
