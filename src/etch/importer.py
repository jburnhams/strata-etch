"""Import flashtap's picture catalogue as the library's first pictures.

Flashtap keeps a checked-in catalogue (`src/flashtap/pictures/catalogue.json`: for each picture an id like `noto:cat`, its
name, plural, category and tags) and draws each name from the icon set it points at in the browser. Etch takes the same
names and the SVG itself from the same sets' iconify JSON (`@iconify-json/noto`, `@iconify-json/lucide`, which
strata-react depends on; `npm pack` gives `icons.json`), so the catalogue and the files never drift: a picture is imported
only when both have it. Run again, it adds what is new and changes nothing else, so a bigger catalogue can follow.

Imported pictures start `approved`: a person already chose them for flashtap, and they are what a request is answered
with until something better is approved. Licences are the sets' own (Noto: Apache-2.0, Lucide: ISC), kept on the look."""

import json
from pathlib import Path
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch.library import digest
from etch.models import Concept, Look, Picture

SETS: dict[str, tuple[str, str, str]] = {
    # set -> (title, licence, attribution)
    "noto": ("Noto colour emoji", "Apache-2.0", "Noto Color Emoji, Google, via @iconify-json/noto"),
    "lucide": ("Lucide line icons", "ISC", "Lucide contributors, via @iconify-json/lucide"),
}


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


def import_flashtap(db: Session, catalogue: Path, icon_sets: dict[str, Path]) -> ImportResult:
    """Import the catalogue's pictures whose set is in `icon_sets` (set name to its `icons.json`, or the folder holding it). A catalogue entry whose
    set was not given, or whose icon the set does not have, is listed in `skipped`, never silently dropped."""
    entries = _read(catalogue).get("pictures")
    if not isinstance(entries, list):
        raise ValueError(f"{catalogue} has no list of pictures.")
    # A set may be given as its `icons.json` or as the package folder that holds it (`node_modules/@iconify-json/noto`).
    sets = {name: _read(path / "icons.json" if path.is_dir() else path) for name, path in icon_sets.items()}
    looks: dict[str, Look] = {}
    for name in sets:
        if name not in SETS:
            raise ValueError(f"Unknown picture set {name!r}; known: {', '.join(SETS)}.")
        look = db.scalar(select(Look).where(Look.name == name))
        if look is None:
            title, licence, attribution = SETS[name]
            look = Look(name=name, title=title, licence=licence, attribution=attribution)
            db.add(look)
            db.flush()
        looks[name] = look
    made_concepts = made_pictures = existing = 0
    skipped: list[str] = []
    for raw in cast("list[Any]", entries):
        entry = cast("dict[str, Any]", raw)
        ref = str(entry.get("id", ""))
        set_name, _, icon = ref.partition(":")
        svg = _svg(sets[set_name], icon) if set_name in sets else None
        if svg is None:
            skipped.append(ref)
            continue
        name = str(entry.get("name") or icon).strip().lower()
        concept = db.scalar(select(Concept).where(Concept.name == name))
        if concept is None:
            concept = Concept(
                name=name,
                plural=str(entry.get("title_plural") or "").strip().lower(),
                category=str(entry.get("category") or ""),
                tags=" ".join(str(t).lower() for t in cast("list[Any]", entry.get("tags") or [])),
            )
            db.add(concept)
            db.flush()
            made_concepts += 1
        look = looks[set_name]
        if db.scalar(
            select(Picture.id).where(
                Picture.concept_id == concept.id, Picture.look_id == look.id, Picture.source_ref == ref
            )
        ):
            existing += 1
            continue
        db.add(
            Picture(
                concept_id=concept.id,
                look_id=look.id,
                svg=svg,
                svg_sha256=digest(svg),
                origin="imported",
                source_ref=ref,
                status="approved",
            )
        )
        made_pictures += 1
    db.commit()
    return ImportResult(concepts=made_concepts, pictures=made_pictures, already_there=existing, skipped=skipped)


def import_icons(db: Session, manifest_path: Path, icon_sets: dict[str, Path]) -> ImportResult:
    """Import concepts listed as `[{"name", "ref", "plural"?, "category"?, "tags"?}, ...]` from iconify JSON sets."""
    try:
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"Cannot read {manifest_path}: {e}") from e
    if not isinstance(entries, list):
        raise ValueError(f"{manifest_path} is not a JSON list.")
    sets = {name: _read(path / "icons.json" if path.is_dir() else path) for name, path in icon_sets.items()}
    looks: dict[str, Look] = {}
    for name in sets:
        if name not in SETS:
            raise ValueError(f"Unknown picture set {name!r}; known: {', '.join(SETS)}.")
        look = db.scalar(select(Look).where(Look.name == name))
        if look is None:
            title, licence, attribution = SETS[name]
            look = Look(name=name, title=title, licence=licence, attribution=attribution)
            db.add(look)
            db.flush()
        looks[name] = look
    made_concepts = made_pictures = existing = 0
    skipped: list[str] = []
    for raw in cast("list[Any]", entries):
        entry = cast("dict[str, Any]", raw)
        ref = str(entry.get("ref", ""))
        set_name, _, icon = ref.partition(":")
        svg = _svg(sets[set_name], icon) if set_name in sets else None
        if svg is None:
            skipped.append(ref)
            continue
        name = str(entry.get("name") or icon).strip().lower()
        concept = db.scalar(select(Concept).where(Concept.name == name))
        if concept is None:
            concept = Concept(
                name=name,
                plural=str(entry.get("plural") or "").strip().lower(),
                category=str(entry.get("category") or ""),
                tags=" ".join(str(t).lower() for t in cast("list[Any]", entry.get("tags") or [])),
            )
            db.add(concept)
            db.flush()
            made_concepts += 1
        look = looks[set_name]
        if db.scalar(
            select(Picture.id).where(
                Picture.concept_id == concept.id, Picture.look_id == look.id, Picture.source_ref == ref
            )
        ):
            existing += 1
            continue
        db.add(
            Picture(
                concept_id=concept.id,
                look_id=look.id,
                svg=svg,
                svg_sha256=digest(svg),
                origin="imported",
                source_ref=ref,
                status="approved",
            )
        )
        made_pictures += 1
    db.commit()
    return ImportResult(concepts=made_concepts, pictures=made_pictures, already_there=existing, skipped=skipped)
