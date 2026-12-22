"""Finding a concept by meaning: the text of each concept embedded by strata-models' `text-embed` role, and the nearest
concepts to a name (docs/design.md §4, the text half; the picture half, CLIP, is not built).

Which model and which distance count as "close" are for strata-models' `picture-match` eval to decide, and it has not
been run (no eval measures name to picture matching today). So nothing here picks a model: the service's default is
used, the model is read back from what it answered and stored with every vector, and the query is made by the model of
the rows it searches, never by whatever the default is now (vectors of two models are not comparable). The one number,
`close_distance`, is 0.35, the distance that eval fitted, checked on the live library; it only marks a match `close`, and a match
carries its distance so a caller can judge for itself.

A concept's text is its heading (else name), plural, subject group (else category), tags and description: the definition and aliases the design wants come with the
taxonomy, and `build` re-embeds a concept whose text has changed, so they will arrive without a new mechanism."""

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import models
from strata_python.contracts import ApiModel
from strata_python.db.vectors import nearest

from etch import settings
from etch.models import Concept, ConceptEmbedding
from etch.requests import best_picture_id

APP = "etch"  # the app name strata-models books its work under
MAX_QUERY = 120


class BuildResult(ApiModel):
    """What `build` did: concepts embedded now, concepts already up to date, and the model that made the vectors."""

    embedded: int
    up_to_date: int
    model: str | None


class Match(ApiModel):
    """A concept near a name. `distance` is cosine distance (0 the same direction, up to 2); `close` says it is within the
    `close_distance` setting; `picture_id` is the approved picture a request for its name (in no look in particular) would be answered with, if any."""

    concept_id: int
    name: str
    category: str
    distance: float
    close: bool
    picture_id: int | None


def concept_text(c: Concept) -> str:
    """What is embedded for a concept: the words a person would use for it, in a fixed order."""
    return "; ".join(
        part
        for part in (
            c.heading or c.name,
            c.plural,
            c.subject_group or c.category,
            " ".join(c.tags.split()),
            c.description,
        )
        if part
    )


def build(db: Session, *, everything: bool = False, model: str | None = None) -> BuildResult:
    """Embed the concepts that have no vector yet or whose text has changed (all of them with `everything`, which is how a
    new default model is adopted when nothing else changed: the service's default is only seen when something is embedded,
    so with nothing stale this returns without asking it). Once a call does embed, and the default has moved, it embeds
    the rest too in the same call, so the table never mixes spaces.
    `model` pins one model; else the service's default. strata_python.clients.models.Unavailable when the service is down."""
    concepts = list(db.scalars(select(Concept).order_by(Concept.id)))
    held = {e.concept_id: e for e in db.scalars(select(ConceptEmbedding))}
    texts = {c.id: concept_text(c) for c in concepts}
    stale = [
        c
        for c in concepts
        if everything or c.id not in held or held[c.id].text != texts[c.id] or (model and held[c.id].model != model)
    ]
    if not stale:
        return BuildResult(embedded=0, up_to_date=len(concepts), model=_held_model(db))
    made = models.embed_text([texts[c.id] for c in stale], APP, model=model, priority="low")
    _store(db, held, stale, texts, made)
    # The default moved under a partial build: the concepts left alone are in the old model's space, and a table of two
    # models cannot be searched. Embed the rest by the model the service just answered with (pinned, so it cannot move again).
    rest = [c for c in concepts if c not in stale and held[c.id].model != made.model]
    if rest:
        again = models.embed_text([texts[c.id] for c in rest], APP, model=made.model, priority="low")
        _store(db, held, rest, texts, again)
        stale = [*stale, *rest]
    db.commit()
    return BuildResult(embedded=len(stale), up_to_date=len(concepts) - len(stale), model=made.model)


def _store(
    db: Session,
    held: dict[int, ConceptEmbedding],
    concepts: list[Concept],
    texts: dict[int, str],
    made: models.TextEmbeddings,
) -> None:
    for c, vector in zip(concepts, made.vectors, strict=True):
        row = held.get(c.id)
        if row is None:
            row = held[c.id] = ConceptEmbedding(
                concept_id=c.id, model=made.model or "", text=texts[c.id], vector=vector
            )
            db.add(row)
        else:
            row.model, row.text, row.vector = made.model or "", texts[c.id], vector


def _held_model(db: Session) -> str | None:
    counts = Counter(db.scalars(select(ConceptEmbedding.model)))
    return counts.most_common(1)[0][0] if counts else None


def match(db: Session, name: str, k: int = 5) -> list[Match]:
    """The `k` concepts nearest to `name` in meaning, closest first. ValueError (a 400) for an empty or overlong name or
    when no concept has been embedded yet (`etch embed`); the service being down is `models.Unavailable`."""
    clean = " ".join((name or "").split())
    if not clean:
        raise ValueError("Say what the picture should show.")
    if len(clean) > MAX_QUERY:
        raise ValueError(f"Use at most {MAX_QUERY} characters for the name; this is {len(clean)}.")
    model = _held_model(db)
    if model is None:
        raise ValueError("No concept has been embedded yet: run `etch embed` first.")
    (vector,) = models.embed_text(
        [clean], APP, model=model, priority="high"
    ).vectors  # the rows' model, not the default
    hits = nearest(db, ConceptEmbedding.vector, vector, k=k, where=[ConceptEmbedding.model == model])
    limit = settings.SETTINGS.get_float("close_distance")
    out: list[Match] = []
    for row, distance in hits:
        c = db.get_one(Concept, row.concept_id)  # the foreign key cascades, so an embedding always has its concept
        _, picture = best_picture_id(db, c.id)
        out.append(
            Match(
                concept_id=c.id,
                name=c.name,
                category=c.category,
                distance=round(distance, 4),
                close=distance <= limit,
                picture_id=picture,
            )
        )
    return out
