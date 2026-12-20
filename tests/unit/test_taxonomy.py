from pathlib import Path

import pytest
from sample import Sample
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import library
from etch.importer import import_flashtap
from etch.models import Concept
from etch.taxonomy import load


def _file(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "concepts.csv"
    p.write_text("name,heading,plural,subject_group\n" + body, encoding="utf-8")
    return p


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
