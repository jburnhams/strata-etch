import json
from pathlib import Path

import pytest
from sample import Sample, thing
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import cli, importer
from etch.assets import resolve_concept
from etch.importer import import_flashtap
from etch.models import Look, Picture


def test_imports_names_svg_and_licences_and_skips_what_has_no_icon(db_session: Session, sample: Sample):
    r = import_flashtap(db_session, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
    assert (r.concepts, r.pictures, r.already_there, r.skipped) == (5, 5, 0, ["noto:no-such-icon"])
    cat = resolve_concept(db_session, "cat")
    assert cat is not None
    assert (cat.plural, cat.category, cat.tags) == ("cats", "animals-nature", "pet whiskers")
    pic = db_session.scalar(select(Picture).where(Picture.concept_id == cat.id))
    assert pic is not None
    assert pic.status == "approved"
    assert pic.origin == "imported"
    assert pic.source_ref == "noto:cat"
    assert pic.svg.startswith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"')
    assert len(pic.svg_sha256) == 64
    looks = {lk.name: lk for lk in db_session.scalars(select(Look))}
    assert looks["noto"].licence == "Apache-2.0"
    assert looks["lucide"].licence == "ISC"
    assert 'viewBox="0 0 24 24"' in (
        db_session.scalar(select(Picture.svg).where(Picture.source_ref == "lucide:tree-pine")) or ""
    )


def test_a_second_import_adds_nothing(db_session: Session, sample: Sample):
    sets = {"noto": sample.noto, "lucide": sample.lucide}
    import_flashtap(db_session, sample.catalogue, sets)
    again = import_flashtap(db_session, sample.catalogue, sets)
    assert (again.concepts, again.pictures, again.already_there) == (0, 0, 5)


def test_entries_of_a_set_that_was_not_given_are_listed_not_dropped(db_session: Session, sample: Sample):
    r = import_flashtap(db_session, sample.catalogue, {"noto": sample.noto})
    assert (r.pictures, "lucide:tree-pine" in r.skipped) == (4, True)
    assert db_session.scalar(select(Look).where(Look.name == "lucide")) is None


def test_a_bad_catalogue_or_set_is_refused_with_the_reason(db_session: Session, sample: Sample, tmp_path: Path):
    with pytest.raises(ValueError, match="Cannot read"):
        import_flashtap(db_session, tmp_path / "missing.json", {"noto": sample.noto})
    (tmp_path / "list.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="not a JSON object"):
        import_flashtap(db_session, tmp_path / "list.json", {"noto": sample.noto})
    (tmp_path / "empty.json").write_text(json.dumps({"pictures": 3}), encoding="utf-8")
    with pytest.raises(ValueError, match="no list of pictures"):
        import_flashtap(db_session, tmp_path / "empty.json", {"noto": sample.noto})
    with pytest.raises(ValueError, match="Unknown picture set 'emoji'"):
        import_flashtap(db_session, sample.catalogue, {"emoji": sample.noto})


def test_an_icon_set_may_be_given_as_the_folder_holding_its_icons_json(
    db_session: Session, sample: Sample, tmp_path: Path
):
    # `node_modules/@iconify-json/noto` is a folder holding `icons.json`: pointing at it must work as well as at the file.
    folders: dict[str, Path] = {}
    for name, icons in (("noto", sample.noto), ("lucide", sample.lucide)):
        folders[name] = tmp_path / "packages" / name
        folders[name].mkdir(parents=True)
        (folders[name] / "icons.json").write_text(icons.read_text(encoding="utf-8"), encoding="utf-8")
    r = import_flashtap(db_session, sample.catalogue, folders)
    assert (r.pictures, r.skipped) == (5, ["noto:no-such-icon"])


def test_a_look_of_etchs_own_is_made_once_and_named_plainly(library: Session):
    look = importer.add_look(library, "etch", "Etch flat colour", "CC0")
    assert (look.name, look.title, look.licence, look.attribution) == ("etch", "Etch flat colour", "CC0", "")
    for bad, why in (
        ("noto", "icon set"),
        ("Etch", "lower-case"),
        ("1etch", "lower-case"),
        ("etch", "already"),
        ("new", "title"),
    ):
        with pytest.raises(ValueError, match=why):
            importer.add_look(library, bad, "" if bad == "new" else "x")


def test_the_look_command_makes_a_look_and_refuses_a_taken_name(client: object, capsys: pytest.CaptureFixture[str]):
    assert cli.main(["look", "add", "etch", "--title", "Etch flat colour", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"name": "etch", "title": "Etch flat colour"}
    with pytest.raises(SystemExit, match="already"):
        cli.main(["look", "add", "etch", "--title", "Again"])


def test_a_second_icon_for_a_concept_waits_for_a_person_to_choose(db_session: Session, sample: Sample, tmp_path: Path):
    sets = {"noto": sample.noto, "lucide": sample.lucide}
    import_flashtap(db_session, sample.catalogue, sets)
    entries = [{"name": "cat", "id": "noto:dog"}]
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"pictures": entries}), encoding="utf-8")
    assert import_flashtap(db_session, other, sets).pictures == 1
    cat = select(Picture.status).where(Picture.concept_id == thing(db_session, "cat").id).order_by(Picture.id)
    assert list(db_session.scalars(cat)) == ["approved", "candidate"]
