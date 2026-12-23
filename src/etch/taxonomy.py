"""Load the taxonomy's names into the library: `etch taxonomy load FILE`.

Etch owns its concepts (docs/design.md §6), so the taxonomy reaches it as a file it reads, never a call at request time.
The file is a CSV from the `pictures` domain of the taxonomies repo (`domains/pictures/concepts.csv`) with these columns:
`name` (the concept's current name, which finds the row), `heading` (the taxonomy's word, qualified where a name has two
senses), `plural` and `subject_group`; `same_as_ids` links rows that are one thing, which is reported so a person can merge
them (`etch concepts merge`); other columns are ignored. A row whose name matches no concept is listed, not
created: concepts come from imports and requests, the taxonomy only names them. A concept the file does not mention keeps
what it has. `plural` is replaced only when the file gives one. A heading may not be held by two concepts, in the file or
against a concept the file does not name; a row with no name, heading or subject group is refused with its line."""

import csv
import hashlib
import re
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch.models import Concept, ConceptAlias
from etch.specs import MERGED, infer_kind

REQUIRED = ("name", "heading", "subject_group")
ALIAS_TEXT_LIMIT = 120  # ConceptAlias.text; validate before writing because PostgreSQL enforces VARCHAR(120).


class LoadResult(ApiModel):
    version: str
    updated: int
    unchanged: int
    unknown: list[str]  # names in the file that match no concept
    untouched: int  # concepts the file does not mention
    merged: int  # names in the file that were merged into another concept (`etch concepts merge`)
    same: list[str]  # pairs the file says are one thing (`same_as_ids`) that are still two concepts


def _parse_aliases(raw: str, exclude: set[str]) -> list[str]:
    # The canonical CSV uses whitespace between single-word aliases. Once a delimiter is present, every entry is a
    # phrase instead: this is how an explicitly multiword alias keeps its identity rather than becoming loose words.
    pieces = re.split(r"[|,]", raw) if re.search(r"[|,]", raw) else raw.split()
    seen: set[str] = set()
    out: list[str] = []
    for piece in pieces:
        clean = " ".join(piece.split()).lower()
        if not clean:
            continue
        if len(clean) > ALIAS_TEXT_LIMIT:
            raise ValueError(
                f"Alias {clean!r} is {len(clean)} characters; aliases.text allows at most {ALIAS_TEXT_LIMIT}."
            )
        if clean in exclude or clean in seen:
            continue
        seen.add(clean)
        out.append(clean)
    return out


def _same(rows: list[dict[str, str]], held: set[str]) -> list[str]:
    """The pairs `same_as_ids` links where both names are still concepts here. They are reported, not merged: the
    taxonomy links two views of a thing (cat, cat face) as well as true synonyms, and a person tells them apart."""
    by_id = {(r.get("id") or "").strip(): r["name"].strip() for r in rows}
    pairs: set[tuple[str, str]] = set()
    for r in rows:
        for other in (by_id.get(i) for i in (r.get("same_as_ids") or "").split()):
            name = r["name"].strip()
            if other and other != name and {name, other} <= held:
                pairs.add((min(name, other), max(name, other)))
    return [f"{a} = {b}" for a, b in sorted(pairs)]


def load(db: Session, path: Path, version: str = "") -> LoadResult:
    """Apply the file to the concepts it names, in one commit. `version` labels the load (default: the file's hash).

    Optional columns `aliases` and `kind` (`illustration`, `diagram`, `map`) are ingested when present. An aliases cell
    without `|` or `,` contains whitespace-separated single-word aliases. With either delimiter, each delimited entry
    remains one phrase (`statue of liberty|lady liberty`); a lone multiword phrase uses a trailing `|`. Non-blank aliases
    replace `source="taxonomy"` rows, while a blank cell keeps existing aliases. Each alias is limited to 120 characters."""
    try:
        raw = path.read_bytes()
        # utf-8-sig: a spreadsheet's CSV starts with a byte order mark, which would otherwise glue itself to `name`.
        rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
    except (OSError, UnicodeDecodeError) as e:
        raise ValueError(f"Cannot read {path}: {e}") from e
    if not rows:
        raise ValueError(f"{path} has no rows.")
    columns = set(rows[0].keys())
    missing = [col for col in REQUIRED if col not in columns]
    if missing:
        raise ValueError(f"{path} lacks the column(s) {', '.join(missing)}.")
    has_aliases = "aliases" in columns
    has_kind = "kind" in columns
    # A short row leaves its trailing fields None; a blank is as useless as a missing value: refuse both with the line.
    # Parse every alias before touching any row, so an overlength alias late in the file cannot leave a partial load.
    parsed_aliases: list[list[str] | None] = []
    for n, r in enumerate(rows, start=2):
        short = [col for col in REQUIRED if not (r.get(col) or "").strip()]
        if short:
            raise ValueError(f"{path} line {n} has no {', '.join(short)}.")
        if has_kind and (r.get("kind") or "").strip():
            infer_kind(r["name"], r["kind"])
        raw_aliases = (r.get("aliases") or "").strip() if has_aliases else ""
        if raw_aliases:
            try:
                parsed_aliases.append(
                    _parse_aliases(raw_aliases, {r["name"].strip().lower(), r["heading"].strip().lower()})
                )
            except ValueError as e:
                raise ValueError(f"{path} line {n}: {e}") from e
        else:
            parsed_aliases.append(None)
    label = version or hashlib.sha256(raw).hexdigest()[:12]
    by_name = {c.name: c for c in db.scalars(select(Concept))}
    # A heading names one concept: within the file, and against the concepts the file does not touch (an earlier load).
    wanted: dict[str, str] = {}
    for r in rows:
        name, heading = r["name"].strip(), r["heading"].strip()
        if name in by_name:
            if heading in wanted and wanted[heading] != name:
                raise ValueError(
                    f"A heading may name one concept only; {heading!r} is given to {wanted[heading]!r} and {name!r}."
                )
            wanted[heading] = name
    for c in by_name.values():
        if c.heading and c.name not in wanted.values() and c.heading in wanted:
            raise ValueError(f"The heading {c.heading!r} is already held by {c.name!r}, which the file does not name.")
    existing_aliases: dict[int, list[str]] = {}
    if has_aliases:
        for row in db.scalars(select(ConceptAlias).where(ConceptAlias.source == "taxonomy").order_by(ConceptAlias.id)):
            existing_aliases.setdefault(row.concept_id, []).append(row.text)
    updated = unchanged = 0
    unknown: list[str] = []
    seen: set[str] = set()
    merged_names = set(db.scalars(select(ConceptAlias.text).where(ConceptAlias.source == MERGED)))
    merged = 0
    for r, new_aliases in zip(rows, parsed_aliases, strict=True):
        name = r["name"].strip()
        c = by_name.get(name)
        if c is None and name.lower() in merged_names:
            merged += 1
            continue
        if c is None:
            unknown.append(name)
            continue
        seen.add(name)
        heading = r["heading"].strip()
        group = r["subject_group"].strip()
        plural = (r.get("plural") or "").strip() or c.plural
        kind = infer_kind(name, r["kind"]) if has_kind and (r.get("kind") or "").strip() else c.kind
        aliases_same = new_aliases is None or sorted(existing_aliases.get(c.id, [])) == sorted(new_aliases)
        if (
            (c.heading, c.subject_group, c.plural, c.kind) == (heading, group, plural, kind)
            and aliases_same
            and c.taxonomy_version == label
        ):
            unchanged += 1
            continue
        c.heading, c.subject_group, c.plural, c.kind = heading, group, plural, kind
        c.taxonomy_version = label
        if new_aliases is not None and not aliases_same:
            db.execute(delete(ConceptAlias).where(ConceptAlias.concept_id == c.id, ConceptAlias.source == "taxonomy"))
            for text in new_aliases:
                db.add(ConceptAlias(concept_id=c.id, text=text, source="taxonomy"))
        updated += 1
    db.commit()
    return LoadResult(
        version=label,
        updated=updated,
        unchanged=unchanged,
        unknown=unknown,
        untouched=len(by_name) - len(seen),
        merged=merged,
        same=_same(rows, set(by_name)),
    )
