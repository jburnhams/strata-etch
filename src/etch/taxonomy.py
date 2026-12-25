"""Load the taxonomy's names into the library: `etch taxonomy load [FILE]`.

Etch owns its concepts (docs/design.md §6), so the taxonomy is read now and then and kept, never asked at request time.
With no FILE it comes from strata-taxonomy (`from_service`), which also says what each picture means and which other
everyday words mean the same ("torch" finds `flashlight`). With a FILE nothing is known of either, and both are left be.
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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session
from strata_python.assets.names import parse_tags, parse_variants
from strata_python.assets.store import KEYWORD, NOT_NAMES
from strata_python.clients.taxonomy import ListItem, TaxonomyClient, WordList
from strata_python.clients.taxonomy import missing as items_missing
from strata_python.contracts import ApiModel

from etch import concepts
from etch.models import Concept, ConceptAlias, Picture
from etch.specs import MERGED, MERGED_WORD, WORD, infer_kind, named_concept

REQUIRED = ("name", "heading", "subject_group")
FROM_FILE = ("taxonomy", KEYWORD)  # the alias sources a load writes, and so replaces
ALIAS_TEXT_LIMIT = 120  # ConceptAlias.text; validate before writing because PostgreSQL enforces VARCHAR(120).


class LoadResult(ApiModel):
    version: str
    updated: int
    unchanged: int
    unknown: list[str]  # names in the file that match no concept
    untouched: int  # concepts the file does not mention
    words: int  # everyday words that now find a concept by what they mean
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


@dataclass(frozen=True)
class Catalogue:
    """The taxonomy's picture catalogue, wherever it was read. `meanings` (by concept name) and `words` (an everyday word
    and the concept it finds) are None when the source does not say, which is not the same as there being none."""

    title: str  # what a refusal calls it: the file's path, or the service
    version: str
    rows: list[dict[str, str]]
    meanings: Mapping[str, str] | None = None
    words: Mapping[str, str] | None = None


def from_service(client: TaxonomyClient) -> Catalogue:
    """The catalogue and the word lists as strata-taxonomy has them now."""
    pictures = client.word_list("pictures")
    lists = [client.word_list(x.name) for x in client.lists() if x.name != pictures.name]
    columns = list(dict.fromkeys(["id", *(c for i in pictures.items for c in i.fields)]))
    return Catalogue(
        title=f"{client.url()} (version {pictures.version})",
        version=pictures.version,
        # A list leaves blank cells out; the loader reads a missing column as "says nothing" and a blank as blank.
        rows=[{c: i.fields.get(c, "") for c in columns} for i in pictures.items],
        # Only an exact fit is the picture's meaning: a red circle is not what "circle" means, but one kind of it.
        meanings={i.label: i.meaning if i.meaning and i.relation == "exact" else "" for i in pictures.items},
        words=words_for(pictures.items, [i for one in lists for i in one.items]),
    )


def words_for(pictures: Sequence[ListItem], words: Sequence[ListItem]) -> dict[str, str]:
    """Everyday words that name no picture, and the one each should find: the picture a word list chose for it ("sheep":
    `ewe`), else the only picture that means exactly what the word usually means ("torch": `flashlight`). Where several
    do, none is guessed. A variant ("cat face") is reached through its concept, and an inflected word through its own."""
    named = {n.lower() for i in pictures for n in (i.label, *i.named("alias"), *i.named("plural"))}
    by_meaning: dict[str, set[str]] = {}
    for i in pictures:
        if i.meaning and i.relation == "exact" and not i.fields.get("variant_of"):
            by_meaning.setdefault(i.meaning, set()).add(i.label)
    chosen: dict[str, str] = {}
    meant: dict[str, str] = {}
    for w in words:
        word = w.label.lower()
        if word in named or w.fields.get("lemma", w.label) != w.label:
            continue
        if ref := w.fields.get("picture_ref"):
            chosen.setdefault(word, ref)
        same = by_meaning.get(w.meaning or "", set())
        if len(same) == 1:
            meant.setdefault(word, next(iter(same)))
    return meant | chosen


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


def from_file(path: Path) -> Catalogue:
    raw, rows = _read(path)
    return Catalogue(title=str(path), version=hashlib.sha256(raw).hexdigest()[:12], rows=rows)


def _word_aliases(db: Session, words: Mapping[str, str], by_name: Mapping[str, Concept]) -> int:
    """Make the `word` aliases exactly these. A name that was merged into a concept keeps that meaning, and a search
    word of the same text on the same concept (`NOT_NAMES`) becomes the word, since a concept holds each text once and a
    search word answers no lookup by name."""
    rows = list(db.scalars(select(ConceptAlias)))
    merged = {a.text.lower() for a in rows if a.source == MERGED}
    wanted = {(c.id, w) for w, n in words.items() if (c := by_name.get(n)) is not None and w not in merged}
    held: set[tuple[int, str]] = set()
    for a in rows:
        key = (a.concept_id, a.text.lower())
        if key in wanted:
            a.source = WORD if a.source in NOT_NAMES else a.source
            held.add(key)
        elif a.source == WORD:
            db.delete(a)
    db.add_all(ConceptAlias(concept_id=i, text=w, source=WORD) for i, w in sorted(wanted - held))
    db.flush()
    return len(wanted)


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


def load(db: Session, source: Path | Catalogue, version: str = "") -> LoadResult:
    """Apply the file, or the catalogue read from strata-taxonomy, to the concepts it names, in one commit. `version`
    labels the load (default: the file's hash, or the service's version).

    Optional columns `aliases` and `kind` (`illustration`, `diagram`, `map`) are ingested when present. An aliases cell
    without `|` or `,` holds search words with spaces between them, which never answer a lookup by name. With either
    delimiter, each entry is another name (`statue of liberty|lady liberty`); a lone name uses a trailing `|`. A cell that
    is not blank replaces the concept's `taxonomy` and `keyword` rows; a blank one keeps them. At most 120 characters each."""
    found = from_file(source) if isinstance(source, Path) else source
    path, rows = found.title, found.rows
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
    label = version or found.version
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
    by_old_name = {n: by_name[o] for n, o in old_names.items() if n not in by_name and o in by_name}
    words = 0 if found.words is None else _word_aliases(db, found.words, by_name | by_old_name)
    existing_aliases: dict[int, dict[str, str]] = {}
    kept_aliases: dict[int, dict[str, str]] = {}  # from a merge, a caller or a word list: the file replaces none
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
        meaning = c.meaning if found.meanings is None else found.meanings.get(name, "")
        variants = _cell(r, "facets") if "facets" in columns else c.variants
        if new_aliases is not None:  # one row per word: a name the file gives wins over a merge's loose word for it
            kept = kept_aliases.get(c.id, {})
            new_aliases = {
                t: s for t, s in new_aliases.items() if t not in kept or (s == "taxonomy" and kept[t] == MERGED_WORD)
            }
        aliases_same = new_aliases is None or existing_aliases.get(c.id, {}) == new_aliases
        if (
            (c.heading, c.subject_group, c.plural, c.kind, c.variants, c.meaning)
            == (heading, group, plural, kind, variants, meaning)
            and aliases_same
            and c.taxonomy_version == label
        ):
            unchanged += 1
            continue
        c.heading, c.subject_group, c.plural, c.kind, c.variants = heading, group, plural, kind, variants
        c.meaning, c.taxonomy_version = meaning, label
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
        words=words,
        merged=merged,
        variants=[n for r in rows if _cell(r, "variant_of") and (n := r["name"].strip()) in by_name],
        same=_same(rows, set(by_name)),
    )


KEY_CONCEPTS = "key-concepts"  # strata-taxonomy's list of what a picture or model library should be able to show


class MissingItem(ApiModel):
    word: str
    group: str
    level: int  # 1 for the words young children meet most, 3 for the least; 0 when the list does not say
    meaning: str
    definition: str


class MissingResult(ApiModel):
    word_list: str
    version: str
    wanted: int
    missing: list[MissingItem]


def missing(db: Session, wanted: WordList, *, group: str = "", level: int = 0) -> MissingResult:
    """What is on the list that no approved picture shows, in the list's order; `level` leaves out the rarer words.
    Compared by meaning first, so an `ewe` answers for a sheep, and nothing here is changed."""
    items = [
        i
        for i in wanted.items
        if (not group or i.fields.get("group") == group) and (not level or int(i.fields.get("level", 0)) <= level)
    ]
    shown = select(Picture.concept_id).where(Picture.status == "approved")
    names: dict[str, str | None] = {}
    held = list(db.scalars(select(Concept).where(Concept.id.in_(shown))))
    by_id = {c.id: c.meaning or None for c in held}
    for a in db.scalars(select(ConceptAlias).where(ConceptAlias.source.not_in(NOT_NAMES))):
        if a.concept_id in by_id:
            names[a.text.lower()] = by_id[a.concept_id]
    for c in held:  # after the aliases, since a concept's own name wins over another's alias
        names |= {n.lower(): by_id[c.id] for n in (c.plural, c.heading, c.name) if n}
    gaps = items_missing(items, meanings={m for m in by_id.values() if m}, names=names)
    return MissingResult(
        word_list=wanted.name,
        version=wanted.version,
        wanted=len(items),
        missing=[
            MissingItem(
                word=i.label,
                group=i.fields.get("group", ""),
                level=int(i.fields.get("level", 0)),
                meaning=i.meaning or "",
                definition=wanted.meanings[i.meaning].definition if i.meaning and i.meaning in wanted.meanings else "",
            )
            for i in gaps
        ],
    )


def merge(db: Session, source: Path | Catalogue) -> MergeResult:
    """Join every name the file gives to another concept (`variant_of`), its pictures tagged with the row's `variant`,
    and tag the imported pictures of a concept with its own variant where they have no tag. The other pictures are
    Etch's own: which variant they show is for a person to say. Each merge is its own commit; running it again is safe."""
    rows = _read(source)[1] if isinstance(source, Path) else source.rows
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
