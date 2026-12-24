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
from collections.abc import Sequence
from typing import Literal, cast

from pydantic import Field
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session
from strata_python.contracts import ApiModel, Page
from strata_python.db.writes import lock_row
from strata_python.svg.render import render_svg_to_png

from etch import settings, verdicts
from etch.mapdraw import FONT
from etch.models import (
    Concept,
    ConceptAlias,
    DrawingJob,
    DrawingVerdict,
    Look,
    Picture,
    PictureDecision,
    PictureSpecRecord,
)
from etch.specs import (
    MERGED,
    Manifest,
    ManifestItem,
    PictureMeta,
    PictureRegion,
    PictureSpec,
    parse_regions,
    parse_tags,
    regions_hash,
    resolve_concept,
)

STATUSES = ("candidate", "approved", "rejected", "superseded")
TRANSITIONS = ("candidate", "approved")
MIN_SIZE, MAX_SIZE = 16, 1024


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


class Count(ApiModel):
    name: str
    count: int


class Facets(ApiModel):
    """What the library holds, for its filters: pictures in each look, category and status."""

    total: int
    looks: list[Count]
    categories: list[Count]
    statuses: list[Count]


FONTS = [str(FONT)]  # the only font a picture's text is drawn in; none is taken from the machine


def _utc(t: datetime.datetime | None) -> datetime.datetime | None:
    # Every time stored here is UTC. SQLite keeps no zone, so its times come back naive; Postgres's come back in the
    # session's zone. Either way the answer is in UTC.
    if t is None:
        return None
    return t.replace(tzinfo=datetime.UTC) if t.tzinfo is None else t.astimezone(datetime.UTC)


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
        svg_sha256=p.svg_sha256,
        created=_utc(p.created) or p.created,
        decided=_utc(p.decided),
        drawing=_drawing_info(db, p),
        others=_others(db, p),
    )


def _joined() -> Select[Picture, Concept, Look]:
    return (
        select(Picture, Concept, Look)
        .join(Concept, Concept.id == Picture.concept_id)
        .join(Look, Look.id == Picture.look_id)
    )


def escape_like(word: str) -> str:
    return word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search(
    db: Session,
    q: str = "",
    status: str | None = None,
    look: str | None = None,
    category: str | None = None,
    after: int | None = None,
    limit: int = 40,
) -> Page[PictureSummary]:
    """One page of pictures, oldest id first (the order they were added, which for an import is the catalogue's own).
    Every word of `q` must appear in the name, plural, category or tags (the start of a word counts: "ele" finds
    "elephant", but "lephant" does not). `after` is the last id the client holds, a cursor, not an offset, so an approval between pages cannot
    make one skip."""
    if status is not None and status not in STATUSES:
        raise ValueError(f"The status must be one of {', '.join(STATUSES)}; not {status!r}.")
    stmt = _joined().order_by(Picture.id).limit(limit + 1)
    for word in q.lower().split():
        # Word starts only: "cat" finds "cat face" and category "cats-..." but not "education" (a substring match
        # filled a search for "cat" with unrelated pictures). Hyphens count as spaces, so "nature" starts a word in
        # "animals-nature".
        escaped = escape_like(word)
        stmt = stmt.where(
            or_(
                *(
                    clause
                    for col in (
                        Concept.name,
                        Concept.heading,
                        Concept.plural,
                        Concept.category,
                        Concept.subject_group,
                        Concept.tags,
                    )
                    for clause in (
                        func.replace(func.lower(col), "-", " ").like(f"{escaped}%", escape="\\"),
                        func.replace(func.lower(col), "-", " ").like(f"% {escaped}%", escape="\\"),
                    )
                )
            )
        )
    if status is not None:
        stmt = stmt.where(Picture.status == status)
    if look:
        stmt = stmt.where(Look.name == look)
    if category:
        stmt = stmt.where(Concept.category == category)
    if after is not None:
        stmt = stmt.where(Picture.id > after)
    rows = db.execute(stmt).all()
    items = [_summary(p, c, lk) for p, c, lk in rows[:limit]]
    return Page[PictureSummary](items=items, next=str(items[-1].id) if len(rows) > limit else None)


def facets(db: Session) -> Facets:
    """How many pictures each look, category and status holds, by name."""

    def counted(column: InstrumentedAttribute[str]) -> list[Count]:
        rows = db.execute(
            select(column, func.count(Picture.id))
            .select_from(Picture)
            .join(Concept)
            .join(Look)
            .group_by(column)
            .order_by(column)
        )
        return [Count(name=str(name), count=n) for name, n in rows]

    total = db.scalar(select(func.count(Picture.id))) or 0
    return Facets(
        total=total,
        looks=counted(Look.name),
        categories=[c for c in counted(Concept.category) if c.name],
        statuses=counted(Picture.status),
    )


def _row(db: Session, picture_id: int) -> tuple[Picture, Concept, Look]:
    row = db.execute(_joined().where(Picture.id == picture_id)).first()
    if row is None:
        raise KeyError(f"There is no picture {picture_id}.")
    return row


def detail(db: Session, picture_id: int) -> PictureDetail:
    return _detail(db, *_row(db, picture_id))


def set_status(db: Session, picture_id: int, status: str) -> PictureDetail:
    """Approve, unapprove or reopen after serializing and revalidating the picture's review state."""
    if status not in TRANSITIONS:
        raise ValueError(f"The target status must be one of {', '.join(TRANSITIONS)}; not {status!r}.")
    return _approve(db, picture_id) if status == "approved" else _unapprove(db, picture_id)


def review_row(db: Session, picture_id: int) -> tuple[Picture, Concept, Look]:
    """Admit a picture with one total lock order per database, and only then read its review state.

    PostgreSQL's concept is located by joining to the immutable picture FK while locking only `Concept`. The joined
    picture is a snapshot read, not a row lock: every approval, rejection and reopening therefore takes Concept before
    Picture, whether it will later approve a different candidate or unapprove the current winner. Taking the target
    first and waiting for the concept would deadlock with that winner waiting in the opposite order. After group
    admission the shared lock_row takes the target's FOR UPDATE lock and reads its current state.

    SQLite must not use that joined lookup before admission: even a plain first SELECT could pin the stale snapshot.
    Its separate branch makes the existing no-op picture UPDATE the first statement, serialising the database before
    any reads, then locks the concept group for the same validation path. This is not a local transaction or a retry
    policy: the caller's single transaction still commits or rolls back every change together.
    """
    try:
        if db.get_bind().dialect.name == "sqlite":
            p = lock_row(db, Picture, picture_id)
            c = lock_row(db, Concept, p.concept_id)
        else:
            c = db.scalars(
                select(Concept)
                .join(Picture, Picture.concept_id == Concept.id)
                .where(Picture.id == picture_id)
                .execution_options(populate_existing=True)
                .with_for_update(of=Concept)
            ).one_or_none()
            if c is None:
                raise KeyError(f"No Concept for picture {picture_id}.")
            p = lock_row(db, Picture, picture_id)
    except KeyError:
        raise KeyError(f"There is no picture {picture_id}.") from None
    # Both locks are now held. Always return current state, not the concept-finding snapshot read above.
    db.refresh(p)
    row = db.execute(_joined().where(Picture.id == picture_id)).first()
    if row is None:
        raise KeyError(f"There is no picture {picture_id}.")
    return p, c, row[2]


def _unapprove(db: Session, picture_id: int) -> PictureDetail:
    p, c, look = review_row(db, picture_id)
    with db.begin_nested():
        if p.status != "candidate":
            record_decision(db, p, "candidate", "", "operator")
        # Reopening an already-waiting picture invents neither another timestamp nor another decision.
    db.commit()
    return _detail(db, p, c, look)


def record_decision(db: Session, p: Picture, status: str, note: str, actor: str, reason: verdicts.Reason = "") -> None:
    """Write a status transition and its audit row together in the caller's review transaction."""
    if status not in STATUSES:
        raise ValueError(f"Invalid review status {status!r}.")
    if "\x00" in note:
        raise ValueError("Review notes must not contain a NUL character.")
    if len(note.strip()) > 500:
        raise ValueError("Keep review notes to 500 characters or fewer.")
    if len(actor.strip()) > 80 or not actor.strip():
        raise ValueError("An operator label must be 1 to 80 characters.")
    now = datetime.datetime.now(datetime.UTC)
    p.status = status
    if status != "approved":
        p.preferred = False
    p.decided = now
    decision = PictureDecision(
        picture_id=p.id, status=status, note=note.strip(), actor=actor.strip(), reason=reason, created=now
    )
    db.add(decision)
    verdicts.note(db, p, decision)


def _approve(db: Session, picture_id: int) -> PictureDetail:
    p, c, look = review_row(db, picture_id)
    with db.begin_nested():
        if p.status not in ("candidate", "approved", "superseded"):
            raise ValueError(f"Only a candidate or superseded picture can be approved; this picture is {p.status}.")
        previous = db.scalars(
            select(Picture).where(
                Picture.concept_id == c.id,
                Picture.look_id == look.id,
                Picture.tags == p.tags,
                Picture.status == "approved",
                Picture.id != picture_id,
            )
        ).all()
        for old in previous:
            p.preferred = p.preferred or old.preferred  # its replacement takes its place
            record_decision(db, old, "superseded", f"Superseded by picture {p.id}.", "operator")
        if p.status != "approved":
            record_decision(db, p, "approved", "", "operator")
        # If the existing winner persists, no new approval event or decided timestamp is invented.
    db.commit()
    return _detail(db, p, c, look)


def reject_picture(db: Session, picture_id: int, note: str = "", reason: verdicts.Reason = "") -> PictureDetail:
    """Reject a candidate without disturbing the currently approved picture for its concept and look."""
    p, c, look = review_row(db, picture_id)
    with db.begin_nested():
        if p.status != "candidate":
            raise ValueError(f"Only a candidate can be rejected; this picture is {p.status}.")
        record_decision(db, p, "rejected", note, "operator", reason)
    db.commit()
    return _detail(db, p, c, look)


def decisions(db: Session, picture_id: int) -> list[DecisionOut]:
    """All decisions on a picture, oldest first; images, spec bodies and regions are not rewritten."""
    _row(db, picture_id)
    rows = db.execute(
        select(PictureDecision, DrawingVerdict)
        .outerjoin(DrawingVerdict, DrawingVerdict.decision_id == PictureDecision.id)
        .where(PictureDecision.picture_id == picture_id)
        .order_by(PictureDecision.id)
    ).all()
    return [
        DecisionOut.model_validate(
            {
                "picture_id": row.picture_id,
                "status": row.status,
                "note": row.note,
                "actor": row.actor,
                "created": _utc(row.created) or row.created,
                "reason": row.reason,
                "told": None if told is None else told.state,
                "answer": "" if told is None else told.answer,
            }
        )
        for row, told in cast("Sequence[tuple[PictureDecision, DrawingVerdict | None]]", rows)
    ]


def resolve_picture(
    db: Session, name: str, look: str | None = None, tags: Sequence[str] = ()
) -> tuple[Picture, Concept, Look]:
    """Resolve a descriptive name (heading, name, plural or alias) to its best approved picture with all of `tags`."""
    from etch.requests import named_picture_id

    wanted_tags = parse_tags(tags)
    wanted_look = (look or "").strip() or None
    if wanted_look is not None and db.scalar(select(Look.id).where(Look.name == wanted_look)) is None:
        raise KeyError(f"There is no look called {wanted_look!r}.")
    concept = resolve_concept(db, name)
    if concept is None:
        raise KeyError(f"There is no approved picture for {name!r}.")
    _, picture_id = named_picture_id(db, concept, name, wanted_look, wanted_tags)
    if picture_id is None:
        tagged = f" tagged {wanted_tags}" if wanted_tags else ""
        raise KeyError(f"There is no approved picture for {name!r}{tagged}.")
    return _row(db, picture_id)


def meta_by_name(db: Session, name: str, look: str | None = None, tags: Sequence[str] = ()) -> PictureMeta:
    """Metadata for an approved picture resolved by descriptive name."""
    p, c, lk = resolve_picture(db, name, look, tags)
    spec_version, spec = _spec_info(db, p.spec_id)
    return PictureMeta(
        picture_id=p.id,
        name=c.name,
        heading=c.heading,
        kind=c.kind,
        look=lk.name,
        svg_sha256=p.svg_sha256,
        spec_version=spec_version,
        regions=parse_regions(p.regions),
        alt=spec.alt if spec is not None else "",
        licence=lk.licence,
        attribution=lk.attribution,
        tags=p.tags.split(),
    )


def svg_by_name(db: Session, name: str, look: str | None = None, tags: Sequence[str] = ()) -> tuple[str, str]:
    """`(svg, svg_sha256)` for an approved picture resolved by descriptive name."""
    p, _, _ = resolve_picture(db, name, look, tags)
    return p.svg, p.svg_sha256


def png_by_name(
    db: Session, name: str, look: str | None = None, size: int = 256, tags: Sequence[str] = ()
) -> tuple[bytes, str]:
    """`(png_bytes, svg_sha256)` for an approved picture resolved by descriptive name."""
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise ValueError(f"The size must be between {MIN_SIZE} and {MAX_SIZE} pixels; not {size}.")
    svg_text, sha = svg_by_name(db, name, look, tags)
    return render_svg_to_png(svg_text, width=size, font_files=FONTS), sha


def manifest(db: Session, look: str | None = None) -> Manifest:
    """Content-addressed snapshot of one approved picture per name (concepts, and names merged into them) in `look` (default: `default_look` setting)."""
    target = (look or settings.default_look()).strip()
    if db.scalar(select(Look.id).where(Look.name == target)) is None:
        raise KeyError(f"There is no look called {target!r}.")
    rows = db.execute(
        _joined()
        .where(Look.name == target, Picture.status == "approved")
        .order_by(Concept.name, Picture.preferred.desc(), Picture.tags != "", Picture.id)
    ).all()
    by_concept: dict[int, list[tuple[Picture, Concept]]] = {}
    for p, c, _ in rows:
        by_concept.setdefault(c.id, []).append((p, c))

    def item(name: str, heading: str, p: Picture, c: Concept) -> ManifestItem:
        return ManifestItem(
            name=name, heading=heading, kind=c.kind, svg_sha256=p.svg_sha256, regions_hash=regions_hash(p.regions)
        )

    items = [item(c.name, c.heading, p, c) for p, c in (held[0] for held in by_concept.values())]
    # A merged name keeps its own line, with the picture it meant, so a consumer that knew it by that name still finds it.
    for a in db.scalars(select(ConceptAlias).where(ConceptAlias.source == MERGED).order_by(ConceptAlias.text)):
        held = by_concept.get(a.concept_id, [])
        meant = [pc for pc in held if set(a.tags.split()) <= set(pc[0].tags.split())]
        if held:
            items.append(item(a.text, a.text, *(meant or held)[0]))
    items.sort(key=lambda i: i.name)
    payload = {"look": target, "items": [i.model_dump(mode="json") for i in items]}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    digest_hex = hashlib.sha256(canonical).hexdigest()[:16]
    return Manifest(manifest_hash=digest_hex, look=target, items=items)


def svg(db: Session, picture_id: int) -> str:
    """The picture's SVG text. KeyError (a 404) when there is no such picture."""
    return _row(db, picture_id)[0].svg


def png(db: Session, picture_id: int, size: int = 256) -> bytes:
    """The picture as a square-fitted PNG `size` pixels wide on white (16 to 1024), rendered from its SVG each time:
    deterministic (resvg, no system fonts), so the HTTP cache in front of it, keyed by picture id and size, is safe."""
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise ValueError(f"The size must be between {MIN_SIZE} and {MAX_SIZE} pixels; not {size}.")
    return render_svg_to_png(svg(db, picture_id), width=size, font_files=FONTS)


def digest(svg_text: str) -> str:
    return hashlib.sha256(svg_text.encode()).hexdigest()
