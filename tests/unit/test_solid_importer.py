import hashlib
import os
from typing import Any

import pytest
from shapes import ENTRIES, a_pack, box, pack_files, reader
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.model3d import gltf

from etch import settings
from etch.models import Model
from etch.solid import importer, library, real
from etch.solid.product import Product


def test_the_packs_in_the_repository_are_whole():
    packs = importer.packs()
    assert set(packs) == {
        "amazon-berkeley",
        "animals",
        "buildings",
        "freight",
        "hedge",
        "holders",
        "kaykit-city",
        "kaykit-furniture",
        "kaykit-restaurant",
        "low-poly",
        "made",
        "movers",
        "streetscape",
        "theatre",
        "treats",
        "usdcraft",
    }
    meant: dict[str, str] = {}
    for m in packs.values():
        assert m.licence in importer.LICENCES
        assert len({e.file for e in m.models}) == len(m.models)
        for e in m.models:
            for text in e.aliases:  # one text never means two things, across every pack
                assert meant.setdefault(text, e.name) == e.name
    names = {e.name for m in packs.values() for e in m.models}
    assert not names & set(meant)
    # Each name has a plain model, so asking for it without a variant is never answered with a slice of it.
    variants = {(e.name, e.variant) for m in packs.values() for e in m.models}
    assert {n for n in names if (n, "") not in variants} == set()
    # Every declared part list must be structurally valid before import time.
    from strata_python import colours

    for m in packs.values():
        for e in m.models:
            if e.parts:
                parts = [colours.Part.model_validate(part) for part in e.parts]
                colours.check_parts(parts)


def test_a_pack_goes_in_with_what_was_measured(db_session: Session):
    r = importer.load(db_session, "shapes", a_pack(), reader())
    assert (r.added, r.replaced, r.already_there, r.skipped) == (4, 0, 0, [])
    m = library.find(db_session, "car")
    assert (m.id, m.author, m.source, m.licence, m.pack_title) == (
        3,
        "Ada",
        "https://example.org/car",
        "CC0-1.0",
        "Shapes",
    )
    assert (m.width, m.height, m.depth, m.triangles, m.real_size) == (3, 1, 1, 12, False)
    assert os.path.getsize(library.glb_path(m.sha256)) == m.size_bytes
    carrot = library.find(db_session, "carrot")
    assert carrot.source == f"https://github.com/example/shapes/blob/{'a' * 40}/models/carrot.gltf"
    assert carrot.author == "Grace"


def test_run_again_it_changes_nothing_and_new_bytes_supersede_the_old(library_db: Session):
    again = importer.load(library_db, "shapes", a_pack(), reader())
    assert (again.added, again.replaced, again.already_there) == (0, 0, 4)

    files = pack_files() | box("carrot", {"scale": [1, 7, 1]})
    moved = importer.load(library_db, "shapes", a_pack(revision="b" * 40), reader(files))
    assert (moved.added, moved.replaced, moved.already_there) == (0, 1, 3)
    new = library.find(library_db, "carrot")
    assert (new.id, new.height, new.answers) == (5, 7, True)
    old = library.detail(library_db, 1)
    assert (old.status, old.answers, old.height) == ("superseded", False, 1)  # the old id still means the old bytes


def test_a_rejected_model_stays_rejected_and_its_new_version_waits_for_a_person(library_db: Session):
    library.decide(library_db, 1, "reopen")
    library.decide(library_db, 1, "reject")
    importer.load(library_db, "shapes", a_pack(), reader())
    assert library.detail(library_db, 1).status == "rejected"
    files = pack_files() | box("carrot", {"scale": [1, 7, 1]})
    importer.load(library_db, "shapes", a_pack(), reader(files))
    assert library.detail(library_db, 5).status == "candidate"


def test_files_that_cannot_be_kept_are_named_and_the_rest_go_in(db_session: Session):
    files = pack_files() | {"car.gltf": b"{}"}
    del files["wagon.gltf"]
    r = importer.load(db_session, "shapes", a_pack(), reader(files))
    assert r.added == 2
    assert r.skipped == ["car: The model has no triangles to draw.", "wagon: no file wagon.gltf"]


def test_an_alias_names_one_thing_and_a_second_pack_can_use_it(library_db: Session):
    entries = [
        ENTRIES[0].model_copy(update={"name": "motor car", "aliases": ["carrot"]}),  # a name that is already an alias
    ]
    r = importer.load(library_db, "more", a_pack(title="More", models=entries), reader())
    assert r.skipped == ["carrot: 'carrot' already means carrot."]
    assert library.detail(library_db, 5).name == "car"
    assert library.find(library_db, "car").id == 5  # of the two packs' cars, the newest


def test_only_free_licences_are_taken(db_session: Session):
    with pytest.raises(ValueError, match="is CC-BY-NC"):
        importer.load(db_session, "shapes", a_pack(licence="CC-BY-NC-4.0"), reader())
    assert db_session.scalar(select(Model)) is None


def test_files_come_from_the_pinned_commit_and_a_shared_one_is_fetched_once(http_server, db_session: Session):
    base = f"/example/shapes/{'a' * 40}/models"
    for name, data in pack_files().items():
        http_server.route("GET", f"{base}/{name}", data)
    m = a_pack()
    r = importer.load(db_session, "shapes", m, importer.from_github(m, http_server.url))
    assert (r.added, r.skipped) == (4, [])
    asked = [q.path for q in http_server.requests]
    assert asked.count(f"{base}/paint.png") == 1
    assert len(asked) == 9


def test_a_file_github_does_not_have_is_skipped(http_server, db_session: Session):
    m = a_pack(models=ENTRIES[:1])
    http_server.route("GET", f"/example/shapes/{'a' * 40}/models/carrot.gltf", "no", status=404)
    r = importer.load(db_session, "shapes", m, importer.from_github(m, http_server.url))
    assert r.added == 0
    assert "404" in r.skipped[0]


def test_a_pack_built_here_takes_etch_names_and_is_only_read_from_a_folder(db_session: Session):
    m = a_pack(models=[ENTRIES[0].model_copy(update={"name": "flag:são tomé"})], repo="", revision="", folder="")
    with pytest.raises(ValueError, match="--folder"):
        importer.from_github(m)
    r = importer.load(db_session, "made", m, reader())
    assert (r.added, r.skipped) == (1, [])


def test_a_checkout_is_read_and_never_left(tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "a.gltf").write_bytes(b"here")
    (tmp_path / "secret").write_bytes(b"no")
    read = importer.from_folder(a_pack(), str(tmp_path))
    assert read("a.gltf") == b"here"
    with pytest.raises(ValueError, match="outside"):
        read("../secret")
    assert settings.model_files().folder.endswith("models")


def test_a_sized_entry_goes_in_to_scale(db_session: Session):
    entry = ENTRIES[0].model_copy(update={"size": real.Size("h", 0.2, 0.1)})
    importer.load(db_session, "shapes", a_pack(models=[entry]), reader())
    m = library.find(db_session, "carrot")
    assert (m.height, m.real_size) == (pytest.approx(0.2), True)


def test_new_bytes_keep_the_concept_a_person_chose_and_keep_waiting(library_db: Session):
    old = library_db.get_one(Model, 1)
    car = library_db.get_one(Model, 3)
    old.concept_id, old.status, old.tags = car.concept_id, "candidate", "toy"
    library_db.commit()
    importer.load(
        library_db, "shapes", a_pack(revision="b" * 40), reader(pack_files() | box("carrot", {"scale": [1, 7, 1]}))
    )
    new = library_db.get_one(Model, 5)
    assert (new.concept_id, new.status, new.tags) == (car.concept_id, "candidate", "toy")


def test_an_entry_with_its_own_url_is_read_from_there(http_server, db_session: Session):
    files = pack_files()
    for name, data in files.items():
        http_server.route("GET", f"/other/{name}", data)
    # The pattern only lets a pinned GitHub file into a pack's TOML; `model_copy` skips it for the local server.
    entry = ENTRIES[0].model_copy(update={"url": f"{http_server.url}/other/carrot.gltf"})
    m = a_pack(models=[entry])
    read = importer.from_github(m, http_server.url)
    assert read(entry.url) == files["carrot.gltf"]
    r = importer.load(db_session, "shapes", m, read)
    assert (r.added, r.skipped) == (1, [])


@pytest.mark.parametrize("tail", ["../main/a.glb", "%2e%2e/main/a.glb", ".."])
def test_an_entry_url_cannot_climb_out_of_its_commit(tail: str):
    url = f"https://raw.githubusercontent.com/o/r/{'a' * 40}/{tail}"
    with pytest.raises(ValueError, match="url"):
        importer.Entry(name="a", file="a", category="b", url=url)


def test_an_entry_url_must_be_pinned_to_a_commit():
    with pytest.raises(ValueError, match="url"):
        importer.Entry(name="a", file="a", category="b", url="https://raw.githubusercontent.com/o/r/main/a.glb")


def test_a_pack_waiting_for_a_person_is_filed_as_candidates_and_kept_as_it_came(db_session: Session):
    r = importer.load(db_session, "shapes", a_pack(review=True, own_physics=True), reader())
    assert r.added == 4
    assert {m.status for m in db_session.scalars(select(Model))} == {"candidate"}


def test_packs_from_taxonomy_applies_overlay_and_falls_back(monkeypatch: pytest.MonkeyPatch):
    from strata_python.client import Unavailable
    from strata_python.clients.taxonomy import Concept, WorldFacts

    from etch import words

    sample_packs = importer.packs()
    target_entry = next(
        e for m in sample_packs.values() if not m.own_physics for e in m.models if e.size is not None and not e.variant
    )
    concept = Concept(
        id=1,
        name=target_entry.name,
        heading=target_entry.name,
        plural="",
        kind="illustration",
        category="",
        subject_group="",
        meaning="",
        description="",
        variants="",
        names=(),
        merged={},
        world=WorldFacts(
            measure=target_entry.size.measure,
            size_m=target_entry.size.metres + 0.25,
            mass_kg=target_entry.size.kg + 1.0,
            friction=0.88,
        ),
        world_variants={},
    )

    class OkVocab:
        def all(self) -> list[Concept]:
            return [concept]

    class DownVocab:
        def all(self) -> list[Concept]:
            raise Unavailable("offline")

    monkeypatch.setattr(words, "VOCABULARY", OkVocab())
    overlaid = importer.packs(from_taxonomy=True)
    got = next(
        e
        for m in overlaid.values()
        if not m.own_physics
        for e in m.models
        if e.name == target_entry.name and not e.variant
    )
    assert got.size == real.Size(
        target_entry.size.measure,
        target_entry.size.metres + 0.25,
        target_entry.size.kg + 1.0,
        friction=0.88,
    )

    monkeypatch.setattr(words, "VOCABULARY", DownVocab())
    fallback = importer.packs(from_taxonomy=True)
    kept = next(
        e
        for m in fallback.values()
        if not m.own_physics
        for e in m.models
        if e.name == target_entry.name and not e.variant
    )
    assert kept.size == target_entry.size


def test_reverting_to_previously_superseded_bytes_replaces_active_model(library_db: Session):
    first = library.find(library_db, "carrot")
    assert first.height == 1
    files_b = pack_files() | box("carrot", {"scale": [1, 7, 1]})
    moved = importer.load(library_db, "shapes", a_pack(revision="b" * 40), reader(files_b))
    assert (moved.added, moved.replaced, moved.already_there) == (0, 1, 3)
    b_model = library.find(library_db, "carrot")
    assert b_model.height == 7

    reverted = importer.load(library_db, "shapes", a_pack(revision="a" * 40), reader())
    assert (reverted.added, reverted.replaced, reverted.already_there) == (0, 1, 3)
    restored = library.find(library_db, "carrot")
    assert (restored.id, restored.height, restored.status) == (first.id, 1, "approved")
    assert library.detail(library_db, b_model.id).status == "superseded"


def test_reverting_to_previously_rejected_superseded_bytes_returns_candidate(library_db: Session):
    first = library.find(library_db, "carrot")
    library.decide(library_db, first.id, "reopen")
    library.decide(library_db, first.id, "reject")
    files_b = pack_files() | box("carrot", {"scale": [1, 7, 1]})
    importer.load(library_db, "shapes", a_pack(revision="b" * 40), reader(files_b))
    b_model = library.detail(library_db, 5)
    assert (b_model.height, b_model.status) == (7, "candidate")
    library.decide(library_db, b_model.id, "approve")
    assert library.detail(library_db, first.id).status == "superseded"

    reverted = importer.load(library_db, "shapes", a_pack(revision="a" * 40), reader())
    assert (reverted.added, reverted.replaced, reverted.already_there) == (0, 1, 3)
    restored = library.detail(library_db, first.id)
    assert restored.status == "candidate"
    assert library.detail(library_db, b_model.id).status == "superseded"


def test_entry_parts_are_validated_stored_and_updated_idempotently(db_session: Session):
    import json
    import struct

    from strata_python import colours
    from strata_python.model3d import gltf

    files = pack_files()
    raw = gltf.pack(files["carrot.gltf"], lambda p: files[p])
    doc, rest = colours.read_glb(raw)
    doc["materials"] = [{"name": "body", "pbrMetallicRoughness": {"baseColorFactor": [1.0, 0.5, 0.0, 1.0]}}]
    body_bytes = json.dumps(doc, separators=(",", ":")).encode()
    body_bytes += b" " * (-len(body_bytes) % 4)
    named_glb = (
        struct.pack("<4sIII4s", b"glTF", 2, 20 + len(body_bytes) + len(rest), len(body_bytes), b"JSON")
        + body_bytes
        + rest
    )
    files["carrot.glb"] = named_glb
    files["carrot_cut.glb"] = named_glb
    mat_names = ["body"]
    entry = ENTRIES[0].model_copy(
        update={
            "parts": [
                {
                    "id": "body",
                    "default": "#ffffff",
                    "main": True,
                    "any_colour": True,
                    "materials": [mat_names[0]],
                }
            ]
        }
    )
    bad = ENTRIES[1].model_copy(
        update={
            "parts": [
                {
                    "id": "body",
                    "default": "#ffffff",
                    "main": True,
                    "any_colour": True,
                    "materials": ["no_such_material"],
                }
            ]
        }
    )
    manifest = a_pack(models=[entry, bad], ext=".glb")
    r = importer.load(db_session, "shapes", manifest, lambda p: files[p])
    assert (r.added, r.replaced, r.already_there) == (1, 0, 0)
    assert len(r.skipped) == 1
    assert "no_such_material" in r.skipped[0] or "not in the file" in r.skipped[0]

    # Stored on new Model row.
    m = library.find(db_session, "carrot")
    assert m.parts
    assert m.parts[0].id == "body"
    assert m.parts[0].main is True

    # Re-importing the exact same bytes updates parts without replacing the model.
    updated_entry = ENTRIES[0].model_copy(
        update={
            "parts": [
                {
                    "id": "renamed",
                    "default": "#ffffff",
                    "main": True,
                    "any_colour": True,
                    "materials": [mat_names[0]],
                }
            ]
        }
    )
    r2 = importer.load(db_session, "shapes", a_pack(models=[updated_entry], ext=".glb"), lambda p: files[p])
    assert (r2.added, r2.replaced, r2.already_there, r2.skipped) == (0, 0, 1, [])
    m2 = library.find(db_session, "carrot")
    assert m2.id == m.id
    assert m2.parts
    assert m2.parts[0].id == "renamed"


def test_theatre_pack_defaults_match_builder_palettes():
    import ast
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "makers" / "theatre.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    palettes: dict[str, dict[str, str]] = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id.endswith("_PALETTE")
        ):
            palettes[node.targets[0].id] = ast.literal_eval(node.value)

    expected = {
        "theatre stage": {
            "curtains": f"#{palettes['STAGE_PALETTE']['curtains'].lower()}",
            "arch": f"#{palettes['STAGE_PALETTE']['arch'].lower()}",
            "wood": f"#{palettes['STAGE_PALETTE']['wood'].lower()}",
        },
        "theatre audience": {
            "silhouette": f"#{palettes['AUDIENCE_PALETTE']['silhouette'].lower()}",
            "seats": f"#{palettes['AUDIENCE_PALETTE']['seats'].lower()}",
        },
        "tomato": {
            "skin": f"#{palettes['TOMATO_PALETTE']['skin'].lower()}",
            "stem": f"#{palettes['TOMATO_PALETTE']['stem'].lower()}",
        },
        "chair": {
            "frame": f"#{palettes['CHAIR_PALETTE']['frame'].lower()}",
            "cushion": f"#{palettes['CHAIR_PALETTE']['cushion'].lower()}",
        },
    }
    theatre_pack = importer.packs()["theatre"]
    for entry in theatre_pack.models:
        actual = {p["id"]: p["default"] for p in entry.parts}
        assert actual == expected[entry.name]


def test_validate_glb_parts_returns_empty_without_parts():
    assert importer.validate_glb_parts(b"", []) == []


CHAIR = Product(id="B0", kind="CHAIR", title="A chair", width_m=1.0, weight_kg=7.5, materials=["Wood"])


def _published(http_server, sha256: str, **changes: Any) -> importer.Manifest:
    """A collection of plain files with one product in it; its address skips the pattern, for the local server."""
    entry = ENTRIES[0].model_copy(update={"sha256": sha256, "product": CHAIR} | changes)
    m = a_pack(models=[entry], repo="", revision="", folder="", real_size=True, review=True)
    return m.model_copy(update={"files": f"{http_server.url}/all"})


def test_a_real_product_keeps_its_size_and_gets_its_weight_and_its_facts(http_server, db_session: Session):
    files = pack_files()
    for name, data in files.items():
        http_server.route("GET", f"/all/{name}", data)
    m = _published(http_server, hashlib.sha256(files["carrot.gltf"]).hexdigest())
    r = importer.load(db_session, "products", m, importer.fetched(m))
    assert (r.added, r.skipped) == (1, [])
    before = gltf.Glb(gltf.pack(files["carrot.gltf"], files.__getitem__)).size
    d = library.detail(db_session, 1)
    assert (d.width, d.height, d.depth) == pytest.approx(before)
    assert (d.status, d.real_size, d.physics, d.product) == ("candidate", True, True, CHAIR)
    assert d.source == f"{http_server.url}/all/carrot.gltf"
    doc = gltf.split_glb(open(library.glb_path(d.sha256), "rb").read())[0]  # noqa: SIM115
    motions = [n["extensions"][real.PHYSICS].get("motion") for n in doc["nodes"] if "extensions" in n]
    assert {"mass": 7.5} in motions
    # What the shop says is put right without a new model.
    heavier = CHAIR.model_copy(update={"title": "A better chair"})
    m = _published(http_server, m.models[0].sha256, product=heavier)
    assert importer.load(db_session, "products", m, importer.fetched(m)).already_there == 1
    assert library.detail(db_session, 1).product == heavier


def test_a_file_that_is_not_the_one_chosen_is_not_kept(http_server, db_session: Session):
    http_server.route("GET", "/all/carrot.gltf", pack_files()["carrot.gltf"])
    m = _published(http_server, "0" * 64)
    r = importer.load(db_session, "products", m, importer.fetched(m))
    assert (r.added, r.skipped) == (0, ["carrot: the file published there is not the one that was chosen."])


def test_every_amazon_model_has_its_product_and_leaves_plain_names_alone():
    packs = importer.packs(from_taxonomy=False)
    m = packs.pop("amazon-berkeley")
    assert (m.review, m.real_size, len(m.models)) == (True, True, 104)
    assert all(e.product and e.product.weight_kg and e.sha256 and e.size is None for e in m.models)
    assert len({(e.name, e.variant) for e in m.models}) == 104
    before = {e.name for other in packs.values() for e in other.models}
    assert [e.file for e in m.models if e.name in before and not e.variant] == []


def test_a_products_sides_are_named_as_it_stands():
    known = importer.packs()["amazon-berkeley"].models
    mirror = next(e.product for e in known if e.product and e.product.id == "B0718ZKL8B")
    assert (mirror.width_m, mirror.height_m, mirror.length_m) == (0.8128, 2.032, 0.0254)  # listed as an inch high
