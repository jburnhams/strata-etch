"""Requests: someone asks for a picture by name (and, optionally, for a look). The ask is kept; the answer is read from
the library each time, so it follows approvals with nothing to update (docs/design.md §4 adds the closest match by
meaning and drawing a new one; today a request nobody can answer stays open, which is the list a drawing step will work
from)."""

import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel, Page

from etch import coded, geo, mapdraw, settings
from etch.models import Concept, Look, Picture, PictureRequest
from etch.specs import PictureSpec, name_tags, parse_variants, resolve_concept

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


def _utc(t: datetime.datetime) -> datetime.datetime:
    return t.replace(tzinfo=datetime.UTC) if t.tzinfo is None else t.astimezone(datetime.UTC)


def best_picture_id(
    db: Session, concept_id: int, audience: str | None = None, tags: str = ""
) -> tuple[bool, int | None]:
    """`(has_pictures, id)`: whether the concept has any picture, and the approved one a request is answered with. Only
    pictures with every tag asked for (`parse_tags` form) are considered; of those, the look asked for, else the
    preferred picture, else the first variant (`Concept.variants`: a whole ham), then one not tagged as any, then the others,
    else the default look, else one with no other tags, else the oldest. Shared with `embeddings.match`, so
    both say the same picture."""
    rows = db.execute(
        select(Picture, Look.name)
        .join(Look, Look.id == Picture.look_id)
        .where(Picture.concept_id == concept_id)
        .order_by(Picture.id)
    ).all()
    wanted = set(tags.split())
    approved = [(p, look) for p, look in rows if p.status == "approved" and wanted <= set(p.tags.split())]
    if not approved:
        return bool(rows), None
    default = settings.default_look()
    facets = parse_variants(db.scalar(select(Concept.variants).where(Concept.id == concept_id)) or "").values()
    first, lesser = {v[0] for v in facets}, {value for v in facets for value in v[1:]}

    def rank(p: Picture, look: str) -> tuple[bool, bool, bool, bool, bool, bool, int]:
        tags = set(p.tags.split())
        return (
            look != audience,
            not p.preferred,
            bool(tags & lesser),
            not tags & first,
            look != default,
            bool(tags - first),
            p.id,
        )

    best = min(approved, key=lambda pl: rank(*pl))
    return True, best[0].id


def named_picture_id(
    db: Session, concept: Concept, name: str, audience: str | None = None, tags: str = ""
) -> tuple[bool, int | None]:
    """`best_picture_id` for a concept found by `name`: a merged name ("cat face") first tries the pictures it meant, and
    gets the concept's own answer when none of them is approved."""
    meant = name_tags(db, concept, name)
    if meant:
        has_any, picture_id = best_picture_id(db, concept.id, audience, f"{tags} {meant}")
        if picture_id is not None:
            return has_any, picture_id
    return best_picture_id(db, concept.id, audience, tags)


def _answer(db: Session, r: PictureRequest, concept_cache: dict[str, Concept | None] | None = None) -> RequestOut:
    key = " ".join((r.name or "").split()).lower()
    if concept_cache is not None and key in concept_cache:
        concept = concept_cache[key]
    else:
        concept = resolve_concept(db, r.name)
        if concept_cache is not None:
            concept_cache[key] = concept
    state, picture_id = "open", None
    if concept is not None:
        meant = name_tags(db, concept, r.name) if concept.kind == "map" else ""
        if meant:  # a labelled map is not answered by the blank one
            has_any, picture_id = best_picture_id(db, concept.id, r.audience, meant)
        else:
            has_any, picture_id = named_picture_id(db, concept, r.name, r.audience)
        state = "answered" if picture_id else "unapproved" if has_any else "open"
    spec = PictureSpec.model_validate(r.spec) if r.spec is not None else None
    return RequestOut(
        id=r.id,
        name=r.name,
        audience=r.audience,
        note=r.note,
        created=_utc(r.created),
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
    cache: dict[str, Concept | None] = {}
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
