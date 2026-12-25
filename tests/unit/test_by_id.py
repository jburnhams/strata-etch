from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sample import Sample
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import db
from etch.importer import add_look, import_flashtap
from etch.models import Picture


def _cat(library: Session) -> Picture:
    return library.scalars(select(Picture).where(Picture.source_ref == "noto:cat")).one()


@pytest.fixture
def library(client: TestClient, sample: Sample) -> Iterator[Session]:
    """The sample imported into the database the server reads."""
    with db.session() as s:
        import_flashtap(s, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
        yield s


def test_one_picture_is_reached_by_source_concept_and_instance(library: Session, client: TestClient) -> None:
    r = client.get("/api/v1/sources/noto:cat/meta")
    assert r.status_code == 200, r.text
    meta = r.json()
    assert (meta["picture_id"], meta["source_ref"], meta["status"]) == (_cat(library).id, "noto:cat", "approved")

    by_concept = client.get(f"/api/v1/concepts/{meta['concept_id']}/picture", params={"look": "noto"})
    by_instance = client.get(f"/api/v1/instances/{meta['picture_id']}/picture")
    assert by_concept.text == by_instance.text == _cat(library).svg
    assert "immutable" in by_instance.headers["cache-control"]
    assert "max-age=300" in by_concept.headers["cache-control"]
    assert client.get(f"/api/v1/concepts/{meta['concept_id']}/meta").json() == meta
    png = client.get(f"/api/v1/instances/{meta['picture_id']}/picture", params={"format": "png", "size": 64})
    assert png.headers["content-type"] == "image/png"


def test_what_is_not_approved_is_not_served(library: Session, client: TestClient) -> None:
    meta = client.get("/api/v1/sources/noto:cat/meta").json()
    cat = _cat(library)
    cat.status = "candidate"
    library.commit()
    for path in (
        f"/api/v1/instances/{cat.id}/picture",
        f"/api/v1/concepts/{meta['concept_id']}/picture",
        "/api/v1/sources/noto:cat/meta",
        "/api/v1/concepts/999999/picture",
        "/api/v1/instances/999999/meta",
    ):
        assert client.get(path).status_code == 404, path


def test_a_tag_nothing_has_and_a_look_nobody_made_are_refused(library: Session, client: TestClient) -> None:
    concept = client.get("/api/v1/sources/noto:cat/meta").json()["concept_id"]
    for params in ({"tag": "flying"}, {"look": "nope"}):
        assert client.get(f"/api/v1/concepts/{concept}/picture", params=params).status_code == 404


def test_status_says_which_would_be_served(library: Session, client: TestClient) -> None:
    meta = client.get("/api/v1/sources/noto:cat/meta").json()
    items = [
        {"picture_id": meta["picture_id"]},
        {"concept_id": meta["concept_id"], "look": "noto"},
        {"name": "cat"},
        {"concept_id": meta["concept_id"], "tags": ["flying"]},
        {"concept_id": 999999},
        {"picture_id": 999999},
        {"name": "no such thing"},
    ]
    r = client.post("/api/v1/status", json={"items": items})
    assert r.json() == {"available": [True, True, True, False, False, False, False]}


def test_status_wants_one_name_each_and_says_no_to_a_candidate(library: Session, client: TestClient) -> None:
    for item in ({}, {"look": "noto"}, {"name": "cat", "concept_id": 1}):
        assert client.post("/api/v1/status", json={"items": [item]}).status_code == 422, item
    cat = _cat(library)
    cat.status = "candidate"
    library.commit()
    r = client.post("/api/v1/status", json={"items": [{"picture_id": cat.id}]})
    assert r.json() == {"available": [False]}


def test_a_second_choice_of_look_is_taken_when_the_first_has_no_picture(library: Session, client: TestClient) -> None:
    add_look(library, "child-vivid", "Child vivid", licence="CC0", attribution="nobody")
    concept = client.get("/api/v1/sources/noto:cat/meta").json()["concept_id"]
    r = client.get(f"/api/v1/concepts/{concept}/meta", params={"look": "child-vivid", "fallback": "noto"})
    assert (r.status_code, r.json()["source_ref"]) == (200, "noto:cat")
    picture = client.get(f"/api/v1/concepts/{concept}/picture", params={"look": "child-vivid", "fallback": "noto"})
    assert picture.text == _cat(library).svg
