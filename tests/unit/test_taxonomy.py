from pathlib import Path

import pytest
from sample import Sample
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import library
from etch.assets import resolve_concept
from etch.importer import import_flashtap
from etch.models import Concept, ConceptAlias
from etch.specs import MERGED, MERGED_WORD
from etch.taxonomy import ALIAS_TEXT_LIMIT, load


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
