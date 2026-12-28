import json
from collections.abc import Iterator
from pathlib import Path

import pytest
import shapes
from fastapi.testclient import TestClient
from sample import Sample
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import cli, db
from etch.importer import import_flashtap
from etch.models import Picture
from etch.solid import importer

# The sample's pictures are one red circle each.
PARTS = [{"id": "body", "default": "#cc0000", "main": True, "any_colour": True}]


@pytest.fixture
def library(client: TestClient, sample: Sample) -> Iterator[Session]:
    """The sample imported into the database the server reads."""
    with db.session() as s:
        import_flashtap(s, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
        yield s


def _meta(client: TestClient, source: str = "noto:cat") -> dict[str, object]:
    return client.get(f"/api/v1/sources/{source}/meta").json()


def _declare(client: TestClient, source: str = "noto:cat", parts: list[dict[str, object]] = PARTS) -> dict[str, object]:
    meta = _meta(client, source)
    r = client.put(f"/api/pictures/{meta['picture_id']}/parts", json=parts)
    assert r.status_code == 200, r.text
    return meta


def test_a_picture_is_repainted_when_asked_and_kept_as_drawn_otherwise(library: Session, client: TestClient) -> None:
    meta = _declare(client)
    url = f"/api/v1/instances/{meta['picture_id']}/picture"
    assert "#cc0000" in client.get(url).text
    blue = client.get(url, params={"colour": "blue"})
    assert "#1565c0" in blue.text
    assert blue.headers["x-etch-colours"] == "body=#1565c0"
    assert "immutable" not in blue.headers["cache-control"]
    assert "#00ff00" in client.get(url, params={"colour.body": "#0f0"}).text
    png = client.get(url, params={"colour": "blue", "format": "png", "size": 32})
    assert png.headers["content-type"] == "image/png"
    assert _meta(client)["parts"] == [
        {
            **PARTS[0],
            "colours": [],
            "ranges": [],
            "shades": [],
            "shapes": [],
            "materials": [],
            "swatches": [],
            "shaded": False,
        }
    ]
    assert "#1565c0" in client.get(f"/api/v1/concepts/{meta['concept_id']}/picture", params={"colour": "blue"}).text
    named = client.get("/api/v1/pictures/cat", params={"colour": "blue"})
    assert "#1565c0" in named.text
    assert named.headers["etag"] != client.get("/api/v1/pictures/cat").headers["etag"]
    assert "#1565c0" in client.get("/api/v1/picture", params={"name": "cat", "colour": "blue"}).text


def test_a_colour_that_cannot_be_given_says_what_can(library: Session, client: TestClient) -> None:
    meta = _declare(
        client,
        parts=[{"id": "body", "default": "#cc0000", "main": True, "colours": [{"name": "gold", "value": "#f2bc1a"}]}],
    )
    url = f"/api/v1/instances/{meta['picture_id']}/picture"
    r = client.get(url, params={"colour": "blue"})
    assert r.status_code == 400
    assert r.json()["detail"] == "body cannot be blue; it takes gold (#f2bc1a)."
    assert client.get(url, params={"colour.lid": "gold"}).status_code == 400


def test_parts_that_do_not_fit_the_drawing_are_refused(library: Session, client: TestClient) -> None:
    meta = _meta(client)
    r = client.put(
        f"/api/pictures/{meta['picture_id']}/parts", json=[{"id": "body", "default": "#123456", "shades": ["#654321"]}]
    )
    assert r.status_code == 400
    assert client.put("/api/pictures/999999/parts", json=[]).status_code == 404


def test_red_things_are_those_drawn_red_and_those_that_could_be(library: Session, client: TestClient) -> None:
    cat = _declare(client)
    dog = _declare(client, "noto:dog", [{"id": "body", "default": "#cc0000", "main": True}])
    apple = _meta(client, "noto:apple")
    library.get_one(Picture, apple["picture_id"]).shows = {"colour": "red"}
    library.commit()

    def found(**params: object) -> dict[object, bool]:
        r = client.get("/api/v1/colours", params=params)
        assert r.status_code == 200, r.text
        return {c["concept_id"]: c["as_drawn"] for c in r.json()}

    assert found(colour="red") == {cat["concept_id"]: True, dog["concept_id"]: True, apple["concept_id"]: True}
    assert found(colour="blue") == {cat["concept_id"]: False}
    assert found(colour="#00f") == {cat["concept_id"]: False}
    assert found(colour="red", concept=[dog["concept_id"]]) == {dog["concept_id"]: True}
    assert found(colour="red", part="lid") == {}
    assert client.get("/api/v1/colours", params={"colour": "mauve"}).status_code == 400


def test_a_concept_answers_with_a_picture_that_can_be_the_colour(library: Session, client: TestClient) -> None:
    meta = _declare(client)
    old = library.get_one(Picture, meta["picture_id"])
    newer = Picture(
        concept_id=old.concept_id, look_id=old.look_id, svg=old.svg, sha256=old.sha256, origin="drawn",
        status="approved", source_ref="drawn:cat", tags="",
    )  # fmt: skip
    library.add(newer)
    library.commit()
    url = f"/api/v1/concepts/{meta['concept_id']}/picture"
    assert "#1565c0" in client.get(url, params={"colour": "blue"}).text


def test_the_command_shows_and_sets_parts(library: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cat = library.scalars(select(Picture).where(Picture.source_ref == "noto:cat")).one()
    file = tmp_path / "parts.json"
    file.write_text(json.dumps(PARTS), encoding="utf-8")
    assert cli.main(["parts", str(cat.id), str(file)]) == 0
    assert cli.main(["parts", str(cat.id)]) == 0
    assert '"any_colour": true' in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["parts", "999999"])


# A box painted one flat colour (#cc0000 in linear light), which can be repainted; the shared boxes are textured.
FLAT = {"name": "paint", "pbrMetallicRoughness": {"baseColorFactor": [0.603827, 0.0, 0.0, 1.0]}}
BODY = [{"id": "body", "default": "#cc0000", "main": True, "materials": ["paint"], "any_colour": True}]


def _flat_cars(client: TestClient) -> None:
    files = shapes.pack_files()
    for name in ("car", "wagon"):
        doc = json.loads(files[f"{name}.gltf"])
        doc["materials"] = [FLAT]
        del doc["textures"], doc["images"]
        files[f"{name}.gltf"] = json.dumps(doc).encode()
    with db.session() as s:
        assert importer.load(s, "shapes", shapes.a_pack(), shapes.reader(files)).skipped == []


def test_a_model_is_recoloured_on_request_and_found_by_colour(client: TestClient) -> None:
    _flat_cars(client)
    assert client.put("/api/models/3/parts", json=BODY).status_code == 200
    meta = client.get("/api/models/3").json()
    assert [p["id"] for p in meta["parts"]] == ["body"]
    plain = client.get("/api/models/3/model.glb")
    for url in (
        "/api/models/3/model.glb",
        "/api/v1/models/car/model.glb",
        f"/api/v1/concepts/{meta['concept_id']}/model.glb",
        "/api/v1/instances/3/model.glb",
    ):
        blue = client.get(url, params={"colour": "blue"})
        assert blue.status_code == 200, blue.text
        assert blue.headers["x-etch-colours"] == "body=#1565c0"
        assert "immutable" not in blue.headers["cache-control"]
        assert blue.content != plain.content
    found = client.get("/api/v1/colours", params={"colour": "blue", "kind": "model"}).json()
    assert [(c["asset_id"], c["as_drawn"]) for c in found] == [(3, False)]
    assert client.get("/api/v1/colours", params={"colour": "blue"}).json() == []


def test_a_models_parts_must_fit_and_each_kind_answers_for_its_own(client: TestClient) -> None:
    _flat_cars(client)
    # The carrot is painted from a texture, which cannot be repainted yet.
    textured = client.put("/api/models/1/parts", json=[{**BODY[0], "materials": ["paint"]}])
    assert textured.status_code == 400
    assert client.put("/api/models/99/parts", json=BODY).status_code == 404
    assert client.put("/api/pictures/3/parts", json=BODY).status_code == 404
    refused = client.get("/api/models/3/model.glb", params={"colour": "blue"})
    assert refused.status_code == 400
