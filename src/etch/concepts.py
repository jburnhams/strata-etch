"""Concepts and the pictures each one has: list them, choose the preferred picture, tag pictures apart, and merge two
concepts that are one thing.

A concept may hold several approved pictures: one per look, and within a look one per set of tags ("side-view",
"flying"). A request that names tags is answered only by a picture that has them all; one that names none gets the
preferred picture (`requests.best_picture_id`).

Merging keeps both names working. The concept that goes leaves its name and heading behind as `source="merged"` aliases,
which imports, specs and drawings follow too (`specs.named_concept`), so nothing makes the second concept again."""

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session
from strata_python.assets.names import parse_tags, parse_variants
from strata_python.contracts import ApiModel, Page
from strata_python.db.writes import lock_row

from etch.assets import PICTURES
from etch.models import (
    Concept,
    ConceptClipText,
    DrawingJob,
    Look,
    Model,
    Picture,
    PictureCheck,
    PictureSpecRecord,
    Sound,
)
from etch.requests import best_picture_id
from etch.specs import PictureRegion, Shows, add_words, named_concept
from etch.words import VOCABULARY

MERGED, WORD = "merged", "word"  # where strata-taxonomy says a name came from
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
    shows: Shows | None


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
    _, answer = best_picture_id(db, c)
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
        ConceptVariant(facet=facet, value=value, picture_id=best_picture_id(db, c, tags=value)[1])
        for facet, values in parse_variants(c.variants).items()
        for value in values
    ]


def _rows(db: Session) -> list[Concept]:
    """One row for each thing, by name. Two that were since found to be one show as the first of them."""
    seen: dict[int, Concept] = {}
    for c in db.scalars(select(Concept).order_by(Concept.id)):
        said = c.said
        if said.id not in seen or c.ref == said.id:
            seen[said.id] = c
    return sorted(seen.values(), key=lambda c: c.name)


def _matches(c: Concept, q: str) -> bool:
    said = c.said
    own = (said.name, said.heading, said.plural, *(n.text for n in said.names if n.source == MERGED))
    return all(any(f" {word}" in f" {text.lower()}" for text in own) for word in q.lower().split())


def _has_gap(db: Session, c: Concept) -> bool:
    return any(v.picture_id is None for v in _variants(db, c))


def page(
    db: Session, q: str = "", show: str | None = None, after: str | None = None, limit: int = 40
) -> Page[ConceptSummary]:
    """Concepts by name. `show` is `several` (more than one picture), `waiting` (a candidate to decide on) or `gaps`
    (a variant with no approved picture). Their names are strata-taxonomy's, so they are filtered and ordered here."""
    if show not in (None, "several", "waiting", "gaps"):
        raise ValueError(f"show must be several, waiting or gaps; not {show!r}.")
    held = None
    if show == "several":
        held = set(db.scalars(select(Picture.concept_id).group_by(Picture.concept_id).having(func.count() > 1)))
    elif show == "waiting":
        held = set(db.scalars(select(Picture.concept_id).where(Picture.status == "candidate")))
    rows: list[Concept] = []
    for c in _rows(db):
        if (after is not None and c.name <= after) or (held is not None and c.id not in held):
            continue
        if not _matches(c, q) or (show == "gaps" and not (c.variants and _has_gap(db, c))):
            continue
        rows.append(c)
        if len(rows) > limit:
            break
    items = [_summary(db, c) for c in rows[:limit]]
    return Page[ConceptSummary](items=items, next=items[-1].name if len(rows) > limit else None)


def detail(db: Session, concept_id: int) -> ConceptDetail:
    c = db.get(Concept, concept_id)
    if c is None:
        raise KeyError(f"There is no concept {concept_id}.")
    rows = db.execute(
        select(Picture, Look).join(Look, Look.id == Picture.look_id).where(Picture.concept_id.in_(PICTURES.same(db, c)))
    ).all()
    rank = {"approved": 0, "candidate": 1, "superseded": 2, "rejected": 3}
    _, answer = best_picture_id(db, c)
    said = c.said
    return ConceptDetail(
        id=c.id,
        name=said.name,
        heading=said.heading,
        plural=said.plural,
        subject_group=said.subject_group,
        description=said.description,
        kind=said.kind,
        also=sorted(
            n.text for n in said.names if n.source == MERGED and n.text not in (said.name, said.heading.lower())
        ),
        words=sorted(n.text for n in said.names if n.source == WORD),
        meaning=said.meaning or None,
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
                shows=Shows.model_validate(p.shows) if p.shows else None,
            )
            for p, look in sorted(rows, key=lambda r: (rank[r[0].status], not r[0].preferred, r[0].id))
        ],
    )


def prefer(db: Session, picture_id: int) -> ConceptDetail:
    """Make an approved picture its concept's preferred one, in place of any other."""
    return detail(db, PICTURES.prefer(db, picture_id).concept_id)


def set_tags(db: Session, picture_id: int, tags: list[str]) -> ConceptDetail:
    """Replace a picture's tags. Two approved pictures in one look need different tags, so a clash is refused."""
    clean = parse_tags(tags)
    p, c = PICTURES.locked(db, picture_id)
    if p.status == "approved":
        clash = db.scalar(
            select(Picture.id).where(
                Picture.concept_id == c.id,
                Picture.look_id == p.look_id,
                Picture.status == "approved",
                Picture.tags == clean,
                Picture.id != p.id,
            )
        )
        if clash is not None:
            look = db.get_one(Look, p.look_id).name
            raise ValueError(f"Picture {clash} is already the approved {look} picture with those tags.")
    p.tags = clean
    db.commit()
    return detail(db, c.id)


def set_shows(db: Session, picture_id: int, shows: Shows) -> ConceptDetail:
    """Replace what a picture is recorded to show. With no fact in it, nothing is recorded any more."""
    p, c = PICTURES.locked(db, picture_id)
    p.shows = shows.model_dump(exclude_none=True) or None
    db.commit()
    return detail(db, c.id)


def set_regions(db: Session, picture_id: int, regions: list[PictureRegion]) -> list[PictureRegion]:
    """Replace a picture's normalised `0..1` named regions (anchors, tap areas). An empty list clears them."""
    p, c = PICTURES.locked(db, picture_id)
    validated = [PictureRegion.model_validate(item) for item in regions]
    if c.kind == "map":
        ids: set[str] = set()
        labels: set[str] = set()
        for region in validated:
            if region.id in ids:
                raise ValueError(f"Map {c.name!r}: duplicate region id {region.id!r}.")
            if region.label.lower() in labels:
                raise ValueError(f"Map {c.name!r}: duplicate region label {region.label!r}.")
            ids.add(region.id)
            labels.add(region.label.lower())
    p.regions = [r.model_dump(mode="json", exclude_none=True) for r in validated] or None
    db.commit()
    return validated


def rename(db: Session, name: str, new: str, tag: str = "") -> ConceptDetail:
    """Give a thing a new name and heading in strata-taxonomy; the old ones stay as names of it. `tag` says which
    pictures the old name meant, for a thing that has grown ("vertical traffic light" becomes "traffic light"; the old
    name: vertical)."""
    tags = parse_tags([tag] if tag.strip() else [])
    old, clean = (" ".join(n.split()).lower() for n in (name, new))
    c = named_concept(db, old)
    if c is None:
        raise KeyError(f"There is no concept called {name!r}.")
    if not clean or len(clean) > 120:
        raise ValueError("Give the concept a name of 1 to 120 characters.")
    taken = VOCABULARY.named(clean)
    if taken is not None and taken[0].id != c.said.id:  # going back to one of its own old names is fine
        raise ValueError(f"{clean!r} is already a name of {taken[0].name!r}.")
    before = sorted({c.name.lower(), c.heading.lower()} - {"", clean})
    VOCABULARY.learn(VOCABULARY.client.change_concept(c.said.id, name=clean, heading=clean, plural=""))
    add_words(c, [(text, MERGED) for text in before], tags)
    return detail(db, c.id)


def _move_models(db: Session, kept: Concept, gone: Concept, extra: str) -> None:
    """`gone`'s 3D models and sounds move to `kept`: removing the concept would take them with it. A model's slot is its
    pack's file, which no merge brings into clash; a sound both have is kept once."""
    has_preferred = db.scalar(select(Model.id).where(Model.concept_id == kept.id, Model.preferred).limit(1))
    for m in db.scalars(select(Model).where(Model.concept_id == gone.id).order_by(Model.id)):
        m.concept_id = kept.id
        m.tags = parse_tags([*m.tags.split(), *extra.split()])
        if has_preferred is not None:
            m.preferred = False
    held = {(x.action, x.at, x.sha256) for x in db.scalars(select(Sound).where(Sound.concept_id == kept.id))}
    for x in db.scalars(select(Sound).where(Sound.concept_id == gone.id).order_by(Sound.id)):
        if (x.action, x.at, x.sha256) in held:
            db.delete(x)
        else:
            x.concept_id = kept.id


def merge(db: Session, keep: str, other: str, tag: str = "") -> ConceptDetail:
    """Make `other` the same thing as `keep`, in strata-taxonomy and here: its pictures move, its names stay. `tag` is
    added to the moved pictures, for a merge of two views of one thing (cat and cat face). Without it, where both have
    an approved picture in the same look and tags, `keep`'s stays approved and the moved one is superseded."""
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
            PICTURES.record(db, p, "superseded", f"{gone.name} was merged into {kept.name}.")
        elif p.status == "approved":
            slots.add((p.look_id, p.tags))  # the tag may have made two of the moved pictures alike
    _move_models(db, kept, gone, extra)
    for model in (PictureSpecRecord, DrawingJob):
        db.execute(update(model).where(model.concept_id == gone.id).values(concept_id=kept.id))
    db.execute(update(PictureCheck).where(PictureCheck.best_concept_id == gone.id).values(best_concept_id=kept.id))

    db.flush()
    db.execute(delete(ConceptClipText).where(ConceptClipText.concept_id == gone.id))
    refs_merged = kept.said.id, gone.said.id
    db.execute(delete(Concept).where(Concept.id == gone.id))
    # Last, so that a refusal there leaves both as they were here too.
    if refs_merged[0] != refs_merged[1]:
        VOCABULARY.learn(VOCABULARY.client.merge_concepts(*refs_merged, extra.split()))
    db.commit()
    return detail(db, kept.id)
