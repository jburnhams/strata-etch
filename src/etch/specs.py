"""Complex picture specs, interactive regions, by-name concept resolution, and manifest shapes.

Illustrations use plain descriptive names (`"cow"`, `"bat (animal)"`); complex spec-backed assets carry an explicit
prefix (`"map:uk-countries"`, `"diagram:plant-parts"`). Calling apps store those names rather than numeric IDs."""

import hashlib
import json
from collections.abc import Sequence
from typing import Annotated, Any, Literal, Self

from pydantic import ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.assets.store import NOT_NAMES
from strata_python.clients.taxonomy import ConceptName
from strata_python.colours import Part
from strata_python.contracts import ApiModel
from strata_python.scene import Colour, State

from etch.assets import resolve_concept
from etch.iconsets import refuse_icon_set
from etch.models import Concept, Look, Picture, PictureSpecRecord
from etch.words import VOCABULARY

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
    # For a later scene of a story: the picture it must match, by concept name ("story fox-1") or handle ("#42").
    first_scene: str = ""


class Shows(ApiModel):
    """What a picture can be seen to show, so that a question about a scene is asked only when the picture answers it
    (`strata_python.scene_questions`). A fact left out is not known, never "no": a table of several colours, or one
    nobody has looked at, has no `colour`. What a thing is made of cannot be seen, so it has no place here."""

    model_config = ConfigDict(extra="forbid")

    colour: Colour | None = None  # the one colour a child would call it
    state: State | None = None
    part: str | None = Field(default=None, min_length=1, max_length=40)  # the broken part of a broken thing
    doing: str | None = Field(default=None, min_length=1, max_length=20)  # what a person or animal is doing
    # Every name it could fairly be given, whatever it is for: the picture of "dig" is ["dog", "puppy"]. Empty: looked
    # at, and nothing nameable is in it.
    things: list[Annotated[str, Field(min_length=1, max_length=40)]] | None = Field(default=None, max_length=12)

    @model_validator(mode="after")
    def _broken(self) -> "Shows":
        if self.part and self.state != "broken":
            raise ValueError("Only a broken thing has a broken part.")
        return self


class PictureMeta(ApiModel):
    """Metadata returned for a picture resolved by descriptive name."""

    picture_id: int
    concept_id: int  # strata-taxonomy's, so it names the same thing in every app
    source_ref: str  # where an import came from ("noto:cat"), "" or Etch's own record otherwise
    status: str
    name: str
    heading: str
    kind: str
    look: str
    svg_sha256: str
    spec_version: int | None
    regions: list[PictureRegion] | None  # tap areas in 0..1 of the picture's width and height
    width: float | None = None  # the drawing's own size (its viewBox), so an app can lay it out before loading it
    height: float | None = None
    alt: str
    licence: str
    attribution: str
    tags: list[str]
    shows: Shows | None = None  # none until someone records it
    parts: list[Part] = Field(default_factory=list[Part])  # what can be recoloured (`?colour=`), none when nothing can


class Wanted(ApiModel):
    """One picture an app means to show: by `picture_id`, by `concept_id` (with `look` and `tags`, as the concept route
    takes them) or by `name`."""

    picture_id: int | None = None
    concept_id: int | None = None
    name: str = ""
    look: str = ""
    tags: list[str] = Field(default_factory=lambda: list[str]())

    @model_validator(mode="after")
    def _names_one(self) -> Self:
        """An item naming nothing must not be answered as if it named something."""
        if (self.picture_id is not None) + (self.concept_id is not None) + bool(self.name.strip()) != 1:
            raise ValueError("Name each picture by exactly one of picture_id, concept_id or name.")
        return self


class StatusIn(ApiModel):
    items: list[Wanted] = Field(max_length=500)


class StatusOut(ApiModel):
    available: list[bool]  # in the order asked: whether the route for that item would answer with a picture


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


def named_concept(db: Session, clean: str) -> Concept | None:
    """Etch's row for the thing a name means, merged and everyday names included."""
    from etch.assets import resolve_concept  # late: `assets` reaches this module through the drawing code

    return resolve_concept(db, clean)


def name_tags(clean: str) -> str:
    """The tags a name stands for ("cat face": `face`), or "" for a concept's own name."""
    hit = VOCABULARY.named(clean)
    return hit[1] if hit else ""


def hold_concept(db: Session, clean: str, **fields: str) -> Concept:
    """Etch's row for a name, telling strata-taxonomy of a thing it does not have, or of a blank it can fill."""
    from etch.assets import PICTURES

    concept, _ = VOCABULARY.tell(clean, **fields)  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
    return PICTURES.held(db, concept)


def add_words(concept: Concept, words: Sequence[tuple[str, str]], tags: str = "") -> int:
    """Give a thing other words, as (word, source) with the tags they stand for; those it has are left. Answers how
    many were new."""
    own = {concept.name, concept.heading.lower()}
    named = own | {n.text for n in concept.said.names if n.source not in NOT_NAMES}
    searched = own | {n.text for n in concept.said.names}
    added = 0
    for word, source in words:
        text = " ".join(word.split()).lower()
        have = searched if source in NOT_NAMES else named  # a name outranks a search word of the same text
        if text and text not in have:
            VOCABULARY.learn(VOCABULARY.client.add_concept_name(concept.ref, ConceptName(text, tags, source)))
            searched.add(text)
            if source not in NOT_NAMES:
                named.add(text)
            added += 1
    return added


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
    if concept is not None and (tags := name_tags(clean)):
        # Its spec would become the concept's latest, and the next plain drawing of the concept would follow it.
        raise ValueError(f"{clean!r} is {concept.name!r} tagged {tags}; save the spec for {concept.name!r}.")
    if concept is None:
        # Let a `map:`/`diagram:` prefix win over PictureSpec.kind's `"diagram"` default unless the caller set `kind`.
        explicit_kind = spec.kind if "kind" in spec.model_fields_set else None
        concept = hold_concept(db, clean, kind=infer_kind(clean, explicit_kind))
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
        concept = hold_concept(db, clean, kind=resolved_kind or "illustration")
    elif resolved_kind is not None and resolved_kind != concept.kind:
        VOCABULARY.learn(VOCABULARY.client.change_concept(concept.ref, kind=resolved_kind))
    regions_json = [r.model_dump(mode="json", exclude_none=True) for r in regions] if regions is not None else None
    sha = digest(svg)
    pic = Picture(
        concept_id=concept.id,
        look_id=look.id,
        svg=svg,
        sha256=sha,
        origin=origin,
        source_ref=source_ref or f"{origin}:{sha[:16]}",
        status=status,
        spec_id=spec_id,
        regions=regions_json,
        tags=name_tags(clean),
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
