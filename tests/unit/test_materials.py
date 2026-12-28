import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Engine, select
from strata_python.clients.taxonomy import Material
from strata_python.colours import read_glb
from strata_python.materials import Look

from etch import cli, db, materials
from etch.models import MaterialLook
from etch.solid import ahead
from etch.words import VOCABULARY
from tests.conftest import TestTaxonomy
from tests.unit.test_colours import BODY, _flat_cars

OAK = Material(901, "oak", "wood")
STEEL = Material(902, "steel", "metal")


def _known(taxonomy: TestTaxonomy, tmp_path: Path) -> Path:
    taxonomy.made_of = (OAK, STEEL)
    VOCABULARY.client = taxonomy
    file = tmp_path / "looks.json"
    looks = [("oak", "#b58a55", 0, 0.6), ("steel", "#b4b8bc", 1, 0.35)]
    file.write_text(json.dumps([{"name": n, "colour": c, "metallic": m, "roughness": r} for n, c, m, r in looks]))
    return file


def test_a_look_is_offered_once_approved_and_a_model_part_drawn_in_it(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path
) -> None:
    file = _known(taxonomy, tmp_path)
    with db.session() as s:
        added = materials.load(s, file)
        assert materials.load(s, file) == []
        assert materials.listed(s) == []
        for look_id in added:
            materials.set_status(s, look_id, "approved")
        with pytest.raises(KeyError):
            materials.set_status(s, 999, "approved")
    offered = client.get("/api/v1/materials").json()
    assert [(o["name"], o["family"]) for o in offered] == [("steel", "metal"), ("oak", "wood")]

    _flat_cars(client)
    assert client.put("/api/models/3/parts", json=BODY).status_code == 200

    got = client.get("/api/models/3/model.glb?material=wood")
    assert got.headers["X-Etch-Colours"] == "material.body=oak"
    document, _ = read_glb(got.content)
    assert "oak" in [m["name"] for m in document["materials"]]

    both = client.get("/api/models/3/model.glb?material.body=steel&colour=red")
    assert both.headers["X-Etch-Colours"] == "body=#d32f2f;material.body=steel"

    for url in ("/api/v1/models/car/model.glb", "/api/v1/instances/3/model.glb"):
        assert client.get(url, params={"material": "oak"}).headers["X-Etch-Colours"] == "material.body=oak"
    concept = client.get("/api/models/3").json()["concept_id"]
    by_concept = client.get(f"/api/v1/concepts/{concept}/model.glb?material=oak")
    assert by_concept.headers["X-Etch-Colours"] == "material.body=oak"

    # What a browser draws from is prepared for the choice asked, and named by what is in the repainted file.
    plain = client.get("/api/v1/models/3/viewed").json()
    painted = client.get("/api/v1/models/3/viewed?material=oak").json()
    assert painted != plain
    assert painted["scene"].startswith("/api/v1/looks/ahead/")
    assert painted["light_scene"] != painted["scene"]
    assert all(client.get(url).status_code == 200 for url in painted.values())
    assert client.get("/api/v1/models/3/viewed?material=oak").json() == painted
    assert client.get("/api/v1/models/3/viewed?material=cheese").status_code == 400

    refused = client.get("/api/models/3/model.glb?material=cheese")
    assert refused.status_code == 400
    assert "oak, steel" in refused.json()["detail"]
    assert client.get("/api/models/3/model.glb?material.legs=oak").status_code == 400


def test_a_model_with_no_parts_takes_a_material_all_over_and_says_what_can_be_picked(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ETCH_INFINIGEN_PYTHON", raising=False)
    file = _known(taxonomy, tmp_path)
    with db.session() as s:
        for look_id in materials.load(s, file):
            materials.set_status(s, look_id, "approved")
    _flat_cars(client)

    bare = client.get("/api/models/3/choices").json()
    assert bare["parts"] == [{"id": "", "colours": []}]
    assert [m["name"] for m in bare["materials"]] == ["steel", "oak"]
    assert bare["bakes"] is False

    got = client.get("/api/models/3/model.glb?material=steel")
    assert got.headers["X-Etch-Colours"] == "material.all=steel"
    document, _ = read_glb(got.content)
    drawn = {p["material"] for mesh in document["meshes"] for p in mesh["primitives"]}
    assert [document["materials"][i]["name"] for i in drawn] == ["steel"]

    assert client.put("/api/models/3/parts", json=BODY).status_code == 200
    (part,) = client.get("/api/models/3/choices").json()["parts"]
    assert part["id"] == "body"
    assert "red" in [c["name"] for c in part["colours"]]


def test_a_look_for_no_known_material_is_refused(client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path) -> None:
    file = _known(taxonomy, tmp_path)
    taxonomy.made_of = (OAK,)
    with db.session() as s, pytest.raises(ValueError, match="steel"):
        materials.load(s, file)


def test_looks_are_loaded_listed_and_decided_from_the_command_line(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = _known(taxonomy, tmp_path)
    assert cli.main(["materials", "load", str(file)]) == 0
    assert cli.main(["materials", "approve", "all"]) == 0
    assert cli.main(["materials", "reject", "1"]) == 0
    assert cli.main(["materials", "list"]) == 0
    said = capsys.readouterr().out
    assert "2 added" in said
    assert "2 approved" in said
    assert "rejected" in said
    with pytest.raises(SystemExit):
        cli.main(["materials", "approve", "999"])


def test_a_candidate_look_waits_on_the_review_page_and_is_decided_there(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path
) -> None:
    file = _known(taxonomy, tmp_path)
    with db.session() as s:
        first, second = materials.load(s, file)
    kinds = {k["kind"]: k["waiting"] for k in client.get("/api/review").json()}
    assert kinds["materials"] == 2
    items = client.get("/api/review/materials").json()["items"]
    assert [i["title"] for i in items] == ["oak", "steel"]
    assert items[0]["preview"] == "material"
    assert items[0]["src"] == f"/api/materials/{first}/swatch.glb"
    assert items[0]["link"] == f"/materials/{first}"
    assert "swatch" in [m["name"] for m in read_glb(client.get(items[0]["src"]).content)[0]["materials"]]
    picture = client.get(f"/api/materials/{first}/swatch.png")
    assert picture.content.startswith(b"\x89PNG")
    assert [o["id"] for o in client.get("/api/materials", params={"status": "candidate"}).json()["items"]] == [
        first,
        second,
    ]
    assert client.get("/api/materials/999/swatch.glb").status_code == 404
    client.post(f"/api/review/materials/{first}", json={"action": "approve"}).raise_for_status()
    client.post(f"/api/review/materials/{second}", json={"action": "reject"}).raise_for_status()
    assert [o["name"] for o in client.get("/api/v1/materials").json()] == ["oak"]


def test_materials_library_facets_detail_decisions_and_textured_swatches(
    client: TestClient,
    taxonomy: TestTaxonomy,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("ETCH_INFINIGEN_PYTHON", raising=False)
    brick = Material(903, "brick", "stone")
    taxonomy.made_of = (OAK, STEEL, brick)
    VOCABULARY.client = taxonomy
    file = tmp_path / "looks.json"
    rows = [
        {"name": "oak", "colour": "#b58a55", "metallic": 0, "roughness": 0.6, "recipe": "procedural:wood_planks"},
        {"name": "steel", "colour": "#b4b8bc", "metallic": 1, "roughness": 0.35},
        {
            "name": "brick",
            "colour": "#a4503a",
            "metallic": 0,
            "roughness": 0.9,
            "recipe": "composites.bricks:bricks_masonry_brown_preset",
        },
    ]
    file.write_text(json.dumps(rows))
    with db.session() as s:
        oak_id, steel_id, brick_id = materials.load(s, file)

    assert client.post(f"/api/materials/{oak_id}/decision", json={"action": "approve"}).json()["status"] == "approved"
    assert client.post(f"/api/materials/{steel_id}/decision", json={"action": "approve"}).json()["status"] == "approved"

    facets = client.get("/api/materials/facets").json()
    assert facets == {
        "materials": 2,
        "textured": 1,
        "waiting": 1,
        "families": {"metal": 1, "wood": 1},
        "families_by_status": {"approved": {"metal": 1, "wood": 1}, "candidate": {"stone": 1}, "rejected": {}},
        "statuses": {"approved": 2, "candidate": 1, "rejected": 0},
    }

    p1 = client.get("/api/materials?limit=1").json()
    assert [i["name"] for i in p1["items"]] == ["oak"]
    assert p1["next"] == str(oak_id)
    p2 = client.get(f"/api/materials?limit=1&after={p1['next']}").json()
    assert [i["name"] for i in p2["items"]] == ["steel"]
    assert p2["next"] is None
    assert [i["name"] for i in client.get("/api/materials?family=wood").json()["items"]] == ["oak"]
    assert [i["name"] for i in client.get("/api/materials?q=wood_planks").json()["items"]] == ["oak"]
    assert [i["name"] for i in client.get("/api/materials?status=candidate").json()["items"]] == ["brick"]

    oak_detail = client.get(f"/api/materials/{oak_id}").json()
    assert oak_detail["backend"] == "procedural"
    assert oak_detail["textured"] is True
    assert oak_detail["created_at"].endswith(("Z", "+00:00"))
    assert client.get(f"/api/materials/{steel_id}").json()["backend"] == "plain"
    assert client.get(f"/api/materials/{brick_id}").json()["backend"] == "infinigen"
    assert client.get("/api/materials/999").status_code == 404
    assert client.post("/api/materials/999/decision", json={"action": "approve"}).status_code == 404

    assert client.post(f"/api/materials/{oak_id}/decision", json={"action": "reopen"}).json()["status"] == "candidate"
    assert client.post(f"/api/materials/{oak_id}/decision", json={"action": "reject"}).json()["status"] == "rejected"
    assert client.post(f"/api/materials/{oak_id}/decision", json={"action": "approve"}).json()["status"] == "approved"

    assert client.get(f"/api/materials/{steel_id}/swatch.glb").status_code == 200
    assert client.get(f"/api/materials/{brick_id}/swatch.glb").status_code == 200
    assert client.get("/api/materials/999/swatch.glb").status_code == 404

    png1 = client.get(f"/api/materials/{oak_id}/swatch.png?size=64")
    assert png1.status_code == 200
    assert png1.content.startswith(b"\x89PNG")
    assert client.get(f"/api/materials/{oak_id}/swatch.png?size=64").content == png1.content
    assert client.get(f"/api/materials/{oak_id}/swatch.png?size=16").status_code == 400
    assert client.get(f"/api/materials/{oak_id}/swatch.png?size=100").status_code == 400
    assert client.get("/api/materials/999/swatch.png").status_code == 404

    viewed = client.get(f"/api/v1/materials/{oak_id}/viewed").json()
    assert all(client.get(url).status_code == 200 for url in viewed.values())

    assert cli.main(["materials", "prebake"]) == 0
    assert "3 material swatches prebaked." in capsys.readouterr().out

    taxonomy.made_of = (OAK, STEEL)
    assert client.get(f"/api/materials/{brick_id}").status_code == 404
    assert client.post(f"/api/materials/{brick_id}/decision", json={"action": "approve"}).status_code == 404
    with db.session() as s:
        brick_row = s.get(MaterialLook, brick_id)
        assert brick_row is not None
        assert brick_row.status == "candidate"
    assert [i["name"] for i in client.get("/api/materials?status=candidate").json()["items"]] == []
    assert client.get("/api/materials/facets").json()["waiting"] == 0


def test_the_seed_looks_are_all_drawable() -> None:
    rows = json.loads(materials.SEED.read_text(encoding="utf-8"))
    assert len({Look.model_validate(r).name for r in rows}) == 42
    assert all(r.get("recipe") for r in rows)


def test_choices_bakes_is_true_with_approved_procedural_look_without_infinigen(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ETCH_INFINIGEN_PYTHON", raising=False)
    file = _known(taxonomy, tmp_path)
    rows = json.loads(file.read_text(encoding="utf-8"))
    rows[0]["recipe"] = "procedural:wood_planks"
    rows[1]["recipe"] = "base_materials.metal:metal_plain_preset"
    file.write_text(json.dumps(rows), encoding="utf-8")
    with db.session() as s:
        for look_id in materials.load(s, file):
            materials.set_status(s, look_id, "approved")
    _flat_cars(client)
    body = client.get("/api/models/3/choices").json()
    assert body["bakes"] is True
    by_name = {m["name"]: m["textured"] for m in body["materials"]}
    assert by_name == {"oak": True, "steel": False}


def test_a_material_taxonomy_calls_something_material_is_loaded_and_asked_for_by_its_plain_name() -> None:
    offer = materials.Offer(
        id=1,
        concept_id=901,
        name="oak material",
        variant="",
        family="wood",
        colour="#b58a55",
        metallic=0,
        roughness=0.6,
        status="approved",
        textured=False,
    )
    assert materials._named("Oak", [offer]) is offer
    assert materials._named("oak material", [offer]) is offer


def test_loading_matches_a_seed_name_to_the_taxonomy_name_ending_in_material(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path
) -> None:
    file = _known(taxonomy, tmp_path)
    taxonomy.made_of = (Material(901, "oak material", "wood"), STEEL)
    with db.session() as s:
        assert len(materials.load(s, file)) == 2
        assert [(o.concept_id, o.name) for o in materials.listed(s, "candidate")] == [
            (902, "steel"),
            (901, "oak material"),
        ]


def test_a_ball_shows_the_surface_not_just_the_colour(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ETCH_INFINIGEN_PYTHON", raising=False)
    file = _known(taxonomy, tmp_path)
    rows = json.loads(file.read_text(encoding="utf-8"))
    rows[0]["recipe"] = "procedural:wood_planks"
    file.write_text(json.dumps(rows), encoding="utf-8")
    with db.session() as s:
        first, _ = materials.load(s, file)
    block = read_glb(client.get(f"/api/materials/{first}/swatch.glb").content)[0]
    assert "baseColorTexture" in block["materials"][0]["pbrMetallicRoughness"]
    assert "normalTexture" in block["materials"][0]
    with Image.open(io.BytesIO(client.get(f"/api/materials/{first}/swatch.png").content)) as drawn:
        # A plain block under a smooth light has only a few dozen shades; baked grain has thousands.
        assert len(set(drawn.convert("RGB").get_flattened_data())) > 5000


def test_balls_are_drawn_ahead_in_the_background(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ETCH_INFINIGEN_PYTHON", raising=False)
    file = _known(taxonomy, tmp_path)
    rows = json.loads(file.read_text(encoding="utf-8"))
    rows[0]["recipe"] = "procedural:wood_planks"
    rows[1]["recipe"] = "base_materials.metal:metal_plain_preset"  # no Infinigen here, so not queued
    file.write_text(json.dumps(rows), encoding="utf-8")
    with db.session() as s:
        materials.load(s, file)
        engine = s.get_bind()
        assert isinstance(engine, Engine)
        ahead.sweep(engine)
        ahead.sweep(engine)  # asked once
        jobs = ahead.queue(engine)
        assert [t.kind for t in jobs.page(limit=50).items].count(ahead.BALL) == 1
        assert jobs.step({ahead.BALL: ahead.run_ball}) is not None
        assert jobs.step({ahead.BALL: ahead.run_ball}) is None
        first = s.scalars(select(MaterialLook).order_by(MaterialLook.id)).first()
        assert first is not None
        assert Path(materials.picture_path(materials.surfaced(first))).read_bytes().startswith(b"\x89PNG")
        ahead.sweep(engine)  # drawn, so not asked again
        assert [t.kind for t in jobs.page(limit=50).items].count(ahead.BALL) == 1


def test_parts_that_only_tint_leave_the_whole_model_to_be_drawn_in_a_material(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path
) -> None:
    file = _known(taxonomy, tmp_path)
    with db.session() as s:
        for look_id in materials.load(s, file):
            materials.set_status(s, look_id, "approved")
    _flat_cars(client)
    tint = [{**BODY[0], "main": False, "shaded": True}]
    assert client.put("/api/models/3/parts", json=tint).status_code == 200

    offered = client.get("/api/models/3/choices").json()["parts"]
    assert [p["id"] for p in offered] == ["body", ""]
    got = client.get("/api/models/3/model.glb?material=steel")
    assert got.headers["X-Etch-Colours"] == "material.all=steel"


def test_a_scanned_surface_is_a_look_of_its_own_beside_the_drawn_one(
    client: TestClient, taxonomy: TestTaxonomy, tmp_path: Path
) -> None:
    file = _known(taxonomy, tmp_path)
    rows = json.loads(file.read_text(encoding="utf-8"))
    rows[0]["recipe"] = "procedural:wood_grain"
    file.write_text(json.dumps(rows), encoding="utf-8")
    scanned = tmp_path / "scanned.json"
    scanned.write_text(json.dumps([{**rows[0], "recipe": "scanned:oak"}]), encoding="utf-8")
    with db.session() as s:
        drawn = materials.load(s, file)[0]
        materials.set_status(s, drawn, "approved")
        [added] = materials.load(s, scanned)
        assert materials.load(s, scanned) == []
        assert materials.detail(s, drawn).recipe == "procedural:wood_grain"
        assert materials.detail(s, drawn).status == "approved"
        found = materials.detail(s, added)
        assert (found.status, found.backend) == ("candidate", "scanned")
        assert found.credit == "https://polyhaven.com/a/oak_veneer_01 (CC0-1.0)"


def test_a_variant_is_asked_for_by_its_own_name_and_never_becomes_the_material(
    taxonomy: TestTaxonomy, tmp_path: Path
) -> None:
    file = _known(taxonomy, tmp_path)
    rows = json.loads(file.read_text(encoding="utf-8"))
    looks = tmp_path / "variants.json"
    looks.write_text(
        json.dumps([{**rows[0], "recipe": f"scanned:{k}"} for k in ("oak", "white-oak")]), encoding="utf-8"
    )
    with db.session() as s:
        for look in materials.load(s, looks):
            materials.set_status(s, look, "approved")
        offers = materials.listed(s)
        assert [o.variant for o in offers] == ["white oak", ""]
        assert materials._named("White Oak", offers).variant == "white oak"
        assert materials._named("oak", offers).variant == ""  # though the variant is newer
        assert materials._named("wood", offers).variant == ""
        assert [o.variant for o in materials.page(s, q="white").items] == ["white oak"]
        with pytest.raises(ValueError, match="oak, white oak"):
            materials._named("cheese", offers)


def test_a_retinted_scan_keeps_its_look_and_its_decision(taxonomy: TestTaxonomy, tmp_path: Path) -> None:
    row = {"name": "oak", "colour": "#111111", "metallic": 0, "roughness": 0.6, "recipe": "scanned:thatch"}
    file = _known(taxonomy, tmp_path)
    file.write_text(json.dumps([row]))
    with db.session() as s:
        (look_id,) = materials.load(s, file)
        materials.set_status(s, look_id, "approved")
        file.write_text(json.dumps([row | {"colour": "#b69658"}]))
        assert materials.load(s, file) == []
        look = s.get(MaterialLook, look_id)
        assert look is not None
        assert (look.colour, look.status) == ("#b69658", "approved")
