"""The real server: the app under uvicorn on a loopback port (the plugin's `live_app`), answering real HTTP requests,
over the settings file and the SQLite fallback database in the test's home folder, which the CLI shares."""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from typing import Any

import pytest
from fastapi import FastAPI
from sample import Sample
from strata_python.testing import CliResult

Cli = Callable[..., CliResult]  # the `cli` fixture (tests/integration/conftest.py)


@pytest.fixture
def server(live_app: Callable[[FastAPI], AbstractContextManager[str]]) -> Iterator[str]:
    from etch.server.app import create_app

    with live_app(create_app()) as base:
        yield base


def call(base: str, method: str, path: str, body: object = None) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})  # noqa: S310 - loopback
    try:
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - loopback
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def fetch(base: str, path: str) -> tuple[str, bytes]:
    with urllib.request.urlopen(base + path, timeout=10) as r:  # noqa: S310 - loopback
        return r.headers["Content-Type"], r.read()


def test_the_cli_import_is_served_searched_approved_and_rendered_over_http(server: str, imported: Sample, cli: Cli):
    status, health = call(server, "GET", "/api/health")
    assert (status, health["ok"], health["version"]) == (200, True, "0.1.0")
    _, page = call(server, "GET", "/api/pictures?q=pet")
    assert [p["name"] for p in page["items"]] == ["cat", "dog"]
    assert call(server, "POST", "/api/pictures/2/unapprove")[1]["status"] == "candidate"
    assert [p["name"] for p in json.loads(cli("search", "--status", "candidate", "--json").stdout)["items"]] == ["dog"]
    kind, svg = fetch(server, "/api/pictures/1/svg")
    assert (kind, svg.startswith(b"<svg")) == ("image/svg+xml", True)
    kind, png = fetch(server, "/api/pictures/1/png?size=64")
    assert (kind, png[:4]) == ("image/png", b"\x89PNG")


def test_a_request_made_over_http_is_listed_and_answered_by_the_library(server: str, imported: Sample, cli: Cli):
    assert call(server, "POST", "/api/requests", {"name": "unicorn"})[1]["state"] == "open"
    assert call(server, "POST", "/api/requests", {"name": "cat", "note": "farm"})[1]["state"] == "answered"
    assert "unicorn" in cli("requests").stdout
    assert call(server, "GET", "/api/system")[1]["requests"] == 2


def test_errors_answer_with_the_sentence(server: str):
    status, body = call(server, "POST", "/api/requests", {"name": "x" * 121})
    assert (status, body["detail"]) == (400, "Use at most 120 characters for the name; this is 121.")
    assert call(server, "GET", "/api/pictures/99")[0] == 404
    assert call(server, "PUT", "/api/settings", {"default_look": " "})[0] == 400


def test_a_reload_on_any_screen_gets_the_app(server: str):
    with urllib.request.urlopen(server + "/requests?tab=open", timeout=10) as r:  # noqa: S310 - loopback
        assert r.status == 200
        assert '<base href="./">' in r.read().decode()


def test_a_picture_is_rigged_and_animated_over_http(server: str, imported: Sample):
    """With the built baker under node, as a server runs it."""
    rig = {"x": 64, "y": 64, "radius": 60}
    assert call(server, "PUT", "/api/pictures/1/rig", rig)[0] == 200
    assert call(server, "PUT", "/api/assets/1/physics", {"radius": 0.15, "mass": 0.15})[0] == 200
    status, made = call(server, "POST", "/api/animations", {"picture_id": 1, "name": "bounce"})
    assert (status, made["status"]) == (200, "candidate")
    kind, svg = fetch(server, f"/api/animations/{made['id']}/svg")
    assert (kind.split(";")[0], b"@keyframes" in svg) == ("image/svg+xml", True)
