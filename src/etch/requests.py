"""Requests: someone asks for a picture by name (and, optionally, for a look). The ask is kept; the answer is read from
the library each time, so it follows approvals with nothing to update (docs/design.md §4 adds the closest match by
meaning and drawing a new one; today a request nobody can answer stays open, which is the list a drawing step will work
from)."""

import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.assets.store import as_utc
from strata_python.contracts import ApiModel, Page

from etch import coded, geo, mapdraw
from etch.assets import PICTURES, by_look, resolve_concept
from etch.models import Concept, Look, Picture, PictureRequest
from etch.specs import PictureSpec

MAX_NAME = 120
MAX_NOTE = 300


class RequestOut(ApiModel):
    """A request and what answers it now: `answered` when an approved picture of that name exists (in the look asked for,
    else the default look, else any), `unapproved` when pictures of it exist but none is approved, else `open`."""

    id: int
    name: str
    audience: str | None
    note: str
    created: datetime.datetime
    state: str
    picture_id: int | None
    spec: PictureSpec | None = None


def best_picture_id(
    db: Session, concept: Concept, audience: str | None = None, tags: str = ""
) -> tuple[bool, int | None]:
    """`(has_pictures, id)`: whether the concept has any picture, and the approved one a request is answered with, by the
    rules in `strata_python.assets` (`AssetLibrary.best`). Shared with matching by meaning (`embeddings.match`), so both say the same picture."""
    first, then = by_look(db, audience)
    best = PICTURES.best(db, concept, tags, first=first, then=then)
    if best is not None:
        return True, best.id
    return db.scalar(select(Picture.id).where(Picture.concept_id == concept.id).limit(1)) is not None, None


def _answer(db: Session, r: PictureRequest, cache: dict[str, tuple[Concept, str] | None] | None = None) -> RequestOut:
    key = " ".join((r.name or "").split()).lower()
    if cache is not None and key in cache:
        found = cache[key]
    else:
        found = PICTURES.named(db, r.name)
        if cache is not None:
            cache[key] = found
    state, picture_id = "open", None
    if found is not None:
        concept, meant = found
        has_any, picture_id = best_picture_id(db, concept, r.audience, meant)
        if meant and picture_id is None and concept.kind != "map":  # a labelled map is not answered by the blank one
            has_any, picture_id = best_picture_id(db, concept, r.audience)
        state = "answered" if picture_id else "unapproved" if has_any else "open"
    spec = PictureSpec.model_validate(r.spec) if r.spec is not None else None
    return RequestOut(
        id=r.id,
        name=r.name,
        audience=r.audience,
        note=r.note,
        created=as_utc(r.created),
        state=state,
        picture_id=picture_id,
        spec=spec,
    )


def _map_asked(name: str, note: str, spec: PictureSpec | None) -> geo.MapRequest | None:
    """The map a request asks for: its spec's `canvas.geography` block, else what its words ask for. A spec for some
    other kind of picture that merely mentions a map is left for drawing."""
    if spec is not None:
        block = spec.canvas.get("geography")
        if block is not None:
            return geo.MapRequest.model_validate(block)
        if spec.kind != "map" and not name.lower().startswith("map:"):
            return None
    return geo.detect(f"{name}. {note}. {spec.alt if spec is not None else ''}")


def _drawing_asked(name: str, spec: PictureSpec | None) -> coded.DrawnRequest | None:
    """The code drawing a request asks for: its spec's `canvas.drawn` block, else what its name says. A spec that
    describes more than the name does (elements, relations or labels) is left for drawing."""
    if spec is not None:
        block = spec.canvas.get("drawn")
        if block is not None:
            return coded.DrawnRequest.model_validate(block)
        if spec.elements or spec.relations or spec.labels:
            return None
    return coded.detect(name)


def create(
    db: Session, name: str, audience: str | None = None, note: str = "", spec: PictureSpec | None = None
) -> RequestOut:
    """Keep a request. ValueError (a 400) with the sentence when the name is empty or too long, the note is too long, or
    the look asked for does not exist."""
    clean = " ".join((name or "").split())
    if not clean:
        raise ValueError("Say what the picture should show.")
    if len(clean) > MAX_NAME:
        raise ValueError(f"Use at most {MAX_NAME} characters for the name; this is {len(clean)}.")
    note = (note or "").strip()
    if len(note) > MAX_NOTE:
        raise ValueError(f"Use at most {MAX_NOTE} characters for the note; this is {len(note)}.")
    audience = (audience or "").strip() or None
    if audience is not None and db.scalar(select(Look.id).where(Look.name == audience)) is None:
        names = ", ".join(db.scalars(select(Look.name).order_by(Look.name)))
        raise ValueError(f"There is no look called {audience!r}; the looks are {names or 'none yet'}.")
    # Words that ask for a map are drawn now, from data, and filed for review under the map's own name.
    if resolve_concept(db, clean) is None:
        wanted = _map_asked(clean, note, spec)
        if wanted is not None:
            wanted.look = audience if audience in mapdraw.STYLES else None
            from etch import maps_saved  # late: the library it files into reaches back to this module

            clean = maps_saved.save(db, wanted).name
        elif (drawn := _drawing_asked(clean, spec)) is not None:
            drawn.look = audience if audience in coded.LOOKS else None
            from etch import coded_saved  # late, as maps_saved is

            clean = coded_saved.save(db, drawn).name
    spec_data = PictureSpec.model_validate(spec).model_dump(mode="json") if spec is not None else None
    row = PictureRequest(name=clean, audience=audience, note=note, spec=spec_data)
    db.add(row)
    db.commit()
    return _answer(db, row)


def page(db: Session, after: int | None = None, limit: int = 20) -> Page[RequestOut]:
    """Requests, newest first, `limit` at a time; `after` is the id of the last one the client holds (ids grow with time
    and are never reused, so it still works when that request has itself been removed)."""
    stmt = select(PictureRequest).order_by(PictureRequest.id.desc()).limit(limit + 1)
    if after is not None:
        stmt = stmt.where(PictureRequest.id < after)
    rows = list(db.scalars(stmt))
    cache: dict[str, tuple[Concept, str] | None] = {}
    items = [_answer(db, r, cache) for r in rows[:limit]]
    return Page[RequestOut](items=items, next=str(items[-1].id) if len(rows) > limit else None)


def count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(PictureRequest)) or 0


def remove(db: Session, request_id: int) -> RequestOut:
    """Remove a request and return it. KeyError (a 404) when there is none."""
    row = db.get(PictureRequest, request_id)
    if row is None:
        raise KeyError(f"There is no request {request_id}.")
    gone = _answer(db, row)
    db.delete(row)
    db.commit()
    return gone
