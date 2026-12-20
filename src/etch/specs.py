"""Complex picture specs, interactive regions, by-name concept resolution, and manifest shapes.

Illustrations use plain descriptive names (`"cow"`, `"bat (animal)"`); complex spec-backed assets carry an explicit
prefix (`"map:uk-countries"`, `"diagram:plant-parts"`). Calling apps store those names rather than numeric IDs."""

import hashlib
import json
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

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
            if any(v is not None for v in (self.x0, self.y0, self.x1, self.y1, self.x, self.y, self.r)):
                raise ValueError(f"Polygon region {self.id!r} only takes `points`.")
        elif self.shape == "rect":
            if self.x0 is None or self.y0 is None or self.x1 is None or self.y1 is None:
                raise ValueError(f"Rect region {self.id!r} needs x0, y0, x1 and y1.")
            in_unit(self.x0, "x0")
            in_unit(self.y0, "y0")
            in_unit(self.x1, "x1")
            in_unit(self.y1, "y1")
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
    """Short deterministic SHA-256 of canonical region JSON, or empty string when there are no regions."""
    if raw is None:
        return ""
    canonical = json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()[:16]


def resolve_concept(db: Session, name: str) -> Concept | None:
    """Resolve a descriptive name case-insensitively: heading -> name -> plural -> alias (lowest Concept.id wins)."""
    key = " ".join((name or "").split()).lower()
    if not key:
        return None
    for column in (Concept.heading, Concept.name, Concept.plural):
        row = db.scalar(select(Concept).where(func.lower(column) == key).order_by(Concept.id).limit(1))
        if row is not None:
            return row
    return db.scalar(
        select(Concept)
        .join(ConceptAlias, ConceptAlias.concept_id == Concept.id)
        .where(func.lower(ConceptAlias.text) == key)
        .order_by(Concept.id)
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
    concept = db.scalar(select(Concept).where(Concept.name == clean))
    if concept is None:
        concept = Concept(name=clean, kind=infer_kind(clean, spec.kind))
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
    look = db.scalar(select(Look).where(Look.name == look_name))
    if look is None:
        raise KeyError(f"There is no look called {look_name!r}.")
    concept = db.scalar(select(Concept).where(Concept.name == clean))
    if concept is None:
        concept = Concept(name=clean, kind=infer_kind(clean, kind))
        db.add(concept)
        db.flush()
    elif kind is not None:
        concept.kind = infer_kind(clean, kind)
    spec_id: int | None = None
    if spec_version is not None:
        spec_row = db.scalar(
            select(PictureSpecRecord).where(
                PictureSpecRecord.concept_id == concept.id,
                PictureSpecRecord.version == spec_version,
            )
        )
        if spec_row is None:
            raise KeyError(f"Concept {clean!r} has no spec version {spec_version}.")
        spec_id = spec_row.id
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
    )
    db.add(pic)
    db.commit()
    return pic
