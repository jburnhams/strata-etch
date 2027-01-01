"""Maps and drawn objects asked for by name, with nothing stored."""

import pytest
from fastapi.testclient import TestClient

from etch import named


def test_a_map_is_served_by_name_with_its_size_and_tap_regions(client: TestClient):
    name = "map:uk tap_seas=irish sea,north sea"
    meta = client.get(f"/api/v1/pictures/{name}/meta").json()
    assert (meta["picture_id"], meta["kind"], meta["look"]) == (0, "map", "educational")
    assert sorted(r["label"] for r in meta["regions"]) == ["Irish Sea", "North Sea"]
    assert meta["width"] > 0
    assert meta["height"] > 0
    picture = client.get(f"/api/v1/pictures/{name}")
    assert picture.status_code == 200
    assert picture.headers["X-Etch-Sha256"] == meta["svg_sha256"]
    assert "<svg" in picture.text
    png = client.get("/api/v1/picture", params={"name": "map:france", "format": "png", "size": 64})
    assert png.content[:4] == b"\x89PNG"


def test_a_names_words_say_what_to_draw():
    asked = named.map_request("world by=continents view=globe capitals=true", "educational")
    assert (asked.area, asked.by, asked.view, asked.capitals) == ("world", "continents", "globe", True)
    with pytest.raises(ValueError, match="cannot say"):
        named.map_request("uk colour=red", "educational")
    with pytest.raises(ValueError, match="no sea called"):
        named.draw("map:uk tap_seas=sea of nowhere")
    with pytest.raises(ValueError, match="draws no"):
        named.draw("diagram:unicorn")


def test_a_drawn_object_is_served_by_name(client: TestClient):
    name = "diagram:clock hours=3 minutes=15"
    meta = client.get(f"/api/v1/pictures/{name}/meta").json()
    assert (meta["kind"], meta["regions"]) == ("diagram", None)
    assert meta["alt"]
    assert "<svg" in client.get(f"/api/v1/pictures/{name}").text


def test_an_unknown_ordinary_name_is_still_not_found(client: TestClient):
    assert client.get("/api/v1/pictures/no such thing/meta").status_code == 404


def test_a_name_says_which_way_a_globe_looks_and_asks_for_a_dot():
    asked = named.map_request("world by=continents view=globe centre=-25,134 dot=true", "educational")
    assert (asked.centre, asked.dot) == ((-25.0, 134.0), True)
