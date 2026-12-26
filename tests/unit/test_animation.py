"""Pictures that move. These run the built baker with node (cd web && npm run build:render), as a server does."""

import io
import wave
import xml.etree.ElementTree as ET

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from strata_python.clients import models
from strata_python.model3d import sound

from etch import animation, animation_media, cli, db, importer
from etch.models import Asset, Look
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


def take() -> bytes:
    """A short decaying knock, as a generated take is."""
    t = np.arange(int(0.3 * 44100)) / 44100
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes((np.sin(2 * np.pi * 220 * t) * np.exp(-t * 20) * 20000).astype("<i2").tobytes())
    return out.getvalue()


def bounce(client_scene: animation.Scene | None = None) -> animation.AnimationOut:
    ball = picture()
    with db.session() as s:
        animation.set_rig(s, ball, RIG)
        animation.set_physics(s, ball, BODY)
        return animation.create(
            s, animation.AnimationIn(picture_id=ball, name="bounce", scene=client_scene or animation.Scene())
        )


def test_each_impact_is_heard_and_weaker_ones_are_quieter():
    made = bounce()
    samples, rate = sound.read(animation_media.soundtrack(made.motion, take()))
    assert rate == 44100
    assert len(samples) / rate == pytest.approx(made.motion.duration, abs=0.01)
    loudness = [np.abs(samples[int(h.t * rate) : int((h.t + 0.05) * rate)]).max() for h in made.motion.impacts[:4]]
    assert loudness == sorted(loudness, reverse=True)
    assert np.abs(samples[: int((made.motion.impacts[0].t - 0.01) * rate)]).max() == 0


def test_the_video_has_the_sound_of_the_thing():
    """A small stage, so that few pixels are drawn; ffmpeg is real."""
    scene = animation.Scene(width=128, height=80, floor=72, pixels_per_metre=48, seconds=1.2)
    made = bounce(scene)
    with db.session() as s:
        silent = animation_media.video(s, made.id, fps=10)
        concept = s.get_one(Asset, made.picture_id).concept_id
        kept = animation_media.keep(s, concept, take(), "a test knock")
        assert animation_media.keep(s, concept, take(), "a test knock").id == kept.id
        heard = animation_media.video(s, made.id, fps=10)
        assert animation_media.video(s, made.id, fps=10) == heard  # kept, not drawn again
    assert b"mp4a" not in silent.read_bytes()
    assert b"mp4a" in heard.read_bytes()


def test_a_sound_needs_an_asset_and_words():
    ball = picture()
    with db.session() as s:
        with pytest.raises(KeyError, match="no asset"):
            animation_media.generate(s, 999, "a knock")
        with pytest.raises(ValueError, match="what the sound is"):
            animation_media.generate(s, ball, " ")


@pytest.mark.parametrize("status", ["done", "failed"])
def test_a_sound_is_generated_by_strata_models(monkeypatch: pytest.MonkeyPatch, tmp_path, status: str):
    """strata-models is a GPU service of its own, so its two calls are stood in for."""
    made = tmp_path / "take.wav"
    made.write_bytes(take())
    job = {"status": status, "model": "stable-audio", "result": {"path": str(made)}, "error": "no GPU"}
    monkeypatch.setattr(models, "submit", lambda *a, **k: {"id": 7})
    monkeypatch.setattr(models, "wait_job", lambda job_id: job)
    ball = picture()
    with db.session() as s:
        if status == "failed":
            with pytest.raises(RuntimeError, match="no GPU"):
                animation_media.generate(s, ball, "a knock")
        else:
            assert animation_media.generate(s, ball, "a knock", seed=3).source == "stable-audio, seed 3: a knock"


SWING = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect data-bg="1" width="64" height="64" fill="#ffffff"/><rect id="bar" x="4" y="4" width="56" height="6"/>'
    '<rect id="rope" x="30" y="10" width="4" height="40"/><rect id="seat" x="20" y="50" width="24" height="6"/></svg>'
)


@pytest.mark.parametrize("depth", [False, True])
def test_a_hinged_part_swings_and_the_rest_stays(depth: bool):
    with db.session() as s:
        importer.add_look(s, "vivid", "vivid", "", "")
        swing = put_picture(s, "swing", "vivid", SWING, status="approved").id
        hinge = animation.Hinge(x=32, y=10, moving=["rope", "seat"], depth=depth)
        animation.set_rig(s, swing, animation.Rig(hinge=hinge))
        animation.set_physics(s, swing, animation.PhysicsBody(mass=20, length=2, angular_damping=0.1))
        scene = animation.Scene(seconds=6, angle=30)
        made = animation.create(s, animation.AnimationIn(picture_id=swing, name="swinging", scene=scene))
        drawn = animation.svg(s, made.id)
    angles = [k[3] for k in made.motion.keys]
    assert angles[0] == pytest.approx(30, abs=0.1)
    assert min(angles) < -15  # it goes past the middle
    assert max(abs(a) for a in angles[len(angles) // 2 :]) < 30  # and dies down
    root = ET.fromstring(drawn)  # noqa: S314 - our own drawing
    hung = [[e.get("id") for e in g] for g in root.findall("{http://www.w3.org/2000/svg}g")]
    assert hung == [["rope"], ["seat"]]
    assert ("scale(" in drawn) == depth
    frames = list(animation.stills(SWING, made.scene, made.physics, made.rig, made.motion, 5))
    assert len(frames) == int(made.motion.duration * 5)
    assert len(set(frames)) > 10


def test_a_rig_is_one_way_of_moving_and_physics_must_suit_it():
    with pytest.raises(ValueError, match="either a radius or a hinge"):
        animation.Rig(x=1, y=1)
    ball = picture()
    with db.session() as s:
        animation.set_rig(s, ball, animation.Rig(hinge=animation.Hinge(x=256, y=0, moving=["skin"])))
        animation.set_physics(s, ball, BODY)
        with pytest.raises(ValueError, match="needs a length"):
            animation.create(s, animation.AnimationIn(picture_id=ball, name="x"))
        animation.set_rig(s, ball, RIG)
        animation.set_physics(s, ball, animation.PhysicsBody(mass=1, length=1))
        with pytest.raises(ValueError, match="needs a radius"):
            animation.create(s, animation.AnimationIn(picture_id=ball, name="x"))


def test_what_the_drawing_takes_from_its_root_goes_with_its_shapes():
    outlined = BALL.replace(
        'viewBox="0 0 512 512"', 'viewBox="0 0 512 512" fill="none" font-family="&quot;A&amp;B&quot;, serif"'
    )
    motion = animation.Motion(duration=1, keys=[(0, 10, 10, 0)], impacts=[])
    drawn = animation.compose(outlined, animation.Scene(), BODY, RIG, motion)
    inner = ET.fromstring(drawn).findall(".//*[@fill='none']")  # noqa: S314 - our own drawing
    assert [g.get("font-family") for g in inner] == ['"A&B", serif'] * 2


def test_a_body_that_does_not_bounce_still_lands_and_one_still_spinning_is_not_at_rest():
    dead = BODY.model_copy(update={"restitution": 0.0})
    assert len(animation.bake(animation.Scene(vx=0, spin=0), dead).impacts) == 1
    ice = BODY.model_copy(update={"friction": 0.0, "angular_damping": 0.0, "restitution": 0.0})
    assert animation.bake(animation.Scene(vx=0, spin=20, seconds=3, y=0.2), ice).duration > 3
    moon = animation.bake(animation.Scene(vx=0, spin=0, y=1, gravity=0.01, seconds=3), BODY)
    assert moon.duration > 3  # slow in mid-air is not at rest: it runs the whole scene
    far = animation.bake(animation.Scene(x=500, vx=0, spin=0, y=0.5), BODY)
    assert far.keys[-1][2] == pytest.approx(540 - 54, abs=1)


def test_a_take_made_again_is_the_one_played_and_a_missing_tool_is_said(client: TestClient, monkeypatch):
    ball = picture()
    with db.session() as s:
        concept = s.get_one(Asset, ball).concept_id
        first = take()
        other = first[:-200]
        other = (
            other[:4]
            + (len(other) - 8).to_bytes(4, "little")
            + other[8:40]
            + (len(other) - 44).to_bytes(4, "little")
            + other[44:]
        )
        animation_media.keep(s, concept, first, "a")
        animation_media.keep(s, concept, other, "b")
        again = animation_media.keep(s, concept, first, "a")
        assert animation_media._latest(s, concept).id == again.id  # pyright: ignore[reportPrivateUsage]
        animation.set_rig(s, ball, RIG)
        animation.set_physics(s, ball, BODY)
    monkeypatch.setenv("ETCH_NODE", "/nowhere/node")
    monkeypatch.setattr(animation, "BAKER", animation.BAKER.with_name("gone.mjs"))
    said = client.post("/api/animations", json={"picture_id": ball, "name": "x"})
    assert (said.status_code, "not built" in said.json()["detail"]) == (503, True)
