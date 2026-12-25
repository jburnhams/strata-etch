"""Matching a picture against the library: is a new drawing of its concept, or does it look like another, and is it a
near copy of a picture already there? The model and the rule are the ones strata-models' `picture-match` eval chose
(docs/implementation-plan.md E2): `clip-vit-bigg`, the picture and the concept's text fused with a text weight of 0.25, a
picture accepted for a concept at a score of 0.778 (fitted once on tune; holdout hit@1 0.964, correct accept 0.960,
wrong accept 0.036).

A concept's score for a picture is `0.25 * cos(text, concept text) + 0.75 * cos(picture, concept pictures)`: the text is
the description of the concept the picture was drawn for (what a request carries), the concept's pictures are the mean
of its other approved pictures' vectors (a picture is never compared with itself). Pictures are rendered as the eval
rendered them (256 px on white) and embedded by strata-models' `image-embed` role, never by a model run here.

`verdict` is `matches` (its own concept scores best, at or above the accept score), `looks-like-other` (another concept
scores best and at or above it) or `unclear`. It is advice for the review; a person still approves or rejects."""

import datetime
import math
import tempfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import models
from strata_python.contracts import ApiModel
from strata_python.svg.render import render_svg_to_png

from etch.embeddings import APP
from etch.models import Concept, ConceptClipText, Picture, PictureCheck, PictureEmbedding

MODEL = "clip-vit-bigg"
TEXT_WEIGHT = 0.25
ACCEPT = 0.778
RENDER_PX = 256
BATCH = 32  # texts per request
PICTURE_BATCH = 8  # pictures per request: clip-vit-bigg holds about 9 GB for 32 at once, and the GPU is shared


class BuildResult(ApiModel):
    """Pictures and concept texts embedded now."""

    pictures: int
    concepts: int


class CheckOut(ApiModel):
    picture_id: int
    verdict: str
    best_concept: str | None
    best_score: float | None
    own_score: float | None
    own_rank: int | None
    nearest_picture_id: int | None
    nearest_similarity: float | None
    model: str


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _mean(vectors: list[list[float]]) -> list[float]:
    return [sum(col) / len(vectors) for col in zip(*vectors, strict=True)]


def built(db: Session) -> bool:
    """Whether the library's pictures have been embedded (so a new picture can be checked without a long first build)."""
    return db.scalar(select(PictureEmbedding.id).limit(1)) is not None


def build(db: Session) -> BuildResult:
    """Embed the approved and candidate pictures that have no current vector, and the description of each concept that
    has one (`etch describe`). strata_python.clients.models.Unavailable when the service is down."""
    held = {e.picture_id: e for e in db.scalars(select(PictureEmbedding))}
    todo = [
        p
        for p in db.scalars(select(Picture).where(Picture.status.in_(("approved", "candidate"))).order_by(Picture.id))
        if p.id not in held or held[p.id].svg_sha256 != p.svg_sha256 or held[p.id].model != MODEL
    ]
    for i in range(0, len(todo), PICTURE_BATCH):
        batch = todo[i : i + PICTURE_BATCH]
        with tempfile.TemporaryDirectory(prefix="etch-check-") as tmp:
            paths: list[str] = []
            for p in batch:
                f = Path(tmp) / f"{p.id}.png"
                f.write_bytes(render_svg_to_png(p.svg, width=RENDER_PX, height=RENDER_PX, background="#ffffff"))
                paths.append(str(f))
            made = models.Embeddings.from_json(models.embed(APP, paths=paths, model=MODEL, priority="low"))
        for p, vector in zip(batch, made.images, strict=True):
            row = held.get(p.id)
            if row is None:
                held[p.id] = row = PictureEmbedding(
                    picture_id=p.id, model=MODEL, svg_sha256=p.svg_sha256, vector=vector
                )
                db.add(row)
            else:
                row.model, row.svg_sha256, row.vector = MODEL, p.svg_sha256, vector
        db.commit()
    texts = {t.concept_id: t for t in db.scalars(select(ConceptClipText))}
    stale = [
        c
        for c in db.scalars(select(Concept).order_by(Concept.id))
        if c.description and (c.id not in texts or texts[c.id].text != c.description or texts[c.id].model != MODEL)
    ]
    for i in range(0, len(stale), BATCH):
        batch = stale[i : i + BATCH]
        made = models.Embeddings.from_json(
            models.embed(APP, texts=[c.description for c in batch], model=MODEL, priority="low")
        )
        for c, vector in zip(batch, made.texts, strict=True):
            row = texts.get(c.id)
            if row is None:
                texts[c.id] = row = ConceptClipText(concept_id=c.id, model=MODEL, text=c.description, vector=vector)
                db.add(row)
            else:
                row.model, row.text, row.vector = MODEL, c.description, vector
        db.commit()
    return BuildResult(pictures=len(todo), concepts=len(stale))


def check(db: Session, picture_id: int) -> PictureCheck:
    """Match one picture against the library and keep the result (replacing an earlier one). KeyError (a 404) when there
    is no such picture; ValueError when it has no vector yet (`build` first)."""
    pic = db.get(Picture, picture_id)
    if pic is None:
        raise KeyError(f"There is no picture {picture_id}.")
    own = db.scalar(select(PictureEmbedding).where(PictureEmbedding.picture_id == pic.id))
    if own is None or own.svg_sha256 != pic.svg_sha256:
        raise ValueError(f"Picture {pic.id} has not been embedded: run `etch check` first.")
    text = db.scalar(select(ConceptClipText).where(ConceptClipText.concept_id == pic.concept_id))
    approved = {p.id: p for p in db.scalars(select(Picture).where(Picture.status == "approved", Picture.id != pic.id))}
    by_concept: dict[int, list[tuple[int, list[float]]]] = {}
    for e in db.scalars(select(PictureEmbedding).where(PictureEmbedding.picture_id.in_(approved))):
        by_concept.setdefault(approved[e.picture_id].concept_id, []).append((e.picture_id, e.vector))
    texts = {t.concept_id: t.vector for t in db.scalars(select(ConceptClipText))}
    scores: dict[int, float] = {}
    for cid, refs in by_concept.items():
        image = _cos(own.vector, _mean([v for _, v in refs]))
        if text is not None and cid in texts:
            scores[cid] = TEXT_WEIGHT * _cos(text.vector, texts[cid]) + (1 - TEXT_WEIGHT) * image
        else:
            scores[cid] = image
    order = sorted(scores, key=lambda c: (-scores[c], c))
    best = order[0] if order else None
    own_score = scores.get(pic.concept_id)
    own_rank = order.index(pic.concept_id) + 1 if pic.concept_id in scores else None
    near = max(by_concept.get(pic.concept_id, []), key=lambda r: _cos(own.vector, r[1]), default=None)
    if best is not None and best == pic.concept_id and scores[best] >= ACCEPT:
        verdict = "matches"
    elif best is not None and best != pic.concept_id and scores[best] >= ACCEPT:
        verdict = "looks-like-other"
    else:
        verdict = "unclear"
    row = db.scalar(select(PictureCheck).where(PictureCheck.picture_id == pic.id))
    if row is None:
        row = PictureCheck(picture_id=pic.id, model=MODEL, verdict=verdict)
        db.add(row)
    row.model, row.verdict = MODEL, verdict
    row.checked = datetime.datetime.now(datetime.UTC)
    row.best_concept_id = best
    row.best_score = round(scores[best], 4) if best is not None else None
    row.own_score = round(own_score, 4) if own_score is not None else None
    row.own_rank = own_rank
    row.nearest_picture_id = near[0] if near else None
    row.nearest_similarity = round(_cos(own.vector, near[1]), 4) if near else None
    db.commit()
    return row


def kept(db: Session, picture_id: int) -> CheckOut | None:
    """The kept check of a picture, None when it has none yet: the usual state of a new picture, so the
    screen asking is not answered with an error. KeyError (a 404) when there is no such picture."""
    if db.get(Picture, picture_id) is None:
        raise KeyError(f"There is no picture {picture_id}.")
    if db.scalar(select(PictureCheck.picture_id).where(PictureCheck.picture_id == picture_id)) is None:
        return None
    return out(db, picture_id)


def out(db: Session, picture_id: int) -> CheckOut:
    """The kept check of a picture. KeyError (a 404) when it has none."""
    row = db.scalar(select(PictureCheck).where(PictureCheck.picture_id == picture_id))
    if row is None:
        raise KeyError(f"Picture {picture_id} has not been checked.")
    best = db.get(Concept, row.best_concept_id) if row.best_concept_id else None
    return CheckOut(
        picture_id=row.picture_id,
        verdict=row.verdict,
        best_concept=best.name if best else None,
        best_score=row.best_score,
        own_score=row.own_score,
        own_rank=row.own_rank,
        nearest_picture_id=row.nearest_picture_id,
        nearest_similarity=row.nearest_similarity,
        model=row.model,
    )
