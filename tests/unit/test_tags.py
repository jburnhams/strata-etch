"""Which elements of a drawing move."""

import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient
from strata_python.svg.render import render_svg_to_png

from etch import cli, db, pieces, tags
from etch.server.app import create_app
from tests.unit.test_animation import picture

CART = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
    '<rect data-bg="1" width="100" height="100" fill="#fff"/>'
    '<rect x="10" y="30" width="80" height="30" fill="#f00"/>'
    # two wheels drawn as one path, each with its hole
    '<path d="M20 60a10 10 0 1 0 20 0a10 10 0 1 0-20 0zm7 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0z'
    'M60 60a10 10 0 1 0 20 0a10 10 0 1 0-20 0z" fill="#000" fill-rule="evenodd"/></svg>'
)


def parts() -> tags.Tags:
    return tags.Tags(
        parts=[
            tags.Part(name="cart", moves="body"),
            tags.Part(name="front", moves="wheel", elements=[1], parent="cart", pivot=(30, 60)),
            tags.Part(name="back", moves="wheel", elements=[2], parent="cart", pivot=(70, 60)),
        ]
    )


def test_pieces_that_do_not_touch_are_cut_apart_and_a_hole_stays_with_its_shape():
    found = tags.elements(CART)
    assert [e.tag for e in found.elements] == ["rect", "path", "path"]
    _, elements = pieces.cut(CART)
    assert elements[1].get("d", "").count("M") == 2  # the wheel and its hole
    assert found.elements[2].box == pytest.approx((60, 50, 80, 70), abs=0.1)


def test_the_cut_drawing_looks_the_same():
    root, _ = pieces.cut(CART)
    assert render_svg_to_png(ET.tostring(root, encoding="unicode"), width=100) == render_svg_to_png(CART, width=100)


def test_path_commands_it_cannot_read_are_refused():
    with pytest.raises(ValueError, match="cannot read"):
        pieces.subpaths("M0 0 X 1 1")
    with pytest.raises(ValueError, match="middle of a command"):
        pieces.subpaths("M0 0 L 1")
    assert len(pieces.subpaths("M0 0a5 5 0 0110 0z l1 1")) == 2  # packed arc flags, and drawing on after closing


def test_a_shape_drawn_again_with_use_is_an_element_of_its_own():
    drawing = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
        '<defs><path id="b" d="M0 0h2v2z"/></defs><use href="#b"/><use href="#b" fill="red"/></svg>'
    )
    assert [e.tag.rpartition("}")[2] for e in pieces.cut(drawing)[1]] == ["use", "use"]


SVG = 'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"'


def test_a_drawing_says_which_of_its_parts_move():
    drawn = (
        f'<svg {SVG}><rect id="cart" x="10" y="10" width="50" height="20"/>'
        '<g id="arm" data-moves="hinge" data-pivot="10 10" data-limits="-5,30"><path d="M10 10h9v3z"/>'
        '<circle id="hand" data-moves="attached" cx="20" cy="11" r="2"/></g>'
        '<circle id="wheel" data-moves="wheel" data-pivot="20 40" data-on="arm" cx="20" cy="40" r="5"/></svg>'
    )
    made = tags.declared(drawn)
    assert made is not None
    assert [(p.name, p.moves, p.parent, p.elements) for p in made.parts] == [
        ("body", "body", None, [0]),
        ("arm", "hinge", "body", [1]),
        ("hand", "attached", "arm", [2]),
        ("wheel", "wheel", "arm", [3]),
    ]
    assert made.parts[1].limits == (-5, 30)
    assert tags.declared(f"<svg {SVG}><rect/></svg>") is None


@pytest.mark.parametrize("marks", ['data-moves="wheel"', 'data-moves="hop"', 'data-moves="wheel" data-pivot="3"'])
def test_a_drawing_that_marks_a_part_wrongly_is_refused(marks):
    with pytest.raises(ValueError, match=r"pivot|moves|two numbers"):
        tags.declared(f'<svg {SVG}><circle id="w" {marks} r="2"/></svg>')


@pytest.mark.parametrize("d", ["M0 0 A 5 5 0", "M0 0 a 5 5 0 10"])
def test_a_cut_off_arc_is_refused_like_any_other_command(d):
    with pytest.raises(ValueError, match="ends in the middle"):
        pieces.subpaths(d)


@pytest.mark.parametrize(
    ("changed", "message"),
    [
        ([("cart", "body", None), ("a", "attached", "b"), ("b", "attached", "a")], "loop"),
        ([("cart", "body", None), ("a", "attached", "gone")], "not a part"),
        ([("cart", "body", None), ("other", "body", None)], "Exactly one"),
        ([("cart", "body", None), ("a", "wheel", "cart")], "needs a pivot"),
    ],
)
def test_parts_make_one_tree(changed, message):
    with pytest.raises(ValueError, match=message):
        tags.Tags(parts=[tags.Part(name=n, moves=m, parent=p) for n, m, p in changed])


def test_tags_are_proposed_previewed_and_approved():
    cart = picture("cart")
    with db.session() as s:
        from etch.models import Picture

        s.get_one(Picture, cart).svg = CART
        s.commit()
        made = tags.propose(s, cart, tags.TagsIn(tags=parts()))
        assert made.status == "candidate"
        assert made.tags.parts[0].elements == [0]  # what nothing named is the body's
        drawn = tags.preview(s, made.id)
        assert drawn.count("@keyframes") == 2
        assert "transform-origin:70px 60px" in drawn
        assert tags.set_status(s, made.id, "approved").status == "approved"
        assert [t.id for t in tags.every(s, cart, "approved")] == [made.id]
        wrong = parts()
        wrong.parts[1].elements = [9]
        with pytest.raises(ValueError, match="no element 9"):
            tags.propose(s, cart, tags.TagsIn(tags=wrong))
        wrong.parts[1].elements = [2]
        with pytest.raises(ValueError, match="two parts"):
            tags.propose(s, cart, tags.TagsIn(tags=wrong))


def test_the_api_and_command_line(tmp_path, capsys):
    ball = picture()
    with TestClient(create_app()) as client:
        assert len(client.get(f"/api/pictures/{ball}/elements").json()["elements"]) == 2
        assert "#ff00ff" in client.get(f"/api/pictures/{ball}/elements.svg").text
        body = {"tags": {"parts": [{"name": "ball", "moves": "body"}]}, "source": "test"}
        made = client.post(f"/api/pictures/{ball}/tags", json=body).json()
        assert client.get(f"/api/tags/{made['id']}/svg").status_code == 200
        assert client.post(f"/api/tags/{made['id']}/approve").json()["status"] == "approved"
        assert client.post(f"/api/tags/{made['id']}/reject").json()["status"] == "rejected"
        assert len(client.get("/api/tags", params={"picture_id": ball}).json()) == 1
    capsys.readouterr()
    assert cli.main(["elements", str(ball), "--sheet", str(tmp_path / "s.png")]) == 0
    assert (tmp_path / "s.png").stat().st_size > 0
    file = tmp_path / "t.json"
    file.write_text('{"parts":[{"name":"ball","moves":"body"}]}')
    assert cli.main(["tags", "add", str(file), "--picture", str(ball), "--source", "test"]) == 0
    assert cli.main(["tags", "approve", "2"]) == 0
    assert cli.main(["tags", "svg", "2", "-o", str(tmp_path / "p.svg")]) == 0
    assert cli.main(["tags", "list", "--picture", str(ball)]) == 0


@pytest.mark.parametrize(
    ("turn", "drawn"),
    [
        ("clockwise", "rotate(360deg)}"),
        ("anticlockwise", "rotate(-360deg)}"),
        ("either", "50%{transform:rotate(360deg)}"),
    ],
)
def test_a_wheel_goes_the_way_it_says(turn, drawn):
    said = parts()
    said.parts[1].turn = turn
    said.parts[2].turn = turn
    assert drawn in tags.animate(CART, tags._complete(said, 3))


def test_a_drawing_says_which_way_its_wheel_goes():
    drawing = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
        '<circle id="w" data-moves="wheel" data-pivot="10 10" data-turn="anticlockwise" cx="10" cy="10" r="5"/></svg>'
    )
    said = tags.declared(drawing)
    assert said is not None
    assert said.parts[1].turn == "anticlockwise"
    with pytest.raises(ValueError, match="clockwise"):
        tags.declared(drawing.replace("anticlockwise", "Backwards"))
