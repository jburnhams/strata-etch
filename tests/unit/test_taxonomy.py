from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from fastapi import FastAPI
from sample import Sample
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import TaxonomyClient

from etch import concepts, library
from etch.assets import resolve_concept
from etch.importer import import_flashtap
from etch.models import Concept, ConceptAlias, Picture
from etch.specs import MERGED, MERGED_WORD
from etch.taxonomy import ALIAS_TEXT_LIMIT, Catalogue, coverage, from_service, load


def _file(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "concepts.csv"
    p.write_text("name,heading,plural,subject_group\n" + body, encoding="utf-8")
    return p


def _aliases_file(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "aliases.csv"
    p.write_text("name,heading,plural,subject_group,aliases\n" + body, encoding="utf-8")
    return p


def _alias_texts(session: Session, concept_name: str) -> list[str]:
    return list(
        session.scalars(
            select(ConceptAlias.text)
            .join(Concept, ConceptAlias.concept_id == Concept.id)
            .where(Concept.name == concept_name)
            .order_by(ConceptAlias.id)
        )
    )


def _rows(session: Session) -> list[tuple[object, ...]]:
    concepts = [
        (c.id, c.name, c.heading, c.subject_group) for c in session.scalars(select(Concept).order_by(Concept.id))
    ]
    aliases = [
        (a.concept_id, a.text, a.source) for a in session.scalars(select(ConceptAlias).order_by(ConceptAlias.id))
    ]
    return [*concepts, *aliases]


def _import(db: Session, sample: Sample) -> None:
    import_flashtap(db, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})


def test_load_names_concepts_and_lists_what_matches_nothing(db_session: Session, sample: Sample, tmp_path: Path):
    _import(db_session, sample)
    r = load(
        db_session,
        _file(tmp_path, "cat,cat,cats,animal\ndog,dog (animal),dogs,animal\nzebra,zebra,zebras,animal\n"),
        "v1",
    )
    assert (r.version, r.updated, r.unchanged, r.unknown, r.untouched) == ("v1", 2, 0, ["zebra"], 3)
    dog = db_session.scalar(select(Concept).where(Concept.name == "dog"))
    assert dog is not None
    assert (dog.heading, dog.subject_group, dog.taxonomy_version) == ("dog (animal)", "animal", "v1")
    again = load(db_session, _file(tmp_path, "cat,cat,cats,animal\ndog,dog (animal),dogs,animal\n"), "v1")
    assert (again.updated, again.unchanged) == (0, 2)


def test_loaded_names_are_searchable_and_listed(db_session: Session, sample: Sample, tmp_path: Path):
    _import(db_session, sample)
    load(db_session, _file(tmp_path, "dog,hound,,pack-animal\n"))
    found = library.search(db_session, "hound").items
    assert [(p.name, p.heading, p.subject_group) for p in found] == [("dog", "hound", "pack-animal")]
    assert [p.name for p in library.search(db_session, "pack").items] == ["dog"]


def test_an_empty_plural_keeps_the_one_the_concept_has(db_session: Session, sample: Sample, tmp_path: Path):
    _import(db_session, sample)
    load(db_session, _file(tmp_path, "cat,cat,,animal\n"))
    cat = db_session.scalar(select(Concept).where(Concept.name == "cat"))
    assert cat is not None
    assert cat.plural == "cats"


def test_a_bad_file_is_refused_with_the_reason(db_session: Session, sample: Sample, tmp_path: Path):
    _import(db_session, sample)
    with pytest.raises(ValueError, match="Cannot read"):
        load(db_session, tmp_path / "missing.csv")
    with pytest.raises(ValueError, match="no rows"):
        load(db_session, _file(tmp_path, ""))
    (tmp_path / "x.csv").write_text("name,plural\ncat,cats\n", encoding="utf-8")
    with pytest.raises(ValueError, match="lacks the column"):
        load(db_session, tmp_path / "x.csv")
    with pytest.raises(ValueError, match="'same' is given to"):
        load(db_session, _file(tmp_path, "cat,same,,animal\ndog,same,,animal\n"))


def test_a_short_or_blank_row_is_refused_with_its_line(db_session: Session, sample: Sample, tmp_path: Path):
    _import(db_session, sample)
    with pytest.raises(ValueError, match="line 3 has no heading, subject_group"):
        load(db_session, _file(tmp_path, "cat,cat,cats,animal\ndog\n"))
    with pytest.raises(ValueError, match="line 2 has no name"):
        load(db_session, _file(tmp_path, ",cat,cats,animal\n"))


def test_a_byte_order_mark_is_ignored(db_session: Session, sample: Sample, tmp_path: Path):
    _import(db_session, sample)
    p = tmp_path / "bom.csv"
    p.write_bytes(b"\xef\xbb\xbfname,heading,plural,subject_group\ncat,cat,cats,animal\n")
    assert load(db_session, p).updated == 1


def test_a_heading_held_by_another_concept_is_refused(db_session: Session, sample: Sample, tmp_path: Path):
    _import(db_session, sample)
    load(db_session, _file(tmp_path, "cat,pet,,animal\n"))
    with pytest.raises(ValueError, match="already held by 'cat'"):
        load(db_session, _file(tmp_path, "dog,pet,,animal\n"))
    # naming the holder in the same file moves it on, so the swap is allowed
    r = load(db_session, _file(tmp_path, "cat,kitten,,animal\ndog,pet,,animal\n"))
    assert r.updated == 2


def test_words_with_only_spaces_between_them_are_search_words_not_names(
    db_session: Session, sample: Sample, tmp_path: Path
):
    _import(db_session, sample)
    load(db_session, _aliases_file(tmp_path, "cat,cat,cats,animal,kitty  feline\tpuss\n"), "v1")
    assert _alias_texts(db_session, "cat") == ["kitty", "feline", "puss"]
    assert resolve_concept(db_session, "kitty") is None  # "car" once answered with an aerial tramway this way
    assert load(db_session, _aliases_file(tmp_path, "cat,cat,cats,animal,puss kitty feline\n"), "v1").unchanged == 1

    # The file says it is a name by listing it with a delimiter, and that replaces the search word.
    assert load(db_session, _aliases_file(tmp_path, "cat,cat,cats,animal,kitty|\n"), "v1").updated == 1
    found = resolve_concept(db_session, "kitty")
    assert found is not None
    assert found.name == "cat"


def test_an_id_among_search_words_is_a_name(db_session: Session, sample: Sample, tmp_path: Path):
    _import(db_session, sample)
    load(db_session, _aliases_file(tmp_path, "cat,cat,cats,animal,pet animal:cat\n"), "v1")
    found = resolve_concept(db_session, "animal:cat")
    assert found is not None
    assert found.name == "cat"
    assert resolve_concept(db_session, "pet") is None


def test_a_load_keeps_one_row_for_a_word_a_merge_left(db_session: Session, sample: Sample, tmp_path: Path):
    """The merge's row stays when the file has only a search word, and gives way when the file has a name."""
    _import(db_session, sample)
    cat = db_session.scalars(select(Concept).where(Concept.name == "cat")).one()
    db_session.add(ConceptAlias(concept_id=cat.id, text="puss", source=MERGED))
    db_session.add(ConceptAlias(concept_id=cat.id, text="moggy", source=MERGED_WORD))
    db_session.commit()
    rows = select(ConceptAlias.text, ConceptAlias.source).order_by(ConceptAlias.text)
    load(db_session, _aliases_file(tmp_path, "cat,cat,cats,animal,puss moggy\n"), "v1")
    assert [tuple(r) for r in db_session.execute(rows)] == [("moggy", "merged-word"), ("puss", "merged")]
    load(db_session, _aliases_file(tmp_path, "cat,cat,cats,animal,puss|moggy\n"), "v1")
    assert [tuple(r) for r in db_session.execute(rows)] == [("moggy", "taxonomy"), ("puss", "merged")]


@pytest.mark.parametrize("cell", ["statue of liberty|lady liberty", "statue of liberty, lady liberty"])
def test_a_delimiter_keeps_each_entry_a_phrase(db_session: Session, sample: Sample, tmp_path: Path, cell: str):
    _import(db_session, sample)
    load(db_session, _aliases_file(tmp_path, f'cat,cat,cats,animal,"{cell}"\n'), "v1")
    assert _alias_texts(db_session, "cat") == ["statue of liberty", "lady liberty"]


def test_a_lone_phrase_uses_a_trailing_delimiter(db_session: Session, sample: Sample, tmp_path: Path):
    _import(db_session, sample)
    load(db_session, _aliases_file(tmp_path, "cat,cat,cats,animal,house cat|\n"), "v1")
    assert _alias_texts(db_session, "cat") == ["house cat"]


def test_an_overlength_alias_is_refused_with_its_line_and_loads_nothing(
    db_session: Session, sample: Sample, tmp_path: Path
):
    _import(db_session, sample)
    before = _rows(db_session)
    long = "x" * (ALIAS_TEXT_LIMIT + 1)
    body = f"cat,cat,cats,animal,kitty\ndog,dog (animal),dogs,animal,{long}\n"
    with pytest.raises(ValueError, match=r"line 3.*121 characters"):
        load(db_session, _aliases_file(tmp_path, body), "v1")
    db_session.rollback()
    assert _rows(db_session) == before


def test_an_alias_of_exactly_the_limit_is_accepted():
    from etch.taxonomy import _parse_aliases

    assert _parse_aliases("y" * ALIAS_TEXT_LIMIT, set()) == {"y" * ALIAS_TEXT_LIMIT: "keyword"}


def _item(name: str, meaning: str | None = None, relation: str = "exact", **fields: str) -> dict[str, object]:
    names = [{"kind": "plural", "text": fields["plural"]}] if "plural" in fields else []
    row = {"id": name, "name": name, "heading": name, "subject_group": "animal"} | fields
    return {
        "id": name,
        "label": name,
        "names": names,
        "fields": row,
        "meaning": meaning,
        "relation": relation if meaning else None,
    }


class _Service:
    """strata-taxonomy's lists, changed by a test between two loads."""

    def __init__(self) -> None:
        self.lists: dict[str, list[dict[str, object]]] = {
            "pictures": [
                _item("cat", "cat-n", plural="cats", aliases="kitty pet"),
                _item("dog", "dog-n", aliases="pet"),
                _item("dog face", "dog-n", variant_of="dog", variant="face"),  # reached through dog, so no rival to it
                _item("red circle", "circle-n", "broad"),  # one kind of circle is not what "circle" means
            ],
            "words": [
                _item("hound", "dog-n"),
                _item("Pet", "dog-n"),  # also a keyword of both
                _item("moggy", None, picture_ref="cat"),  # chosen by a person, whatever it means
                _item("pup", "cat-n", picture_ref="dog"),  # chosen beats meant
                _item("cats", "dog-n"),  # already a picture's plural
                _item("hounds", "dog-n", lemma="hound"),  # its base word's business
                _item("round", "circle-n"),
                _item("ghost", None, picture_ref="ghost"),  # a picture Etch does not have
            ],
        }

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.get("/api/v1/lists")
        def lists() -> list[dict[str, object]]:
            return [{"name": n, "domain": "d", "items": len(x), "version": "v7"} for n, x in self.lists.items()]

        @app.get("/api/v1/lists/{name}")
        def one(name: str) -> dict[str, object]:
            return {"name": name, "version": "v7", "items": self.lists[name], "meanings": {}}

        return app


def test_words_and_meanings_come_from_strata_taxonomy(
    db_session: Session, sample: Sample, live_app: Callable[..., AbstractContextManager[str]], tmp_path: Path
):
    _import(db_session, sample)
    service = _Service()

    def found(name: str) -> str | None:
        c = resolve_concept(db_session, name)
        return c.name if c else None

    with live_app(service.app()) as url:
        client = TaxonomyClient(url)
        r = load(db_session, from_service(client))
        assert (r.version, r.updated, r.words, r.unknown) == ("v7", 2, 4, ["dog face", "red circle"])
        assert [found(w) for w in ("hound", "PET", "moggy", "pup", "round", "ghost")] == [
            *("dog", "dog", "cat", "dog"),
            *(None, None),
        ]
        dog = db_session.scalars(select(Concept).where(Concept.name == "dog")).one()
        shown = concepts.detail(db_session, dog.id)
        assert (shown.words, shown.meaning) == (["hound", "pet", "pup"], "dog-n")
        again = load(db_session, from_service(client))
        assert (again.updated, again.unchanged, again.words) == (0, 2, 4)

        # A file says nothing of words or meanings, so it takes neither away.
        load(db_session, _aliases_file(tmp_path, "dog,dog,dogs,animal,pet|woof\n"))
        assert (found("hound"), dog.meaning, found("woof")) == ("dog", "dog-n", "dog")

        service.lists["words"] = [_item("moggy", "dog-n")]
        service.lists["pictures"][1] = _item("dog", None, aliases="pet")
        r = load(db_session, from_service(client))
        assert (r.words, found("hound"), found("moggy"), found("pet"), dog.meaning) == (0, None, None, None, "")


def test_a_merged_name_keeps_its_picture_when_a_word_wants_it(db_session: Session, sample: Sample):
    _import(db_session, sample)
    concepts.merge(db_session, "cat", "dog", "bark")
    words = {"dog": "cat", "hound": "dog"}
    r = load(
        db_session, Catalogue("test", "v1", [{"name": "cat", "heading": "cat", "subject_group": "animal"}], {}, words)
    )
    assert r.words == 1  # "dog" is a name that was merged, so it still means the barking picture
    hound = resolve_concept(db_session, "hound")
    assert hound is not None
    assert hound.name == "cat"
    assert _alias_texts(db_session, "cat").count("dog") == 1


def test_coverage_counts_a_name_or_a_meaning_with_an_approved_picture(
    db_session: Session, sample: Sample, live_app: Callable[..., AbstractContextManager[str]]
):
    _import(db_session, sample)
    cat = db_session.scalars(select(Concept).where(Concept.name == "cat")).one()
    cat.meaning = "cat-n"
    db_session.commit()

    def key(word: str, group: str, level: str, meaning: str | None = None, relation: str = "exact"):
        return _item(word, meaning, relation, group=group, level=level)

    service = _Service()
    service.lists["key-concepts"] = [
        key("dog", "animal", "1"),  # by name
        key("moggy", "animal", "2", "cat-n"),  # by meaning
        key("tabby", "animal", "2", "cat-n", "broad"),  # one kind of cat is not what cat-n means
        key("zebra", "animal", "3"),
        key("yak", "animal", "1"),
        key("spoon", "kitchen", "1"),
    ]
    before = _rows(db_session)
    with live_app(service.app()) as url:
        r = coverage(db_session, TaxonomyClient(url))
        assert [(x.level, x.covered, x.total) for x in r.levels] == [(1, 1, 3), (2, 1, 2), (3, 0, 1)]
        assert r.missing == {"animal": ["yak", "tabby", "zebra"], "kitchen": ["spoon"]}
        one = coverage(db_session, TaxonomyClient(url), 2)
        assert [(x.level, x.covered, x.total) for x in one.levels] == [(2, 1, 2)]
        assert one.missing == {"animal": ["tabby"]}

        # A picture that is not approved covers nothing, by name or by meaning.
        for picture in db_session.scalars(select(Picture)):
            picture.status = "candidate"
        db_session.commit()
        assert [x.covered for x in coverage(db_session, TaxonomyClient(url)).levels] == [0, 0, 0]
    assert _rows(db_session) == before
