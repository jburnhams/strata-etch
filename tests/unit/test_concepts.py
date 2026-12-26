from pathlib import Path

import pytest
from pydantic import ValidationError
from sample import Sample, thing
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import cli, concepts, importer, library, requests, specs
from etch.models import Picture
from etch.specs import Shows


def _svg(n: int) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}"/>'


def _put(db: Session, name: str, n: int, look: str = "own", status: str = "approved") -> int:
    return specs.put_picture(db, name, look, _svg(n), status=status).id


@pytest.fixture
def planes(db_session: Session) -> Session:
    """aeroplane and airplane, one approved picture each in the same look, as two concepts."""
    importer.add_look(db_session, "own", "Own")
    importer.add_look(db_session, "other", "Other")
    _put(db_session, "aeroplane", 1)
    _put(db_session, "airplane", 2)
    gone = thing(db_session, "airplane")
    specs.add_words(gone, [("jet", "added")])
    db_session.commit()
    return db_session


def _status(db: Session) -> dict[int, str]:
    return {p.id: p.status for p in db.scalars(select(Picture).order_by(Picture.id))}


def test_merging_keeps_both_names_and_every_picture(planes: Session):
    out = concepts.merge(planes, "aeroplane", "airplane")
    assert (out.name, out.also, len(out.pictures)) == ("aeroplane", ["airplane", "jet"], 2)
    # one approved picture per look: the kept concept's own
    assert _status(planes) == {1: "approved", 2: "superseded"}
    assert library.decisions(planes, 2)[-1].note == "airplane was merged into aeroplane."
    assert library.meta_by_name(planes, "airplane").picture_id == 1
    assert library.meta_by_name(planes, "jet").name == "aeroplane"
    assert thing(planes, "airplane").name == "aeroplane"
    # nothing makes the second concept again
    spec = specs.save_spec(planes, "airplane", specs.PictureSpec(kind="illustration", alt="A plane"))
    assert spec.concept_id == out.id
    _put(planes, "airplane", 3, status="candidate")
    assert specs.save_spec(planes, "jet", specs.PictureSpec(kind="illustration")).concept_id == out.id


def test_a_merge_can_tag_the_moved_pictures_so_both_stay_approved(planes: Session):
    out = concepts.merge(planes, "aeroplane", "airplane", tag="flying")
    assert _status(planes) == {1: "approved", 2: "approved"}
    assert out.answer_id == 1  # the untagged one answers a plain request
    assert library.meta_by_name(planes, "aeroplane", tags=["flying"]).picture_id == 2
    with pytest.raises(KeyError, match="tagged parked"):
        library.meta_by_name(planes, "aeroplane", tags=["parked"])


def test_a_merge_that_would_lose_something_is_refused(planes: Session):
    with pytest.raises(KeyError, match="no concept"):
        concepts.merge(planes, "aeroplane", "zeppelin")
    with pytest.raises(ValueError, match="already one concept"):
        concepts.merge(planes, "aeroplane", "aeroplane")
    for name in ("aeroplane", "airplane"):
        specs.save_spec(planes, name, specs.PictureSpec(kind="illustration"))
    with pytest.raises(ValueError, match="both have specs"):
        concepts.merge(planes, "aeroplane", "airplane")
    _put(planes, "map:x", 9)
    with pytest.raises(ValueError, match="cannot be merged"):
        concepts.merge(planes, "aeroplane", "map:x")
    planes.rollback()
    assert thing(planes, "airplane").name == "airplane"


def test_merging_twice_carries_the_first_merge_along(planes: Session):
    _put(planes, "plane", 5)
    concepts.merge(planes, "airplane", "plane")
    out = concepts.merge(planes, "aeroplane", "airplane")
    assert out.also == ["airplane", "jet", "plane"]
    assert library.meta_by_name(planes, "plane").name == "aeroplane"


def test_the_preferred_picture_answers_unless_a_look_is_asked_for(planes: Session):
    other = _put(planes, "aeroplane", 4, look="other")
    assert library.meta_by_name(planes, "aeroplane").picture_id == other  # the newest of equals
    concepts.prefer(planes, 1)
    assert library.meta_by_name(planes, "aeroplane").picture_id == 1
    out = concepts.prefer(planes, other)
    assert (out.answer_id, [p.id for p in out.pictures if p.preferred]) == (other, [other])
    assert library.meta_by_name(planes, "aeroplane").picture_id == other
    assert library.meta_by_name(planes, "aeroplane", "own").picture_id == 1
    assert [p.id for p in concepts.prefer(planes, 1).pictures if p.preferred] == [1]
    waiting = _put(planes, "aeroplane", 6, status="candidate")
    with pytest.raises(ValueError, match="Only an approved picture"):
        concepts.prefer(planes, waiting)
    # its replacement takes its place; taking approval away takes the preference away
    library.set_status(planes, waiting, "approved")
    assert [p.id for p in concepts.detail(planes, 1).pictures if p.preferred] == [waiting]
    library.set_status(planes, waiting, "candidate")
    assert not any(p.preferred for p in concepts.detail(planes, 1).pictures)


def test_tags_keep_two_approved_pictures_apart_in_one_look(planes: Session):
    side = _put(planes, "aeroplane", 4, status="candidate")
    out = concepts.set_tags(planes, side, ["Side view", "flying", "flying", " "])
    assert next(p for p in out.pictures if p.id == side).picture_tags == ["flying", "side-view"]
    library.set_status(planes, side, "approved")
    assert _status(planes)[1] == "approved"
    assert library.meta_by_name(planes, "aeroplane", tags=["side view"]).tags == ["flying", "side-view"]
    # the manifest keeps one picture a concept: the untagged one, until another is preferred
    sha = {i.name: i.svg_sha256 for i in library.manifest(planes, "own").items}
    assert sha["aeroplane"] == library.digest(_svg(1))
    with pytest.raises(ValueError, match="already the approved own picture"):
        concepts.set_tags(planes, side, [])
    with pytest.raises(ValueError, match="letters, digits and hyphens"):
        concepts.set_tags(planes, side, ["no/slash"])
    with pytest.raises(ValueError, match="at most 12"):
        concepts.set_tags(planes, side, [f"t{n}" for n in range(13)])


def test_what_a_picture_shows_is_recorded_and_told_to_apps(planes: Session):
    assert library.meta_by_name(planes, "aeroplane", "own").shows is None  # nobody has looked: not known, not "no"
    out = concepts.set_shows(planes, 1, Shows(colour="blue", state="broken", part="wing"))
    assert next(p for p in out.pictures if p.id == 1).shows == Shows(colour="blue", state="broken", part="wing")
    assert library.meta_by_name(planes, "aeroplane", "own").shows == Shows(colour="blue", state="broken", part="wing")
    # a new record replaces the old one whole, and an empty one clears it
    concepts.set_shows(planes, 1, Shows(state="whole"))
    assert planes.get_one(Picture, 1).shows == {"state": "whole"}
    concepts.set_shows(planes, 1, Shows())
    assert planes.get_one(Picture, 1).shows is None
    with pytest.raises(ValidationError, match="Only a broken thing has a broken part"):
        Shows(state="whole", part="wing")
    with pytest.raises(KeyError):
        concepts.set_shows(planes, 999, Shows(state="whole"))


def test_picture_regions_route_and_cli(client: object, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    from fastapi.testclient import TestClient

    from etch import db

    with db.session() as s:
        importer.add_look(s, "own", "Own")
        _put(s, "aeroplane", 1)

    http = client
    assert isinstance(http, TestClient)
    head = {"id": "head", "label": "head", "shape": "rect", "x0": 0.2, "y0": 0.1, "x1": 0.8, "y1": 0.4}
    saved = http.put("/api/pictures/1/regions", json=[head])
    assert saved.status_code == 200, saved.text
    assert [{k: v for k, v in r.items() if v is not None} for r in saved.json()] == [head]
    meta = http.get("/api/v1/pictures/aeroplane/meta", params={"look": "own"}).json()
    assert [{k: v for k, v in r.items() if v is not None} for r in meta["regions"]] == [head]
    assert http.put("/api/pictures/999/regions", json=[head]).status_code == 404
    assert http.put("/api/pictures/1/regions", json=[{**head, "x0": 1.5}]).status_code == 422

    reg_file = tmp_path / "regions.json"
    anchor = {"id": "anchor", "label": "base", "shape": "circle", "x": 0.5, "y": 0.9, "r": 0.05}
    reg_file.write_text(f"[{repr(anchor).replace(chr(39), chr(34))}]", encoding="utf-8")
    assert cli.main(["regions", "1", str(reg_file)]) == 0
    assert '"anchor"' in capsys.readouterr().out
    assert cli.main(["regions", "1"]) == 0
    assert '"anchor"' in capsys.readouterr().out
    assert cli.main(["regions", "1", "--clear"]) == 0
    assert capsys.readouterr().out.strip() == "[]"
    with db.session() as s:
        assert s.get_one(Picture, 1).regions is None
    with pytest.raises(SystemExit, match="not both"):
        cli.main(["regions", "1", str(reg_file), "--clear"])
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit, match="JSON list"):
        cli.main(["regions", "1", str(bad_file)])
    with db.session() as s:
        from etch.models import Concept
        from etch.words import VOCABULARY

        c = s.get_one(Concept, s.get_one(Picture, 1).concept_id)
        VOCABULARY.learn(VOCABULARY.client.change_concept(c.ref, kind="map"))
    assert http.put("/api/pictures/1/regions", json=[head, {**head, "label": "other"}]).status_code == 400
    assert http.put("/api/pictures/1/regions", json=[head, {**head, "id": "head2", "label": "HEAD"}]).status_code == 400
    with pytest.raises(SystemExit, match="no picture 999"):
        cli.main(["regions", "999"])


def test_the_list_finds_narrows_and_pages(planes: Session):
    _put(planes, "bird", 7, status="candidate")
    assert [c.name for c in concepts.page(planes).items] == ["aeroplane", "airplane", "bird"]
    first = concepts.page(planes, limit=2)
    assert first.next == "airplane"
    assert [c.name for c in concepts.page(planes, after=first.next).items] == ["bird"]
    waiting = concepts.page(planes, show="waiting").items
    assert [(c.name, c.waiting, c.picture_id) for c in waiting] == [("bird", 1, 3)]
    assert concepts.page(planes, show="several").items == []
    concepts.merge(planes, "aeroplane", "airplane")
    assert [c.name for c in concepts.page(planes, show="several").items] == ["aeroplane"]
    assert [c.name for c in concepts.page(planes, "airpl").items] == ["aeroplane"]
    with pytest.raises(ValueError, match="several, waiting or gaps"):
        concepts.page(planes, show="all")
    with pytest.raises(KeyError, match="no concept 99"):
        concepts.detail(planes, 99)


def test_importing_again_does_not_undo_a_merge(library: Session, sample: Sample):
    sets = {"noto": sample.noto, "lucide": sample.lucide}
    concepts.merge(library, "cat", "dog", tag="dog")
    before = len(list(library.scalars(select(Picture.id))))
    r = importer.import_flashtap(library, sample.catalogue, sets)
    assert (r.concepts, r.pictures) == (0, 0)
    assert len(list(library.scalars(select(Picture.id)))) == before
    assert requests.create(library, "dog").picture_id == 2


def test_the_commands(db_env: str, sample: Sample, capsys: pytest.CaptureFixture[str]):
    cli.main(["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)])
    capsys.readouterr()
    assert cli.main(["concepts", "merge", "cat", "dog", "--tag", "dog"]) == 0
    assert "cat (also dog)" in capsys.readouterr().out
    assert cli.main(["concepts", "rename", "cat", "pet"]) == 0
    assert "pet (also cat, dog)" in capsys.readouterr().out
    assert cli.main(["prefer", "2"]) == 0
    assert "[dog] preferred" in capsys.readouterr().out
    assert cli.main(["shows", "2", "--colour", "brown", "--doing", "sitting"]) == 0
    assert "(shows: colour brown, doing sitting)" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="Only a broken thing has a broken part"):
        cli.main(["shows", "2", "--part", "leg"])
    assert cli.main(["tag", "2", "puppy"]) == 0
    assert cli.main(["concepts", "show", "dog"]) == 0
    assert "[puppy]" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no concept called"):
        cli.main(["concepts", "show", "zeppelin"])


def test_a_merged_view_still_answers_by_its_old_name(db_session: Session):
    db = db_session
    importer.add_look(db, "own", "Own")
    cat, face = _put(db, "cat", 1), _put(db, "cat face", 2)
    before = {i.name: i.svg_sha256 for i in library.manifest(db, "own").items}
    concepts.merge(db, "cat", "cat face", tag="face")
    assert (library.meta_by_name(db, "cat").picture_id, library.meta_by_name(db, "Cat  Face").picture_id) == (cat, face)
    assert requests.create(db, "cat face").picture_id == face
    # an app that pinned either name sees no change
    assert {i.name: i.svg_sha256 for i in library.manifest(db, "own").items} == before
    # a new picture under the old name is tagged like the ones it meant, and a spec is refused
    new = _put(db, "cat face", 3, status="candidate")
    library.set_status(db, new, "approved")
    assert (library.meta_by_name(db, "cat").picture_id, library.meta_by_name(db, "cat face").picture_id) == (cat, new)
    with pytest.raises(ValueError, match="'cat face' is 'cat' tagged face"):
        specs.save_spec(db, "cat face", specs.PictureSpec(kind="illustration"))
    # with none of them approved, the name gets the concept's own answer
    library.set_status(db, new, "candidate")
    assert library.meta_by_name(db, "cat face").picture_id == cat
    assert {i.name: i.svg_sha256 for i in library.manifest(db, "own").items}["cat face"] == before["cat"]


def test_two_kinds_become_one_concept_under_a_plain_name(db_session: Session):
    db = db_session
    importer.add_look(db, "own", "Own")
    tall, wide = _put(db, "vertical traffic light", 1), _put(db, "horizontal traffic light", 2)
    concepts.merge(db, "vertical traffic light", "horizontal traffic light", tag="horizontal")
    concepts.set_tags(db, tall, ["vertical"])
    out = concepts.rename(db, "vertical traffic light", "Traffic light", tag="vertical")
    assert (out.name, out.also) == ("traffic light", ["horizontal traffic light", "vertical traffic light"])
    concepts.prefer(db, tall)
    got = {n: library.meta_by_name(db, n).picture_id for n in ("traffic light", *out.also)}
    assert got == {"traffic light": tall, "horizontal traffic light": wide, "vertical traffic light": tall}
    concepts.prefer(db, wide)
    assert library.meta_by_name(db, "vertical traffic light").picture_id == tall
    # back to an old name: it is the concept's own again
    assert concepts.rename(db, "traffic light", "vertical traffic light").also == [
        "horizontal traffic light",
        "traffic light",
    ]
    _put(db, "lantern", 3)
    with pytest.raises(ValueError, match="already a name"):
        concepts.rename(db, "traffic light", "lantern")
    with pytest.raises(ValueError, match="1 to 120"):
        concepts.rename(db, "traffic light", " ")
    with pytest.raises(KeyError, match="no concept"):
        concepts.rename(db, "lamp", "light")


def test_a_merge_never_leaves_two_approved_pictures_alike(planes: Session):
    concepts.set_tags(planes, 2, ["flying"])
    _put(planes, "airplane", 3)
    concepts.merge(planes, "aeroplane", "airplane", tag="flying")
    assert _status(planes) == {1: "approved", 2: "approved", 3: "superseded"}  # 3 had no tag


def test_two_names_given_the_same_icon_can_be_merged(planes: Session):
    for p in planes.scalars(select(Picture)):
        p.source_ref = "noto:airplane"
    planes.commit()
    concepts.merge(planes, "aeroplane", "airplane")
    assert [p.source_ref for p in planes.scalars(select(Picture).order_by(Picture.id))] == [
        "noto:airplane",
        "noto:airplane (airplane)",
    ]
