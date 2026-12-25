import contextlib
import hashlib
import json
from typing import Any

import pytest
from sample import Sample
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import cli, drawing, importer, picmatch, settings, specs
from etch.library import STATUSES
from etch.models import DrawingJob, Picture

SPEC = specs.PictureSpec(
    kind="diagram",
    elements=[{"id": "cat", "what": "a cat"}, {"id": "box", "what": "a box"}],
    relations=["cat is inside box"],
    canvas={"width": 512, "height": 512},
    alt="A cat in a box",
)
SVG = "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'/>"
SHA = hashlib.sha256(SVG.encode()).hexdigest()


class Agent:
    """A stand-in for strata-agent's routes that remembers what it was asked."""

    def __init__(self, answer: dict[str, Any] | None = None):
        self.calls: list[tuple[str, str, dict[str, Any] | None]] = []
        self.answer = answer or {"status": "running"}

    def __call__(self, method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        self.calls.append((method, path, body))
        return {"id": "run-1"} if method == "POST" and path.endswith("/drawings") else self.answer


@pytest.fixture
def ready(library: Session, monkeypatch: pytest.MonkeyPatch) -> Session:
    monkeypatch.setenv("ETCH_AUTHOR_MODEL", "free-author")
    monkeypatch.setenv("ETCH_JUDGE_MODEL", "free-judge")
    specs.save_spec(library, "cat", SPEC)
    importer.add_look(library, "child-vivid", "Child vivid")
    importer.add_look(library, "educational", "Educational")
    return library


def test_nothing_is_drawn_until_the_free_models_are_chosen(library: Session):
    specs.save_spec(library, "cat", SPEC)
    agent = Agent()
    with pytest.raises(drawing.DrawingError, match="Choose the free models"):
        drawing.submit(library, "cat", transport=agent)
    assert agent.calls == []


def test_a_request_names_the_spec_the_models_and_a_zero_budget(ready: Session):
    agent = Agent()
    job = drawing.submit(ready, "Cat", transport=agent)
    assert (job.status, job.remote_id, job.spec_version, job.look) == ("running", "run-1", 1, "child-vivid")
    method, path, body = agent.calls[0]
    assert (method, path) == ("POST", "/api/etch/drawings")
    assert body is not None
    assert body["models"] == {"author": "free-author", "judge": "free-judge"}
    assert body["budget"] == {"max_cost_usd": 0, "max_turns": 50, "max_tokens_in": 500_000}
    assert body["target"] == "cat"
    assert body["definition"]["picture"]["elements"][0]["id"] == "cat"
    assert body["idempotency_key"] == "etch-1-1-3-1"


def test_a_missing_concept_spec_or_look_and_a_drawing_under_way_are_refused(ready: Session):
    with pytest.raises(drawing.DrawingError, match="no concept"):
        drawing.submit(ready, "zebra", transport=Agent())
    with pytest.raises(drawing.DrawingError, match="no spec"):
        drawing.submit(ready, "dog", transport=Agent())
    with pytest.raises(drawing.DrawingError, match="no spec"):
        drawing.submit(ready, "cat", spec_version=9, transport=Agent())
    with pytest.raises(drawing.DrawingError, match="no look"):
        drawing.submit(ready, "cat", look="comic", transport=Agent())
    drawing.submit(ready, "cat", transport=Agent())
    with pytest.raises(drawing.DrawingError, match="already under way"):
        drawing.submit(ready, "cat", transport=Agent())


def test_a_refused_request_leaves_no_job(ready: Session):
    def refuse(*_: Any) -> dict[str, Any]:
        raise drawing.DrawingError("strata-agent refused the request (422)")

    with pytest.raises(drawing.DrawingError, match="422"):
        drawing.submit(ready, "cat", transport=refuse)
    assert drawing.jobs(ready) == []


def test_an_answer_without_a_run_id_is_a_failed_job(ready: Session):
    job = drawing.submit(ready, "cat", transport=lambda *_: {})
    assert (job.status, job.failure) == ("failed", "strata-agent gave no run id.")


def _finished() -> Agent:
    return Agent({"status": "succeeded", "cost_usd": 0, "candidate": {"svg": SVG, "svg_sha256": SHA, "version": 2}})


def test_a_new_drawing_is_checked_against_the_library_once_that_is_embedded(
    ready: Session, monkeypatch: pytest.MonkeyPatch
):
    checked: list[int] = []
    monkeypatch.setattr(picmatch, "build", lambda db: picmatch.BuildResult(pictures=0, concepts=0))
    monkeypatch.setattr(picmatch, "check", lambda db, picture_id: checked.append(picture_id))
    job = drawing.submit(ready, "cat", transport=Agent())
    drawing.refresh(ready, job.id, transport=_finished())  # the library is not embedded: no check
    assert checked == []
    other = drawing.submit(ready, "cat", spec_version=1, transport=Agent(), look="educational")
    monkeypatch.setattr(picmatch, "built", lambda db: True)
    done = drawing.refresh(ready, other.id, transport=_finished())
    assert checked == [done.picture_id]


def test_a_check_that_goes_wrong_never_stops_the_drawing_being_kept_and_handed_back(
    ready: Session, monkeypatch: pytest.MonkeyPatch
):
    def broken(db: Session) -> None:
        raise RuntimeError("renderer fell over")

    monkeypatch.setattr(picmatch, "built", lambda db: True)
    monkeypatch.setattr(picmatch, "build", broken)
    job = drawing.submit(ready, "cat", transport=Agent())
    agent = _finished()
    done = drawing.refresh(ready, job.id, transport=agent)
    assert done.status == "stored"
    assert agent.calls[-1][1].endswith("/consume")


def test_a_finished_drawing_is_kept_as_an_unapproved_candidate_and_handed_back(ready: Session):
    job = drawing.submit(ready, "cat", transport=Agent())
    agent = Agent({"status": "succeeded", "cost_usd": 0, "candidate": {"svg": SVG, "svg_sha256": SHA, "version": 2}})
    done = drawing.refresh(ready, job.id, transport=agent)
    assert done.status == "stored"
    assert done.picture_id is not None
    pic = ready.get(Picture, done.picture_id)
    assert pic is not None
    assert (pic.status, pic.origin, pic.source_ref, pic.svg_sha256) == (
        "candidate",
        "generated",
        "strata-agent:run-1",
        SHA,
    )
    assert pic.spec_id == 1
    assert agent.calls[1] == (
        "POST",
        "/api/etch/drawings/run-1/consume",
        {"picture_id": str(pic.id), "candidate_id": 2, "svg_sha256": SHA},
    )
    assert "candidate" in STATUSES
    again = Agent()
    assert drawing.refresh(ready, job.id, transport=again).status == "stored"
    assert again.calls == []  # a finished job is not asked about again


def test_a_drawing_that_cost_something_or_has_a_wrong_hash_is_not_kept(ready: Session):
    paid = drawing.submit(ready, "cat", transport=Agent())
    candidate = {"svg": SVG, "svg_sha256": SHA, "version": 1}
    out = drawing.refresh(
        ready, paid.id, transport=Agent({"status": "succeeded", "cost_usd": 0.01, "candidate": candidate})
    )
    assert out.status == "failed"
    assert "over its $0.00 ceiling" in out.failure
    bad = drawing.submit(ready, "cat", transport=Agent())
    assert bad.status == "running"
    out = drawing.refresh(
        ready, bad.id, transport=Agent({"status": "succeeded", "candidate": {**candidate, "svg_sha256": "0" * 64}})
    )
    assert (out.status, out.picture_id) == ("failed", None)
    assert "hash" in out.failure


def test_failed_and_cancelled_runs_are_recorded_and_a_new_drawing_gets_a_new_key(ready: Session):
    job = drawing.submit(ready, "cat", transport=Agent())
    out = drawing.refresh(ready, job.id, transport=Agent({"status": "failed", "failure_detail": "the judge refused"}))
    assert (out.status, out.failure) == ("failed", "the judge refused")
    agent = Agent()
    second = drawing.submit(ready, "cat", transport=agent)
    assert agent.calls[0][2] is not None
    assert agent.calls[0][2]["idempotency_key"] == "etch-1-1-3-2"
    out = drawing.refresh(ready, second.id, transport=Agent({"status": "cancelled", "failure_code": "cancelled"}))
    assert out.status == "cancelled"
    assert drawing.refresh(ready, second.id, transport=Agent({"status": "running"})).status == "cancelled"


def test_a_running_drawing_stays_running_and_can_be_cancelled(ready: Session):
    job = drawing.submit(ready, "cat", transport=Agent())
    assert drawing.refresh(ready, job.id, transport=Agent({"status": "running"})).status == "running"
    agent = Agent()
    assert drawing.cancel(ready, job.id, transport=agent).status == "cancelled"
    assert agent.calls == [("POST", "/api/etch/drawings/run-1/cancel", {})]
    assert drawing.cancel(ready, job.id, transport=agent).status == "cancelled"
    assert len(agent.calls) == 1
    for fn in (drawing.refresh, drawing.cancel):
        with pytest.raises(KeyError):
            fn(ready, 99, transport=agent)


def test_the_real_transport_needs_the_url_the_token_and_http(monkeypatch: pytest.MonkeyPatch):
    with pytest.raises(drawing.DrawingError, match="Drawing is off"):
        drawing.http_transport("GET", "/x", None)
    monkeypatch.setenv("ETCH_AGENT_URL", "ftp://agent")
    with pytest.raises(drawing.DrawingError, match="http"):
        drawing.http_transport("GET", "/x", None)
    monkeypatch.setenv("ETCH_AGENT_URL", "http://127.0.0.1:9/agent/")
    monkeypatch.delenv("ETCH_AGENT_TOKEN", raising=False)
    with pytest.raises(drawing.DrawingError, match="ETCH_AGENT_TOKEN"):
        drawing.http_transport("GET", "/x", None)
    monkeypatch.setenv("ETCH_AGENT_TOKEN", "t")
    with pytest.raises(drawing.DrawingError, match="Cannot reach"):
        drawing.http_transport("GET", "/x", None)


def test_the_real_transport_sends_the_token_and_reads_json_and_errors(monkeypatch: pytest.MonkeyPatch):
    import http.server
    import threading

    seen: list[tuple[str, str, bytes]] = []

    class H(http.server.BaseHTTPRequestHandler):
        def _go(self):
            n = int(self.headers.get("Content-Length") or 0)
            seen.append((self.command, self.headers.get("Authorization", ""), self.rfile.read(n)))
            code = 422 if self.path.endswith("/bad") else 200
            self.send_response(code)
            self.end_headers()
            if self.path.endswith("/html"):
                self.wfile.write(b"<html>bad gateway</html>")
                return
            self.wfile.write(json.dumps({"id": "r9"} if code == 200 else {"detail": "no"}).encode())

        do_GET = do_POST = _go

        def log_message(self, *_: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("ETCH_AGENT_URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setenv("ETCH_AGENT_TOKEN", "tok")
        assert drawing.http_transport("POST", "/ok", {"a": 1}) == {"id": "r9"}
        assert drawing.http_transport("GET", "/ok", None) == {"id": "r9"}
        with pytest.raises(drawing.DrawingError, match="422"):
            drawing.http_transport("GET", "/bad", None)
        with pytest.raises(drawing.DrawingError, match="not JSON"):
            drawing.http_transport("GET", "/html", None)
    finally:
        server.shutdown()
    assert seen[0] == ("POST", "Bearer tok", b'{"a": 1}')
    assert settings.SETTINGS.get("agent_url").startswith("http://127.0.0.1")


def test_the_commands_draw_list_and_cancel(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], db_env: str, sample: Sample
):
    from etch import db

    monkeypatch.setenv("ETCH_AUTHOR_MODEL", "free-author")
    monkeypatch.setenv("ETCH_JUDGE_MODEL", "free-judge")
    args = ["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)]
    assert cli.main(args) == 0
    with db.session() as s:
        specs.save_spec(s, "cat", SPEC)
    assert cli.main(["look", "add", "child-vivid", "--title", "Child vivid"]) == 0
    agent = Agent()
    monkeypatch.setattr(drawing, "http_transport", agent)
    capsys.readouterr()
    assert cli.main(["draw", "cat"]) == 0
    assert "drawing #1: 'cat' in child-vivid, spec v1: running" in capsys.readouterr().out
    assert cli.main(["jobs", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["status"] == "running"
    agent.answer = {"status": "failed", "failure_detail": "no luck"}
    assert cli.main(["jobs", "--refresh"]) == 0
    assert "failed (no luck)" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no concept"):
        cli.main(["draw", "zebra"])
    with pytest.raises(SystemExit, match="no drawing job 9"):
        cli.main(["cancel", "9"])
    assert cli.main(["draw", "cat", "--json"]) == 0
    assert cli.main(["cancel", "2"]) == 0
    assert "cancelled" in capsys.readouterr().out
    assert cli.main(["draw", "cat"]) == 0
    assert cli.main(["cancel", "3"]) == 0
    assert cli.main(["draw", "cat", "--author", "claude-haiku-5-5", "--max-cost", "0.25", "--json"]) == 0
    with db.session() as s:
        assert max(j.max_cost_usd for j in s.scalars(select(DrawingJob))) == 0.25
    monkeypatch.setattr(drawing, "http_transport", _off)
    with pytest.raises(SystemExit, match="off"):
        cli.main(["jobs", "--refresh"])


def _off(*_: Any) -> dict[str, Any]:
    raise drawing.DrawingError("Drawing is off")


def test_a_failed_receipt_keeps_the_picture_once_and_says_so(ready: Session):
    job = drawing.submit(ready, "cat", transport=Agent())
    candidate = {"svg": SVG, "svg_sha256": SHA, "version": 1}

    def flaky(method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        if path.endswith("/consume"):
            raise drawing.DrawingError("timeout")
        return {"status": "succeeded", "candidate": candidate}

    out = drawing.refresh(ready, job.id, transport=flaky)
    assert (out.status, out.picture_id) == ("stored", 1 + 5)  # the sample library holds five pictures
    assert "did not take the receipt: timeout" in out.failure
    assert drawing.refresh(ready, job.id, transport=flaky).picture_id == out.picture_id  # no second picture
    assert ready.query(Picture).filter(Picture.origin == "generated").count() == 1


def test_a_succeeded_run_with_no_drawing_is_a_failed_job(ready: Session):
    job = drawing.submit(ready, "cat", transport=Agent())
    out = drawing.refresh(ready, job.id, transport=Agent({"status": "succeeded"}))
    assert (out.status, "no drawing" in out.failure) == ("failed", True)


def test_spec_version_zero_is_a_missing_spec_not_the_latest(ready: Session):
    with pytest.raises(drawing.DrawingError, match="no spec"):
        drawing.submit(ready, "cat", spec_version=0, transport=Agent())


def test_look_for_draws_pictures_vivid_and_sizes_up_diagrams() -> None:
    assert drawing.look_for("illustration", {"elements": [{}] * 12, "labels": []}) == "child-vivid"
    assert drawing.look_for("diagram", {"elements": [{}] * 5, "labels": ["a", "b"]}) == "child-vivid"
    assert drawing.look_for("diagram", {"elements": [{}] * 6}) == "educational"
    assert drawing.look_for("map", {"elements": [{}], "labels": ["a", "b", "c"]}) == "educational"


def test_submit_uses_the_complexity_look_the_explicit_look_and_the_default_when_unregistered(ready: Session):
    from sqlalchemy import delete

    from etch.models import Look

    big = SPEC.model_copy(update={"elements": [{"id": str(i)} for i in range(6)]})
    specs.save_spec(ready, "big", big)
    assert drawing.submit(ready, "big", transport=Agent()).look == "educational"
    agent = Agent()
    for imported in ("lucide", "noto"):  # their looks credit the set's authors, so a drawing may not go there
        with pytest.raises(drawing.DrawingError, match="only imported pictures"):
            drawing.submit(ready, "cat", look=imported, transport=agent)
    assert agent.calls == []
    ready.execute(delete(Look).where(Look.name == "child-vivid"))
    ready.commit()
    with pytest.raises(drawing.DrawingError, match="only imported pictures"):  # the default look is noto
        drawing.submit(ready, "cat", transport=agent)
    assert agent.calls == []


def test_the_agent_run_page_is_kept_and_shown_on_the_picture(ready: Session, monkeypatch: pytest.MonkeyPatch):
    from etch import library

    monkeypatch.setenv("ETCH_AGENT_RUNS_URL", "https://example.test/agent/runs/")
    job = drawing.submit(ready, "cat", transport=Agent())
    done = {"status": "succeeded", "agent_run_id": 77, "candidate": {"svg": SVG, "svg_sha256": SHA}}
    out = drawing.refresh(ready, job.id, transport=Agent(done))
    assert (out.status, out.agent_run_id) == ("stored", 77)
    assert out.picture_id is not None
    detail = library.detail(ready, out.picture_id)
    assert detail.drawing is not None
    assert detail.drawing.agent_run_url == "https://example.test/agent/runs/77"
    assert detail.drawing.author_model == "free-author"
    assert [o.look for o in detail.others] == ["noto"]


def test_a_picture_has_no_run_link_without_the_setting_or_a_run_id(ready: Session, monkeypatch: pytest.MonkeyPatch):
    from etch import library

    monkeypatch.setenv("ETCH_AGENT_RUNS_URL", "")
    job = drawing.submit(ready, "cat", transport=Agent())
    out = drawing.refresh(
        ready, job.id, transport=Agent({"status": "succeeded", "candidate": {"svg": SVG, "svg_sha256": SHA}})
    )
    assert out.picture_id is not None
    detail = library.detail(ready, out.picture_id)
    assert detail.drawing is not None
    assert (detail.drawing.agent_run_id, detail.drawing.agent_run_url) == (None, "")


def test_a_paid_author_with_a_ceiling_is_asked_for_and_a_run_within_it_is_kept(ready: Session):
    agent = Agent()
    job = drawing.submit(ready, "cat", author="claude-sonnet-5-5", max_cost=0.5, transport=agent)
    body = agent.calls[0][2]
    assert body is not None
    assert body["models"]["author"] == "claude-sonnet-5-5"
    assert body["budget"]["max_cost_usd"] == 0.5
    done = {"status": "succeeded", "cost_usd": 0.2, "candidate": {"svg": SVG, "svg_sha256": SHA}}
    assert drawing.refresh(ready, job.id, transport=Agent(done)).status == "stored"
    dear = drawing.submit(ready, "cat", author="claude-sonnet-5-5", max_cost=0.1, transport=Agent())
    over = {"status": "succeeded", "cost_usd": 0.2, "candidate": {"svg": SVG, "svg_sha256": SHA}}
    out = drawing.refresh(ready, dear.id, transport=Agent(over))
    assert (out.status, "over its $0.10 ceiling" in out.failure) == ("failed", True)


def test_a_cost_ceiling_above_a_dollar_or_below_zero_is_refused(ready: Session):
    for bad in (1.5, -1):
        with pytest.raises(drawing.DrawingError, match="between 0 and 1"):
            drawing.submit(ready, "cat", max_cost=bad, transport=Agent())


def test_a_later_scene_is_sent_the_picture_it_must_match(ready: Session):
    first = specs.put_picture(ready, "story one", "child-vivid", SVG, source_ref="test")
    ready.commit()
    for n, wanted in enumerate(("story one", f"#{first.id}")):
        specs.save_spec(ready, f"story two {n}", SPEC.model_copy(update={"first_scene": wanted}))
        agent = Agent()
        drawing.submit(ready, f"story two {n}", look="child-vivid", transport=agent)
        body = agent.calls[0][2]
        assert body is not None
        assert body["first_scene_svg"] == SVG
        assert "first_scene" not in body["definition"]["picture"]
    for wanted in ("zebra", "cat", "#999"):
        specs.save_spec(ready, "story three", SPEC.model_copy(update={"first_scene": wanted}))
        with pytest.raises(drawing.DrawingError, match="to match"):
            drawing.submit(ready, "story three", transport=Agent())


def test_every_drawing_under_way_is_listed_for_collecting(ready: Session):
    ids = [drawing.submit(ready, "cat", transport=Agent()).id]
    specs.save_spec(ready, "cow", SPEC)
    ids.append(drawing.submit(ready, "cow", transport=Agent()).id)
    assert drawing.under_way(ready) == ids[::-1]
    done = ready.get_one(DrawingJob, ids[0])
    done.status = "cancelled"
    ready.commit()
    assert drawing.under_way(ready) == ids[1:]
    assert [j.id for j in drawing.jobs(ready, limit=1)] == ids[1:]


def test_refresh_reaches_old_drawings_and_goes_on_past_one_it_cannot_read(
    ready: Session, monkeypatch: pytest.MonkeyPatch
):
    ids = []
    for name in ["cat", *(f"thing {n}" for n in range(51))]:
        specs.save_spec(ready, name, SPEC)
        ids.append(drawing.submit(ready, name, transport=Agent()).id)
    seen: list[int] = []

    def refresh(db: Session, job_id: int) -> None:
        seen.append(job_id)
        if job_id == ids[-1]:
            raise drawing.DrawingError("cannot be read")

    monkeypatch.setattr(drawing, "refresh", refresh)
    monkeypatch.setattr(cli.db, "session", lambda: contextlib.nullcontext(ready))
    with pytest.raises(SystemExit, match="cannot be read"):
        cli.main(["jobs", "--refresh"])
    assert seen == ids[::-1]
