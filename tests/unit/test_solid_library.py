import os
from pathlib import Path

import pytest
from shapes import ENTRIES, a_pack, reader
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import Near, Unavailable
from strata_python.clients.taxonomy_memory import MemoryTaxonomy
from strata_python.model3d import gltf

from etch import settings
from etch.solid import importer, library
from etch.solid.library import MODELS


def names(db: Session, *args, **kw) -> list[int]:
    return [m.id for m in library.page(db, *args, **kw).items]


@pytest.mark.parametrize(
    ("asked", "variant", "got"),
    [
        ("carrot", "", 1),
        (" Carrot ", "", 1),
        ("carrot", "Chopped", 2),
        ("motor  car", "", 3),
        ("estate car", "", 4),  # an alias can mean a variant
    ],
)
def test_a_name_finds_its_model(library_db: Session, asked: str, variant: str, got: int):
    assert library.find(library_db, asked, variant).id == got


def test_a_name_with_no_model_says_so(library_db: Session):
    with pytest.raises(KeyError, match="no model of 'apple'"):
        library.find(library_db, "apple")
    with pytest.raises(KeyError, match="no approved model of 'carrot' tagged sliced"):
        library.find(library_db, "carrot", "sliced")


def turn_down(db: Session, model_id: int) -> None:
    library.decide(db, model_id, "reopen")
    library.decide(db, model_id, "reject", "not what it says")


def test_a_rejected_model_is_not_answered_with(library_db: Session):
    turn_down(library_db, 1)
    assert library.find(library_db, "carrot").id == 2  # better a chopped carrot than none
    turn_down(library_db, 2)
    with pytest.raises(KeyError, match="no approved model of 'carrot'"):
        library.find(library_db, "carrot")
    library.decide(library_db, 1, "reopen")
    back = library.decide(library_db, 1, "approve")
    assert (back.status, back.answers) == ("approved", True)
    assert [(d.status, d.note) for d in back.decisions] == [
        ("candidate", ""),
        ("rejected", "not what it says"),
        ("candidate", ""),
        ("approved", ""),
    ]


def test_a_person_chooses_which_model_a_name_gets(library_db: Session):
    importer.load(library_db, "more", a_pack(models=[ENTRIES[0]]), reader())
    assert library.find(library_db, "carrot").id == 5  # of two equals, the newest
    assert [library.detail(library_db, n).answers for n in (1, 2, 5)] == [False, True, True]  # 2 for "carrot, chopped"
    assert library.decide(library_db, 1, "prefer").answers
    assert library.find(library_db, "carrot").id == 1
    assert not library.detail(library_db, 5).answers
    turn_down(library_db, 5)
    with pytest.raises(ValueError, match="Only an approved model can be preferred"):
        library.decide(library_db, 5, "prefer")


def test_a_file_that_declares_a_vehicle_says_so_on_its_own_page(library_db: Session):
    assert library.detail(library_db, 1).vehicle == ""
    path = Path(library.glb_path(library.sha_of(library_db, 1)))
    doc, binary = gltf.split_glb(path.read_bytes())
    doc["scenes"][0]["extras"] = {"strata": {"vehicle": {"kind": "bicycle"}}}
    path.write_bytes(gltf.join_glb(doc, binary))
    assert library.detail(library_db, 1).vehicle == "bicycle"
    path.unlink()
    assert library.detail(library_db, 1).vehicle == ""  # the page still opens without its file


def test_a_file_with_a_body_that_has_a_mass_can_be_played_with(library_db: Session):
    path = Path(library.glb_path(library.sha_of(library_db, 1)))
    doc, binary = gltf.split_glb(path.read_bytes())
    for node in doc["nodes"]:
        node.pop("extensions", None)
    path.write_bytes(gltf.join_glb(doc, binary))
    assert not library.detail(library_db, 1).physics
    doc["nodes"][0]["extensions"] = {"KHR_physics_rigid_bodies": {"motion": {"mass": 1}}}
    path.write_bytes(gltf.join_glb(doc, binary))
    assert library.detail(library_db, 1).physics


def test_search_wants_every_word_somewhere(library_db: Session):
    assert names(library_db) == [1, 2, 3, 4]
    assert names(library_db, "car") == [1, 2, 3, 4]
    assert names(library_db, "chopped carrot") == [2]
    assert names(library_db, "motor") == [3, 4]
    assert names(library_db, "vegetable") == [1, 2]
    assert names(library_db, "100%") == []  # a wildcard is a character
    assert names(library_db, "arrot") == []  # the start of a word, as in Etch
    assert names(library_db, category="vehicle") == [3, 4]
    assert names(library_db, pack="other") == []
    turn_down(library_db, 3)
    assert names(library_db, status="rejected") == [3]


def test_pages_follow_the_last_one_held(library_db: Session):
    first = library.page(library_db, limit=3)
    assert ([m.id for m in first.items], first.next) == ([1, 2, 3], "3")
    rest = library.page(library_db, after=3, limit=3)
    assert ([m.id for m in rest.items], rest.next) == ([4], None)


def test_facets_count_what_is_approved(library_db: Session):
    turn_down(library_db, 1)
    turn_down(library_db, 2)
    f = library.facets(library_db)
    assert (f.models, f.concepts, f.categories) == (2, 1, {"vehicle": 2})
    assert [(p.slug, p.models) for p in f.packs] == [("shapes", 2)]


def test_a_superseded_model_can_be_brought_back(library_db: Session):
    from shapes import box, pack_files

    importer.load(library_db, "shapes", a_pack(), reader(pack_files() | box("car", {"scale": [1, 9, 1]})))
    assert library.find(library_db, "car").id == 5
    assert library.detail(library_db, 3).decisions[0].actor == "import"
    # A person can still bring the old one back, and it takes the new one's place.
    assert library.decide(library_db, 3, "approve").answers
    assert library.detail(library_db, 5).status == "superseded"
    with pytest.raises(KeyError, match="no model 99"):
        library.detail(library_db, 99)


def test_a_still_is_drawn_once_and_a_lost_file_is_said(library_db: Session, monkeypatch: pytest.MonkeyPatch):
    sha = library.sha_of(library_db, 1)
    path = library.still_path(sha)
    drawn = os.stat(path).st_mtime_ns
    os.remove(settings.model_files().path(sha, ".glb"))
    assert library.still_path(sha) == path
    assert os.stat(path).st_mtime_ns == drawn
    with pytest.raises(KeyError, match="import its pack again"):
        library.glb_path(sha)


def test_each_look_is_cached_apart(library_db: Session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        "strata_python.model3d.realistic.draw", lambda path, python, size: b"lit"
    )  # Blender is the true external
    sha = library.sha_of(library_db, 1)
    paths = {look: library.still_path(sha, look) for look in ("standard", "toon", "flat", "realistic")}
    assert len(set(paths.values())) == 4
    with open(paths["realistic"], "rb") as f:
        assert f.read() == b"lit"


def test_a_name_nothing_is_called_is_matched_by_meaning(library_db: Session, taxonomy: MemoryTaxonomy):
    carrot = library.find(library_db, "carrot")
    taxonomy.nearby = [Near(library.detail(library_db, carrot.id).concept_id, "carrot", 0.2, True, True)]
    (hit,) = library.match(library_db, "orange root")
    assert (hit.name, hit.model_id, hit.close) == ("carrot", carrot.id, True)
    with pytest.raises(ValueError, match="Say what"):
        library.match(library_db, "  ")
    for m in library.page(library_db, limit=100).items:  # nothing left to give: the thing is not offered
        if m.name == "carrot":
            turn_down(library_db, m.id)
    assert library.match(library_db, "orange root") == []
    taxonomy.meaning_down = True
    assert library.match(library_db, "orange root") == []  # words still rank it, and it has no model left
    taxonomy.nearby = []
    with pytest.raises(Unavailable):
        library.match(library_db, "orange root")


def test_match_passes_over_a_thing_with_no_model_and_stops_at_the_limit(library_db: Session, taxonomy: MemoryTaxonomy):
    carrot = library.detail(library_db, library.find(library_db, "carrot").id)
    apple = taxonomy.ensure_concept("apple").concept
    bare = MODELS.held(library_db, apple)  # a row with no model
    others = [m for m in library.page(library_db, limit=100).items if m.name != "carrot"]
    other = library.detail(library_db, others[0].id)
    taxonomy.nearby = [
        Near(bare.ref, "apple", 0.1, True),
        Near(carrot.concept_id, "carrot", 0.2, True),
        Near(other.concept_id, other.name, 0.3, True),
    ]
    assert [m.name for m in library.match(library_db, "root", limit=1)] == ["carrot"]
    assert [m.name for m in library.match(library_db, "root", limit=5)] == ["carrot", other.name]


def test_detail_builds_all_levels_once_on_cold_cache_and_reuses_cache(
    library_db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    real_lighten_all = library.levels.lighten_all

    def spy_lighten_all(data: bytes) -> dict[library.levels.Lighter, bytes]:
        calls.append(len(data))
        return real_lighten_all(data)

    monkeypatch.setattr(library.levels, "lighten_all", spy_lighten_all)
    cold = library.detail(library_db, 1)
    assert [lv.level for lv in cold.levels] == ["full", *library.levels.LEVELS]
    assert len(calls) == 1
    warm = library.detail(library_db, 1)
    assert [lv.level for lv in warm.levels] == ["full", *library.levels.LEVELS]
    assert len(calls) == 1


def test_detail_includes_medium_level_health_findings(library_db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        library.health,
        "check_level",
        lambda full, med: [library.health.Finding(check="broken medium level", severity="fail", message="lost -X")],
    )
    info = library.detail(library_db, 1)
    assert any(f.check == "broken medium level" and f.severity == "fail" for f in info.health)

    # Corrupting the optional cached medium file must not hide full-model findings.
    sha = library.sha_of(library_db, 1)
    Path(library._level_path(sha, "medium")).write_bytes(b"corrupt")
    monkeypatch.setattr(
        library.health,
        "check",
        lambda data, **kw: [library.health.Finding(check="inside out", severity="fail", message="flipped")],
    )
    corrupt_info = library.detail(library_db, 1)
    assert any(f.check == "inside out" and f.severity == "fail" for f in corrupt_info.health)

    # Scale warnings and cached semantic findings also surface on model detail.
    monkeypatch.setattr(
        library.health,
        "check_scale",
        lambda *a, **kw: [library.health.Finding(check="unexpected size", severity="warn", message="too big")],
    )
    monkeypatch.setattr(
        library.health,
        "cached_semantic",
        lambda *a, **kw: [library.health.Finding(check="wrong object", severity="fail", message="not a carrot")],
    )
    extra_info = library.detail(library_db, 1)
    assert any(f.check == "unexpected size" for f in extra_info.health)
    assert any(f.check == "wrong object" for f in extra_info.health)


def test_glb_path_and_ensure_all_levels_share_one_lock(library_db: Session) -> None:
    sha = library.sha_of(library_db, 1)
    expected_lock = library._levels_lock_path(sha)
    assert expected_lock.endswith(".all.lock")
    paths = library._ensure_all_levels(sha)
    assert os.path.isfile(paths["medium"])
    assert os.path.isfile(expected_lock)

    # Remove cached level files and lock, then verify glb_path(..., "medium") recreates via the shared lock.
    for p in paths.values():
        os.remove(p)
    os.remove(expected_lock)
    med = library.glb_path(sha, "medium")
    assert med == paths["medium"]
    assert os.path.isfile(med)
    assert os.path.isfile(expected_lock)
