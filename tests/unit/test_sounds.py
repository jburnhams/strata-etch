"""Unit tests for the first-class sounds library, taxonomy-backed actions, review workflow, specificity lookup,
HTTP routes (`/api/` and `/api/v1/`), sound requests, and `etch sound` CLI commands."""

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from shapes import a_pack, a_wav, reader
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.client import Unavailable
from strata_python.clients.taxonomy import Concept as TaxonomyConcept
from strata_python.clients.taxonomy import ConceptName

from etch import cli, db, sounds, words
from etch.models import Concept, Look, Picture
from etch.solid import importer as model_importer
from etch.solid import library as model_library


def _make_picture(session: Session, taxonomy, name: str = "cow") -> tuple[Concept, Picture]:
    tax = taxonomy.ensure_concept(name, category="animal").concept
    concept = sounds.SOUNDS.held(session, tax)
    look = session.scalar(select(Look).where(Look.name == "child-vivid"))
    if look is None:
        look = Look(name="child-vivid", title="Child vivid")
        session.add(look)
        session.flush()
    pic = Picture(
        concept_id=concept.id,
        look_id=look.id,
        svg="<svg/>",
        sha256="a" * 64,
        origin="seeded",
        status="approved",
        source_ref=f"test:{name}",
    )
    session.add(pic)
    session.flush()
    return concept, pic


def test_sound_actions_load_aliases_and_fallback(taxonomy):
    actions = words.sound_actions()
    assert any(a.id == "moo" and a.family == "vocalisation" for a in actions)
    assert words.resolve_sound_action("boing") == "bounce"
    assert words.resolve_sound_action("RIBBIT") == "croak"
    assert words.resolve_sound_action("rebound") == "bounce"
    assert words.resolve_sound_action("combine") == "merge"
    assert words.sound_action_family("pop") == "impact"
    assert words.sound_action_family("nonexistent") == ""
    with pytest.raises(ValueError, match="no sound action"):
        words.resolve_sound_action("zorkblat")
    with pytest.raises(ValueError, match="no sound action"):
        words.resolve_sound_action("   ")

    # Fallback to the 8 animation actions when an older taxonomy server answers 404.
    del taxonomy.word_lists["sound-actions"]
    words.reset_sound_actions_cache()
    fallback = words.sound_actions()
    assert [a.id for a in fallback] == ["idle", "walk", "run", "attack", "pain", "death", "jump", "crouch"]
    with pytest.raises(ValueError, match="no sound action"):
        words.resolve_sound_action("moo")

    # Outage raises Unavailable and backs off without retrying immediately.
    taxonomy.down = True
    words.reset_sound_actions_cache()
    with pytest.raises(Unavailable):
        words.sound_actions()
    with pytest.raises(Unavailable):
        words.sound_actions()
    assert words.sound_action_family("walk") == ""


def test_add_dedup_validation_and_by_name_creates_concept(db_session: Session, taxonomy):
    tax_cow = taxonomy.ensure_concept("cow", names=(ConceptName("bull"),), category="animal").concept
    row = sounds.add_by_name(
        db_session,
        "cow",
        "boing",
        a_wav(),
        "recorded",
        "CC0-1.0",
        tags=("gentle", "toy"),
        origin="recorded",
        source_ref="rec:cow-bounce-1",
    )
    assert row.action == "bounce"
    assert row.status == "candidate"
    assert row.tags == "gentle toy"
    assert row.duration_s > 0
    assert row.concept_id == sounds.SOUNDS.rows(db_session, tax_cow)[0].id

    # Exact duplicate returns existing row, and honors requested approval when it was not yet approved.
    again = sounds.add(
        db_session,
        row.concept_id,
        "bounce",
        a_wav(),
        "recorded",
        "CC0-1.0",
        tags=("toy", "gentle"),
    )
    assert (again.id, again.status) == (row.id, "candidate")
    approved_again = sounds.add(
        db_session,
        row.concept_id,
        "bounce",
        a_wav(),
        "recorded",
        "CC0-1.0",
        tags=("toy", "gentle"),
        status="approved",
        record_decision=True,
    )
    assert (approved_again.id, approved_again.status) == (row.id, "approved")
    assert len(sounds.decisions(db_session, row.id)) == 1

    # Infer concept from asset_id when name is blank.
    _, pic = _make_picture(db_session, taxonomy, "duck")
    duck_sound = sounds.add_by_name(db_session, "", "quack", a_wav(), "synth", "CC0-1.0", asset_id=pic.id)
    assert duck_sound.asset_id == pic.id
    assert duck_sound.concept_id == pic.concept_id

    # Adding with mismatched asset raises ValueError; missing concept/asset raises KeyError.
    with pytest.raises(ValueError, match="does not belong"):
        sounds.add(db_session, row.concept_id, "moo", a_wav(), "x", "CC0-1.0", asset_id=pic.id)
    with pytest.raises(KeyError, match="no asset"):
        sounds.add(db_session, row.concept_id, "moo", a_wav(), "x", "CC0-1.0", asset_id=9999)
    with pytest.raises(KeyError, match="no concept"):
        sounds.add(db_session, 9999, "moo", a_wav(), "x", "CC0-1.0")
    with pytest.raises(KeyError, match="no concept called"):
        sounds.add_by_name(db_session, "dragon", "roar", a_wav(), "x", "CC0-1.0")
    with pytest.raises(ValueError, match="which concept or asset"):
        sounds.add_by_name(db_session, "", "moo", a_wav(), "x", "CC0-1.0")
    with pytest.raises(KeyError, match="no asset"):
        sounds.add_by_name(db_session, "", "moo", a_wav(), "x", "CC0-1.0", asset_id=9999)
    with pytest.raises(ValueError, match="origin"):
        sounds.add(db_session, row.concept_id, "moo", a_wav(), "x", "CC0-1.0", origin="magic")
    with pytest.raises(ValueError, match="clip name"):
        sounds.add(db_session, row.concept_id, "moo", a_wav(), "x", "CC0-1.0", clip="c" * 81)
    with pytest.raises(ValueError, match="from 0 to 60"):
        sounds.add(db_session, row.concept_id, "moo", a_wav(), "x", "CC0-1.0", at=61)


def test_review_workflow_multiple_takes_and_scoped_prefer(db_session: Session, taxonomy):
    concept, pic = _make_picture(db_session, taxonomy, "cow")
    moo1 = sounds.add(db_session, concept.id, "moo", a_wav(100), "rec 1", "CC0-1.0")
    moo2 = sounds.add(db_session, concept.id, "moo", a_wav(200), "rec 2", "CC0-1.0")
    walk = sounds.add(db_session, concept.id, "walk", a_wav(300), "walk 1", "CC0-1.0")
    pic_moo = sounds.add(db_session, concept.id, "moo", a_wav(400), "pic moo", "CC0-1.0", asset_id=pic.id)
    db_session.commit()

    # Only approved sounds can be preferred.
    with pytest.raises(ValueError, match="Only an approved sound"):
        sounds.prefer(db_session, moo1.id)
    with pytest.raises(ValueError, match="no reason"):
        sounds.reject(db_session, moo1.id, reason="bogus")

    # Approve both takes + walk + pic_moo: multiple approved takes coexist!
    sounds.approve(db_session, moo1.id, note="good")
    sounds.approve(db_session, moo2.id, note="also good")
    sounds.approve(db_session, walk.id)
    sounds.approve(db_session, pic_moo.id)
    sounds.prefer(db_session, walk.id)
    sounds.prefer(db_session, moo1.id)
    assert sounds.detail(db_session, moo1.id).preferred is True
    assert sounds.detail(db_session, walk.id).preferred is True  # scoped!

    # Preferring moo2 clears moo1 but leaves walk and pic_moo preferred flags untouched.
    sounds.prefer(db_session, moo2.id)
    assert sounds.detail(db_session, moo1.id).preferred is False
    assert sounds.detail(db_session, moo2.id).preferred is True
    assert sounds.detail(db_session, walk.id).preferred is True
    assert len(sounds.detail(db_session, moo2.id).others) == 2

    # Reject / reopen cycle records reasons and notes.
    bad = sounds.add(db_session, concept.id, "pop", a_wav(500), "noisy", "CC0-1.0")
    db_session.commit()
    rejected = sounds.reject(db_session, bad.id, reason="unclear", note="too quiet")
    assert rejected.status == "rejected"
    assert rejected.decisions[-1].reason == "unclear"
    assert rejected.decisions[-1].note == "too quiet"
    reopened = sounds.reopen(db_session, bad.id, note="listen again")
    assert reopened.status == "candidate"
    assert len(sounds.decisions(db_session, bad.id)) == 2

    # Tags and remove.
    tagged = sounds.set_tags(db_session, moo2.id, ("Loud", "farm"))
    assert tagged.tags == ["farm", "loud"]
    sounds.remove(db_session, bad.id)
    db_session.commit()
    with pytest.raises(KeyError, match="no sound"):
        sounds.detail(db_session, bad.id)
    with pytest.raises(KeyError, match="no sound"):
        sounds.sha_of(db_session, bad.id)
    with pytest.raises(KeyError, match="no sound"):
        sounds.path(db_session, bad.id)
    with pytest.raises(KeyError, match="no sound"):
        sounds.remove(db_session, bad.id)


def test_specificity_asset_clip_and_tag_fallback(db_session: Session, taxonomy):
    model_importer.load(db_session, "shapes", a_pack(), reader())
    db_session.commit()
    car = model_library.find(db_session, "car")
    estate = model_library.find(db_session, "car", "estate")
    concept = db_session.get(Concept, sounds.SOUNDS.named(db_session, "car")[0].id)  # type: ignore[index]
    assert concept is not None

    general = sounds.add(db_session, concept.id, "bounce", a_wav(100), "general", "CC0-1.0", status="approved")
    car_only = sounds.add(
        db_session, concept.id, "bounce", a_wav(200), "car-only", "CC0-1.0", asset_id=car.id, status="approved"
    )
    car_clip = sounds.add(
        db_session,
        concept.id,
        "bounce",
        a_wav(300),
        "car-clip",
        "CC0-1.0",
        asset_id=car.id,
        clip="Roll",
        status="approved",
    )
    tagged = sounds.add(
        db_session,
        concept.id,
        "bounce",
        a_wav(400),
        "metal",
        "CC0-1.0",
        tags=("metal",),
        status="approved",
    )
    db_session.commit()

    # Without asset_id: concept-wide only (no asset override or clip leaks).
    plain = sounds.find_by_name(db_session, "car", action="bounce")
    assert [s.id for s in plain] == [general.id, tagged.id]

    # With car + clip "Roll": clip override beats asset override beats concept-wide.
    roll = sounds.find_by_name(db_session, "car", action="bounce", asset_id=car.id, clip="Roll")
    assert [s.id for s in roll] == [car_clip.id, car_only.id, general.id, tagged.id]

    # Another asset (estate) never sees car_only or car_clip.
    other = sounds.for_asset(db_session, estate.id, action="bounce")
    assert [s.id for s in other] == [general.id, tagged.id]
    assert sounds.for_asset(db_session, estate.id, action="bounce", include_concept=False) == []

    # Tag query filters accurately.
    assert [s.id for s in sounds.find_by_name(db_session, "car", action="bounce", tags=("metal",))] == [tagged.id]

    # Missing asset / concept / sound errors.
    with pytest.raises(KeyError, match="no asset"):
        sounds.for_asset(db_session, 9999)
    with pytest.raises(KeyError, match="no approved"):
        sounds.best(db_session, "car", action="splash")
    with pytest.raises(KeyError, match="no sound of"):
        sounds.find_by_name(db_session, "submarine")

    # Taxonomy concept id route returns [] when Etch holds no rows yet.
    other_tax: TaxonomyConcept = taxonomy.ensure_concept("whale", category="animal").concept
    assert sounds.for_taxonomy_concept(db_session, other_tax.id) == []

    # Name-implied tag lookup via taxonomy alias.
    taxonomy.ensure_concept("frog", names=(ConceptName("green frog", tags="green"),), category="animal")
    frog_plain = sounds.add_by_name(db_session, "frog", "croak", a_wav(110), "plain", "CC0-1.0", status="approved")
    frog_green = sounds.add_by_name(
        db_session, "frog", "croak", a_wav(120), "green", "CC0-1.0", tags=("green",), status="approved"
    )
    db_session.commit()
    assert sounds.best(db_session, "green frog", action="ribbit").id == frog_green.id
    assert sounds.best(db_session, "frog", action="croak").id == frog_plain.id


def test_http_routes_and_requests_lifecycle(client: TestClient, taxonomy):
    tax_cow = taxonomy.ensure_concept("cow", category="animal").concept
    wav_bytes = a_wav(150)
    b64 = base64.b64encode(wav_bytes).decode()

    assert client.get("/api/sounds/actions").status_code == 200
    assert any(a["id"] == "moo" for a in client.get("/api/sounds/actions", params={"family": "vocalisation"}).json())
    assert any(a["id"] == "bounce" for a in client.get("/api/v1/sound-actions").json())

    # Bad base64 rejected cleanly with 400.
    assert (
        client.post(
            "/api/sounds",
            json={"name": "cow", "action": "moo", "wav_base64": "!!!", "source": "s", "licence": "CC0-1.0"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/sounds",
            json={"name": "cow", "action": "moo", "wav_base64": "", "source": "s", "licence": "CC0-1.0"},
        ).status_code
        == 400
    )

    # Create a sound request first: state starts "open".
    req = client.post("/api/v1/sound-requests", json={"name": "cow", "action": "low", "note": "warm moo"}).json()
    assert req["action"] == "moo"
    assert req["state"] == "open"
    assert req["sound_id"] is None

    # Upload candidate sound -> request becomes "unapproved".
    made = client.post(
        "/api/sounds",
        json={"name": "cow", "action": "moo", "wav_base64": b64, "source": "field rec", "licence": "CC0-1.0"},
    )
    assert made.status_code == 200
    sid = made.json()["id"]
    assert made.json()["status"] == "candidate"
    assert client.get("/api/sound-requests").json()["items"][0]["state"] == "unapproved"

    # Approve via HTTP -> request becomes "answered".
    approved = client.post(f"/api/sounds/{sid}/approve", json={"note": "clear"})
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert client.get("/api/sound-requests").json()["items"][0]["state"] == "answered"
    assert client.get("/api/sound-requests").json()["items"][0]["sound_id"] == sid

    # Facets, search, detail, decisions, prefer, tags.
    facets = client.get("/api/sounds/facets").json()
    assert facets["statuses"] == [{"name": "approved", "count": 1}]
    assert facets["families"] == [{"name": "vocalisation", "count": 1}]
    assert len(client.get("/api/sounds", params={"q": "cow", "family": "vocalisation"}).json()["items"]) == 1
    assert client.get("/api/sounds", params={"family": "nonexistent"}).json()["items"] == []
    assert client.get("/api/sounds", params={"category": "nonexistent"}).json()["items"] == []
    assert len(client.get("/api/sounds", params={"category": "animal"}).json()["items"]) == 1
    assert client.get(f"/api/sounds/{sid}/decisions").json()[0]["status"] == "approved"
    assert client.post(f"/api/sounds/{sid}/prefer").json()["preferred"] is True
    assert client.put(f"/api/sounds/{sid}/tags", json={"tags": ["farm"]}).json()["tags"] == ["farm"]

    # Public /api/v1/ routes.
    assert len(client.get("/api/v1/sounds", params={"name": "cow", "action": "moo"}).json()) == 1
    assert len(client.get(f"/api/v1/concepts/{tax_cow.id}/sounds", params={"action": "moo"}).json()) == 1
    meta = client.get(f"/api/v1/sounds/{sid}/meta")
    assert meta.status_code == 200
    assert meta.json()["url"] == f"/api/v1/sounds/{sid}.wav"
    wav_got = client.get(f"/api/v1/sounds/{sid}.wav")
    assert wav_got.content == wav_bytes
    assert wav_got.headers["content-type"] == "audio/wav"
    assert "immutable" in wav_got.headers["cache-control"]
    assert wav_got.headers["x-etch-sha256"] == meta.json()["sha256"]
    best_got = client.get("/api/v1/sounds/best.wav", params={"name": "cow", "action": "moo"})
    assert best_got.content == wav_bytes
    assert best_got.headers["x-etch-sound-id"] == str(sid)
    assert client.get(f"/api/sounds/{sid}.wav").content == wav_bytes

    # Direct approved upload by concept_id.
    direct = client.post(
        "/api/sounds",
        json={
            "concept_id": meta.json()["concept_id"],
            "action": "walk",
            "wav_base64": b64,
            "source": "steps",
            "licence": "CC0-1.0",
            "approve": True,
        },
    )
    assert direct.status_code == 200
    assert direct.json()["status"] == "approved"

    # Reopen, reject, delete sound, delete request.
    assert client.post(f"/api/sounds/{sid}/reopen", json={"note": "recheck"}).json()["status"] == "candidate"
    assert (
        client.post(f"/api/sounds/{sid}/reject", json={"reason": "looks_wrong", "note": "clip"}).json()["status"]
        == "rejected"
    )
    assert client.delete(f"/api/sounds/{sid}").status_code == 204
    assert client.delete(f"/api/sound-requests/{req['id']}").status_code == 200
    assert client.delete("/api/sound-requests/999").status_code == 404


def test_sound_request_validation_and_missing_blob(db_session: Session, taxonomy):
    concept, _ = _make_picture(db_session, taxonomy, "cow")
    _, duck = _make_picture(db_session, taxonomy, "duck")
    with pytest.raises(ValueError, match="which concept"):
        sounds.create_request(db_session, "   ", "moo")
    with pytest.raises(ValueError, match="at most 120"):
        sounds.create_request(db_session, "x" * 121, "moo")
    with pytest.raises(ValueError, match="at most 300"):
        sounds.create_request(db_session, "cow", "moo", note="n" * 301)
    with pytest.raises(KeyError, match="no asset"):
        sounds.create_request(db_session, "cow", "moo", asset_id=9999)
    with pytest.raises(ValueError, match="does not belong"):
        sounds.create_request(db_session, "cow", "moo", asset_id=duck.id)

    row = sounds.add(db_session, concept.id, "moo", a_wav(), "test", "CC0-1.0")
    db_session.commit()
    blob = Path(sounds.path(db_session, row.id))
    blob.unlink()
    with pytest.raises(KeyError, match="not in the library's folder"):
        sounds.path(db_session, row.id)


def test_cli_sound_commands(db_env, taxonomy, tmp_path: Path, capsys):
    taxonomy.ensure_concept("cow", category="animal")
    wav_path = tmp_path / "moo.wav"
    wav_path.write_bytes(a_wav())

    assert cli.main(["sound", "actions", "--family", "vocalisation"]) == 0
    assert "moo" in capsys.readouterr().out
    assert cli.main(["sound", "actions", "--json"]) == 0
    assert '"bounce"' in capsys.readouterr().out

    assert cli.main(["sound", "request", "cow", "moo", "--note", "happy"]) == 0
    assert "[open]" in capsys.readouterr().out
    assert cli.main(["sound", "requests"]) == 0
    assert "cow" in capsys.readouterr().out

    assert cli.main(["sound", "add", "cow", "moo", str(wav_path), "--source", "test", "--licence", "CC0-1.0"]) == 0
    assert "[candidate]" in capsys.readouterr().out
    assert cli.main(["sound", "search", "--status", "candidate", "cow"]) == 0
    assert "cow" in capsys.readouterr().out
    assert cli.main(["sound", "approve", "1", "--note", "nice"]) == 0
    assert "[approved]" in capsys.readouterr().out
    assert cli.main(["sound", "prefer", "1"]) == 0
    assert "(preferred)" in capsys.readouterr().out
    assert cli.main(["sound", "decisions", "1"]) == 0
    assert "nice" in capsys.readouterr().out
    assert cli.main(["sound", "reopen", "1"]) == 0
    assert cli.main(["sound", "reject", "1", "--reason", "unclear"]) == 0
    assert cli.main(["sound", "remove", "1"]) == 0
    assert cli.main(["sound", "search", "--status", "all"]) == 0
    assert "(none)" in capsys.readouterr().out

    # Missing file and bad id exit non-zero cleanly.
    with pytest.raises(SystemExit):
        cli.main(["sound", "add", "cow", "moo", str(tmp_path / "missing.wav"), "--source", "s", "--licence", "CC0-1.0"])
    with pytest.raises(SystemExit):
        cli.main(["sound", "approve", "999"])
    with pytest.raises(SystemExit):
        cli.main(["sound", "decisions", "999"])
    with pytest.raises(SystemExit):
        cli.main(["sound", "remove", "999"])
    with pytest.raises(SystemExit):
        cli.main(["sound", "search", "--action", "zorkblat"])
    with pytest.raises(SystemExit):
        cli.main(["sound", "request", "cow", "zorkblat"])

    # Ensure DB stays intact for subsequent check.
    with db.session() as s:
        assert sounds.list_requests(s).items[0].state == "open"
