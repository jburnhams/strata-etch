"""Pictures that move. These run the built baker with node (cd web && npm run build:render), as a server does."""

import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from etch import animation, cli, db, importer
from etch.models import Look
from etch.specs import put_picture

BALL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    '<rect data-bg="1" width="512" height="512" fill="#ffffff"/>'
    '<circle id="skin" cx="256" cy="256" r="232" fill="#f44336"/>'
    '<circle id="shine" cx="133" cy="97" r="12" fill="#ffffff"/></svg>'
)
RIG = animation.Rig(x=256, y=256, radius=232, fixed=["shine"])
BODY = animation.PhysicsBody(radius=0.15, mass=0.15, squash=animation.Squash())


def picture(name: str = "ball", look: str = "vivid") -> int:
    with db.session() as s:
        if look not in {k.name for k in s.scalars(select(Look))}:
            importer.add_look(s, look, look, "", "")
        return put_picture(s, name, look, BALL, status="approved").id


def test_a_ball_falls_bounces_squashes_and_comes_to_rest():
    ball = picture()
    with db.session() as s:
        animation.set_rig(s, ball, RIG)
        animation.set_physics(s, ball, BODY)
        made = animation.create(s, animation.AnimationIn(picture_id=ball, name="beach ball bounce"))
        drawn = animation.svg(s, made.id)
        again = animation.create(s, animation.AnimationIn(picture_id=ball, name="again"))
    assert made.status == "candidate"
    assert made.motion == again.motion  # the same scene bakes the same way
    hits = made.motion.impacts
    assert len(hits) > 3
    assert [h.squash for h in hits] == sorted((h.squash for h in hits), reverse=True)
    # At rest it sits on the floor: its centre is one radius (54 px) above it.
    assert made.motion.keys[-1][2] == pytest.approx(540 - 54, abs=1)
    root = ET.fromstring(drawn)  # noqa: S314 - our own drawing
    turning = root.find(".//*[@id='etch-turn']")
    assert turning is not None
    assert [e.get("id") for e in turning.iter() if e.get("id") in ("skin", "shine")] == ["skin"]
    assert "@keyframes etch-give" in drawn
    assert "data-bg" not in drawn


def test_physics_is_shared_by_a_things_pictures_until_one_has_its_own():
    first, second = picture(), picture(look="plain")
    with db.session() as s:
        with pytest.raises(KeyError, match="set its physics"):
            animation.physics_of(s, second)
        animation.set_physics(s, first, BODY)
        assert animation.physics_of(s, second) == BODY
        heavy = BODY.model_copy(update={"mass": 2.0})
        animation.set_physics(s, second, heavy)
        assert animation.physics_of(s, second) == heavy
        assert animation.physics_of(s, first) == BODY


def test_a_rig_must_fit_the_drawing_and_an_animation_needs_one():
    ball = picture()
    with db.session() as s:
        with pytest.raises(ValueError, match="no rig"):
            animation.create(s, animation.AnimationIn(picture_id=ball, name="x"))
        for fixed in (["tail"], [2]):
            with pytest.raises(ValueError, match="shape"):
                animation.set_rig(s, ball, RIG.model_copy(update={"fixed": fixed}))
        with pytest.raises(KeyError, match="no picture"):
            animation.set_rig(s, 999, RIG)
        with pytest.raises(KeyError, match="no animation"):
            animation.get(s, 999)


def test_over_http(client: TestClient):
    ball = picture()
    assert client.put(f"/api/pictures/{ball}/rig", json=RIG.model_dump()).status_code == 200
    assert client.put(f"/api/assets/{ball}/physics", json=BODY.model_dump()).status_code == 200
    assert client.get(f"/api/assets/{ball}/physics").json()["mass"] == 0.15
    made = client.post("/api/animations", json={"picture_id": ball, "name": "bounce"}).json()
    assert client.get("/api/animations", params={"picture_id": ball}).json() == [made]
    assert client.get(f"/api/animations/{made['id']}").json() == made
    drawn = client.get(f"/api/animations/{made['id']}/svg")
    assert drawn.headers["content-type"].startswith("image/svg+xml")
    assert client.post(f"/api/animations/{made['id']}/approve").json()["status"] == "approved"
    said = client.post(f"/api/animations/{made['id']}/reject", json={"note": "too floaty"}).json()
    assert said["status"] == "rejected"


def test_from_the_command_line(tmp_path, capsys):
    ball = picture()
    rig, body, out = tmp_path / "rig.json", tmp_path / "physics.json", tmp_path / "ball.svg"
    rig.write_text(RIG.model_dump_json(), encoding="utf-8")
    body.write_text(BODY.model_dump_json(), encoding="utf-8")
    assert cli.main(["rig", str(ball), str(rig)]) == 0
    assert cli.main(["physics", str(ball), str(body)]) == 0
    assert cli.main(["physics", str(ball)]) == 0
    assert cli.main(["animate", str(ball), "bounce", "-o", str(out)]) == 0
    assert "etch-move" in out.read_text(encoding="utf-8")
    assert cli.main(["animation", "1", "approve"]) == 0
    assert cli.main(["animation", "1", "svg"]) == 0
    assert cli.main(["animation", "1", "svg", "-o", str(out)]) == 0
    assert "approved" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no animation"):
        cli.main(["animation", "9", "reject"])
