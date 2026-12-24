"""Complex picture specs, interactive regions, by-name concept resolution, and manifest shapes.

Illustrations use plain descriptive names (`"cow"`, `"bat (animal)"`); complex spec-backed assets carry an explicit
prefix (`"map:uk-countries"`, `"diagram:plant-parts"`). Calling apps store those names rather than numeric IDs."""

import hashlib
import json
import re
from collections.abc import Iterable, Sequence
from typing import Any, Literal

from pydantic import Field, model_validator
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch.iconsets import refuse_icon_set
from etch.models import Concept, ConceptAlias, Look, Picture, PictureSpecRecord

CONCEPT_KINDS = ("illustration", "diagram", "map")
ALIAS_SOURCES = ("taxonomy", "proposed")
PREFIX_KIND: dict[str, str] = {"map:": "map", "diagram:": "diagram"}


class PictureRegion(ApiModel):
    """One named interactive area on a picture in normalised `0..1` coordinates (matching `strata_python.exercises`)."""

    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    shape: Literal["polygon", "rect", "circle"]
    points: list[tuple[float, float]] | None = None
    x0: float | None = None
    y0: float | None = None
    x1: float | None = None
    y1: float | None = None
    x: float | None = None
    y: float | None = None
    r: float | None = None
    more: list[list[tuple[float, float]]] | None = None  # a polygon's other parts (islands); `points` is the largest

    @model_validator(mode="after")
    def _check_geometry(self) -> "PictureRegion":
        def in_unit(v: float, name: str) -> None:
            if not 0.0 <= v <= 1.0:
                raise ValueError(f"Region {self.id!r}: {name} must be between 0 and 1, not {v}.")

        if self.shape == "polygon":
            if self.points is None or len(self.points) < 3:
                raise ValueError(f"Polygon region {self.id!r} needs at least 3 points.")
            for i, (px, py) in enumerate(self.points):
                in_unit(px, f"points[{i}][0]")
                in_unit(py, f"points[{i}][1]")
            for part in self.more or []:
                if len(part) < 3 or not all(0.0 <= v <= 1.0 for point in part for v in point):
                    raise ValueError(f"Polygon region {self.id!r}: each part of `more` needs 3 points between 0 and 1.")
            if any(v is not None for v in (self.x0, self.y0, self.x1, self.y1, self.x, self.y, self.r)):
                raise ValueError(f"Polygon region {self.id!r} only takes `points`.")
        elif self.shape == "rect":
            if self.x0 is None or self.y0 is None or self.x1 is None or self.y1 is None:
                raise ValueError(f"Rect region {self.id!r} needs x0, y0, x1 and y1.")
            in_unit(self.x0, "x0")
            in_unit(self.y0, "y0")
            in_unit(self.x1, "x1")
            in_unit(self.y1, "y1")
            if self.x0 >= self.x1:
                raise ValueError(f"Rect region {self.id!r}: x0 ({self.x0}) must be less than x1 ({self.x1}).")
            if self.y0 >= self.y1:
                raise ValueError(f"Rect region {self.id!r}: y0 ({self.y0}) must be less than y1 ({self.y1}).")
            if self.points is not None or any(v is not None for v in (self.x, self.y, self.r)):
                raise ValueError(f"Rect region {self.id!r} only takes x0, y0, x1 and y1.")
        else:
            if self.x is None or self.y is None or self.r is None:
                raise ValueError(f"Circle region {self.id!r} needs x, y and r.")
            in_unit(self.x, "x")
            in_unit(self.y, "y")
            in_unit(self.r, "r")
            if self.r <= 0.0:
                raise ValueError(f"Circle region {self.id!r}: r must be greater than 0.")
            if self.points is not None or any(v is not None for v in (self.x0, self.y0, self.x1, self.y1)):
                raise ValueError(f"Circle region {self.id!r} only takes x, y and r.")
        return self


def _empty_dicts() -> list[dict[str, Any]]:
    return []


class PictureSpec(ApiModel):
    """Look-independent structured brief for a complex diagram, map or scene (shared with `strata-agent` diagram)."""

    kind: Literal["illustration", "diagram", "map"] = "diagram"
    elements: list[dict[str, Any]] = Field(default_factory=_empty_dicts)
    relations: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    forbidden: list[str] = Field(default_factory=list)
    canvas: dict[str, Any] = Field(default_factory=dict)
    alt: str = ""


class PictureMeta(ApiModel):
    """Metadata returned for a picture resolved by descriptive name."""

    picture_id: int
    name: str
    heading: str
    kind: str
    look: str
    svg_sha256: str
    spec_version: int | None
    regions: list[PictureRegion] | None
    alt: str
    licence: str
    attribution: str
    tags: list[str]


class ManifestItem(ApiModel):
    """One approved picture inside a content-addressed manifest snapshot."""

    name: str
    heading: str
    kind: str
    svg_sha256: str
    regions_hash: str


class Manifest(ApiModel):
    """Content-addressed snapshot of all approved pictures for a look (pinned by consumer apps and R2 exports)."""

    manifest_hash: str
    look: str
    items: list[ManifestItem]


def infer_kind(name: str, explicit: str | None = None) -> str:
    """Validate `explicit` kind when supplied, else infer from a `map:`/`diagram:` prefix."""
    if explicit is not None:
        cleaned = explicit.strip().lower()
        if cleaned not in CONCEPT_KINDS:
            raise ValueError(f"Concept kind must be one of {', '.join(CONCEPT_KINDS)}; not {explicit!r}.")
        return cleaned
    lower = name.strip().lower()
    for prefix, kind in PREFIX_KIND.items():
        if lower.startswith(prefix):
            return kind
    return "illustration"


def parse_regions(raw: list[dict[str, Any]] | None) -> list[PictureRegion] | None:
    if raw is None:
        return None
    return [PictureRegion.model_validate(item) for item in raw]


def regions_hash(raw: list[dict[str, Any]] | None) -> str:
    """Short deterministic SHA-256 of canonical validated region JSON, or empty string when absent or empty."""
    parsed = parse_regions(raw)
    if not parsed:
        return ""
    payload = [r.model_dump(mode="json", exclude_none=True) for r in parsed]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()[:16]


# Alias sources a concept merge leaves behind: the merged concept's own names, and its loose search words.
MERGED, MERGED_WORD = "merged", "merged-word"
WORD = "word"  # an everyday word that means the concept (taxonomy.words_for)
# A search word the taxonomy gives a concept. It says the two go together ("car" with aerial tramway, "bowl" with
# american football), never that the word is a name for it, so no lookup by name may answer from one.
KEYWORD = "keyword"
NOT_NAMES = (KEYWORD, MERGED_WORD)
TAG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def parse_tags(tags: Iterable[str]) -> str:
    """Picture tags as they are stored: lower case, sorted, no repeats, spaces between. ValueError for a bad one."""
    clean = sorted({"-".join(t.lower().split()) for t in tags if t.strip()})
    for t in clean:
        if len(t) > 30 or not TAG.fullmatch(t):
            raise ValueError(f"A tag is letters, digits and hyphens, at most 30 characters; not {t!r}.")
    if len(clean) > 12:
        raise ValueError(f"Use at most 12 tags; this is {len(clean)}.")
    return " ".join(clean)


def parse_variants(text: str) -> dict[str, list[str]]:
    """A concept's variants by facet, from `cut: whole sliced; view: side-view front-view`. The first value of a facet is
    the one a plain request means. ValueError for anything else."""
    out: dict[str, list[str]] = {}
    for part in filter(None, (p.strip() for p in text.split(";"))):
        facet, _, listed = part.partition(":")
        values = listed.split()
        if not TAG.fullmatch(facet) or len(values) < 2 or len(set(values)) < len(values) or facet in out:
            raise ValueError(f"Variants are a facet and two or more values, as in 'cut: whole sliced'; not {part!r}.")
        parse_tags(values)
        out[facet] = values
    return out


def named_concept(db: Session, clean: str) -> Concept | None:
    """The concept with exactly this name, or the one a concept of this name was merged into. Writers use it, so a
    merged name never makes a second concept again."""
    concept = db.scalar(select(Concept).where(Concept.name == clean))
    if concept is not None:
        return concept
    return db.scalar(
        select(Concept)
        .join(ConceptAlias, ConceptAlias.concept_id == Concept.id)
        .where(ConceptAlias.source == MERGED, ConceptAlias.text == clean)
        .order_by(Concept.id)
        .limit(1)
    )


def name_tags(db: Session, concept: Concept, name: str) -> str:
    """The tags a merged name stands for ("cat face": `face`), or "" for any other name of the concept."""
    key = " ".join((name or "").split()).lower()
    if key in (concept.name.lower(), concept.heading.lower()):
        return ""
    found = db.scalar(
        select(ConceptAlias.tags).where(
            ConceptAlias.concept_id == concept.id, ConceptAlias.source == MERGED, func.lower(ConceptAlias.text) == key
        )
    )
    return found or ""


def resolve_concept(db: Session, name: str) -> Concept | None:
    """Resolve a descriptive name case-insensitively in one query: heading -> name -> plural -> alias (lowest id wins).
    A keyword is not a name (`NOT_NAMES`): no picture is a better answer than a picture of something else."""
    key = " ".join((name or "").split()).lower()
    if not key:
        return None
    alias_ids = select(ConceptAlias.concept_id).where(
        func.lower(ConceptAlias.text) == key, ConceptAlias.source.not_in(NOT_NAMES)
    )
    priority = case(
        (func.lower(Concept.heading) == key, 0),
        (func.lower(Concept.name) == key, 1),
        (func.lower(Concept.plural) == key, 2),
        else_=3,
    )
    return db.scalar(
        select(Concept)
        .where(
            or_(
                func.lower(Concept.heading) == key,
                func.lower(Concept.name) == key,
                func.lower(Concept.plural) == key,
                Concept.id.in_(alias_ids),
            )
        )
        .order_by(priority, Concept.id)
        .limit(1)
    )


def save_spec(
    db: Session,
    name: str,
    spec: PictureSpec,
    *,
    author_model: str = "",
    prompt_version: str = "",
) -> PictureSpecRecord:
    """Store the next immutable `PictureSpec` version for `name`, creating the concept if it does not exist yet."""
    clean = " ".join((name or "").split()).lower()
    if not clean:
        raise ValueError("Say which concept the spec belongs to.")
    concept = named_concept(db, clean)
    if concept is not None and (tags := name_tags(db, concept, clean)):
        # Its spec would become the concept's latest, and the next plain drawing of the concept would follow it.
        raise ValueError(f"{clean!r} is {concept.name!r} tagged {tags}; save the spec for {concept.name!r}.")
    if concept is None:
        # Let a `map:`/`diagram:` prefix win over PictureSpec.kind's `"diagram"` default unless the caller set `kind`.
        explicit_kind = spec.kind if "kind" in spec.model_fields_set else None
        concept = Concept(name=clean, kind=infer_kind(clean, explicit_kind))
        db.add(concept)
        db.flush()
    current_max = (
        db.scalar(select(func.max(PictureSpecRecord.version)).where(PictureSpecRecord.concept_id == concept.id)) or 0
    )
    record = PictureSpecRecord(
        concept_id=concept.id,
        version=int(current_max) + 1,
        body=spec.model_dump(mode="json"),
        author_model=author_model,
        prompt_version=prompt_version,
    )
    db.add(record)
    db.commit()
    return record


def put_picture(
    db: Session,
    name: str,
    look_name: str,
    svg: str,
    *,
    origin: str = "generated",
    source_ref: str = "",
    status: str = "candidate",
    regions: Sequence[PictureRegion] | None = None,
    spec_version: int | None = None,
    kind: str | None = None,
) -> Picture:
    """Insert a picture SVG for `name` in `look_name`, optionally linked to a spec version and hit-regions."""
    from etch.library import STATUSES, digest

    clean = " ".join((name or "").split()).lower()
    if not clean:
        raise ValueError("Say what the picture should show.")
    if status not in STATUSES:
        raise ValueError(f"The status must be one of {', '.join(STATUSES)}; not {status!r}.")
    if origin != "imported":
        refuse_icon_set(look_name)
    look = db.scalar(select(Look).where(Look.name == look_name))
    if look is None:
        raise KeyError(f"There is no look called {look_name!r}.")
    concept = named_concept(db, clean)
    resolved_kind = infer_kind(clean, kind) if (concept is None or kind is not None) else None
    spec_id: int | None = None
    if spec_version is not None:
        if concept is None:
            raise KeyError(f"Concept {clean!r} has no spec version {spec_version}.")
        spec_row = db.scalar(
            select(PictureSpecRecord).where(
                PictureSpecRecord.concept_id == concept.id,
                PictureSpecRecord.version == spec_version,
            )
        )
        if spec_row is None:
            raise KeyError(f"Concept {clean!r} has no spec version {spec_version}.")
        spec_id = spec_row.id
    if concept is None:
        concept = Concept(name=clean, kind=resolved_kind or "illustration")
        db.add(concept)
        db.flush()
    elif resolved_kind is not None:
        concept.kind = resolved_kind
    regions_json = [r.model_dump(mode="json", exclude_none=True) for r in regions] if regions is not None else None
    sha = digest(svg)
    pic = Picture(
        concept_id=concept.id,
        look_id=look.id,
        svg=svg,
        svg_sha256=sha,
        origin=origin,
        source_ref=source_ref or f"{origin}:{sha[:16]}",
        status=status,
        spec_id=spec_id,
        regions=regions_json,
        tags=name_tags(db, concept, clean),
    )
    db.add(pic)
    db.commit()
    return pic


def described(db: Session, name: str, version: int | None = None) -> bool:
    """Whether the concept's brief (the latest, or that version) asks for more than its name."""
    concept = resolve_concept(db, name)
    if concept is None:
        return False
    stmt = select(PictureSpecRecord.body).where(PictureSpecRecord.concept_id == concept.id)
    if version is not None:
        stmt = stmt.where(PictureSpecRecord.version == version)
    body = db.scalar(stmt.order_by(PictureSpecRecord.version.desc()).limit(1))
    return body is not None and any(body.get(key) for key in ("elements", "relations", "labels"))
