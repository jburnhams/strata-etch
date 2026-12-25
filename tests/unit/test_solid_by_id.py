import io

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from strata_python.clients.taxonomy_memory import MemoryTaxonomy

from etch import db
from etch.models import Concept, Model
from etch.words import VOCABULARY


def test_one_model_is_reached_by_concept_and_instance(stocked: TestClient) -> None:
    meta = stocked.get("/api/v1/models/car/meta").json()
    concept = stocked.get(f"/api/v1/concepts/{meta['concept_id']}/model.glb")
    instance = stocked.get(f"/api/v1/instances/{meta['id']}/model.glb")
    assert concept.content == instance.content == stocked.get(f"/api/models/{meta['id']}/model.glb").content
    assert "immutable" in instance.headers["cache-control"]
    assert "max-age=300" in concept.headers["cache-control"]
    assert stocked.get(f"/api/v1/concepts/{meta['concept_id']}/model/meta").json() == meta
    assert stocked.get(f"/api/v1/instances/{meta['id']}/model/meta").json() == meta


def test_a_still_comes_in_the_size_asked(stocked: TestClient) -> None:
    meta = stocked.get("/api/v1/models/car/meta").json()
    for path in (f"/api/v1/concepts/{meta['concept_id']}", f"/api/v1/instances/{meta['id']}", "/api/v1/models/car"):
        small = stocked.get(f"{path}/still.png", params={"size": 64})
        assert Image.open(io.BytesIO(small.content)).size == (64, 64)
        assert stocked.get(f"{path}/still.png", params={"size": 4000}).status_code == 400


def test_what_is_not_approved_or_not_there_is_not_served(stocked: TestClient) -> None:
    meta = stocked.get("/api/v1/models/car/meta").json()
    assert stocked.post(f"/api/models/{meta['id']}/decision", json={"action": "reopen"}).status_code == 200
    other = stocked.get(f"/api/v1/concepts/{meta['concept_id']}/model/meta")
    assert other.status_code == 404 or other.json()["id"] != meta["id"]
    for path in (
        f"/api/v1/instances/{meta['id']}/model.glb",
        "/api/v1/concepts/999999/model/meta",
        "/api/v1/instances/999999/still.png",
    ):
        assert stocked.get(path).status_code == 404, path


def test_a_variant_the_lower_size_bound_and_a_replaced_model(stocked: TestClient) -> None:
    chopped = stocked.get("/api/v1/models/carrot/meta", params={"variant": "chopped"}).json()
    by_concept = f"/api/v1/concepts/{chopped['concept_id']}"
    assert stocked.get(f"{by_concept}/model/meta", params={"variant": "chopped"}).json() == chopped
    assert stocked.get(f"{by_concept}/model/meta").json()["id"] != chopped["id"]
    assert stocked.get(f"{by_concept}/model/meta", params={"variant": "peeled"}).status_code == 404
    for path in (f"{by_concept}/still.png", f"/api/models/{chopped['id']}/still.png"):
        assert stocked.get(path, params={"size": 16}).status_code == 200
        assert stocked.get(path, params={"size": 15}).status_code == 400
    with db.session() as s:
        s.get_one(Model, chopped["id"]).status = "superseded"
        s.commit()
    assert stocked.get(f"/api/v1/instances/{chopped['id']}/model.glb").status_code == 200


def test_a_merged_concept_id_still_finds_the_model(stocked: TestClient, taxonomy: MemoryTaxonomy) -> None:
    car = stocked.get("/api/v1/models/car/meta").json()
    carrot = stocked.get("/api/v1/models/carrot/meta").json()
    VOCABULARY.learn(VOCABULARY.client.merge_concepts(car["concept_id"], carrot["concept_id"], []))
    old = stocked.get(f"/api/v1/concepts/{carrot['concept_id']}/model/meta")
    assert old.status_code == 200, old.text
    assert old.json()["concept_id"] == car["concept_id"]
    # Its models are still found once the row left behind has nothing approved.
    with db.session() as s:
        for model in s.scalars(select(Model).join(Concept).where(Concept.ref == car["concept_id"])):
            model.status = "rejected"
        s.commit()
    assert stocked.get(f"/api/v1/concepts/{car['concept_id']}/model/meta").status_code == 200


def test_an_id_takes_a_level_of_detail(stocked: TestClient) -> None:
    meta = stocked.get("/api/v1/models/car/meta").json()
    for path in (f"/api/v1/concepts/{meta['concept_id']}", f"/api/v1/instances/{meta['id']}"):
        for file in ("model.glb", "still.png"):
            assert stocked.get(f"{path}/{file}", params={"detail": "full"}).status_code == 200
            # The stock models are textured, so they have no lighter copy and say so.
            assert stocked.get(f"{path}/{file}", params={"detail": "low"}).status_code == 400
            assert stocked.get(f"{path}/{file}", params={"detail": "tiny"}).status_code == 422
