"""Load the taxonomy's names into the library: `etch taxonomy load FILE`.

Etch owns its concepts (docs/design.md §6), so the taxonomy reaches it as a file it reads, never a call at request time.
The file is a CSV from the `pictures` domain of the taxonomies repo (`domains/pictures/concepts.csv`) with these columns:
`name` (the concept's current name, which finds the row), `heading` (the taxonomy's word, qualified where a name has two
senses), `plural` and `subject_group`; `same_as_ids` links rows that may be one thing, which is reported so a person can
merge them (`etch concepts merge`); `variant_of` is the id of the concept a row belongs to, `variant` the tag its picture
gets, and `facets` the variants a concept should have (`cut: whole sliced`): `etch taxonomy merge FILE` joins those; other columns are ignored. A row whose name matches no concept is listed, not
created: concepts come from imports and requests, the taxonomy only names them. A concept the file does not mention keeps
what it has. `plural` is replaced only when the file gives one. A heading may not be held by two concepts, in the file or
against a concept the file does not name; a row with no name, heading or subject group is refused with its line."""

import csv
import hashlib
import re
from pathlib import Path

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session
from strata_python.assets.names import parse_tags, parse_variants
from strata_python.assets.store import KEYWORD
from strata_python.contracts import ApiModel

from etch import concepts
from etch.models import Concept, ConceptAlias, Picture
from etch.specs import MERGED, MERGED_WORD, infer_kind, named_concept

REQUIRED = ("name", "heading", "subject_group")
FROM_FILE = ("taxonomy", KEYWORD)  # the alias sources a load writes, and so replaces
ALIAS_TEXT_LIMIT = 120  # ConceptAlias.text; validate before writing because PostgreSQL enforces VARCHAR(120).


class LoadResult(ApiModel):
    version: str
    updated: int
    unchanged: int
    unknown: list[str]  # names in the file that match no concept
    untouched: int  # concepts the file does not mention
    merged: int  # names in the file that were merged into another concept (`etch concepts merge`)
    variants: list[str]  # names the file gives to another concept (`variant_of`) that are still their own
    same: list[str]  # other pairs the file says are one thing (`same_as_ids`) that are still two concepts


def _parse_aliases(raw: str, exclude: set[str]) -> dict[str, str]:
    """Each alias in the cell with its source. Words with only spaces between them are the search words the pictures'
    emoji came with (`KEYWORD`), except one with a colon, which is an exact id (`map:uk-countries`). Once a delimiter is
    present every entry is a name, and keeps its spaces: that is how the file says a word really is another name."""
    listed = re.search(r"[|,]", raw) is not None
    pieces = re.split(r"[|,]", raw) if listed else raw.split()
    out: dict[str, str] = {}
    for piece in pieces:
        clean = " ".join(piece.split()).lower()
        if not clean:
            continue
        if len(clean) > ALIAS_TEXT_LIMIT:
            raise ValueError(
                f"Alias {clean!r} is {len(clean)} characters; aliases.text allows at most {ALIAS_TEXT_LIMIT}."
            )
        if clean not in exclude and clean not in out:
            out[clean] = "taxonomy" if listed or ":" in clean else KEYWORD
    return out


class MergeResult(ApiModel):
    merged: list[str]  # "airplane -> aeroplane"
    already: int  # names that were joined before
    tagged: list[int]  # imported pictures that got their concept's own variant
    unknown: list[str]  # names in the file that match no concept
    refused: list[str]  # with the reason; the rest are still done


def _cell(r: dict[str, str], col: str) -> str:
    return (r.get(col) or "").strip()


def _rows(raw: bytes, path: Path) -> list[dict[str, str]]:
    # utf-8-sig: a spreadsheet's CSV starts with a byte order mark, which would otherwise glue itself to `name`.
    rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
    if not rows:
        raise ValueError(f"{path} has no rows.")
    missing = [col for col in REQUIRED if col not in rows[0]]
    if missing:
        raise ValueError(f"{path} lacks the column(s) {', '.join(missing)}.")
    return rows


def _read(path: Path) -> tuple[bytes, list[dict[str, str]]]:
    try:
        raw = path.read_bytes()
        return raw, _rows(raw, path)
    except (OSError, UnicodeDecodeError) as e:
        raise ValueError(f"Cannot read {path}: {e}") from e


def _same(rows: list[dict[str, str]], held: set[str]) -> list[str]:
    """The pairs `same_as_ids` links where both names are still concepts here. They are reported, not merged: the
    taxonomy links two views of a thing (cat, cat face) as well as true synonyms, and a person tells them apart."""
    by_id = {(r.get("id") or "").strip(): r["name"].strip() for r in rows}
    owned = {(n, by_id.get(o, "")) for r in rows if (n := r["name"].strip()) and (o := _cell(r, "variant_of"))}
    pairs: set[tuple[str, str]] = set()
    for r in rows:
        for other in (by_id.get(i) for i in (r.get("same_as_ids") or "").split()):
            name = r["name"].strip()
            joined = (name, other) in owned or (other, name) in owned
            if other and other != name and {name, other} <= held and not joined:
                pairs.add((min(name, other), max(name, other)))
    return [f"{a} = {b}" for a, b in sorted(pairs)]


def load(db: Session, path: Path, version: str = "") -> LoadResult:
    """Apply the file to the concepts it names, in one commit. `version` labels the load (default: the file's hash).

    Optional columns `aliases` and `kind` (`illustration`, `diagram`, `map`) are ingested when present. An aliases cell
    without `|` or `,` holds search words with spaces between them, which never answer a lookup by name. With either
    delimiter, each entry is another name (`statue of liberty|lady liberty`); a lone name uses a trailing `|`. A cell that
    is not blank replaces the concept's `taxonomy` and `keyword` rows; a blank one keeps them. At most 120 characters each."""
    raw, rows = _read(path)
    columns = set(rows[0].keys())
    has_aliases = "aliases" in columns
    has_kind = "kind" in columns
    # A short row leaves its trailing fields None; a blank is as useless as a missing value: refuse both with the line.
    # Parse every alias before touching any row, so an overlength alias late in the file cannot leave a partial load.
    parsed_aliases: list[dict[str, str] | None] = []
    for n, r in enumerate(rows, start=2):
        short = [col for col in REQUIRED if not (r.get(col) or "").strip()]
        if short:
            raise ValueError(f"{path} line {n} has no {', '.join(short)}.")
        if has_kind and (r.get("kind") or "").strip():
            infer_kind(r["name"], r["kind"])
        try:
            parse_variants(_cell(r, "facets"))
        except ValueError as e:
            raise ValueError(f"{path} line {n}: {e}") from e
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
    # A row follows a concept that was renamed ("vertical traffic light", now "traffic light"), but the row of a name that
    # was merged into another concept is passed over: its heading is not that concept's word.
    old_names = dict(
        db.execute(
            select(ConceptAlias.text, Concept.name)
            .join(Concept, Concept.id == ConceptAlias.concept_id)
            .where(ConceptAlias.source == MERGED)
            .order_by(Concept.id.desc())
        )
        .tuples()
        .all()
    )
    in_file = {r["name"].strip() for r in rows}
    merged = 0
    for r in rows:
        name = r["name"].strip()
        now = old_names.get(name.lower())
        if name in by_name or now is None:
            continue
        same = r["heading"].strip().lower() in (now.lower(), by_name[now].heading.lower())
        if now in in_file or _cell(r, "variant_of") or not same:
            merged += 1
        else:
            by_name[name] = by_name[now]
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
    named = {by_name[n].name for n in wanted.values()}
    for c in by_name.values():
        if c.heading and c.name not in named and c.heading in wanted:
            raise ValueError(f"The heading {c.heading!r} is already held by {c.name!r}, which the file does not name.")
    existing_aliases: dict[int, dict[str, str]] = {}
    kept_aliases: dict[int, dict[str, str]] = {}  # what a merge or a caller left: the file does not replace these
    if has_aliases:
        for row in db.scalars(select(ConceptAlias)):
            held = existing_aliases if row.source in FROM_FILE else kept_aliases
            held.setdefault(row.concept_id, {})[row.text.lower()] = row.source
    updated = unchanged = 0
    unknown: list[str] = []
    seen: set[int] = set()
    for r, new_aliases in zip(rows, parsed_aliases, strict=True):
        name = r["name"].strip()
        c = by_name.get(name)
        if c is None:
            if name.lower() not in old_names:
                unknown.append(name)
            continue
        seen.add(c.id)
        heading = r["heading"].strip()
        group = r["subject_group"].strip()
        plural = (r.get("plural") or "").strip() or c.plural
        kind = infer_kind(name, r["kind"]) if has_kind and (r.get("kind") or "").strip() else c.kind
        variants = _cell(r, "facets") if "facets" in columns else c.variants
        if new_aliases is not None:  # one row per word: a name the file gives wins over a merge's loose word for it
            kept = kept_aliases.get(c.id, {})
            new_aliases = {
                t: s for t, s in new_aliases.items() if t not in kept or (s == "taxonomy" and kept[t] == MERGED_WORD)
            }
        aliases_same = new_aliases is None or existing_aliases.get(c.id, {}) == new_aliases
        if (
            (c.heading, c.subject_group, c.plural, c.kind, c.variants) == (heading, group, plural, kind, variants)
            and aliases_same
            and c.taxonomy_version == label
        ):
            unchanged += 1
            continue
        c.heading, c.subject_group, c.plural, c.kind, c.variants = heading, group, plural, kind, variants
        c.taxonomy_version = label
        if new_aliases is not None and not aliases_same:
            replaced = or_(ConceptAlias.source.in_(FROM_FILE), func.lower(ConceptAlias.text).in_(new_aliases))
            db.execute(delete(ConceptAlias).where(ConceptAlias.concept_id == c.id, replaced))
            db.add_all(ConceptAlias(concept_id=c.id, text=t, source=s) for t, s in new_aliases.items())
        updated += 1
    db.commit()
    return LoadResult(
        version=label,
        updated=updated,
        unchanged=unchanged,
        unknown=unknown,
        untouched=len({c.id for c in by_name.values()} - seen),
        merged=merged,
        variants=[n for r in rows if _cell(r, "variant_of") and (n := r["name"].strip()) in by_name],
        same=_same(rows, set(by_name)),
    )


def merge(db: Session, path: Path) -> MergeResult:
    """Join every name the file gives to another concept (`variant_of`), its pictures tagged with the row's `variant`,
    and tag the imported pictures of a concept with its own variant where they have no tag. The other pictures are
    Etch's own: which variant they show is for a person to say. Each merge is its own commit; running it again is safe."""
    _, rows = _read(path)
    by_id = {_cell(r, "id"): r["name"].strip() for r in rows}
    out = MergeResult(merged=[], already=0, tagged=[], unknown=[], refused=[])
    for r in rows:  # a concept's own pictures first, so the tags of those that join it stay apart from them
        own, name = parse_tags([_cell(r, "variant")]), r["name"].strip()
        c = None if not own or _cell(r, "variant_of") else named_concept(db, name.lower())
        if c is None:
            continue
        untagged = select(Picture.id).where(
            Picture.concept_id == c.id, Picture.tags == "", Picture.origin == "imported"
        )
        for picture_id in db.scalars(untagged.order_by(Picture.id)).all():
            try:
                concepts.set_tags(db, picture_id, [own])
                out.tagged.append(picture_id)
            except ValueError as e:
                out.refused.append(f"{name}: {e}")
    for r in rows:
        if not (owner_id := _cell(r, "variant_of")):
            continue
        name, owner = r["name"].strip(), by_id.get(owner_id, "")
        mine, theirs = named_concept(db, name.lower()), named_concept(db, owner.lower())
        if mine is None or theirs is None:
            out.unknown.append(name if mine is None else owner or f"id {owner_id}")
        elif mine.id == theirs.id:
            out.already += 1
        else:
            try:
                concepts.merge(db, owner, name, _cell(r, "variant"))
                out.merged.append(f"{name} -> {owner}")
            except ValueError as e:
                db.rollback()
                out.refused.append(f"{name}: {e}")
    return out
