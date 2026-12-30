"""Unit tests for `POST /api/v1/bundle`, DB-session release before disk/CPU work, and `plan_paint`."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from shapes import a_wav
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.bundle import BUNDLE_MEDIA_TYPE, unpack_bundle
from strata_python.colours import ColourRequest

from etch import db, materials, sounds
from etch.models import Look, Model, Picture
from etch.solid import library as solid_library
from etch.words import VOCABULARY
from tests.unit.test_colours import BODY, _flat_cars


def _add_picture_and_sound(taxonomy: Any) -> tuple[int, int]:
    """Seed an approved picture (`cow`) and approved sound (`car`/`idle`), returning `(concept_id, sound_id)`."""
    with db.session() as s:
        tax = taxonomy.ensure_concept("cow", category="animal").concept
        VOCABULARY.use(taxonomy)
        concept = sounds.SOUNDS.held(s, tax)
        look = s.scalar(select(Look).where(Look.name == "child-vivid"))
        if look is None:
            look = Look(name="child-vivid", title="Child vivid")
            s.add(look)
            s.flush()
        pic = Picture(
            concept_id=concept.id,
            look_id=look.id,
            svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="#fff"/><circle cx="32" cy="32" r="20" fill="#222"/></svg>',
            sha256="b" * 64,
            origin="seeded",
            status="approved",
            source_ref="test:cow-bundle",
        )
        s.add(pic)
        row = sounds.add_by_name(
            s,
            "car",
            "idle",
            a_wav(),
            "test",
            "CC0-1.0",
            status="approved",
        )
        s.commit()
        return tax.id, row.id


def test_bundle_packs_mixed_assets_dedupes_and_handles_per_item_errors(stocked: TestClient, taxonomy: Any) -> None:
    _cow_concept_id, sound_id = _add_picture_and_sound(taxonomy)
    car_concept = stocked.get("/api/models/3").json()["concept_id"]

    paths = [
        "/api/v1/models/estate%20car/model.glb",
        "/api/v1/models/estate%20car/model.glb",  # duplicate: deduped preserving order
        "/api/v1/instances/3/model.glb",
        f"/api/v1/concepts/{car_concept}/model.glb",
        "/api/v1/models/car/still.png?size=64",
        "/api/v1/instances/3/still.png?size=64",
        f"/api/v1/concepts/{car_concept}/still.png?size=64",
        f"/api/v1/sounds/{sound_id}.wav",
        "/api/v1/sounds/best.wav?name=car&action=idle",
        "/api/v1/pictures/cow?format=svg&background=transparent",
        "/api/v1/picture?name=cow&format=png&size=32&background=transparent",
        "/api/v1/models/no-such-thing/model.glb",
        "/api/v1/models/car/still.png?size=99999",
        "/api/v1/sounds/best.wav",  # missing name -> 400
    ]
    resp = stocked.post("/api/v1/bundle", json={"paths": paths})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == BUNDLE_MEDIA_TYPE
    assert resp.headers["cache-control"] == "private, no-store"

    entries = unpack_bundle(resp.content)
    assert [e.path for e in entries] == list(dict.fromkeys(paths))
    by_path = {e.path: e for e in entries}

    assert by_path["/api/v1/models/estate%20car/model.glb"].status == 200
    assert by_path["/api/v1/models/estate%20car/model.glb"].content_type == "model/gltf-binary"
    assert by_path["/api/v1/models/estate%20car/model.glb"].body[:4] == b"glTF"

    assert by_path["/api/v1/instances/3/model.glb"].status == 200
    assert "immutable" in by_path["/api/v1/instances/3/model.glb"].headers["Cache-Control"]
    assert by_path[f"/api/v1/concepts/{car_concept}/model.glb"].status == 200

    for key in (
        "/api/v1/models/car/still.png?size=64",
        "/api/v1/instances/3/still.png?size=64",
        f"/api/v1/concepts/{car_concept}/still.png?size=64",
    ):
        assert by_path[key].status == 200
        assert by_path[key].content_type == "image/png"
        assert by_path[key].body[:4] == b"\x89PNG"

    assert by_path[f"/api/v1/sounds/{sound_id}.wav"].status == 200
    assert by_path[f"/api/v1/sounds/{sound_id}.wav"].content_type == "audio/wav"
    assert by_path[f"/api/v1/sounds/{sound_id}.wav"].body == a_wav()
    assert by_path["/api/v1/sounds/best.wav?name=car&action=idle"].status == 200
    assert by_path["/api/v1/sounds/best.wav?name=car&action=idle"].headers["X-Etch-Sound-Id"] == str(sound_id)

    svg_entry = by_path["/api/v1/pictures/cow?format=svg&background=transparent"]
    assert svg_entry.status == 200
    assert svg_entry.content_type == "image/svg+xml"
    assert "<rect" not in svg_entry.body.decode("utf-8")

    png_entry = by_path["/api/v1/picture?name=cow&format=png&size=32&background=transparent"]
    assert png_entry.status == 200
    assert png_entry.content_type == "image/png"
    assert png_entry.body[:4] == b"\x89PNG"

    missing = by_path["/api/v1/models/no-such-thing/model.glb"]
    assert missing.status == 404
    assert "no model" in json.loads(missing.body)["detail"].lower()

    bad_size = by_path["/api/v1/models/car/still.png?size=99999"]
    assert bad_size.status == 400

    missing_name = by_path["/api/v1/sounds/best.wav"]
    assert missing_name.status == 400


def test_bundle_rejects_disallowed_and_invalid_paths(stocked: TestClient) -> None:
    for bad in (
        "/api/models/3/model.glb",
        "/api/v1/pictures/cow/meta",
        "/api/v1/models/../secrets/model.glb",
        "/api/v1/models/car/meta",
        "/api/v1/sounds/not-an-id.wav",
    ):
        resp = stocked.post("/api/v1/bundle", json={"paths": [bad]})
        assert resp.status_code == 400, f"expected 400 for {bad!r}, got {resp.status_code}"

    assert stocked.post("/api/v1/bundle", json={"paths": []}).status_code == 422
    assert stocked.post("/api/v1/bundle", json={"paths": ["/api/v1/models/car/model.glb"] * 257}).status_code == 422


def test_bundle_rolls_back_db_session_before_disk_materialization(
    stocked: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    order: list[str] = []
    real_rollback = Session.rollback
    real_web_glb_path = solid_library.web_glb_path

    def spy_rollback(self: Session) -> None:
        order.append("rollback")
        real_rollback(self)

    def spy_web_glb_path(sha256: str, level: Any) -> str:
        order.append("web_glb_path")
        return real_web_glb_path(sha256, level)

    monkeypatch.setattr(Session, "rollback", spy_rollback)
    monkeypatch.setattr(solid_library, "web_glb_path", spy_web_glb_path)

    resp = stocked.post("/api/v1/bundle", json={"paths": ["/api/v1/models/car/model.glb"]})
    assert resp.status_code == 200
    assert "rollback" in order
    assert "web_glb_path" in order
    assert order.index("rollback") < order.index("web_glb_path")


def test_plan_paint_skips_listed_when_no_material_requested(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _flat_cars(client)
    assert client.put("/api/models/3/parts", json=BODY).status_code == 200

    def fail_listed(*_args: Any, **_kwargs: Any) -> list[Any]:
        raise AssertionError("materials.listed should not be called for colour-only requests")

    monkeypatch.setattr(materials, "listed", fail_listed)
    with db.session() as s:
        m = s.get_one(Model, 3)
        plan = materials.plan_paint(s, m, ColourRequest(main="red"), {})
        assert plan.key == "body=#d32f2f"
        assert plan.looks == {}
        assert plan.whole is None


def test_bundle_query_validation_and_drawn_picture_and_locks(stocked: TestClient) -> None:
    resp = stocked.post(
        "/api/v1/bundle",
        json={
            "paths": [
                "/api/v1/models/car/model.glb?detail=invalid",
                "/api/v1/models/car/model.glb?max_texture=16",
                "/api/v1/models/car/model.glb?max_texture=9999",
                "/api/v1/models/car/model.glb?max_texture=abc",
                "/api/v1/models/car/model.glb?normalize=maybe",
                "/api/v1/models/car/model.glb?textures=bmp",
                "/api/v1/models/car/still.png?yaw=1.0",
                "/api/v1/models/car/still.png?yaw=abc",
                "/api/v1/instances/3/still.png?look=lamplit",
                "/api/v1/picture",
                "/api/v1/pictures/cow?format=bmp",
                "/api/v1/pictures/cow?background=neon",
                "/api/v1/canopy.png",
                "/api/v1/models/car/model.glb?detail=medium&normalize=true&max_texture=128&textures=webp",
                "/api/v1/pictures/diagram:clock%20hours=3%20minutes=15?format=svg",
            ]
        },
    )
    assert resp.status_code == 200
    by_path = {e.path: e for e in unpack_bundle(resp.content)}
    for bad in (
        "/api/v1/models/car/model.glb?detail=invalid",
        "/api/v1/models/car/model.glb?max_texture=16",
        "/api/v1/models/car/model.glb?max_texture=9999",
        "/api/v1/models/car/model.glb?max_texture=abc",
        "/api/v1/models/car/model.glb?normalize=maybe",
        "/api/v1/models/car/model.glb?textures=bmp",
        "/api/v1/models/car/still.png?yaw=1.0",
        "/api/v1/models/car/still.png?yaw=abc",
        "/api/v1/instances/3/still.png?look=lamplit",
        "/api/v1/picture",
        "/api/v1/pictures/cow?format=bmp",
        "/api/v1/pictures/cow?background=neon",
        "/api/v1/canopy.png",
    ):
        assert by_path[bad].status == 400, f"expected 400 for {bad!r}, got {by_path[bad].status}"

    assert (
        by_path["/api/v1/models/car/model.glb?detail=medium&normalize=true&max_texture=128&textures=webp"].status == 200
    )
    clock = by_path["/api/v1/pictures/diagram:clock%20hours=3%20minutes=15?format=svg"]
    assert clock.status == 200
    assert clock.content_type == "image/svg+xml"

    # Verify per-path lock file is created for still caching (cache dir already populated by requests above).
    with db.session() as s:
        sha = solid_library.find_row(s, "car").sha256
    still_file = solid_library.still_path(sha, size=64)
    assert os.path.isfile(still_file)
    assert Path(f"{still_file}.lock").exists()


def test_bundle_allows_encoded_hex_colour_query_params(client: TestClient) -> None:
    _flat_cars(client)
    assert client.put("/api/models/3/parts", json=BODY).status_code == 200
    paths = [
        "/api/v1/models/car/model.glb?colour.body=%23d32f2f",
        "/api/v1/models/car/model.glb",
    ]
    resp = client.post("/api/v1/bundle", json={"paths": paths})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == BUNDLE_MEDIA_TYPE
    entries = unpack_bundle(resp.content)
    assert [e.path for e in entries] == paths
    coloured, plain = entries
    assert all(e.status == 200 for e in entries)
    assert all(e.content_type == "model/gltf-binary" for e in entries)
    assert all(e.body[:4] == b"glTF" for e in entries)
    assert coloured.headers["X-Etch-Colours"] == "body=#d32f2f"
    assert coloured.body != plain.body
