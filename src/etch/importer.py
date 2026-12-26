"""Import flashtap's picture catalogue as the library's first pictures.

Flashtap keeps a checked-in catalogue (`src/flashtap/pictures/catalogue.json`: for each picture an id like `noto:cat`, its
name, plural, category and tags) and draws each name from the icon set it points at in the browser. Etch takes the same
names and the SVG itself from the same sets' iconify JSON (`@iconify-json/noto`, `@iconify-json/lucide`, which
strata-react depends on; `npm pack` gives `icons.json`), so the catalogue and the files never drift: a picture is imported
only when both have it. Run again, it adds what is new and changes nothing else, so a bigger catalogue can follow.

Imported pictures start `approved`: a person already chose them for flashtap, and they are what a request is answered
with until something better is approved. Licences are the sets' own (Noto: Apache-2.0, Lucide: ISC), kept on the look."""

import datetime
import json
import re
from pathlib import Path
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python import colours as colour_ops
from strata_python.contracts import ApiModel

from etch import settings
from etch.iconsets import SETS, refuse_icon_set
from etch.library import digest
from etch.models import Look, Picture
from etch.specs import add_words, hold_concept, name_tags, named_concept, parse_regions


class ImportResult(ApiModel):
    concepts: int
    pictures: int
    already_there: int
    skipped: list[str]


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"Cannot read {path}: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object.")
    return data  # type: ignore[return-value]


def _svg(icons: dict[str, Any], name: str) -> str | None:
    table = cast("dict[str, Any]", icons.get("icons") or {})
    icon = cast("dict[str, Any] | None", table.get(name))
    if not isinstance(icon, dict):
        return None
    width = icon.get("width", icons.get("width", 16))
    height = icon.get("height", icons.get("height", 16))
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">{icon["body"]}</svg>'


def _opt_str(entry: dict[str, Any], key: str, idx: int) -> str:
    val = entry.get(key)
    if val is None:
        return ""
    if not isinstance(val, str):
        raise ValueError(f"Entry {idx}: {key!r} must be a string.")
    return val


def _str_list(entry: dict[str, Any], key: str, idx: int) -> list[str]:
    raw = entry.get(key)
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(t, str) for t in cast("list[Any]", raw)):
        raise ValueError(f"Entry {idx}: {key!r} must be a list of strings.")
    return cast("list[str]", raw)


def _tags(entry: dict[str, Any], idx: int) -> str:
    return " ".join(t.lower() for t in _str_list(entry, "tags", idx))


def ensure_look(db: Session, name: str) -> Look:
    """Return the look called `name`, creating it when it is one of the built-in icon sets (`SETS`)."""
    look = db.scalar(select(Look).where(Look.name == name))
    if look is not None:
        return look
    if name not in SETS:
        raise KeyError(f"There is no look called {name!r}.")
    title, licence, attribution = SETS[name]
    look = Look(name=name, title=title, licence=licence, attribution=attribution)
    db.add(look)
    db.flush()
    return look


LOOK_NAME = re.compile(r"[a-z][a-z0-9-]{0,39}")


def add_look(db: Session, name: str, title: str, licence: str = "", attribution: str = "") -> Look:
    """Make a look of Etch's own (pictures drawn here, not imported from an icon set). ValueError for a bad or taken name."""
    clean = (name or "").strip()
    if not LOOK_NAME.fullmatch(clean):
        raise ValueError(
            "A look's name is lower-case letters, digits and hyphens, starting with a letter (at most 40)."
        )
    if clean in SETS:
        raise ValueError(f"{clean!r} is the name of an imported icon set; the import makes that look.")
    if db.scalar(select(Look).where(Look.name == clean)) is not None:
        raise ValueError(f"There is already a look called {clean!r}.")
    heading = " ".join((title or "").split())
    if not heading:
        raise ValueError("Give the look a title a person can read.")
    look = Look(name=clean, title=heading[:120], licence=licence.strip()[:120], attribution=attribution.strip()[:300])
    db.add(look)
    db.commit()
    return look


def read_safe_svg(base_dir: Path, rel_path: str, idx: int) -> str:
    """Read a standalone SVG file strictly inside `base_dir` (refusing traversal and non-SVG files)."""
    root = base_dir.resolve()
    candidate = (root / rel_path).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"Entry {idx}: svg path {rel_path!r} escapes {base_dir}.")
    try:
        svg_text = candidate.read_text(encoding="utf-8")
    except OSError as e:
        raise ValueError(f"Entry {idx}: cannot read svg {rel_path!r}: {e}") from e
    if not svg_text.lstrip().startswith("<svg"):
        raise ValueError(f"Entry {idx}: svg file {rel_path!r} does not start with <svg.")
    return svg_text


def _import_entries(
    db: Session,
    entries: list[Any],
    icon_sets: dict[str, Path],
    *,
    ref_key: str,
    plural_key: str,
    base_dir: Path | None = None,
    default_look: str | None = None,
    for_review: bool = False,
) -> ImportResult:
    # A set may be given as its `icons.json` or as the package folder that holds it (`node_modules/@iconify-json/noto`).
    sets = {name: _read(path / "icons.json" if path.is_dir() else path) for name, path in icon_sets.items()}
    looks: dict[str, Look] = {}
    for name in sets:
        if name not in SETS:
            raise ValueError(f"Unknown picture set {name!r}; known: {', '.join(SETS)}.")
        looks[name] = ensure_look(db, name)
    made_concepts = made_pictures = existing = 0
    skipped: list[str] = []
    for idx, raw in enumerate(entries, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"Entry {idx} must be a JSON object.")
        entry = cast("dict[str, Any]", raw)
        ref = _opt_str(entry, ref_key, idx)
        set_name, _, icon = ref.partition(":")
        svg_rel = _opt_str(entry, "svg", idx) if base_dir is not None else ""
        if svg_rel and base_dir is not None:
            svg = read_safe_svg(base_dir, svg_rel, idx)
            svg_sha = digest(svg)
            look_name = (default_look or settings.default_look()).strip()
            refuse_icon_set(look_name)
            look = looks.setdefault(look_name, ensure_look(db, look_name))
            name = (_opt_str(entry, "name", idx) or icon).strip().lower()
            slug = re.sub(r"[^a-z0-9]+", "-", name).strip("-") or "asset"
            origin, source_ref = "seeded", f"seed:{slug}:{svg_sha[:12]}"
            raw_regions = entry.get("regions")
            if raw_regions is not None and not isinstance(raw_regions, list):
                raise ValueError(f"Entry {idx}: 'regions' must be a list.")
            parsed_regions = parse_regions(cast("list[dict[str, Any]] | None", raw_regions))
            regions_json = (
                [r.model_dump(mode="json", exclude_none=True) for r in parsed_regions] if parsed_regions else None
            )
            raw_parts = entry.get("parts")
            parts_json: list[dict[str, Any]] | None = None
            if raw_parts is not None:
                if not isinstance(raw_parts, list):
                    raise ValueError(f"Entry {idx}: 'parts' must be a list.")
                validated_parts = [colour_ops.Part.model_validate(p) for p in cast("list[Any]", raw_parts)]
                colour_ops.check_parts(validated_parts)
                if validated_parts:
                    trial = {p.id: "#010203" if p.default != "#010203" else "#030201" for p in validated_parts}
                    colour_ops.recolour_svg(svg, validated_parts, trial)
                    parts_json = [p.model_dump(mode="json", exclude_defaults=True) for p in validated_parts]
        else:
            svg = _svg(sets[set_name], icon) if set_name in sets else None
            if svg is None:
                skipped.append(ref)
                continue
            svg_sha = digest(svg)
            look = looks[set_name]
            name = (_opt_str(entry, "name", idx) or icon).strip().lower()
            origin, source_ref = "imported", ref
            regions_json = None
            parts_json = None
        heading = _opt_str(entry, "heading", idx).strip()
        subject_group = _opt_str(entry, "subject_group", idx).strip()
        made_concepts += named_concept(db, name) is None
        concept = hold_concept(
            db,
            name,
            plural=_opt_str(entry, plural_key, idx).strip().lower(),
            category=_opt_str(entry, "category", idx),
            heading=heading,
            subject_group=subject_group,
        )
        words = [(t, "keyword") for t in _tags(entry, idx).split()]
        words += [(t, "added") for t in _str_list(entry, "aliases", idx)]
        add_words(concept, words)
        existing_pic = db.scalar(
            select(Picture).where(
                Picture.concept_id == concept.id, Picture.look_id == look.id, Picture.source_ref == source_ref
            )
        )
        if existing_pic is not None:
            if (
                origin == "seeded"
                and not for_review
                and (existing_pic.regions != regions_json or existing_pic.parts != parts_json)
            ):
                existing_pic.regions = regions_json
                existing_pic.parts = parts_json
            existing += 1
            continue
        tags = name_tags(name)
        if origin == "seeded" and not for_review:
            # Demote superseded seeded approvals so manifest/resolver (one approval a slot) serve the edited SVG.
            now = datetime.datetime.now(datetime.UTC)
            for prev in db.scalars(
                select(Picture).where(
                    Picture.concept_id == concept.id,
                    Picture.look_id == look.id,
                    Picture.tags == tags,
                    Picture.origin == "seeded",
                    Picture.status == "approved",
                )
            ):
                prev.status = "candidate"
                prev.decided = now
            db.flush()
        # One approved picture per concept, look and set of tags: a second one waits for a person to choose.
        taken = db.scalar(
            select(Picture.id).where(
                Picture.concept_id == concept.id,
                Picture.look_id == look.id,
                Picture.tags == tags,
                Picture.status == "approved",
            )
        )
        db.add(
            Picture(
                concept_id=concept.id,
                look_id=look.id,
                svg=svg,
                sha256=svg_sha,
                origin=origin,
                source_ref=source_ref,
                status="candidate" if taken or for_review else "approved",
                tags=tags,
                regions=regions_json,
                parts=parts_json,
            )
        )
        made_pictures += 1
    db.commit()
    return ImportResult(concepts=made_concepts, pictures=made_pictures, already_there=existing, skipped=skipped)


def import_flashtap(db: Session, catalogue: Path, icon_sets: dict[str, Path]) -> ImportResult:
    """Import the catalogue's pictures whose set is in `icon_sets` (set name to its `icons.json`, or the folder holding it). A catalogue entry whose
    set was not given, or whose icon the set does not have, is listed in `skipped`, never silently dropped."""
    entries = _read(catalogue).get("pictures")
    if not isinstance(entries, list):
        raise ValueError(f"{catalogue} has no list of pictures.")
    return _import_entries(db, cast("list[Any]", entries), icon_sets, ref_key="id", plural_key="title_plural")


def import_icons(
    db: Session,
    manifest_path: Path,
    icon_sets: dict[str, Path] | None = None,
    *,
    look: str | None = None,
    for_review: bool = False,
) -> ImportResult:
    """Import standalone concepts listed as `[{"name", "ref", "plural"?, "category"?, "tags"?, "heading"?, "subject_group"?, "aliases"?, "svg"?}, ...]`.

    Entries with a local relative `"svg"` path load directly into `look` (default: `default_look` setting); entries
    without `"svg"` load from the supplied iconify JSON `icon_sets` and are listed in `skipped` when absent.

    With `for_review` every new picture waits as a candidate and nothing already approved changes: for icons a person
    has not yet looked at, unlike Flashtap's, which learners were already shown."""
    try:
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"Cannot read {manifest_path}: {e}") from e
    if not isinstance(entries, list):
        raise ValueError(f"{manifest_path} is not a JSON list.")
    return _import_entries(
        db,
        cast("list[Any]", entries),
        icon_sets or {},
        ref_key="ref",
        plural_key="plural",
        base_dir=manifest_path.parent,
        default_look=look,
        for_review=for_review,
    )
