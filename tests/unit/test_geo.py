import json

import pytest
from fastapi.testclient import TestClient
from strata_python.svg import validate_and_measure_svg
from strata_python.svg.render import render_svg_to_png

from etch import assets, cli, db, geo, mapdraw, named


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "A map of the UK showing the countries and capital cities",
            {"area": "uk", "countries": True, "capitals": True},
        ),
        ("Map of Europe with seas labelled", {"area": "europe", "seas": True}),
        ("a globe showing the oceans", {"view": "globe", "seas": True}),
        ("map of the world highlighting Brazil and India", {"highlight": ["Brazil", "India"]}),
        ("Map of France with 5 major cities", {"area": "France", "cities": 5}),
        ("a world map with the continents labelled", {"countries": True, "by": "continents"}),
        ("a blank map of Africa with no labels", {"area": "africa"}),
        ("a map of South America", {"area": "south america"}),
        ("a map of Spain and Portugal showing Madrid", {"area": "Spain,Portugal"}),
        ("Our story needs a map showing the journey to Paris", {"names": ["Paris"]}),
    ],
)
def test_detect_reads_the_map_out_of_words(text: str, expected: dict[str, object]):
    found = geo.detect(text)
    assert found is not None
    got = found.model_dump(exclude_defaults=True)
    assert {k: got.get(k) for k in expected} == expected


@pytest.mark.parametrize("text", ["a cat reading in the bath", "a pirate's treasure map", "a mind map of plants"])
def test_detect_leaves_other_pictures_alone(text: str):
    assert geo.detect(text) is None


def test_areas_and_places():
    assert geo.area("map:uk-countries").key == "uk"
    assert geo.area("USA").title == "United States of America"
    assert geo.find("copenhagen").capital
    assert geo.search("edinb")[0].name == "Edinburgh"
    assert geo.search(" ") == []
    for bad in ("Narnia", "Paris", ","):
        with pytest.raises(ValueError, match=r"(?i)area|place|city"):
            geo.area(bad)
    with pytest.raises(KeyError):
        geo.find("Narnia")


def test_russia_and_french_guiana_sit_where_schools_put_them():
    land = geo.continent_land()
    assert max(p[0] for r in land["Europe"] for p in r) <= geo.URALS
    assert any(-55 < p[0] < -51 and 2 < p[1] < 6 for r in land["South America"] for p in r)


def test_labels_are_asked_for_and_never_overlap_or_leak():
    blank = mapdraw.draw(geo.MapRequest(area="uk"), "child-vivid")
    assert blank.labels == []
    assert "<text" not in blank.svg
    assert [r.id for r in blank.regions] == ["england", "scotland", "wales", "northern_ireland"]
    assert blank.regions[1].more  # Scotland's islands are part of the same tap area
    validate_and_measure_svg(blank.svg)

    full = mapdraw.draw(geo.MapRequest(area="uk", countries=True, seas=True, capitals=True, cities=3), "educational")
    names = {x.name for x in full.labels}
    assert {"Scotland", "England", "Wales", "London", "Cardiff", "Edinburgh", "Irish Sea"} <= names
    assert render_svg_to_png(full.svg, font_files=[str(mapdraw.FONT)]) != render_svg_to_png(full.svg)


def test_crowded_labels_go_to_the_biggest_that_fit():
    def names(**options: object) -> list[str]:
        req = geo.MapRequest.model_validate({"area": "europe", "countries": True, **options})
        return [x.name for x in mapdraw.draw(req, "educational").labels]

    default = names()
    assert {"France", "Germany", "Spain"} <= set(default)
    assert "Vatican City" not in default
    assert "Vatican City" in names(label_order="importance")
    assert len(names(label_size=28)) < len(default) < len(names(label_order="importance"))
    assert len(names(label_spacing="roomy")) <= len(default)
    assert len(names(max_labels=5)) == 5
    assert "Vatican City" in names(names=["Vatican City"])
    assert "Turkey" not in default  # not Europe's, so drawn grey and left unnamed
    europe = mapdraw.draw(geo.MapRequest(area="europe", countries=True), "educational")
    assert ">UK</text>" in europe.svg


def test_regions_can_be_clicked():
    out = mapdraw.draw(geo.MapRequest(area="africa", countries=True), "educational")
    ids = [r.id for r in out.regions]
    assert len(ids) == len(set(ids))
    assert all(f'<path id="{i}"' in out.svg for i in ids)
    assert ids.index("south_africa") < ids.index("lesotho")  # the last match is the one on top
    assert out.svg.count('<g id="label-') == out.svg.count('pointer-events="none"')


@pytest.mark.parametrize(
    "options",
    [{"area": "europe"}, {"area": "world"}, {"area": "world", "view": "globe"}, {"area": "uk"}],
)
def test_a_click_finds_the_place_it_was_drawn_at(options: dict[str, object]):
    req = geo.MapRequest.model_validate({**options, "click_capitals": True})
    drawn = mapdraw.draw(req, "educational")
    dot = next(r for r in drawn.regions if r.id == "city_london")
    assert dot.points is not None
    x = sum(p[0] for p in dot.points) / len(dot.points)
    y = sum(p[1] for p in dot.points) / len(dot.points)
    found = mapdraw.locate(req, x, y, target="London", kind="capital")
    assert found.country == "United Kingdom"
    assert found.continent == "Europe"
    assert found.target is not None
    assert found.target.distance_km < 15
    assert found.nearest[0].name == "London"


def test_seas_are_clickable_and_measured():
    req = geo.MapRequest(area="uk", click_seas=True, click_cities=3)
    drawn = mapdraw.draw(req, "child-vivid")
    ids = [r.id for r in drawn.regions]
    assert "sea_irish_sea" in ids
    assert ids.index("sea_irish_sea") < ids.index("england") < ids.index("city_london")
    assert "<text" not in drawn.svg
    assert geo.at(-4.8, 53.8)[2] == "Irish Sea"
    paris = geo.find("Paris").at
    assert 330 < geo.distance_km(geo.find("London").at, paris) < 360
    inside = mapdraw.locate(req, 0.62, 0.75, target="England")
    assert inside.target is not None
    assert inside.target.distance_km == 0
    with pytest.raises(ValueError, match="Earth"):
        mapdraw.locate(geo.MapRequest(view="globe"), 0.01, 0.01)


def test_locate_over_http(client: TestClient):
    body = {"map": {"area": "europe"}, "x": 0.5, "y": 0.5, "target": "Paris"}
    found = client.post("/api/v1/maps/locate", json=body).json()
    assert found["target"]["distance_km"] > 0
    assert len(found["nearest"]) == 3


def test_globe_highlight_names_and_markers():
    req = geo.MapRequest(
        view="globe",
        centre=(20, 0),
        highlight=["Egypt"],
        names=["Cairo"],
        markers=[geo.Marker(place="London", label="Start"), geo.Marker(lat=0, lon=180, label="behind")],
    )
    out = mapdraw.draw(req, "noto")
    assert {x.name for x in out.labels} == {"Cairo", "Start"}
    assert mapdraw.VIVID.highlight in out.svg
    with pytest.raises(ValueError, match="library"):
        mapdraw.draw(geo.MapRequest(markers=[geo.Marker(place="London", picture="cat")]), "noto")


def test_a_marker_picture_is_nested_with_its_ids_renamed():
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path id="a" d="M0 0h9v9z"/></svg>'
    req = geo.MapRequest(area="uk", markers=[geo.Marker(place="London", picture="cat")])
    out = mapdraw.draw(req, "educational", lambda name: svg)
    assert 'id="marker-0-a"' in out.svg
    validate_and_measure_svg(out.svg)


def test_maps_over_http(client: TestClient):
    made = client.post("/api/v1/maps", json={"area": "uk", "capitals": True, "save": True}).json()
    assert made["name"] == "map:uk (capitals)"
    again = client.post("/api/v1/maps", json={"area": "uk", "capitals": True, "save": True}).json()
    assert again["picture_id"] == made["picture_id"]
    assert client.post("/api/v1/maps", json={"area": "Narnia"}).status_code == 400

    # Nothing answers a labelled map until a person has approved that one, not even the blank map.
    client.post("/api/v1/maps", json={"area": "uk", "save": True})
    blank = client.get("/api/pictures", params={"q": "map:uk"}).json()["items"]
    client.post(f"/api/pictures/{next(p['id'] for p in blank if p['id'] != made['picture_id'])}/approve")
    asked = client.post("/api/v1/requests", json={"name": "a map of the UK with the capitals"}).json()
    assert (asked["name"], asked["state"]) == ("map:uk (capitals)", "unapproved")
    client.post(f"/api/pictures/{made['picture_id']}/approve")
    served = client.get("/api/v1/pictures/map:uk (capitals)")
    assert "London" in served.text
    assert "London" not in client.get("/api/v1/pictures/map:uk").text

    image = client.get("/api/v1/maps", params={"area": "europe", "countries": True, "format": "png"})
    assert image.headers["content-type"] == "image/png"
    assert client.get("/api/v1/maps").text.startswith("<svg")
    assert client.post("/api/v1/maps/detect", json={"text": "a map of Kenya"}).json()["request"]["area"] == "Kenya"
    assert client.get("/api/v1/places", params={"q": "nairo"}).json()["items"][0]["name"] == "Nairobi"


def test_a_spec_asks_for_its_map(client: TestClient):
    block = {"kind": "map", "canvas": {"geography": {"area": "africa", "countries": True}}}
    asked = client.post("/api/v1/requests", json={"name": "our safari", "spec": block}).json()
    assert asked["name"] == "map:africa (countries)"
    words = {"kind": "map", "alt": "A map of Italy"}
    assert client.post("/api/v1/requests", json={"name": "holiday", "spec": words}).json()["name"] == "map:italy"
    # A diagram that only mentions a map is still a diagram.
    other = {"kind": "diagram", "alt": "A child reading a map of Italy"}
    assert client.post("/api/v1/requests", json={"name": "reader", "spec": other}).json()["name"] == "reader"


def test_maps_over_mcp(client: TestClient):
    def call(tool: str, args: dict[str, object]) -> dict[str, object]:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}
        return client.post("/mcp", json=body).json()["result"]

    listed = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()
    assert {t["name"] for t in listed["result"]["tools"]} == {
        "find_places",
        "make_map",
        "get_flag",
        "find_picture",
        "get_picture",
        "save_variant",
    }
    made = json.loads(call("make_map", {"text": "a globe showing the oceans"})["content"][0]["text"])
    assert "Atlantic Ocean" in made["labelled"]
    assert made["svg"].startswith("<svg")
    structured = json.loads(call("make_map", {"area": "uk", "countries": True})["content"][0]["text"])
    assert next(r["label"] for r in structured["regions"]) == "England"
    assert call("make_map", {"text": "a cat"})["isError"]
    assert "Cairo" in call("find_places", {"query": "cairo"})["content"][0]["text"]


def test_map_command(db_env: object, tmp_path, capsys: pytest.CaptureFixture[str]):
    out = tmp_path / "m.svg"
    assert cli.main(["map", "a", "map", "of", "Italy", "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("<svg")
    assert cli.main(["map", "--area", "uk", "--capitals", "--save"]) == 0
    assert "map:uk (capitals)" in capsys.readouterr().out
    with db.session() as s:
        assert assets.resolve_concept(s, "map:uk") is not None
    for bad in (["map", "a", "cat"], ["map", "--area", "Narnia"]):
        with pytest.raises(SystemExit):
            cli.main(bad)


def test_a_sea_can_be_coloured_in_and_named_as_one_word() -> None:
    plain = named.draw("map:uk highlight=irish sea", "educational")
    assert named.draw("map:uk+highlight=irish+sea", "educational").svg == plain.svg
    assert 'id="sea_irish_sea"' in plain.svg
    assert 'id="sea_north_sea"' not in plain.svg
    assert "sea_irish_sea" not in {r.id for r in plain.regions}  # coloured, not something to tap
    ocean = named.draw("map:world by=continents tap_seas=indian ocean highlight=indian ocean", "educational")
    assert [r.id for r in ocean.regions] == ["sea_indian_ocean"]


def test_a_dot_is_drawn_where_the_globe_looks():
    svg = mapdraw.draw(geo.MapRequest(view="globe", centre=(10, 20), dot=True, width=400), "educational").svg
    assert '<circle id="dot" cx="200.0" cy="200.0"' in svg
    flat_map = mapdraw.draw(geo.MapRequest(area="europe", dot=True, width=400), "educational").svg
    assert 'id="dot"' in flat_map  # a flat map takes one too


def test_the_map_route_turns_a_globe_to_a_dot(client: TestClient):
    asked = client.get("/api/v1/maps", params={"view": "globe", "centre": "-25,134", "dot": True})
    assert asked.status_code == 200
    assert 'id="dot"' in asked.text
    assert client.get("/api/v1/maps", params={"centre": "10"}).status_code == 400
    off = client.get("/api/v1/maps", params={"area": "uk", "centre": "0,0", "dot": True})
    assert off.status_code == 200
    assert 'id="dot"' not in off.text
