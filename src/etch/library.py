"""The picture library: finding pictures, reading one, approving and unapproving it, and serving it as SVG or bitmap.

Functions take the caller's `Session` and commit their own writes, as the server's per-request `DbSession`, the CLI's
`db.session()` and a test's `db_session` all give one. The answers are `contracts.ApiModel`s, so the routes' schema
(`web/openapi.json`) and the web app's types come from them.

Search is plain text for now: a word is looked for in a concept's name, heading, plural, category, subject group and tags (docs/design.md §4
adds the embeddings, and matching by meaning, once strata-models' `picture-match` eval has chosen the models). A picture
is `candidate` until a person approves it; only approved pictures answer a request."""

import datetime
import hashlib
import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Literal, cast

from pydantic import Field
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session
from strata_python.assets.names import parse_tags
from strata_python.assets.store import STATUSES, Count, as_utc
from strata_python.colours import ColourRequest
from strata_python.contracts import ApiModel, Page
from strata_python.svg import strip_svg_background
from strata_python.svg.render import render_svg_to_png

from etch import colours, features, settings, verdicts
from etch.assets import PICTURES, by_look
from etch.mapdraw import FONT
from etch.models import (
    Concept,
    DrawingJob,
    DrawingVerdict,
    Look,
    Picture,
    PictureDecision,
    PictureSpecRecord,
)
from etch.specs import (
    Manifest,
    ManifestItem,
    PictureMeta,
    PictureRegion,
    PictureSpec,
    Shows,
    Wanted,
    parse_regions,
    regions_hash,
)
from etch.words import VOCABULARY

TRANSITIONS = ("candidate", "approved")
MIN_SIZE, MAX_SIZE = 16, 1024
Background = Literal["white", "transparent"]


def apply_background(svg_text: str, background: Background = "white") -> str:
    """Strips a leading full-canvas background `<rect>` when serving `background="transparent"`."""
    return strip_svg_background(svg_text) if background == "transparent" else svg_text


class PictureSummary(ApiModel):
    """A picture as the library lists it."""

    id: int
    name: str
    category: str
    heading: str
    subject_group: str
    look: str
    status: str
    origin: str
    concept_id: int
    picture_tags: list[str]
    preferred: bool


class DrawingInfo(ApiModel):
    """How a drawn picture was made: the job, its models and strata-agent's run page (a link when `agent_runs_url` is set)."""

    job_id: int
    author_model: str
    judge_model: str
    cost_usd: float
    agent_run_id: int | None
    agent_run_url: str


class OtherPicture(ApiModel):
    """Another approved picture of the same concept, in whichever look: what a new candidate would sit beside."""

    id: int
    look: str


class PictureDetail(PictureSummary):
    """One picture with where it came from. `decided` is when its status last changed, none if it never has."""

    plural: str
    tags: list[str]
    kind: str
    spec_version: int | None
    spec: PictureSpec | None = None
    regions: list[PictureRegion] | None
    look_title: str
    licence: str
    attribution: str
    source_ref: str
    svg_sha256: str
    created: datetime.datetime
    decided: datetime.datetime | None
    drawing: DrawingInfo | None = None
    others: list[OtherPicture] = Field(default_factory=lambda: list[OtherPicture]())


class DecisionOut(ApiModel):
    """One immutable review event; actor is recorded, never a claim about an unknown person."""

    picture_id: int
    status: str
    note: str
    actor: str
    created: datetime.datetime
    reason: verdicts.Reason = ""
    told: Literal["waiting", "sent", "refused", "replaced"] | None = None  # strata-agent, when it is about its drawing
    answer: str = ""  # why it refused, or has not been told yet


class Facets(ApiModel):
    """What the library holds, for its filters: pictures in each look, category and status."""

    total: int
    looks: list[Count]
    categories: list[Count]
    statuses: list[Count]


FONTS = [str(FONT)]  # the only font a picture's text is drawn in; none is taken from the machine


def _summary(p: Picture, c: Concept, look: Look) -> PictureSummary:
    return PictureSummary(
        id=p.id,
        name=c.name,
        category=c.category,
        heading=c.heading,
        subject_group=c.subject_group,
        look=look.name,
        status=p.status,
        origin=p.origin,
        concept_id=c.id,
        picture_tags=p.tags.split(),
        preferred=p.preferred,
    )


def _spec_info(db: Session, spec_id: int | None) -> tuple[int | None, PictureSpec | None]:
    if spec_id is None:
        return None, None
    row = db.get(PictureSpecRecord, spec_id)
    if row is None:
        return None, None
    return row.version, PictureSpec.model_validate(row.body)


def _drawing_info(db: Session, p: Picture) -> DrawingInfo | None:
    job = db.scalars(select(DrawingJob).where(DrawingJob.picture_id == p.id).order_by(DrawingJob.id.desc())).first()
    if job is None:
        return None
    base = settings.SETTINGS.get("agent_runs_url")
    url = f"{base}/{job.agent_run_id}" if base and job.agent_run_id else ""
    return DrawingInfo(
        job_id=job.id,
        author_model=job.author_model,
        judge_model=job.judge_model,
        cost_usd=job.cost_usd,
        agent_run_id=job.agent_run_id,
        agent_run_url=url,
    )


def _others(db: Session, p: Picture) -> list[OtherPicture]:
    rows = db.execute(
        select(Picture.id, Look.name)
        .join(Look, Look.id == Picture.look_id)
        .where(Picture.concept_id == p.concept_id, Picture.status == "approved", Picture.id != p.id)
        .order_by(Picture.id)
    )
    return [OtherPicture(id=i, look=name) for i, name in rows]


def _detail(db: Session, p: Picture, c: Concept, look: Look) -> PictureDetail:
    spec_version, spec = _spec_info(db, p.spec_id)
    return PictureDetail(
        **_summary(p, c, look).model_dump(),
        plural=c.plural,
        tags=c.tags.split(),
        kind=c.kind,
        spec_version=spec_version,
        spec=spec,
        regions=parse_regions(p.regions),
        look_title=look.title,
        licence=look.licence,
        attribution=look.attribution,
        source_ref=p.source_ref,
        svg_sha256=p.sha256,
        created=as_utc(p.created),
        decided=None if p.decided is None else as_utc(p.decided),
        drawing=_drawing_info(db, p),
        others=_others(db, p),
    )


def _joined() -> Select[Picture, Concept, Look]:
    return (
        select(Picture, Concept, Look)
        .join(Concept, Concept.id == Picture.concept_id)
        .join(Look, Look.id == Picture.look_id)
    )


def search(
    db: Session,
    q: str = "",
    status: str | None = None,
    look: str | None = None,
    category: str | None = None,
    after: int | None = None,
    limit: int = 40,
    having: Mapping[str, features.Answer | None] | None = None,
    concepts: set[int] | None = None,
) -> Page[PictureSummary]:
    """One page of pictures, oldest id first (the order they were added, which for an import is the catalogue's own).
    Every word of `q` must appear in the name, plural, category or tags (the start of a word counts: "ele" finds
    "elephant", but "lephant" does not). `after` is the last id the client holds, a cursor, not an offset, so an approval between pages cannot
    make one skip."""
    if status is not None and status not in STATUSES:
        raise ValueError(f"The status must be one of {', '.join(STATUSES)}; not {status!r}.")
    stmt = PICTURES.matching(_joined(), q)
    if status is not None:
        stmt = stmt.where(Picture.status == status)
    if look:
        stmt = stmt.where(Look.name == look)
    if category:
        stmt = stmt.where(Concept.id.in_([c.id for c in db.scalars(select(Concept)) if c.category == category]))
    if concepts is not None:
        stmt = stmt.where(Concept.id.in_(sorted(concepts)))
    stmt = features.narrow(db, stmt, having or {})
    return PICTURES.page(db, stmt, make=lambda row: _summary(*row), after=after, limit=limit)


def facets(db: Session) -> Facets:
    """How many pictures each look, category and status holds, by name."""
    looks = select(Look.name, func.count(Picture.id)).join(Picture).group_by(Look.name).order_by(Look.name)
    return Facets(
        total=db.scalar(select(func.count(Picture.id))) or 0,
        looks=[Count(name=name, count=n) for name, n in db.execute(looks)],
        categories=_categories(db),
        statuses=PICTURES.counts(db, Picture.status),
    )


def _row(db: Session, picture_id: int) -> tuple[Picture, Concept, Look]:
    row = db.execute(_joined().where(Picture.id == picture_id)).first()
    if row is None:
        raise KeyError(f"There is no picture {picture_id}.")
    return row


def detail(db: Session, picture_id: int) -> PictureDetail:
    return _detail(db, *_row(db, picture_id))


def set_status(db: Session, picture_id: int, status: str) -> PictureDetail:
    """Approve a picture, or put it back to waiting."""
    if status not in TRANSITIONS:
        raise ValueError(f"The target status must be one of {', '.join(TRANSITIONS)}; not {status!r}.")
    (PICTURES.approve if status == "approved" else PICTURES.reopen)(db, picture_id)
    return detail(db, picture_id)


def reject_picture(db: Session, picture_id: int, note: str = "", reason: verdicts.Reason = "") -> PictureDetail:
    """Reject a candidate without disturbing the currently approved picture for its concept and look."""
    PICTURES.reject(db, picture_id, note, reason=reason)
    return detail(db, picture_id)


def decisions(db: Session, picture_id: int) -> list[DecisionOut]:
    """All decisions on a picture, oldest first; images, spec bodies and regions are not rewritten."""
    _row(db, picture_id)
    rows = db.execute(
        select(PictureDecision, DrawingVerdict)
        .outerjoin(DrawingVerdict, DrawingVerdict.decision_id == PictureDecision.id)
        .where(PictureDecision.asset_id == picture_id)
        .order_by(PictureDecision.id)
    ).all()
    return [
        DecisionOut.model_validate(
            {
                "picture_id": row.asset_id,
                "status": row.status,
                "note": row.note,
                "actor": row.actor,
                "created": as_utc(row.created),
                "reason": row.reason,
                "told": None if told is None else told.state,
                "answer": "" if told is None else told.answer,
            }
        )
        for row, told in cast("Sequence[tuple[PictureDecision, DrawingVerdict | None]]", rows)
    ]


def has_look(db: Session, look: str | None) -> bool:
    """Whether `look` is one Etch has; an ask that names none has it."""
    wanted = (look or "").strip()
    return not wanted or db.scalar(select(Look.id).where(Look.name == wanted)) is not None


def resolve_picture(
    db: Session, name: str, look: str | None = None, tags: Sequence[str] = ()
) -> tuple[Picture, Concept, Look]:
    """Resolve a descriptive name (heading, name, plural or alias) to its best approved picture with all of `tags`."""
    wanted = (look or "").strip()
    if wanted and db.scalar(select(Look.id).where(Look.name == wanted)) is None:
        raise KeyError(f"There is no look called {wanted!r}.")
    first, then = by_look(db, wanted)
    return _row(db, PICTURES.find(db, name, tags, first=first, then=then).id)


def meta_by_name(db: Session, name: str, look: str | None = None, tags: Sequence[str] = ()) -> PictureMeta:
    """Metadata for an approved picture resolved by descriptive name."""
    return _meta(db, *resolve_picture(db, name, look, tags))


def resolve_concept_picture(
    db: Session,
    concept_id: int,
    look: str | None = None,
    tags: Sequence[str] = (),
    fallback: str | None = None,
    asked: ColourRequest | None = None,
) -> tuple[Picture, Concept, Look]:
    """The approved picture a concept is answered with, by strata-taxonomy's id (one since merged into another still
    works), in `look` where it has one, else in `fallback`, with all of `tags`. With `asked` colours, another approved
    picture that can be them is preferred to the usual one that cannot."""
    wanted, other = (look or "").strip(), (fallback or "").strip()
    for named in (wanted, other):
        if named and db.scalar(select(Look.id).where(Look.name == named)) is None:
            raise KeyError(f"There is no look called {named!r}.")
    said = VOCABULARY.get(concept_id)
    row = db.scalars(select(Concept).where(Concept.ref.in_([said.id, *said.merged])).order_by(Concept.id)).first()
    if row is None:
        raise KeyError(f"There is no picture of {said.name!r}.")
    first, then = by_look(db, wanted, other)
    best = PICTURES.best(db, row, parse_tags(tags), first=first, then=then)
    if best is None:
        tagged = f" tagged {parse_tags(tags)}" if tags else ""
        raise KeyError(f"There is no approved picture of {said.name!r}{tagged}.")
    if asked is not None and asked.asked() and not colours.can(best, asked):
        wanted_tags = set(parse_tags(tags).split())
        others = db.scalars(
            select(Picture)
            .where(Picture.concept_id == row.id, Picture.status == "approved")
            .order_by(Picture.id.desc())
        )
        best = next((p for p in others if wanted_tags <= set(p.tags.split()) and colours.can(p, asked)), best)
    return _row(db, best.id)


def instance(db: Session, picture_id: int) -> tuple[Picture, Concept, Look]:
    """One exact drawing by its id, for a caller that means that one. It stays answerable once a newer one has replaced
    it; a candidate or a rejected picture was never for use."""
    row = _row(db, picture_id)
    if row[0].status not in ("approved", "superseded"):
        raise KeyError(f"Picture {picture_id} is not approved.")
    return row


def source_instance(db: Session, source_ref: str) -> tuple[Picture, Concept, Look]:
    """The approved picture imported as `source_ref` ("noto:red-apple"), to move an app off ids like it."""
    found = db.scalar(
        select(Picture.id)
        .where(Picture.source_ref == source_ref, Picture.status == "approved")
        .order_by(Picture.id)
        .limit(1)
    )
    if found is None:
        raise KeyError(f"There is no approved picture imported as {source_ref!r}.")
    return _row(db, found)


def available(db: Session, items: Sequence[Wanted]) -> list[bool]:
    """Whether each picture would be served, so an app can leave out what it could not draw."""

    def has(w: Wanted) -> bool:
        try:
            if w.picture_id is not None:
                instance(db, w.picture_id)
            elif w.concept_id is not None:
                resolve_concept_picture(db, w.concept_id, w.look, w.tags)
            else:
                resolve_picture(db, w.name, w.look, w.tags)
        except (KeyError, ValueError):
            return False
        return True

    return [has(w) for w in items]


def concept_meta(
    db: Session, concept_id: int, look: str | None = None, tags: Sequence[str] = (), fallback: str | None = None
) -> PictureMeta:
    return _meta(db, *resolve_concept_picture(db, concept_id, look, tags, fallback))


def instance_meta(db: Session, picture_id: int) -> PictureMeta:
    return _meta(db, *instance(db, picture_id))


def source_meta(db: Session, source_ref: str) -> PictureMeta:
    return _meta(db, *source_instance(db, source_ref))


def size_of(svg: str) -> tuple[float | None, float | None]:
    """The width and height of a drawing's viewBox."""
    found = re.search(r'viewBox="\s*-?[\d.]+[ ,]+-?[\d.]+[ ,]+([\d.]+)[ ,]+([\d.]+)', svg[:2000])
    return (float(found[1]), float(found[2])) if found else (None, None)


def _meta(db: Session, p: Picture, c: Concept, lk: Look) -> PictureMeta:
    spec_version, spec = _spec_info(db, p.spec_id)
    width, height = size_of(p.svg)
    return PictureMeta(
        width=width,
        height=height,
        picture_id=p.id,
        concept_id=c.said.id,
        source_ref=p.source_ref,
        status=p.status,
        name=c.name,
        heading=c.heading,
        kind=c.kind,
        look=lk.name,
        svg_sha256=p.sha256,
        spec_version=spec_version,
        regions=parse_regions(p.regions),
        alt=spec.alt if spec is not None else "",
        licence=lk.licence,
        attribution=lk.attribution,
        tags=p.tags.split(),
        shows=Shows.model_validate(p.shows) if p.shows else None,
        parts=colours.parts_of(p),
    )


def svg_by_name(
    db: Session,
    name: str,
    look: str | None = None,
    tags: Sequence[str] = (),
    background: Background = "white",
) -> tuple[str, str]:
    """`(svg, svg_sha256)` for an approved picture resolved by descriptive name."""
    p, _, _ = resolve_picture(db, name, look, tags)
    return apply_background(p.svg, background), p.sha256


def png_by_name(
    db: Session,
    name: str,
    look: str | None = None,
    size: int = 256,
    tags: Sequence[str] = (),
    background: Background = "white",
) -> tuple[bytes, str]:
    """`(png_bytes, svg_sha256)` for an approved picture resolved by descriptive name."""
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise ValueError(f"The size must be between {MIN_SIZE} and {MAX_SIZE} pixels; not {size}.")
    p, _, _ = resolve_picture(db, name, look, tags)
    return render(p.svg, size, background=background), p.sha256


def _categories(db: Session) -> list[Count]:
    """How many pictures each category holds. A category is strata-taxonomy's to say, so the counting is done here."""
    held = Counter[str]()
    per_concept = select(Concept, func.count(Picture.id)).join(Picture, Picture.concept_id == Concept.id)
    for c, n in db.execute(per_concept.group_by(Concept.id)):
        if c.category:
            held[c.category] += n
    return [Count(name=name, count=n) for name, n in sorted(held.items())]


def manifest(db: Session, look: str | None = None) -> Manifest:
    """Content-addressed snapshot of one approved picture per name (concepts, and names merged into them) in `look` (default: `default_look` setting)."""
    target = (look or settings.default_look()).strip()
    if db.scalar(select(Look.id).where(Look.name == target)) is None:
        raise KeyError(f"There is no look called {target!r}.")
    rows = db.execute(
        _joined()
        .where(Look.name == target, Picture.status == "approved")
        .order_by(Picture.preferred.desc(), Picture.tags != "", Picture.id)
    ).all()
    by_thing: dict[int, list[tuple[Picture, Concept]]] = {}
    for p, c, _ in rows:
        by_thing.setdefault(c.said.id, []).append((p, c))

    def item(name: str, heading: str, p: Picture, c: Concept) -> ManifestItem:
        return ManifestItem(
            name=name, heading=heading, kind=c.kind, svg_sha256=p.sha256, regions_hash=regions_hash(p.regions)
        )

    items = [item(c.name, c.heading, p, c) for p, c in (held[0] for held in by_thing.values())]
    # A merged name keeps its own line, with the picture it meant, so a consumer that knew it by that name still finds it.
    for held in by_thing.values():
        for a in held[0][1].said.names:
            if a.source != "merged":
                continue
            meant = [pc for pc in held if set(a.tags.split()) <= set(pc[0].tags.split())]
            items.append(item(a.text, a.text, *(meant or held)[0]))
    items.sort(key=lambda i: i.name)
    payload = {"look": target, "items": [i.model_dump(mode="json") for i in items]}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    digest_hex = hashlib.sha256(canonical).hexdigest()[:16]
    return Manifest(manifest_hash=digest_hex, look=target, items=items)


def svg(db: Session, picture_id: int, background: Background = "white") -> str:
    """The picture's SVG text. KeyError (a 404) when there is no such picture."""
    return apply_background(_row(db, picture_id)[0].svg, background)


def png(db: Session, picture_id: int, size: int = 256, background: Background = "white") -> bytes:
    """The picture as a square-fitted PNG `size` pixels wide (16 to 1024), on white by default or RGBA transparent,
    rendered from its SVG each time: deterministic (resvg, no system fonts), so the HTTP cache keyed by id/size/background is safe."""
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise ValueError(f"The size must be between {MIN_SIZE} and {MAX_SIZE} pixels; not {size}.")
    return render(_row(db, picture_id)[0].svg, size, background=background)


def render(svg_text: str, size: int, background: Background = "white") -> bytes:
    """`png`'s rendering, for a drawing that is not stored (a repainted one)."""
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise ValueError(f"The size must be between {MIN_SIZE} and {MAX_SIZE} pixels; not {size}.")
    if background == "transparent":
        return render_svg_to_png(svg_text, width=size, background=None, strip_background=True, font_files=FONTS)
    return render_svg_to_png(svg_text, width=size, font_files=FONTS)


def digest(svg_text: str) -> str:
    return hashlib.sha256(svg_text.encode()).hexdigest()
