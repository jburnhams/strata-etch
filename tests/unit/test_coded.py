"""Pictures drawn from code. These run the built renderer with node (cd web && npm run build:render), as a server does."""

import pytest
from fastapi.testclient import TestClient

from etch import cli, coded, coded_saved, db, drawing, importer, library, specs
from etch.specs import put_picture

# Every kind, with parameters that draw it: a strata-react update that adds a class the renderer cannot colour fails here.
EXAMPLES: dict[str, dict[str, object]] = {
    "ruler": {"length": 15},
    "flat_shape": {"shape": "trapezium"},
    "solid": {"shape": "cylinder"},
    "flag": {"code": "jp"},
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


@pytest.mark.parametrize(
    ("said", "kind", "params"),
    [
        ("one o\u2019clock", "clock", {"hours": 1, "minutes": 0}),
        ("twelve-thirty", "clock", {"hours": 12, "minutes": 30}),
        ("straight ruler", "ruler", {"length": 15}),
        ("6 inch ruler", "ruler", {"length": 6, "unit": "in"}),
        ("hexagon", "flat_shape", {"shape": "regular", "sides": 6}),
        ("cube", "solid", {"shape": "cube"}),
    ],
)
def test_bare_names_are_drawings(said, kind, params):
    assert coded.detect(said) == coded.DrawnRequest(kind=kind, params=params)


@pytest.mark.parametrize(
    ("kind", "params"),
    [
        ("ruler", {"length": 6, "unit": "in"}),
        ("flat_shape", {"shape": "star", "sides": 6, "fill": "#112233"}),
        ("solid", {"shape": "prism", "sides": 6}),
        ("flag", {"code": "gb"}),
    ],
)
def test_new_kinds_draw_without_stylesheet(kind, params):
    svg = coded.draw(coded.DrawnRequest(kind=kind, params=params)).svg
    assert "class=" not in svg
    assert "var(" not in svg


@pytest.mark.parametrize(
    ("kind", "params"),
    [("ruler", {"length": 99}), ("flat_shape", {"shape": "square", "fill": "url(#x)"}), ("flag", {"code": "zz"})],
)
def test_new_kinds_refuse_bad_params(kind, params):
    with pytest.raises(ValueError, match="must be"):
        coded.draw(coded.DrawnRequest(kind=kind, params=params))


SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="5" height="5"/></svg>'


def test_switch_files_drawings_beside_emoji_only(db_session):
    importer.add_look(db_session, "emoji", "Emoji", "", "")
    for name in ("one o'clock", "40 cm ruler", "cube", "fox"):
        put_picture(db_session, name, "emoji", SVG, origin="imported", status="approved")
    put_picture(db_session, "cube", "emoji", SVG.replace("5", "6"), status="approved")  # someone's own drawing
    db_session.commit()
    filed, skipped = coded_saved.switch(db_session)
    assert [d.name for d in filed] == ["one o'clock"]
    assert list(skipped) == ["40 cm ruler"]
    assert [d.picture_id for d in coded_saved.switch(db_session)[0]] == [filed[0].picture_id]
    detail = library.detail(db_session, filed[0].picture_id)
    assert detail.status == "candidate"
    assert detail.spec is not None
    assert detail.spec.alt == filed[0].alt


def test_switch_and_approve_answers_in_place_of_the_emoji(client: TestClient):
    with db.session() as s:
        importer.add_look(s, "emoji", "Emoji", "", "")
        emoji = put_picture(s, "cube", "emoji", SVG, origin="imported", status="approved").id
        s.commit()
    assert cli.main(["drawn", "--switch", "--approve"]) == 0
    assert cli.main(["drawn", "--switch", "--approve"]) == 0  # safe to run again
    with db.session() as s:
        best, _, _ = library.resolve_picture(s, "cube", None)
        assert best.id != emoji
        assert best.preferred


def test_switch_keeps_a_rejection_resumes_and_leaves_a_described_brief(
    client: TestClient, capsys: pytest.CaptureFixture[str]
):
    with db.session() as s:
        importer.add_look(s, "emoji", "Emoji", "", "")
        for name in ("cube", "sphere", "triangle"):
            put_picture(s, name, "emoji", SVG, origin="imported", status="approved")
        specs.save_spec(s, "triangle", specs.PictureSpec(alt="A triangle", labels=["corner"]))
        s.commit()
        filed, skipped = coded_saved.switch(s)
        assert list(skipped) == ["triangle"]
        ids = {d.name: d.picture_id for d in filed}
        cube, sphere = ids["cube"], ids["sphere"]
        assert cube is not None
        assert sphere is not None
        library.reject_picture(s, cube, note="no")
        library.set_status(s, sphere, "approved")  # a run that stopped before preferring it
    assert cli.main(["drawn", "--switch"]) == 0
    assert "0 drawn, to approve" in capsys.readouterr().out
    assert cli.main(["drawn", "--switch", "--approve"]) == 0
    with db.session() as s:
        assert library.detail(s, cube).status == "rejected"
        assert library.resolve_picture(s, "sphere", None)[0].id == sphere


def test_a_described_shape_is_still_drawn_by_a_model(client: TestClient):
    with db.session() as s:
        specs.save_spec(s, "triangle", specs.PictureSpec(alt="A triangle", labels=["corner"]))
        with pytest.raises(drawing.DrawingError) as e:
            drawing.submit(s, "triangle")
        assert "from code" not in str(e.value)
        specs.save_spec(s, "triangle", specs.PictureSpec(alt="A plain triangle"))
        with pytest.raises(drawing.DrawingError) as e:
            drawing.submit(s, "triangle", spec_version=1)
        assert "from code" not in str(e.value)
