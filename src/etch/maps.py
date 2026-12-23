"""Declarative seed import and export for region-backed interactive maps (`map:uk`, `map:world`, ...).

Maps keep their `PictureSpec` brief (with region labels in `forbidden` so SVG masters never leak answers), normalised
`0..1` hit-regions, taxonomy aliases (`map:uk-countries`, `map:world-continents`), and SVG master together in one
round-trippable JSON format (`src/etch/seeds/maps.json` by default)."""

import datetime
import json
import math
from pathlib import Path

from pydantic import Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch import importer, settings
from etch.iconsets import refuse_icon_set
from etch.library import digest
from etch.models import Concept, ConceptAlias, Look, Picture, PictureSpecRecord
from etch.specs import PictureRegion, PictureSpec, parse_regions, regions_hash

DEFAULT_SEED_FILE = Path(__file__).resolve().parent / "seeds" / "maps.json"


class MapSeed(ApiModel):
    """One declarative region-backed map asset with either an external `svg_file` or inline `svg` text."""

    name: str = Field(min_length=1)
    heading: str = ""
    plural: str = ""
    category: str = "maps"
    subject_group: str = "place"
    aliases: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    aspect: float = Field(gt=0)
    spec: PictureSpec
    regions: list[PictureRegion] = Field(min_length=1)
    svg_file: str | None = None
    svg: str | None = None

    @model_validator(mode="after")
    def _validate_map(self) -> "MapSeed":
        if (self.svg_file is None) == (self.svg is None):
            raise ValueError(f"Map {self.name!r}: set exactly one of 'svg_file' or 'svg'.")
        if self.spec.kind != "map":
            raise ValueError(f"Map {self.name!r}: spec.kind must be 'map', not {self.spec.kind!r}.")
        canvas_aspect = self.spec.canvas.get("aspect")
        if canvas_aspect is not None and (
            not isinstance(canvas_aspect, (int, float))
            or isinstance(canvas_aspect, bool)
            or not math.isclose(float(canvas_aspect), self.aspect, rel_tol=1e-6, abs_tol=1e-6)
        ):
            raise ValueError(
                f"Map {self.name!r}: aspect ({self.aspect}) does not match spec.canvas.aspect ({canvas_aspect!r})."
            )
        ids: set[str] = set()
        labels: set[str] = set()
        for region in self.regions:
            if region.id in ids:
                raise ValueError(f"Map {self.name!r}: duplicate region id {region.id!r}.")
            if region.label.lower() in labels:
                raise ValueError(f"Map {self.name!r}: duplicate region label {region.label!r}.")
            ids.add(region.id)
            labels.add(region.label.lower())
        return self


class MapSeedFile(ApiModel):
    """Container written by `etch export maps` and read by `etch import maps`."""

    maps: list[MapSeed] = Field(min_length=1)


class MapImportResult(ApiModel):
    concepts: int
    specs: int
    pictures: int
    aliases: int
    already_there: int


def _load_svg(seed: MapSeed, base_dir: Path, idx: int) -> str:
    if seed.svg is not None:
        text = seed.svg
        if not text.lstrip().startswith("<svg"):
            raise ValueError(f"Map {seed.name!r}: inline svg does not start with <svg.")
        return text
    if seed.svg_file is None:  # pragma: no cover - enforced by MapSeed validator
        raise ValueError(f"Map {seed.name!r}: set 'svg_file' or 'svg'.")
    return importer.read_safe_svg(base_dir, seed.svg_file, idx)


def _slug_filename(name: str) -> str:
    # Colons are illegal in Windows filenames, so replace `map:uk` with `map-uk.svg`.
    return name.strip().lower().replace(":", "-").replace("/", "-") + ".svg"


def import_maps(db: Session, path: Path | None = None, *, look: str | None = None) -> MapImportResult:
    """Import declarative region-backed maps idempotently into `look` (default: `default_look` setting).

    Creates the concept (with `kind="map"`), missing taxonomy aliases, a new immutable `PictureSpecRecord` only when
    the spec body changed, and a new approved `Picture` (`origin="seeded"`) only when no approved picture in that
    look already matches `(svg_sha256, regions_hash, spec_id)`."""
    seed_path = path or DEFAULT_SEED_FILE
    try:
        raw = seed_path.read_text(encoding="utf-8")
        seed_file = MapSeedFile.model_validate_json(raw)
    except (OSError, ValueError) as e:
        raise ValueError(f"Cannot read map seed {seed_path}: {e}") from e

    # Pre-load and validate every SVG before touching the database so a bad file fails atomically.
    loaded = [(seed, _load_svg(seed, seed_path.parent, idx)) for idx, seed in enumerate(seed_file.maps, start=1)]

    look_name = (look or settings.default_look()).strip()
    refuse_icon_set(look_name)
    target_look = importer.ensure_look(db, look_name)

    made_concepts = made_specs = made_pictures = made_aliases = existing = 0
    for seed, svg_text in loaded:
        clean = " ".join(seed.name.split()).lower()
        heading = seed.heading.strip() or clean
        concept = db.scalar(select(Concept).where(Concept.name == clean))
        if concept is None:
            concept = Concept(
                name=clean,
                plural=seed.plural.strip().lower(),
                category=seed.category.strip(),
                tags=" ".join(t.lower() for t in seed.tags),
                heading=heading,
                subject_group=seed.subject_group.strip(),
                kind="map",
            )
            db.add(concept)
            db.flush()
            made_concepts += 1
        else:
            concept.kind = "map"
            if not concept.heading:
                concept.heading = heading
            if not concept.subject_group and seed.subject_group.strip():
                concept.subject_group = seed.subject_group.strip()
            if not concept.plural and seed.plural.strip():
                concept.plural = seed.plural.strip().lower()
            if not concept.category and seed.category.strip():
                concept.category = seed.category.strip()
            if not concept.tags and seed.tags:
                concept.tags = " ".join(t.lower() for t in seed.tags)

        have_aliases = {
            a.text.lower() for a in db.scalars(select(ConceptAlias).where(ConceptAlias.concept_id == concept.id))
        }
        excluded = {concept.name.lower(), concept.heading.lower()}
        for raw_alias in seed.aliases:
            alias = " ".join(raw_alias.split()).lower()
            if not alias or alias in excluded or alias in have_aliases:
                continue
            db.add(ConceptAlias(concept_id=concept.id, text=alias, source="taxonomy"))
            have_aliases.add(alias)
            made_aliases += 1

        spec_body = seed.spec.model_dump(mode="json")
        canvas = dict(spec_body.get("canvas") or {})
        canvas.setdefault("aspect", seed.aspect)
        spec_body["canvas"] = canvas
        latest_spec = db.scalar(
            select(PictureSpecRecord)
            .where(PictureSpecRecord.concept_id == concept.id)
            .order_by(PictureSpecRecord.version.desc())
            .limit(1)
        )
        if latest_spec is None or latest_spec.body != spec_body:
            next_version = (
                int(
                    db.scalar(
                        select(func.max(PictureSpecRecord.version)).where(PictureSpecRecord.concept_id == concept.id)
                    )
                    or 0
                )
                + 1
            )
            spec_rec = PictureSpecRecord(
                concept_id=concept.id,
                version=next_version,
                body=spec_body,
                author_model="seed",
                prompt_version="geography.toml",
            )
            db.add(spec_rec)
            db.flush()
            made_specs += 1
        else:
            spec_rec = latest_spec

        regions_json = [r.model_dump(mode="json", exclude_none=True) for r in seed.regions]
        sha = digest(svg_text)
        r_hash = regions_hash(regions_json)
        approved = db.scalars(
            select(Picture).where(
                Picture.concept_id == concept.id,
                Picture.look_id == target_look.id,
                Picture.status == "approved",
            )
        ).all()
        if any(
            p.svg_sha256 == sha and regions_hash(p.regions) == r_hash and p.spec_id == spec_rec.id for p in approved
        ):
            existing += 1
            continue
        # Demote superseded seeded approvals so manifest/resolver (oldest approved wins) serve the updated map.
        now = datetime.datetime.now(datetime.UTC)
        for prev in approved:
            if prev.origin == "seeded":
                prev.status = "candidate"
                prev.decided = now
        db.add(
            Picture(
                concept_id=concept.id,
                look_id=target_look.id,
                svg=svg_text,
                svg_sha256=sha,
                origin="seeded",
                source_ref=f"seed:{clean}:{sha[:12]}:{r_hash[:8]}",
                status="approved",
                spec_id=spec_rec.id,
                regions=regions_json,
            )
        )
        made_pictures += 1

    db.commit()
    return MapImportResult(
        concepts=made_concepts,
        specs=made_specs,
        pictures=made_pictures,
        aliases=made_aliases,
        already_there=existing,
    )


def export_maps(
    db: Session,
    *,
    look: str | None = None,
    svg_dir: Path | None = None,
    output_path: Path | None = None,
) -> MapSeedFile:
    """Export the active approved map picture per concept in `look` as a round-trippable `MapSeedFile`.

    When `svg_dir` is given, `output_path` must also be given and `svg_dir` must sit inside `output_path.parent`, so
    every exported `svg_file` path stays relative and safe for `etch import maps` to re-import."""
    look_name = (look or settings.default_look()).strip()
    target_look = db.scalar(select(Look).where(Look.name == look_name))
    if target_look is None:
        raise KeyError(f"There is no look called {look_name!r}.")
    if svg_dir is not None:
        if output_path is None:
            raise ValueError("Use -o/--output with --svg-dir so svg_file paths are relative to the exported JSON.")
        out_root = output_path.resolve().parent
        if not svg_dir.resolve().is_relative_to(out_root):
            raise ValueError(f"--svg-dir {svg_dir} must be inside {out_root} so exported svg_file paths can re-import.")

    rows = db.execute(
        select(Picture, Concept)
        .join(Concept, Concept.id == Picture.concept_id)
        .where(Picture.look_id == target_look.id, Picture.status == "approved", Concept.kind == "map")
        .order_by(Concept.name, Picture.id)
    ).all()
    seen: set[int] = set()
    seeds: list[MapSeed] = []
    for pic, concept in rows:
        if concept.id in seen:
            continue
        regions = parse_regions(pic.regions) or []
        if not regions:
            # Skip region-less map concepts rather than letting one block export of the rest of the look.
            continue
        seen.add(concept.id)
        aliases = list(
            db.scalars(
                select(ConceptAlias.text).where(ConceptAlias.concept_id == concept.id).order_by(ConceptAlias.text)
            )
        )
        spec_row = db.get(PictureSpecRecord, pic.spec_id) if pic.spec_id is not None else None
        spec = (
            PictureSpec.model_validate(spec_row.body)
            if spec_row is not None
            else PictureSpec(kind="map", alt=concept.heading or concept.name)
        )
        raw_aspect = spec.canvas.get("aspect", 1.0)
        aspect = float(raw_aspect) if isinstance(raw_aspect, (int, float)) and raw_aspect > 0 else 1.0
        svg_file: str | None = None
        inline_svg: str | None = None
        if svg_dir is not None and output_path is not None:
            svg_dir.mkdir(parents=True, exist_ok=True)
            dest = svg_dir / _slug_filename(concept.name)
            dest.write_text(pic.svg, encoding="utf-8")
            svg_file = dest.resolve().relative_to(output_path.resolve().parent).as_posix()
        else:
            inline_svg = pic.svg
        seeds.append(
            MapSeed(
                name=concept.name,
                heading=concept.heading,
                plural=concept.plural,
                category=concept.category,
                subject_group=concept.subject_group,
                aliases=aliases,
                tags=concept.tags.split(),
                aspect=aspect,
                spec=spec,
                regions=regions,
                svg_file=svg_file,
                svg=inline_svg,
            )
        )
    if not seeds:
        raise ValueError(f"Look {look_name!r} has no approved region-backed maps to export.")
    return MapSeedFile(maps=seeds)


def write_maps_export(
    db: Session,
    output_path: Path | None,
    *,
    look: str | None = None,
    svg_dir: Path | None = None,
) -> MapSeedFile:
    """Export maps and write formatted JSON to `output_path` when supplied."""
    bundle = export_maps(db, look=look, svg_dir=svg_dir, output_path=output_path)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(bundle.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")
    return bundle
