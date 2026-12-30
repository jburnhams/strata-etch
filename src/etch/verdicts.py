"""Telling strata-agent what a person made of its drawing: approved, or rejected with a quick reason and, if they like,
their own words.

strata-agent's judge only says a drawing met its brief. Whether it was used is decided in Etch's review, so that decision
goes back to the drawing it is about (`POST /api/etch/drawings/{id}/verdict`, strata-agent's `docs/authoring.md`).
Reopening a picture and being replaced by a newer one are not sent: neither says anything about the drawing. A picture's
SVG never changes here, so there is no verdict for an edit.

The decision never waits on strata-agent. `note` writes what to say beside the decision, in its transaction, and `deliver`
sends what is waiting: the server does it straight after a decision and every `EVERY_S` until it gets through
(`server/app.py` `run_deliveries`), and the command line after its own decisions and on `etch jobs --refresh`."""

import datetime
import logging
import uuid
from collections.abc import Callable
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from etch import drawing
from etch.models import DrawingJob, DrawingVerdict, Picture, PictureDecision

log = logging.getLogger(__name__)

# strata-agent's list, the same for a round, a story, a lesson and a picture, so they can be counted together.
Reason = Literal["", "incorrect", "unclear", "too_hard", "too_easy", "looks_wrong", "off_brief", "not_needed", "other"]
EVERY_S = 15 * 60.0  # strata-agent restarts in minutes; a verdict is evidence for later, so nothing hurries it
PASSING = frozenset({0, 401, 403, 408, 429})  # not reached, not signed in yet, busy: worth asking again, as any 5xx is


def note(db: Session, p: Picture, decision: PictureDecision) -> None:
    """Keep what to tell strata-agent about `decision`, in the caller's transaction, when the picture is its drawing.

    What the person decided about this picture before, and nobody has sent yet, is no longer what they think, so it is
    replaced: strata-agent keeps the last verdict it was given. Being superseded is not that: it follows from approving
    another picture, and this one was still good enough to use."""
    if decision.status == "superseded" or decision.actor == "auto":  # strata-agent is told what a person made of it
        return
    db.execute(
        update(DrawingVerdict)
        .where(
            DrawingVerdict.state == "waiting",
            DrawingVerdict.decision_id.in_(select(PictureDecision.id).where(PictureDecision.asset_id == p.id)),
        )
        .values(state="replaced", answer="", updated=datetime.datetime.now(datetime.UTC))
        .execution_options(synchronize_session=False)
    )
    if decision.status not in ("approved", "rejected"):
        return
    job = db.scalars(
        select(DrawingJob)
        .where(DrawingJob.picture_id == p.id, DrawingJob.remote_id != "")
        .order_by(DrawingJob.id.desc())
        .limit(1)
    ).first()
    if job is not None:
        # The request id is made here, once per decision: however often it is sent, strata-agent knows it for the same.
        db.add(DrawingVerdict(decision_id=decision.id, job_id=job.id, request_id=uuid.uuid4().hex))


def _again(e: drawing.DrawingError) -> bool:
    # A strata-agent older than this route says "Not Found"; one that has it names the drawing it does not know.
    return e.status in PASSING or e.status >= 500 or (e.status == 404 and '"Not Found"' in str(e))


def deliver(db: Session, *, timeout_s: float = drawing.TIMEOUT_S) -> str:
    """Send every verdict that is waiting, oldest first; why some still wait, or "" when none does or drawing is not set
    up."""
    if not drawing.is_configured():
        return ""
    rows = db.execute(
        select(DrawingVerdict, PictureDecision, DrawingJob.remote_id, Picture.sha256)
        .join(PictureDecision, PictureDecision.id == DrawingVerdict.decision_id)
        .join(DrawingJob, DrawingJob.id == DrawingVerdict.job_id)
        .join(Picture, Picture.id == PictureDecision.asset_id)
        .where(DrawingVerdict.state == "waiting")
        .order_by(DrawingVerdict.id)
    ).all()
    todo: list[tuple[int, str, dict[str, Any]]] = []
    for v, d, remote_id, sha in rows:
        body = {
            "verdict": d.status,
            "reason": (d.reason or "other") if d.status == "rejected" else "",  # a rejection has to give one
            "note": d.note,
            "request_id": v.request_id,
            "svg_sha256": sha,
        }
        todo.append((v.id, remote_id, body))
    waiting = ""
    for verdict_id, remote_id, body in todo:
        # Asked again just before sending: while the ones before it went out, the person may have decided otherwise, or
        # another sender (the server, a command) may have sent it.
        state = db.scalar(select(DrawingVerdict.state).where(DrawingVerdict.id == verdict_id))
        db.commit()  # nothing is held open while strata-agent is asked
        if state != "waiting":
            continue
        try:
            drawing.http_transport("POST", f"/api/etch/drawings/{remote_id}/verdict", body, timeout_s=timeout_s)
        except drawing.DrawingError as e:
            if _again(e):
                waiting = str(e)
                _settle(db, verdict_id, "waiting", waiting)
                db.commit()
                if e.status == 0:
                    break  # nobody is there: do not wait out the timeout once per verdict
                continue
            log.warning("strata-agent refused the verdict on drawing %s: %s", remote_id, e)
            _settle(db, verdict_id, "refused", str(e))  # asking again would get the same answer
        else:
            _settle(db, verdict_id, "sent")
        db.commit()
    return waiting


def _settle(db: Session, verdict_id: int, state: str, answer: str = "") -> None:
    """Only a waiting verdict moves, so a second sender finishing late cannot undo what the first one learned."""
    db.execute(
        update(DrawingVerdict)
        .where(DrawingVerdict.id == verdict_id, DrawingVerdict.state == "waiting")
        .values(state=state, answer=answer[:400], updated=datetime.datetime.now(datetime.UTC))
    )


def sender(open_session: Callable[[], Session]) -> Callable[[], None]:
    """What the server's ticker runs. It opens no database until drawing is set up."""

    def run() -> None:
        if drawing.is_configured():
            with open_session() as db:
                deliver(db)

    return run
