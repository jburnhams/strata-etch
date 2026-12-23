"""Telling strata-agent what a person made of its drawing (etch.verdicts), against a scripted strata-agent on loopback
(`http_server`: the true external edge) over the real library."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from strata_python.http_server import ScriptedServer

from etch import cli, db, drawing, importer, library, specs, verdicts
from etch.models import DrawingJob, DrawingVerdict, Look
from etch.server import app as server_app

SVG = "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'/>"
PATH = "/api/etch/drawings/run-1/verdict"


@pytest.fixture
def agent(http_server: ScriptedServer, monkeypatch: pytest.MonkeyPatch) -> ScriptedServer:
    monkeypatch.setenv("ETCH_AGENT_URL", http_server.url)
    monkeypatch.setenv("ETCH_AGENT_TOKEN", "tok")
    return http_server


def draw(s: Session, run: str = "run-1") -> int:
    """A candidate picture strata-agent drew."""
    if s.scalar(select(Look.id).where(Look.name == "etch")) is None:
        importer.add_look(s, "etch", "Etch drawings")
    spec = specs.save_spec(s, "kite", specs.PictureSpec(kind="illustration", elements=[{"id": "k", "what": "a kite"}]))
    picture = specs.put_picture(s, "kite", "etch", SVG, source_ref=f"strata-agent:{run}")
    job = DrawingJob(
        concept_id=picture.concept_id,
        spec_id=spec.id,
        look_id=picture.look_id,
        idempotency_key=run,
        author_model="a",
        judge_model="j",
        remote_id=run,
        status="stored",
        picture_id=picture.id,
    )
    s.add(job)
    s.commit()
    return picture.id


def sent(agent: ScriptedServer) -> list[tuple[Any, ...]]:
    return [(r.path, *(r.json()[k] for k in ("verdict", "reason", "note"))) for r in agent.requests]


def told(s: Session, picture_id: int) -> list[tuple[str, str | None]]:
    return [(d.status, d.told) for d in library.decisions(s, picture_id)]


def test_an_approval_and_a_rejection_are_sent_with_the_picture_they_judge(db_session: Session, agent: ScriptedServer):
    agent.route("POST", PATH, {"id": 1})
    p = draw(db_session)
    library.set_status(db_session, p, "approved")
    assert told(db_session, p) == [("approved", "waiting")]
    assert verdicts.deliver(db_session) == ""
    library.set_status(db_session, p, "candidate")
    library.reject_picture(db_session, p, " two tails ", "incorrect")
    assert verdicts.deliver(db_session) == ""
    assert verdicts.deliver(db_session) == ""  # nothing is said twice
    assert sent(agent) == [(PATH, "approved", "", ""), (PATH, "rejected", "incorrect", "two tails")]
    assert told(db_session, p) == [("approved", "sent"), ("candidate", None), ("rejected", "sent")]
    body = agent.requests[0].json()
    assert body["svg_sha256"] == library.digest(SVG)
    assert set(body) == {"verdict", "reason", "note", "request_id", "svg_sha256"}
    assert agent.requests[0].headers["authorization"] == "Bearer tok"


def test_a_rejection_with_no_reason_is_sent_as_something_else_but_kept_as_it_was(
    db_session: Session, agent: ScriptedServer
):
    agent.route("POST", PATH, {"id": 1})
    p = draw(db_session)
    library.reject_picture(db_session, p)
    verdicts.deliver(db_session)
    assert sent(agent) == [(PATH, "rejected", "other", "")]
    assert library.decisions(db_session, p)[0].reason == ""


def test_a_picture_strata_agent_did_not_draw_or_one_replaced_by_another_says_nothing(
    db_session: Session, agent: ScriptedServer
):
    agent.route("POST", PATH, {"id": 1})
    p = draw(db_session)
    library.set_status(db_session, p, "approved")
    verdicts.deliver(db_session)
    other = specs.put_picture(db_session, "kite", "etch", SVG)
    library.set_status(db_session, other.id, "approved")  # replaces the drawing
    assert verdicts.deliver(db_session) == ""
    assert len(agent.requests) == 1
    assert told(db_session, p) == [("approved", "sent"), ("superseded", None)]
    assert told(db_session, other.id) == [("approved", None)]


def test_reopening_a_picture_takes_back_what_nobody_was_told_but_being_replaced_does_not(
    db_session: Session, agent: ScriptedServer
):
    agent.route("POST", PATH, {"id": 1})
    p = draw(db_session)
    library.set_status(db_session, p, "approved")
    library.set_status(db_session, p, "candidate")
    assert verdicts.deliver(db_session) == ""
    assert agent.requests == []
    assert told(db_session, p) == [("approved", "replaced"), ("candidate", None)]
    library.set_status(db_session, p, "approved")
    library.set_status(db_session, specs.put_picture(db_session, "kite", "etch", SVG).id, "approved")
    verdicts.deliver(db_session)
    assert sent(agent) == [(PATH, "approved", "", "")]  # it was good enough to use, whatever came after it


def test_a_verdict_replaced_while_the_ones_before_it_went_out_is_not_sent(
    db_session: Session, agent: ScriptedServer, monkeypatch: pytest.MonkeyPatch
):
    agent.route("POST", PATH, {"id": 1})
    first, second = draw(db_session), draw(db_session, "run-2")
    library.reject_picture(db_session, first)
    library.set_status(db_session, second, "approved")
    real = drawing.http_transport

    def reopen_the_other(*args: Any, **kwargs: Any) -> dict[str, Any]:
        library.set_status(db_session, second, "candidate")
        return real(*args, **kwargs)

    monkeypatch.setattr(drawing, "http_transport", reopen_the_other)
    assert verdicts.deliver(db_session) == ""
    assert sent(agent) == [(PATH, "rejected", "other", "")]


def test_an_answer_that_is_not_json_holds_back_only_its_own_verdict(db_session: Session, agent: ScriptedServer):
    agent.route("POST", PATH, b"<html>")
    agent.route("POST", "/api/etch/drawings/run-2/verdict", {"id": 1})
    first, second = draw(db_session), draw(db_session, "run-2")
    library.reject_picture(db_session, first)
    library.reject_picture(db_session, second)
    assert "not JSON" in verdicts.deliver(db_session)
    assert told(db_session, first) == [("rejected", "waiting")]
    assert told(db_session, second) == [("rejected", "sent")]


@pytest.mark.parametrize("status", [404, 401, 429, 503])
def test_a_strata_agent_that_cannot_take_it_now_is_told_later_with_the_same_request_id(
    db_session: Session, agent: ScriptedServer, status: int
):
    agent.route("POST", PATH, {"detail": "Not Found"}, status=status, once=True)
    agent.route("POST", PATH, {"id": 1})
    p = draw(db_session)
    library.set_status(db_session, p, "approved")
    assert str(status) in verdicts.deliver(db_session)
    assert told(db_session, p) == [("approved", "waiting")]
    assert str(status) in library.decisions(db_session, p)[0].answer
    assert verdicts.deliver(db_session) == ""
    assert library.decisions(db_session, p)[0].answer == ""
    first, second = (r.json() for r in agent.requests)
    assert first == second


def test_a_refusal_is_kept_with_its_reason_and_not_repeated(db_session: Session, agent: ScriptedServer):
    agent.route("POST", PATH, {"detail": "Unknown drawing."}, status=404)
    p = draw(db_session)
    library.set_status(db_session, p, "approved")
    assert verdicts.deliver(db_session) == ""
    assert verdicts.deliver(db_session) == ""
    assert len(agent.requests) == 1
    decision = library.decisions(db_session, p)[0]
    assert decision.told == "refused"
    assert "Unknown drawing." in decision.answer


def test_only_the_newest_of_several_waiting_decisions_is_sent(db_session: Session, agent: ScriptedServer):
    agent.route("POST", PATH, {"id": 1})
    p = draw(db_session)
    library.set_status(db_session, p, "approved")
    library.set_status(db_session, p, "candidate")
    library.reject_picture(db_session, p, reason="looks_wrong")
    verdicts.deliver(db_session)
    assert sent(agent) == [(PATH, "rejected", "looks_wrong", "")]
    assert told(db_session, p) == [("approved", "replaced"), ("candidate", None), ("rejected", "sent")]


def test_with_nobody_there_it_stops_at_the_first_and_without_drawing_set_up_it_asks_nobody(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    for run in ("run-1", "run-2"):
        library.reject_picture(db_session, draw(db_session, run))
    assert verdicts.deliver(db_session) == ""
    monkeypatch.setenv("ETCH_AGENT_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("ETCH_AGENT_TOKEN", "tok")
    assert "Cannot reach" in verdicts.deliver(db_session)
    answers = db_session.scalars(select(DrawingVerdict.answer).order_by(DrawingVerdict.id)).all()
    assert "Cannot reach" in answers[0]
    assert answers[1] == ""


def test_the_server_opens_no_database_for_it_until_drawing_is_set_up():
    def never() -> Session:
        raise AssertionError("opened")

    verdicts.sender(never)()


def until(done: Callable[[], bool]) -> None:
    import time

    end = time.monotonic() + 20
    while not done():
        assert time.monotonic() < end, "it was not sent in time"
        time.sleep(0.02)


def test_the_served_app_sends_what_was_waiting_at_start_and_each_decision_after(db_env: str, agent: ScriptedServer):
    agent.route("POST", PATH, {"id": 1})
    with db.session() as s:
        p = draw(s)
        library.set_status(s, p, "approved")
    with TestClient(server_app.run_deliveries(server_app.create_app())) as client:
        until(lambda: len(agent.requests) == 1)
        client.post(f"/api/pictures/{p}/unapprove").raise_for_status()
        body = {"note": "", "reason": "off_brief"}
        assert client.post(f"/api/pictures/{p}/reject", json=body).json()["status"] == "rejected"
        until(lambda: len(agent.requests) == 2)
        until(lambda: client.get(f"/api/pictures/{p}/decisions").json()[-1]["told"] == "sent")
        assert client.post(f"/api/pictures/{p}/reject", json={"reason": "ugly"}).status_code == 422
    assert sent(agent)[1] == (PATH, "rejected", "off_brief", "")


def test_the_commands_tell_strata_agent_or_say_it_will_be_told_later(
    db_env: str, agent: ScriptedServer, capsys: pytest.CaptureFixture[str]
):
    agent.route("POST", PATH, {"detail": "restarting"}, status=503, once=True)
    agent.route("POST", PATH, {"id": 1})
    with db.session() as s:
        p = str(draw(s))
    assert cli.main(["reject", p, "--reason", "unclear", "--note", "too small"]) == 0
    out = capsys.readouterr()
    assert "is now rejected" in out.out
    assert "will be later" in out.err
    assert cli.main(["decisions", p]) == 0
    assert "[unclear] too small (strata-agent: waiting)" in capsys.readouterr().out
    assert cli.main(["jobs", "--refresh"]) == 0
    assert capsys.readouterr().err == ""
    assert cli.main(["decisions", p]) == 0
    assert "(strata-agent: sent)" in capsys.readouterr().out


def test_a_drawing_that_cannot_be_read_does_not_hold_back_the_verdicts(db_env: str, agent: ScriptedServer):
    agent.route("GET", "/api/etch/drawings/run-2", {"detail": "broken"}, status=500)
    agent.route("POST", PATH, {"id": 1})
    with db.session() as s:
        library.reject_picture(s, draw(s))
        draw(s, "run-2")
        s.execute(update(DrawingJob).where(DrawingJob.remote_id == "run-2").values(status="running", picture_id=None))
        s.commit()
    with pytest.raises(SystemExit, match="broken"):
        cli.main(["jobs", "--refresh"])
    assert [r.path for r in agent.requests if r.method == "POST"] == [PATH]
