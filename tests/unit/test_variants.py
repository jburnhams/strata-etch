"""The taxonomy's variants: one concept, the ways its pictures differ, and the ones it has no picture of."""

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import assets, cli, concepts, importer, library, settings, specs, taxonomy
from etch.models import Concept, Picture

HEAD = "id,name,heading,plural,subject_group,same_as_ids,variant_of,variant,facets\n"
FILE = (
    HEAD
    + """1,cat,cat,cats,animal,2,,whole,part: whole face
2,cat face,cat face,cat faces,animal,1,1,face,
3,ham,ham,hams,food,,,whole,cut: whole sliced
4,aeroplane,aeroplane,aeroplanes,vehicle,5,,,
5,airplane,airplane,airplanes,vehicle,4,4,,
6,chair,chair,chairs,home,7,,,
7,armchair,armchair,armchairs,home,6,,,
8,upright light,light,lights,place,,,upright,way: upright flat
"""
)


def _put(db: Session, name: str, look: str, status: str = "approved", origin: str = "imported") -> int:
    n = len(db.scalars(select(Picture.id)).all()) + 1
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}"/>'
    return specs.put_picture(db, name, look, svg, status=status, origin=origin).id


@pytest.fixture
def file(tmp_path: Path) -> Path:
    path = tmp_path / "concepts.csv"
    path.write_text(FILE, encoding="utf-8")
    return path


@pytest.fixture
def lib(db_session: Session) -> Session:
    """The face came first, so without variants the oldest picture would win."""
    for look in ("own", "other"):
        importer.add_look(db_session, look, look.title())
    for name in ("cat face", "cat", "ham", "aeroplane", "airplane", "chair", "armchair", "upright light"):
        _put(db_session, name, "other" if name == "airplane" else "own")
    return db_session


def _slots(db: Session, name: str) -> dict[str, int | None]:
    c = assets.resolve_concept(db, name)
    assert c is not None
    return {v.value: v.picture_id for v in concepts.detail(db, c.id).variants}


def test_merging_by_the_file_joins_names_and_tags_what_each_shows(lib: Session, file: Path):
    first = taxonomy.load(lib, file)
    assert first.variants == ["cat face", "airplane"]
    assert first.same == ["armchair = chair"]  # not a variant: left for a person
    out = taxonomy.merge(lib, file)
    assert out.merged == ["cat face -> cat", "airplane -> aeroplane"]
    assert (out.tagged, out.unknown, out.refused) == ([2, 3, 8], [], [])
    assert _slots(lib, "cat") == {"whole": 2, "face": 1}
    assert _slots(lib, "ham") == {"whole": 3, "sliced": None}
    # a plain request means the first variant, though the face is older; the old name still means the face
    assert library.meta_by_name(lib, "cat").picture_id == 2
    assert library.meta_by_name(lib, "cat face").picture_id == 1
    again = taxonomy.merge(lib, file)
    assert (again.merged, again.already, again.tagged) == ([], 2, [])
    loaded = taxonomy.load(lib, file)
    assert (loaded.merged, loaded.variants, loaded.unknown) == (2, [], [])


def test_the_first_variant_wins_over_the_default_look_but_not_over_a_choice(lib: Session, file: Path):
    taxonomy.load(lib, file)
    taxonomy.merge(lib, file)
    sliced = _put(lib, "ham", "other", origin="generated")
    concepts.set_tags(lib, sliced, ["sliced"])
    assert library.meta_by_name(lib, "ham").picture_id == 3
    assert library.meta_by_name(lib, "ham", "other").picture_id == sliced
    concepts.prefer(lib, sliced)
    assert library.meta_by_name(lib, "ham").picture_id == sliced


def test_the_first_variant_wins_over_an_untagged_picture_in_the_default_look(
    lib: Session, file: Path, monkeypatch: pytest.MonkeyPatch
):
    taxonomy.load(lib, file)
    taxonomy.merge(lib, file)
    monkeypatch.setattr(settings, "default_look", lambda: "other")
    _put(lib, "ham", "other", origin="generated")
    assert library.meta_by_name(lib, "ham").picture_id == 3


def test_a_row_of_a_name_merged_by_hand_does_not_rename_its_concept(lib: Session, tmp_path: Path):
    concepts.merge(lib, "aeroplane", "airplane")
    path = tmp_path / "one.csv"
    path.write_text(f"{HEAD}5,airplane,airplane,airplanes,vehicle,,,,\n", encoding="utf-8")
    out = taxonomy.load(lib, path)
    assert (out.merged, out.updated) == (1, 0)
    assert lib.scalars(select(Concept.heading).where(Concept.name == "aeroplane")).one() != "airplane"


def test_only_imported_pictures_are_tagged_by_the_file(lib: Session, file: Path):
    drawn = _put(lib, "ham", "other", origin="generated")
    assert drawn not in taxonomy.merge(lib, file).tagged


def test_concepts_with_a_gap_are_listed(lib: Session, file: Path):
    taxonomy.load(lib, file)
    taxonomy.merge(lib, file)
    assert [c.name for c in concepts.page(lib, show="gaps").items] == ["ham", "upright light"]


def test_a_renamed_concept_is_still_found_by_its_row(lib: Session, file: Path):
    concepts.rename(lib, "upright light", "light", tag="upright")
    out = taxonomy.load(lib, file)
    assert (out.unknown, out.merged) == ([], 0)
    light = lib.scalars(select(Concept).where(Concept.name == "light")).one()
    assert (light.subject_group, light.variants) == ("place", "way: upright flat")


def test_a_merge_that_is_refused_does_not_stop_the_rest(lib: Session, file: Path):
    for name in ("cat", "cat face"):
        specs.save_spec(lib, name, specs.PictureSpec(kind="illustration"))
    out = taxonomy.merge(lib, file)
    assert out.merged == ["airplane -> aeroplane"]
    assert len(out.refused) == 1
    assert "both have specs" in out.refused[0]


@pytest.mark.parametrize(
    "cell", ["cut", "cut: whole", "cut: whole whole", "cut: a b; cut: c d", "Cut: a b", "cut: a/b c"]
)
def test_a_bad_facets_cell_is_refused_with_its_line(lib: Session, tmp_path: Path, cell: str):
    path = tmp_path / "bad.csv"
    path.write_text(f"{HEAD}1,cat,cat,cats,animal,,,whole,{cell}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        taxonomy.load(lib, path)


def test_the_command_reports_each_name(client: object, file: Path, capsys: pytest.CaptureFixture[str]):
    assert cli.main(["taxonomy", "merge", str(file)]) == 0
    assert "0 names joined" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="Cannot read"):
        cli.main(["taxonomy", "merge", str(file.with_name("none.csv"))])
