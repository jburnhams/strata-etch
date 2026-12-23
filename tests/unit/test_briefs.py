import json
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import briefs, cli, concepts, importer, specs
from etch.models import Concept, PictureSpecRecord

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"/>'
BRIEF = {
    "title": "Parts of a Plant Cell",
    "width": 800,
    "height": 520,
    "palette": {"wall": "#4a8a3a"},
    "elements": [{"id": "wall", "what": "a thick wall"}, {"id": "nucleus", "what": "a purple nucleus"}],
    "labels": ["cell wall", "nucleus"],
    "relations": [{"a": "nucleus", "relation": "inside", "b": "wall", "tolerance": 4}],
    "requirements": ["The wall is visibly thicker than the membrane"],
    "spec": {"intent": "Label the main parts of a plant cell."},
}


def test_a_brief_becomes_a_spec_with_its_relations_and_requirements_as_sentences():
    spec = briefs.to_spec(BRIEF)
    assert spec.kind == "diagram"
    assert spec.elements == [{"id": "wall", "what": "a thick wall"}, {"id": "nucleus", "what": "a purple nucleus"}]
    assert spec.relations == ["nucleus is inside wall", "The wall is visibly thicker than the membrane"]
    assert spec.labels == ["cell wall", "nucleus"]
    assert spec.canvas == {"width": 800, "height": 520}
    assert spec.alt == "Label the main parts of a plant cell."


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"elements": []}, "no elements"),
        ({"relations": [], "requirements": []}, "no relations"),
        ({"relations": [{"a": "a", "relation": "beside", "b": "b"}]}, "unknown relation"),
        ({"labels": [f"l{i}" for i in range(41)]}, "too big"),
    ],
)
def test_a_brief_that_does_not_fit_says_why(change: dict[str, object], why: str):
    with pytest.raises(ValueError, match=why):
        briefs.to_spec({**BRIEF, **change})


def test_the_title_is_the_alt_text_when_the_brief_has_no_intent():
    spec = briefs.to_spec({**BRIEF, "spec": None})
    assert spec.alt == "Parts of a Plant Cell"


def test_importing_a_folder_saves_one_spec_per_brief_and_changes_nothing_the_second_time(
    library: Session, tmp_path: Path
):
    (tmp_path / "a.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    (tmp_path / "index.json").write_text("[]", encoding="utf-8")  # the corpus's list of its files
    (tmp_path / "bad.json").write_text("{nope", encoding="utf-8")
    (tmp_path / "empty.json").write_text(json.dumps({**BRIEF, "title": "", "elements": [{"id": "x", "what": "y"}]}))
    many = [{"id": f"e{i}", "what": "a thing"} for i in range(41)]
    (tmp_path / "big.json").write_text(json.dumps({**BRIEF, "title": "Big", "elements": many}), encoding="utf-8")
    (tmp_path / "twin.json").write_text(json.dumps(BRIEF), encoding="utf-8")  # the same title as a.json
    first = briefs.import_briefs(library, tmp_path)
    assert first.saved == ["diagram:parts of a plant cell"]
    reasons = " | ".join(first.skipped)
    assert len(first.skipped) == 4
    assert "not JSON" in reasons
    assert "no title" in reasons
    assert "too big" in reasons
    assert "already has the title" in reasons
    concept = library.scalars(select(Concept).where(Concept.name == "diagram:parts of a plant cell")).one()
    assert concept.kind == "diagram"
    assert (
        library.scalars(select(PictureSpecRecord).where(PictureSpecRecord.concept_id == concept.id)).one().version == 1
    )
    again = briefs.import_briefs(library, tmp_path)
    assert (again.saved, again.already_there) == ([], ["diagram:parts of a plant cell"])


def test_a_missing_folder_is_a_plain_error_and_the_command_reports(
    client: object, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    with pytest.raises(SystemExit, match="no brief files"):
        cli.main(["import", "briefs", str(tmp_path / "nowhere")])
    (tmp_path / "a.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    assert cli.main(["import", "briefs", str(tmp_path)]) == 0
    assert "1 specs saved" in capsys.readouterr().out
    assert cli.main(["import", "briefs", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["already_there"] == ["diagram:parts of a plant cell"]


def test_a_brief_for_a_name_merged_as_one_view_is_left_out_and_the_rest_are_saved(library: Session, tmp_path: Path):
    importer.add_look(library, "own", "Own")
    for name in ("diagram:cell", "diagram:cell close up"):
        specs.put_picture(library, name, "own", SVG)
    concepts.merge(library, "diagram:cell", "diagram:cell close up", tag="close-up")
    (tmp_path / "a.json").write_text(json.dumps({**BRIEF, "title": "Cell close up"}), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    out = briefs.import_briefs(library, tmp_path)
    assert out.saved == ["diagram:parts of a plant cell"]
    assert len(out.skipped) == 1
    assert "a.json" in out.skipped[0]
