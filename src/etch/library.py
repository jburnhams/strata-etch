"""The picture library: finding pictures, reading one, approving and unapproving it, and serving it as SVG or bitmap.

Functions take the caller's `Session` and commit their own writes, as the server's per-request `DbSession`, the CLI's
`db.session()` and a test's `db_session` all give one. The answers are `contracts.ApiModel`s, so the routes' schema
(`web/openapi.json`) and the web app's types come from them.

Search is plain text for now: a word is looked for in a concept's name, heading, plural, category, subject group and tags (docs/design.md §4
adds the embeddings, and matching by meaning, once strata-models' `picture-match` eval has chosen the models). A picture
is `candidate` until a person approves it; only approved pictures answer a request."""

import datetime
import hashlib

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session
from strata_python.contracts import ApiModel, Page
from strata_python.svg.render import render_svg_to_png

from etch.models import Concept, Look, Picture

STATUSES = ("candidate", "approved")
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


class PictureDetail(PictureSummary):
    """One picture with where it came from. `decided` is when its status last changed, none if it never has."""

    plural: str
    tags: list[str]
    look_title: str
    licence: str
    attribution: str
    source_ref: str
    svg_sha256: str
    created: datetime.datetime
    decided: datetime.datetime | None


class Count(ApiModel):
    name: str
    count: int


class Facets(ApiModel):
    """What the library holds, for its filters: pictures in each look, category and status."""

    total: int
    looks: list[Count]
    categories: list[Count]
    statuses: list[Count]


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
    )


def _detail(p: Picture, c: Concept, look: Look) -> PictureDetail:
    return PictureDetail(
        **_summary(p, c, look).model_dump(),
        plural=c.plural,
        tags=c.tags.split(),
        look_title=look.title,
        licence=look.licence,
        attribution=look.attribution,
        source_ref=p.source_ref,
        svg_sha256=p.svg_sha256,
        created=_utc(p.created) or p.created,
        decided=_utc(p.decided),
    )


def _joined() -> Select[Picture, Concept, Look]:
    return (
        select(Picture, Concept, Look)
        .join(Concept, Concept.id == Picture.concept_id)
        .join(Look, Look.id == Picture.look_id)
    )


def _escape_like(word: str) -> str:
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
        escaped = _escape_like(word)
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
    return _detail(*_row(db, picture_id))


def set_status(db: Session, picture_id: int, status: str) -> PictureDetail:
    """Approve or unapprove (`candidate`) a picture. Setting the status it already has changes nothing, not even `decided`."""
    if status not in STATUSES:
        raise ValueError(f"The status must be one of {', '.join(STATUSES)}; not {status!r}.")
    p, c, look = _row(db, picture_id)
    if p.status != status:
        p.status = status
        p.decided = datetime.datetime.now(datetime.UTC)
        db.commit()
    return _detail(p, c, look)


def svg(db: Session, picture_id: int) -> str:
    """The picture's SVG text. KeyError (a 404) when there is no such picture."""
    return _row(db, picture_id)[0].svg


def png(db: Session, picture_id: int, size: int = 256) -> bytes:
    """The picture as a square-fitted PNG `size` pixels wide on white (16 to 1024), rendered from its SVG each time:
    deterministic (resvg, no system fonts), so the HTTP cache in front of it, keyed by picture id and size, is safe."""
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise ValueError(f"The size must be between {MIN_SIZE} and {MAX_SIZE} pixels; not {size}.")
    return render_svg_to_png(svg(db, picture_id), width=size)


def digest(svg_text: str) -> str:
    return hashlib.sha256(svg_text.encode()).hexdigest()
