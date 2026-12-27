"""Contract tests locking `EtchClient` and Etch's canonical colour checks to OpenAPI and `strata-taxonomy`."""

from __future__ import annotations

import json
from contextlib import nullcontext

import pytest
from sqlalchemy.orm import Session
from strata_python.clients.etch import EtchClient, PictureMeta
from strata_python.testing import assert_client_covers_openapi

from etch import cli, colours
from etch.models import Picture
from etch.server.app import create_app


def test_etch_client_routes_and_picture_meta_match_openapi() -> None:
    app = create_app()
    schema = app.openapi()
    covered = {
        ("GET", "/api/v1/manifest"): "manifest",
        ("GET", "/api/v1/picture/meta"): "meta",
        ("GET", "/api/v1/sources/{source_ref}/meta"): "source_meta",
        ("POST", "/api/v1/requests"): "request",
    }
    declared = {
        (method.upper(), path)
        for path, ops in schema["paths"].items()
        if path.startswith("/api/v1/")
        for method in ops
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    }
    assert_client_covers_openapi(
        schema,
        client_routes=covered,
        model_fields={"PictureMeta": PictureMeta},
        client_cls=EtchClient,
        path_prefix="/api/v1/",
        ignore_routes=declared - set(covered),
        ignore_fields={
            "PictureMeta": {"id", "svg_url", "png_url", "attribution", "regions", "height", "parts", "status", "width"}
        },
    )


def test_colours_names_come_from_taxonomy_and_shows_check_flags_invalid_entries(library: Session, taxonomy) -> None:
    palette = colours.names()
    assert palette["grey"] == "#9e9e9e"
    assert palette["gray"] == "#9e9e9e"
    assert palette["red"] == "#d32f2f"
    assert colours.names(taxonomy) is palette

    pic = library.query(Picture).first()
    assert pic is not None
    pic.shows = {}
    library.commit()
    assert colours.check_shows(library) == []

    pic.shows = {"state": "whole"}
    library.commit()
    assert colours.check_shows(library) == []

    pic.shows = {"colour": "red", "state": "whole"}
    library.commit()
    assert colours.check_shows(library) == []

    pic.shows = {"colour": "chartreuse", "state": "exploded"}
    library.commit()
    issues = colours.check_shows(library)
    assert len(issues) == 2
    assert any("chartreuse" in str(i["issue"]) for i in issues)
    assert any("exploded" in str(i["issue"]) for i in issues)


def test_shows_check_cli(library: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cli.db, "session", lambda: nullcontext(library))
    pic = library.query(Picture).first()
    assert pic is not None
    pic.shows = {"colour": "red", "state": "whole"}
    library.commit()
    assert cli.main(["shows-check", "--strict"]) == 0
    assert "match strata-taxonomy" in capsys.readouterr().out

    pic.shows = {"colour": "chartreuse", "state": "exploded"}
    library.commit()
    assert cli.main(["shows-check"]) == 0
    assert "chartreuse" in capsys.readouterr().out
    assert cli.main(["shows-check", "--strict", "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 2
    with pytest.raises(KeyError, match="no asset"):
        colours.set_parts(library, 999999, [])
    with pytest.raises(KeyError, match="no picture"):
        colours.of_kind(library, 999999, "picture")


def test_explicit_hex_requests_skip_taxonomy_palette_lookup(
    library: Session, taxonomy, monkeypatch: pytest.MonkeyPatch
) -> None:
    from strata_python.client import Unavailable

    def down() -> tuple[()]:
        raise Unavailable("taxonomy down")

    monkeypatch.setattr(taxonomy, "colours", down)
    colours.clear_names_cache()
    assert colours.names_for(["#1565c0", " #d32f2f "]) == {}
    pic = library.query(Picture).first()
    assert pic is not None
    pic.parts = [{"id": "body", "default": "#cc0000", "main": True, "any_colour": True, "shades": ["#cc0000"]}]
    svg, key = colours.paint(pic, colours.request({"colour": "#1565c0"}))
    assert key or svg
    assert colours.can(pic, colours.request({"colour": "#1565c0"}))
