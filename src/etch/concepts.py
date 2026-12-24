"""Concepts and the pictures each one has: list them, choose the preferred picture, tag pictures apart, and merge two
concepts that are one thing.

A concept may hold several approved pictures: one per look, and within a look one per set of tags ("side-view",
"flying"). A request that names tags is answered only by a picture that has them all; one that names none gets the
preferred picture (`requests.best_picture_id`).

Merging keeps both names working. The concept that goes leaves its name and heading behind as `source="merged"` aliases,
which imports, specs and drawings follow too (`specs.named_concept`), so nothing makes the second concept again."""

from sqlalchemy import Select, delete, func, or_, select, update
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel, Page
from strata_python.db.writes import lock_row

from etch import library
from etch.models import (
    Concept,
    ConceptAlias,
    ConceptClipText,
    ConceptEmbedding,
    DrawingJob,
    Look,
    Picture,
    PictureCheck,
    PictureSpecRecord,
)
from etch.requests import best_picture_id
from etch.specs import MERGED, MERGED_WORD, NOT_NAMES, WORD, named_concept, parse_tags, parse_variants

SOURCE_REF_LIMIT = 160  # Picture.source_ref


class ConceptSummary(ApiModel):
    """A concept as the list shows it. `picture_id` is the picture a plain request gets, else its newest candidate."""

    id: int
    name: str
    heading: str
    subject_group: str
    pictures: int
    approved: int
    waiting: int
    picture_id: int | None


class ConceptPicture(ApiModel):
    id: int
    look: str
    look_title: str
    status: str
    origin: str
    picture_tags: list[str]
    preferred: bool


class ConceptVariant(ApiModel):
    """One variant the taxonomy lists for a concept; `picture_id` is null while no approved picture has its tag."""

    facet: str
    value: str
    picture_id: int | None


class ConceptDetail(ApiModel):
    """A concept with every picture it has. `words` are everyday words that find it by what they mean, and `meaning` its
    id in WordNet (strata-taxonomy says both). `answer_id` is the picture a request with no look or tags gets."""

    id: int
    name: str
    heading: str
    plural: str
    subject_group: str
    description: str
    kind: str
    also: list[str]
    words: list[str]
    meaning: str | None
    answer_id: int | None
    variants: list[ConceptVariant]
    pictures: list[ConceptPicture]


def _summary(db: Session, c: Concept) -> ConceptSummary:
    rows = db.execute(select(Picture.id, Picture.status).where(Picture.concept_id == c.id).order_by(Picture.id)).all()
    waiting = [i for i, status in rows if status == "candidate"]
    _, answer = best_picture_id(db, c.id)
    return ConceptSummary(
        id=c.id,
        name=c.name,
        heading=c.heading,
        subject_group=c.subject_group,
        pictures=len(rows),
        approved=sum(status == "approved" for _, status in rows),
        waiting=len(waiting),
        picture_id=answer or (waiting[-1] if waiting else None),
    )


def _variants(db: Session, c: Concept) -> list[ConceptVariant]:
    return [
        ConceptVariant(facet=facet, value=value, picture_id=best_picture_id(db, c.id, tags=value)[1])
        for facet, values in parse_variants(c.variants).items()
        for value in values
    ]


def _with_gaps(db: Session) -> list[int]:
    listed = db.scalars(select(Concept).where(Concept.variants != "")).all()  # a few dozen
    return [c.id for c in listed if any(v.picture_id is None for v in _variants(db, c))]


def _found(stmt: Select[Concept], q: str) -> Select[Concept]:
    for word in q.lower().split():
        like = library.escape_like(word)
        aliased = select(ConceptAlias.concept_id).where(
            ConceptAlias.source == MERGED, func.lower(ConceptAlias.text).like(f"{like}%", escape="\\")
        )
        stmt = stmt.where(
            or_(
                *(
                    func.lower(col).like(pattern, escape="\\")
                    for col in (Concept.name, Concept.heading, Concept.plural)
                    for pattern in (f"{like}%", f"% {like}%")
                ),
                Concept.id.in_(aliased),
            )
        )
    return stmt


def page(
    db: Session, q: str = "", show: str | None = None, after: str | None = None, limit: int = 40
) -> Page[ConceptSummary]:
    """Concepts by name. `show` is `several` (more than one picture), `waiting` (a candidate to decide on) or `gaps`
    (a variant with no approved picture)."""
    if show not in (None, "several", "waiting", "gaps"):
        raise ValueError(f"show must be several, waiting or gaps; not {show!r}.")
    stmt = _found(select(Concept).order_by(Concept.name).limit(limit + 1), q)
    if show == "several":
        stmt = stmt.where(
            Concept.id.in_(select(Picture.concept_id).group_by(Picture.concept_id).having(func.count() > 1))
        )
    elif show == "waiting":
        stmt = stmt.where(Concept.id.in_(select(Picture.concept_id).where(Picture.status == "candidate")))
    elif show == "gaps":
        stmt = stmt.where(Concept.id.in_(_with_gaps(db)))
    if after is not None:
        stmt = stmt.where(Concept.name > after)
    rows = list(db.scalars(stmt))
    items = [_summary(db, c) for c in rows[:limit]]
    return Page[ConceptSummary](items=items, next=items[-1].name if len(rows) > limit else None)


def detail(db: Session, concept_id: int) -> ConceptDetail:
    c = db.get(Concept, concept_id)
    if c is None:
        raise KeyError(f"There is no concept {concept_id}.")
    rows = db.execute(
        select(Picture, Look).join(Look, Look.id == Picture.look_id).where(Picture.concept_id == c.id)
    ).all()
    rank = {"approved": 0, "candidate": 1, "superseded": 2, "rejected": 3}
    _, answer = best_picture_id(db, c.id)
    return ConceptDetail(
        id=c.id,
        name=c.name,
        heading=c.heading,
        plural=c.plural,
        subject_group=c.subject_group,
        description=c.description,
        kind=c.kind,
        also=list(
            db.scalars(
                select(ConceptAlias.text)
                .where(ConceptAlias.concept_id == c.id, ConceptAlias.source == MERGED)
                .order_by(ConceptAlias.text)
            )
        ),
        words=list(
            db.scalars(
                select(ConceptAlias.text)
                .where(ConceptAlias.concept_id == c.id, ConceptAlias.source == WORD)
                .order_by(ConceptAlias.text)
            )
        ),
        meaning=c.meaning or None,
        answer_id=answer,
        variants=_variants(db, c),
        pictures=[
            ConceptPicture(
                id=p.id,
                look=look.name,
                look_title=look.title,
                status=p.status,
                origin=p.origin,
                picture_tags=p.tags.split(),
                preferred=p.preferred,
            )
            for p, look in sorted(rows, key=lambda r: (rank[r[0].status], not r[0].preferred, r[0].id))
        ],
    )


def prefer(db: Session, picture_id: int) -> ConceptDetail:
    """Make an approved picture its concept's preferred one, in place of any other."""
    p, c, _ = library.review_row(db, picture_id)
    if p.status != "approved":
        raise ValueError(f"Only an approved picture can be preferred; this picture is {p.status}.")
    db.execute(update(Picture).where(Picture.concept_id == c.id, Picture.id != p.id).values(preferred=False))
    p.preferred = True
    db.commit()
    return detail(db, c.id)


def set_tags(db: Session, picture_id: int, tags: list[str]) -> ConceptDetail:
    """Replace a picture's tags. Two approved pictures in one look need different tags, so a clash is refused."""
    clean = parse_tags(tags)
    p, c, look = library.review_row(db, picture_id)
    if p.status == "approved":
        clash = db.scalar(
            select(Picture.id).where(
                Picture.concept_id == c.id,
                Picture.look_id == look.id,
                Picture.status == "approved",
                Picture.tags == clean,
                Picture.id != p.id,
            )
        )
        if clash is not None:
            raise ValueError(f"Picture {clash} is already the approved {look.name} picture with those tags.")
    p.tags = clean
    db.commit()
    return detail(db, c.id)


def _leave_name(db: Session, already: dict[str, ConceptAlias], concept_id: int, text: str, tags: str) -> None:
    if text not in already:
        already[text] = ConceptAlias(concept_id=concept_id, text=text, source=MERGED)
        db.add(already[text])
    already[text].source, already[text].tags = MERGED, tags


def rename(db: Session, name: str, new: str, tag: str = "") -> ConceptDetail:
    """Give a concept a new name and heading; the old ones stay as aliases. `tag` says which pictures the old name
    meant, for a concept that has grown ("vertical traffic light" becomes "traffic light"; the old name: vertical)."""
    tags = parse_tags([tag] if tag.strip() else [])
    old, clean = (" ".join(n.split()).lower() for n in (name, new))
    c = named_concept(db, old)
    if c is None:
        raise KeyError(f"There is no concept called {name!r}.")
    if not clean or len(clean) > 120:
        raise ValueError("Give the concept a name of 1 to 120 characters.")
    taken = named_concept(db, clean) or db.scalar(select(Concept).where(func.lower(Concept.heading) == clean))
    if taken is not None and taken.id != c.id:  # going back to one of its own old names is fine
        raise ValueError(f"{clean!r} is already a name of {taken.name!r}.")
    concept_id = c.id
    db.rollback()
    c = lock_row(db, Concept, concept_id)
    already = {a.text.lower(): a for a in db.scalars(select(ConceptAlias).where(ConceptAlias.concept_id == c.id))}
    for text in sorted({c.name.lower(), c.heading.lower()} - {"", clean}):
        _leave_name(db, already, c.id, text, tags)
    if clean in already:
        db.delete(already[clean])
    c.name = c.heading = clean
    c.plural = ""
    db.commit()
    return detail(db, c.id)


def merge(db: Session, keep: str, other: str, tag: str = "") -> ConceptDetail:
    """Move everything `other` has to `keep`, leave its names as aliases and remove it, in one commit. `tag` is added to
    the moved pictures, for a merge of two views of one thing (cat and cat face). Without it, where both have an
    approved picture in the same look and tags, `keep`'s stays approved and the moved one is superseded."""
    extra = parse_tags([tag] if tag.strip() else [])
    found: list[Concept] = []
    for name in (keep, other):
        c = named_concept(db, " ".join(name.split()).lower())
        if c is None:
            raise KeyError(f"There is no concept called {name!r}.")
        found.append(c)
    ids = (found[0].id, found[1].id)
    if ids[0] == ids[1]:
        raise ValueError(f"{keep!r} and {other!r} are already one concept.")
    db.rollback()  # the lookups above are not the snapshot to write from: lock first, always lowest id first
    locked = {i: lock_row(db, Concept, i) for i in sorted(ids)}
    kept, gone = locked[ids[0]], locked[ids[1]]
    if kept.kind != gone.kind:
        raise ValueError(f"{kept.name!r} is a {kept.kind} and {gone.name!r} is a {gone.kind}; they cannot be merged.")
    with_specs = set(
        db.scalars(select(PictureSpecRecord.concept_id).where(PictureSpecRecord.concept_id.in_(ids)).distinct())
    )
    if len(with_specs) == 2:
        raise ValueError(f"{kept.name!r} and {gone.name!r} both have specs; their versions would clash.")

    mine = list(db.scalars(select(Picture).where(Picture.concept_id == kept.id)))
    slots = {(p.look_id, p.tags) for p in mine if p.status == "approved"}
    refs = {(p.look_id, p.source_ref) for p in mine}
    has_preferred = any(p.preferred for p in mine)
    for p in db.scalars(select(Picture).where(Picture.concept_id == gone.id).order_by(Picture.id)):
        if (p.look_id, p.source_ref) in refs:  # both names were given the same icon; a picture's source is unique
            p.source_ref = f"{p.source_ref} ({gone.name})"[:SOURCE_REF_LIMIT]
        p.concept_id = kept.id
        p.tags = parse_tags([*p.tags.split(), *extra.split()])
        if has_preferred:
            p.preferred = False
        if p.status == "approved" and (p.look_id, p.tags) in slots:
            library.record_decision(db, p, "superseded", f"{gone.name} was merged into {kept.name}.", "operator")
        elif p.status == "approved":
            slots.add((p.look_id, p.tags))  # the tag may have made two of the moved pictures alike
    for model in (PictureSpecRecord, DrawingJob):
        db.execute(update(model).where(model.concept_id == gone.id).values(concept_id=kept.id))
    db.execute(update(PictureCheck).where(PictureCheck.best_concept_id == gone.id).values(best_concept_id=kept.id))

    names = {gone.name.lower(), gone.heading.lower()}
    have = {kept.name.lower(), kept.heading.lower(), ""}
    already = {a.text.lower(): a for a in db.scalars(select(ConceptAlias).where(ConceptAlias.concept_id == kept.id))}
    for text in sorted(names - have):
        _leave_name(db, already, kept.id, text, extra)
    for a in list(db.scalars(select(ConceptAlias).where(ConceptAlias.concept_id == gone.id))):
        text = a.text.lower()
        if a.source not in NOT_NAMES and text not in have:
            _leave_name(db, already, kept.id, text, parse_tags([*a.tags.split(), *extra.split()]))
        elif text not in already and text not in have:
            # A search word of the concept that went. Kept apart from `keyword`, which a taxonomy load replaces.
            already[text] = ConceptAlias(concept_id=kept.id, text=a.text, source=MERGED_WORD)
            db.add(already[text])
    kept.variants = kept.variants or gone.variants
    kept.tags = " ".join(dict.fromkeys([*kept.tags.split(), *gone.tags.split()]))
    db.flush()
    for model in (ConceptAlias, ConceptEmbedding, ConceptClipText):
        db.execute(delete(model).where(model.concept_id == gone.id))
    db.execute(delete(Concept).where(Concept.id == gone.id))
    db.commit()
    return detail(db, kept.id)
