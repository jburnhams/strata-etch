"""The merged strata-python client against the real Etch HTTP service, not an equivalent local client."""

import hashlib
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sample import Sample
from sqlalchemy import select
from strata_python.clients.etch import EtchClient

from etch import db, specs
from etch.models import Concept, ConceptAlias
from etch.server.app import create_app


@pytest.fixture
def server(live_app) -> Iterator[str]:
    with live_app(create_app()) as base:
        yield base


@pytest.fixture
def shared_client(server: str, imported: Sample) -> EtchClient:
    return EtchClient(base_url=server)


def test_merged_client_answers_metadata_bytes_manifest_and_requests(
    client: TestClient, shared_client: EtchClient
) -> None:
    http = client
    client = shared_client
    assert client.available()

    with db.session() as s:
        specs.save_spec(s, "map:uk-countries", specs.PictureSpec(kind="map", alt="Countries of the UK"))
        specs.put_picture(
            s,
            "map:uk-countries",
            "noto",
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="M0 0h100v100H0z"/></svg>',
            status="approved",
            origin="imported",  # the noto look takes nothing else
            spec_version=1,
            regions=[specs.PictureRegion(id="wales", label="Wales", shape="rect", x0=0.1, y0=0.2, x1=0.4, y1=0.7)],
        )

    meta = client.meta("MAP:UK-COUNTRIES", look="noto")
    assert (meta.name, meta.kind, meta.look, meta.alt, meta.spec_version) == (
        "map:uk-countries",
        "map",
        "noto",
        "Countries of the UK",
        1,
    )
    assert meta.regions is not None
    assert [region.id for region in meta.regions] == ["wales"]
    svg = client.svg(meta.name, look="noto")
    assert svg.startswith(b"<svg")
    assert hashlib.sha256(svg).hexdigest() == meta.svg_sha256
    png = client.png(meta.name, look="noto", size=48)
    assert png[:4] == b"\x89PNG"
    png_raw = http.get("/api/v1/pictures/map:uk-countries", params={"format": "png", "size": 48, "look": "noto"})
    assert (png_raw.status_code, png_raw.headers["content-type"]) == (200, "image/png")
    assert png_raw.headers["x-etch-sha256"] == meta.svg_sha256
    assert png_raw.content == png

    first = client.manifest(look="noto")
    assert any(item.name == "map:uk-countries" for item in first.items)
    again = client.manifest(look="noto")
    assert first.manifest_hash == again.manifest_hash
    assert again.raw == first.raw
    request = client.request(
        "diagram:plant-parts",
        audience="noto",
        note="Needs a leaf and stem.",
        spec={"kind": "diagram", "labels": ["leaf", "stem"], "alt": "The visible plant parts"},
    )
    assert (request.name, request.state, request.audience) == ("diagram:plant-parts", "open", "noto")
    assert request.raw["spec"] == {
        "kind": "diagram",
        "elements": [],
        "relations": [],
        "labels": ["leaf", "stem"],
        "forbidden": [],
        "canvas": {},
        "alt": "The visible plant parts",
    }
    # Unknown names are recorded as work, not silently substituted by a close match.
    assert request.picture_id is None


def test_merged_client_resolves_encoded_descriptive_names(client: TestClient, shared_client: EtchClient) -> None:
    with db.session() as s:
        cat = s.scalar(select(Concept).where(Concept.name == "cat"))
        assert cat is not None
        s.add(ConceptAlias(concept_id=cat.id, text="farm cat/male", source="taxonomy"))
        s.add(ConceptAlias(concept_id=cat.id, text="cow/calf", source="taxonomy"))
        s.add(ConceptAlias(concept_id=cat.id, text="cat & kitten (100% feline)", source="taxonomy"))
        s.add(ConceptAlias(concept_id=cat.id, text="cow/meta", source="taxonomy"))
        s.commit()

    for alias in ("farm cat/male", "CAT & KITTEN (100% FELINE)", "cow/calf", "cow/meta"):
        meta = shared_client.meta(alias, look="noto")
        assert meta.name == "cat"
        svg = shared_client.svg(alias)
        assert svg.startswith(b"<svg")
        assert svg == shared_client.svg(meta.name)
        direct = client.get(
            "/api/v1/picture" if alias == "cow/meta" else "/api/v1/pictures/" + alias,
            params={"name": alias, "look": "noto"} if alias == "cow/meta" else {"look": "noto"},
        )
        assert direct.status_code == 200
        assert direct.headers["x-etch-sha256"] == meta.svg_sha256
