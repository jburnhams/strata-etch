"""Drawing: Etch asks strata-agent to draw a concept's spec, and keeps what comes back as an unapproved candidate.

strata-agent owns the run (its `/api/etch/drawings` routes, enabled by its `etch-service.json`); Etch owns the job, the
picture and the review. A drawing runs on the two free models named in the settings (`author_model`,
`judge_model`) with a zero cost cap, unless a person asks for another author and a cost ceiling (`etch draw --author MODEL
--max-cost DOLLARS`, at most 1); nothing is drawn unless `agent_url` and both models are set. A returned drawing
is stored with `status="candidate"` and linked to the spec version it was drawn from; a person approves it in the
review queue. The call is asynchronous: `submit` returns at once and `refresh` collects the answer.

The HTTP step is a function (`Transport`) so tests, and a caller with another client, can replace it."""

import datetime
import hashlib
import json
import logging
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch import autoapprove, coded, picmatch, settings, tags
from etch.assets import resolve_concept
from etch.iconsets import refuse_icon_set
from etch.models import Concept, DrawingJob, Look, Picture, PictureSpecRecord
from etch.specs import described, put_picture

Transport = Callable[[str, str, dict[str, Any] | None], dict[str, Any]]
ACTIVE = ("submitted", "running")
TIMEOUT_S = 30


class DrawingError(ValueError):
    """Something a person can fix: drawing is off, the spec is missing, or strata-agent refused the request. `status` is
    strata-agent's HTTP status when it answered (502 for an answer that is not its own JSON), else 0."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class JobOut(ApiModel):
    id: int
    name: str
    look: str
    spec_version: int
    status: str
    failure: str
    picture_id: int | None
    remote_id: str
    cost_usd: float
    agent_run_id: int | None = None


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def is_configured() -> bool:
    return bool(settings.SETTINGS.get("agent_url") and os.environ.get("ETCH_AGENT_TOKEN"))


def http_transport(
    method: str, path: str, body: dict[str, Any] | None, *, timeout_s: float = TIMEOUT_S
) -> dict[str, Any]:
    """The real call: JSON in and out, the bearer token from ETCH_AGENT_TOKEN. DrawingError on any failure."""
    base = settings.SETTINGS.get("agent_url")
    token = os.environ.get("ETCH_AGENT_TOKEN", "")
    if not base:
        raise DrawingError("Drawing is off: set agent_url to the strata-agent service (etch set agent_url URL).")
    if not base.startswith(("http://", "https://")):
        raise DrawingError("agent_url must start with http:// or https://.")
    if not token:
        raise DrawingError("Set the ETCH_AGENT_TOKEN environment variable to strata-agent's Etch token.")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(  # noqa: S310 - the configured service, http(s) checked above
        base + path,
        data=data,
        method=method,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise DrawingError(f"strata-agent refused the request ({e.code}): {detail}", e.code) from e
    except json.JSONDecodeError as e:
        raise DrawingError(f"strata-agent answered something that is not JSON: {e}", 502) from e
    except (urllib.error.URLError, OSError) as e:
        raise DrawingError(f"Cannot reach strata-agent: {e}") from e


def _parts(db: Session, job: DrawingJob) -> tuple[Concept, Look, PictureSpecRecord]:
    concept, look, spec = (
        db.get(Concept, job.concept_id),
        db.get(Look, job.look_id),
        db.get(PictureSpecRecord, job.spec_id),
    )
    if concept is None or look is None or spec is None:
        raise KeyError(f"Drawing job {job.id} points at something that is gone.")  # foreign keys make this unreachable
    return concept, look, spec


def _out(db: Session, job: DrawingJob) -> JobOut:
    concept, look, spec = _parts(db, job)
    return JobOut(
        id=job.id,
        name=concept.name,
        look=look.name,
        spec_version=spec.version,
        status=job.status,
        failure=job.failure,
        picture_id=job.picture_id,
        remote_id=job.remote_id,
        cost_usd=job.cost_usd,
        agent_run_id=job.agent_run_id,
    )


SIMPLE_ELEMENTS, SIMPLE_LABELS = 5, 2
# A run's limits (never money: that is always 0). The defaults, 15 turns and 100 000 tokens in, ran out once every drawing
# was also judged on realism (2026-12-22: five of nine runs ended budget_exhausted).
MAX_COST_CEILING = 1.0  # dollars a person may allow one drawing (strata-agent refuses more)
MAX_TURNS = 50
MAX_TOKENS_IN = 500_000


def look_for(kind: str, body: dict[str, Any]) -> str:
    """The look to draw in when none is asked for. A picture of a thing is drawn child-vivid (the Noto-like look, however
    many parts it has); a diagram or map is child-vivid only when simple (at most 5 elements and 2 labels), else
    educational."""
    if kind == "illustration":
        return "child-vivid"
    elements = cast("list[object]", body.get("elements") or [])
    labels = cast("list[object]", body.get("labels") or [])
    simple = len(elements) <= SIMPLE_ELEMENTS and len(labels) <= SIMPLE_LABELS
    return "child-vivid" if simple else "educational"


def _is_drawn(db: Session, name: str) -> bool:
    concept = resolve_concept(db, name)
    stmt = select(PictureSpecRecord).where(PictureSpecRecord.concept_id == (concept.id if concept else 0))
    return any("drawn" in spec.body.get("canvas", {}) for spec in db.scalars(stmt))


def submit(
    db: Session,
    name: str,
    *,
    look: str | None = None,
    spec_version: int | None = None,
    author: str | None = None,
    max_cost: float = 0,
    transport: Transport | None = None,
) -> JobOut:
    """Ask strata-agent to draw `name` from its latest (or the given) spec version in `look` (default: by the concept's kind and the spec's size, see look_for).
    DrawingError, with the sentence to show, when the models are not chosen, the concept or spec is missing, a drawing of
    the same spec and look is still under way, or strata-agent refuses."""
    transport = transport or http_transport
    # A spec that describes more than the name ("triangle" with labelled corners) is still left for a model to draw.
    if (coded.detect(name.removeprefix("diagram:")) and not described(db, name, spec_version)) or (
        name.startswith("diagram:") and _is_drawn(db, name)
    ):
        raise DrawingError(f"Etch draws {name!r} from code (etch drawn), so no model is asked.")
    author, judge = author or settings.SETTINGS.get("author_model"), settings.SETTINGS.get("judge_model")
    if not 0 <= max_cost <= MAX_COST_CEILING:
        raise DrawingError(f"The cost ceiling must be between 0 and {MAX_COST_CEILING} dollars.")
    if not author or not judge:
        raise DrawingError("Choose the free models first: etch set author_model ID, and etch set judge_model ID.")
    concept = resolve_concept(db, name)
    if concept is None:
        raise DrawingError(f"There is no concept called {name!r}.")
    stmt = select(PictureSpecRecord).where(PictureSpecRecord.concept_id == concept.id)
    if spec_version is not None:
        stmt = stmt.where(PictureSpecRecord.version == spec_version)
    spec = db.scalars(stmt.order_by(PictureSpecRecord.version.desc()).limit(1)).first()
    if spec is None:
        raise DrawingError(f"{concept.name!r} has no spec to draw from; save one first.")
    look_name = look or look_for(concept.kind, spec.body)
    look_row = db.scalar(select(Look).where(Look.name == look_name))
    if look_row is None and not look:  # the chosen look is not registered here yet: use the default look
        look_name = settings.default_look()
        look_row = db.scalar(select(Look).where(Look.name == look_name))
    if look_row is None:
        raise DrawingError(f"There is no look called {look_name!r}.")
    try:
        refuse_icon_set(look_row.name)  # before asking: a drawing filed there would be credited to the set's authors
    except ValueError as e:
        raise DrawingError(str(e)) from e
    same = [DrawingJob.spec_id == spec.id, DrawingJob.look_id == look_row.id]
    if db.scalar(select(DrawingJob.id).where(*same, DrawingJob.status.in_(ACTIVE)).limit(1)):
        raise DrawingError(
            "A drawing of this spec in this look is already under way; collect it with etch jobs --refresh."
        )
    picture = {k: v for k, v in spec.body.items() if k != "first_scene"}
    first_scene = _first_scene(db, str(spec.body.get("first_scene") or "").strip(), look_row.id)
    n = db.scalar(select(func.count()).select_from(DrawingJob).where(*same)) or 0
    job = DrawingJob(
        concept_id=concept.id,
        spec_id=spec.id,
        look_id=look_row.id,
        idempotency_key=f"etch-{concept.id}-{spec.id}-{look_row.id}-{n + 1}",
        author_model=author,
        judge_model=judge,
        max_cost_usd=max_cost,
    )
    db.add(job)
    db.flush()
    body = {
        "version": 1,
        "external_id": str(job.id),
        "target": concept.name,
        "idempotency_key": job.idempotency_key,
        "definition": {"version": spec.version, "key": concept.name, "picture": picture},
        "models": {"author": author, "judge": judge},
        "budget": {"max_cost_usd": max_cost, "max_turns": MAX_TURNS, "max_tokens_in": MAX_TOKENS_IN},
        "look": {"name": look_row.name, "title": look_row.title, "licence": look_row.licence},
    }
    if first_scene:
        body["first_scene_svg"] = first_scene
    try:
        answer = transport("POST", "/api/etch/drawings", body)
    except DrawingError:
        db.rollback()
        raise
    job.remote_id = str(answer.get("id", ""))
    job.status = "running" if job.remote_id else "failed"
    job.failure = "" if job.remote_id else "strata-agent gave no run id."
    db.commit()
    return _out(db, job)


def _first_scene(db: Session, wanted: str, look_id: int) -> str:
    """The SVG of the picture a later scene must match: the one with that handle, or the named concept's in this look,
    an approved one first, else its latest candidate (a story is often drawn before anyone has reviewed it)."""
    if not wanted:
        return ""
    stmt = select(Picture).where(Picture.status != "rejected")
    if wanted.startswith("#") and wanted[1:].isdigit():
        stmt = stmt.where(Picture.id == int(wanted[1:]))
    elif concept := resolve_concept(db, wanted):
        stmt = stmt.where(Picture.concept_id == concept.id, Picture.look_id == look_id)
    else:
        raise DrawingError(f"There is no concept called {wanted!r} to match.")
    found = db.scalars(stmt.order_by((Picture.status == "approved").desc(), Picture.id.desc()).limit(1)).first()
    if found is None:
        raise DrawingError(f"There is no picture of {wanted!r} to match yet; draw that one first.")
    return found.svg


def refresh(db: Session, job_id: int, *, transport: Transport | None = None) -> JobOut:
    """Ask strata-agent how a drawing is going. A finished one is stored as a candidate picture, linked to its spec, and
    handed back as consumed; a failed or cancelled one is recorded. KeyError (a 404) when there is no such job."""
    transport = transport or http_transport
    job = db.get(DrawingJob, job_id)
    if job is None:
        raise KeyError(f"There is no drawing job {job_id}.")
    if job.status not in ACTIVE:
        return _out(db, job)
    status = transport("GET", f"/api/etch/drawings/{job.remote_id}", None)
    job.cost_usd = float(status.get("cost_usd", 0) or 0)
    run = status.get("agent_run_id")
    if isinstance(run, int):
        job.agent_run_id = run
    state = status.get("status")
    if state in ("failed", "cancelled"):
        job.status = state
        job.failure = str(status.get("failure_detail") or status.get("failure_code") or state)[:400]
    elif state == "succeeded":
        _store(db, job, status.get("candidate"), transport)
    job.updated = _now()
    db.commit()
    return _out(db, job)


def _store(db: Session, job: DrawingJob, candidate: dict[str, Any] | None, transport: Transport) -> None:
    if not candidate:
        job.status, job.failure = "failed", "strata-agent says the run succeeded but gave no drawing."
        return
    if job.cost_usd > job.max_cost_usd:
        job.status, job.failure = (
            "failed",
            f"The run cost ${job.cost_usd:.4f}, over its ${job.max_cost_usd:.2f} ceiling (a drawing costs nothing unless a person asked for more).",
        )
        return
    svg = str(candidate.get("svg", ""))
    sha = hashlib.sha256(svg.encode("utf-8")).hexdigest()
    if sha != candidate.get("svg_sha256"):
        job.status, job.failure = "failed", "The drawing's hash does not match its SVG; it was not kept."
        return
    concept, look, spec = _parts(db, job)
    picture: Picture = put_picture(
        db,
        concept.name,
        look.name,
        svg,
        origin="generated",
        source_ref=f"strata-agent:{job.remote_id}",
        status="candidate",
        spec_version=spec.version,
    )
    job.picture_id = picture.id
    job.status = "stored"
    db.commit()  # the picture is kept before the hand-back, so a failed hand-back never loses or duplicates it
    _check(db, picture.id)
    _parts_drawn(db, picture.id, picture.svg)
    try:
        transport(
            "POST",
            f"/api/etch/drawings/{job.remote_id}/consume",
            {"picture_id": str(picture.id), "candidate_id": int(candidate.get("version", 1)), "svg_sha256": sha},
        )
    except DrawingError as e:
        job.failure = f"Stored as picture #{picture.id}, but strata-agent did not take the receipt: {e}"[:400]


def _parts_drawn(db: Session, picture_id: int, svg: str) -> None:
    """Propose the moving parts the agent marked as it drew, for a person to approve. Best effort, like `_check`."""
    try:
        found = tags.declared(svg)
        if found:
            saved = tags.propose(db, picture_id, tags.TagsIn(tags=found, source="drawing agent"))
            autoapprove.moving_parts(db, only=saved.id)
    except Exception:
        logging.getLogger(__name__).warning("could not read the parts of picture %s", picture_id, exc_info=True)
        db.rollback()


def _check(db: Session, picture_id: int) -> None:
    """Match the new candidate against the library for the review, when the library has been embedded. Best effort: the
    drawing is already kept, and `etch check` can do it later, so a missing service or build is not a failure."""
    if not picmatch.built(db):
        return
    try:
        picmatch.build(db)
        picmatch.check(db, picture_id)
    except Exception:
        logging.getLogger(__name__).warning("could not check picture %s against the library", picture_id, exc_info=True)
        db.rollback()


def cancel(db: Session, job_id: int, *, transport: Transport | None = None) -> JobOut:
    """Stop a drawing that is under way. KeyError (a 404) when there is no such job."""
    transport = transport or http_transport
    job = db.get(DrawingJob, job_id)
    if job is None:
        raise KeyError(f"There is no drawing job {job_id}.")
    if job.status in ACTIVE:
        transport("POST", f"/api/etch/drawings/{job.remote_id}/cancel", {})
        job.status, job.updated = "cancelled", _now()
        db.commit()
    return _out(db, job)


def under_way(db: Session) -> list[int]:
    """Every drawing not yet finished, newest first: all of them, however many newer ones there are."""
    return list(db.scalars(select(DrawingJob.id).where(DrawingJob.status.in_(ACTIVE)).order_by(DrawingJob.id.desc())))


def jobs(db: Session, limit: int = 50) -> list[JobOut]:
    """Drawing jobs, newest first."""
    return [_out(db, j) for j in db.scalars(select(DrawingJob).order_by(DrawingJob.id.desc()).limit(limit))]
