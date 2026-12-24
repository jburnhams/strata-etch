"""Pictures drawn from code. These run the built renderer with node (cd web && npm run build:render), as a server does."""

import pytest
from fastapi.testclient import TestClient

from etch import cli, coded, db, drawing, library

# Every kind, with parameters that draw it: a strata-react update that adds a class the renderer cannot colour fails here.
EXAMPLES: dict[str, dict[str, object]] = {
    "clock": {"hours": 3, "minutes": 15},
    "digital_clock": {"hours": 14, "minutes": 30, "hour12": False},
    "number_line": {"min": 0, "max": 20, "marks": [7]},
    "ten_frame": {"count": 13},
    "rekenrek": {"count": 13},
    "base_ten": {"tens": 4, "ones": 7},
    "array": {"rows": 3, "columns": 4},
    "equal_groups": {"groups": 3, "perGroup": 4},
    "number_bond": {"whole": 10, "parts": [6, 4]},
    "fraction": {"shape": "circle", "parts": 4, "shaded": 1},
    "money": {"pence": 50},
    "tally": {"count": 12},
    "thermometer": {"value": 20},
    "measuring_jug": {"value": 350},
    "scale": {"value": 400},
    "length_bar": {"length": 6},
    "fill_level": {"level": 0.5},
}


def test_every_kind_draws_in_every_look():
    assert {k.kind for k in coded.kinds()} == set(EXAMPLES)
    faces = [("clock", {"hours": 1, "minutes": 5, "face": f}) for f in ("railway", "classic", "aviator", "minimal")]
    faces += [("digital_clock", {"hours": 9, "minutes": 5, "face": f}) for f in ("segments", "flip", "plain")]
    for look in coded.LOOKS:
        for kind, params in [*EXAMPLES.items(), *faces]:
            out = coded.draw(coded.DrawnRequest(kind=kind, params=params, look=look))
            assert out.svg.startswith("<svg "), kind
            assert "class=" not in out.svg, kind
            assert "var(" not in out.svg, kind
            assert out.alt, kind
            assert library.render_svg_to_png(out.svg, width=64, font_files=library.FONTS).startswith(b"\x89PNG")


@pytest.mark.parametrize(
    ("kind", "params", "says"),
    [
        ("unicorn", {}, "there is no drawing"),
        ("clock", {"hours": 3}, "needs hours, minutes"),
        ("clock", {"hours": 3, "minutes": 75}, "minutes 0 to 59"),
        ("ten_frame", {"count": 7, "colour": "red"}, "takes count"),
        ("money", {"pence": 3}, "pence must be one of"),
        ("clock", {"hours": 3, "minutes": 0, "face": "sundial"}, "face must be one of"),
    ],
)
def test_a_wrong_ask_says_why(kind: str, params: dict[str, object], says: str):
    with pytest.raises((ValueError, RuntimeError), match=says):
        coded.draw(coded.DrawnRequest(kind=kind, params=params))


@pytest.mark.parametrize(
    ("words", "kind", "params"),
    [
        ("A clock showing quarter past three", "clock", {"hours": 3, "minutes": 15}),
        ("clock at quarter to one", "clock", {"hours": 12, "minutes": 45}),
        ("a picture of a clock showing seven o'clock", "clock", {"hours": 7, "minutes": 0}),
        ("digital clock 14:30", "digital_clock", {"hours": 14, "minutes": 30, "hour12": False}),
        ("circle with 1/4 shaded", "fraction", {"shape": "circle", "parts": 4, "shaded": 1}),
        ("number line from 0 to 20 marking 7", "number_line", {"min": 0, "max": 20, "marks": [7]}),
        ("ten frame showing seven", "ten_frame", {"count": 7}),
        ("3 by 4 array", "array", {"rows": 3, "columns": 4}),
        ("array of 2 x 5", "array", {"rows": 2, "columns": 5}),
        ("three groups of four", "equal_groups", {"groups": 3, "perGroup": 4}),
        ("base ten blocks 47", "base_ten", {"tens": 4, "ones": 7}),
        ("a 50p coin", "money", {"pence": 50}),
        ("£5 note", "money", {"pence": 500}),
        ("thermometer showing 20 degrees", "thermometer", {"value": 20}),
    ],
)
def test_words_that_are_a_drawing(words: str, kind: str, params: dict[str, object]):
    found = coded.detect(words)
    assert found is not None
    assert (found.kind, found.params) == (kind, params)


@pytest.mark.parametrize(
    "words", ["cat", "a cat under a clock", "clock tower", "three groups of children", "coin purse"]
)
def test_words_that_are_left_for_drawing(words: str):
    assert coded.detect(words) is None


def test_a_request_is_drawn_from_code_and_filed_once(client: TestClient):
    first = client.post("/api/v1/requests", json={"name": "a clock showing half past two"}).json()
    again = client.post("/api/v1/requests", json={"name": "Clock at 2:30"}).json()
    assert first["name"] == again["name"] == "diagram:clock hours=2 minutes=30"
    assert first["state"] == "unapproved"
    block = {"kind": "diagram", "canvas": {"drawn": {"kind": "money", "params": {"pence": 20}}}}
    assert client.post("/api/v1/requests", json={"name": "pocket", "spec": block}).json()["state"] == "unapproved"
    # A spec that asks for more than the name says is left for someone to draw.
    more = {"kind": "diagram", "labels": ["hour hand"]}
    asked = client.post("/api/v1/requests", json={"name": "clock at 4:00", "spec": more}).json()
    assert asked["name"] == "clock at 4:00"
    assert asked["state"] == "open"


def test_drawings_routes(client: TestClient):
    assert "clock" in [k["kind"] for k in client.get("/api/v1/drawings").json()]
    body = {"kind": "ten_frame", "params": {"count": 3}}
    assert client.post("/api/v1/drawings", json=body).json()["picture_id"] is None
    assert client.post("/api/v1/drawings", json=body | {"save": True}).json()["picture_id"]
    assert client.post("/api/v1/drawings", json={"kind": "clock"}).status_code == 400


def test_drawn_command(db_env: object, tmp_path, capsys: pytest.CaptureFixture[str]):
    out = tmp_path / "c.svg"
    assert cli.main(["drawn", "3", "by", "4", "array", "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("<svg")
    assert cli.main(["drawn", "a", "50p", "coin", "--save"]) == 0
    assert "diagram:money pence=50" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["drawn", "a", "cat"])


def test_no_model_is_asked_to_draw_what_code_draws(client: TestClient):
    filed = client.post("/api/v1/drawings", json={"kind": "money", "params": {"pence": 20}, "save": True}).json()
    with db.session() as s:
        # By its words, and by the name it was filed under (which says nothing `detect` can read).
        for name in ("clock showing 3:15", "diagram:clock showing 3:15", filed["name"]):
            with pytest.raises(drawing.DrawingError, match="from code"):
                drawing.submit(s, name)
