"""The HTTP routes for 3D models, beside the pictures'. They are strata-threedee's, unchanged, with two differences an
app porting from it sees: the metadata by id is at `.../model/meta` (the pictures have `.../meta`), and a model's id is
its asset id, the old number being kept as `legacy_id` and answered at `/from-threedee/`.

    GET  /api/models?q=&category=&pack=&status=&after=&limit=   one page of the models (a Page: items, next)
    GET  /api/models/facets                 counts and packs, for the filters
    GET  /api/models/{id}                   one model, with its maker, licence, size and levels of detail
    GET  /api/models/{id}/candidates        every model of the same thing, to compare
    GET  /api/compare                       the things with more than one model
    GET  /api/models/{id}/model.glb         its file      (an id always means the same bytes, so both are kept for good)
    GET  /api/models/{id}/still.png?look=   its picture: standard (the thumbnail), toon, flat or realistic
    POST /api/v1/models {name, variant, category, source, key, glb}   a model an authoring run made, to be judged
    POST /api/models/{id}/decision {action, note}   approve, reject or reopen it, or prefer it for its name
    PUT  /api/models/{id}/parts            what can be recoloured: parts naming materials of its file
    GET  /api/models/{id}/export?format=md2&kind=&name=&skin=&height=   a zip of it in another format

For the other apps, by name (404 when there is none, so the caller can use a picture instead):

    GET  /api/v1/models/{name}/meta | model.glb | still.png | export   ?variant=
    GET  /api/v1/match?name=&limit=                        things with a model nearest a name; [] when none
    GET  /api/v1/concepts/{id}/model/meta | model.glb | still.png      by strata-taxonomy's concept id
    GET  /api/v1/instances/{id}/model/meta | model.glb | still.png     one exact model

    The lamplit look (`solid/lamplit.py`): still.png?look=lamplit&size=&yaw=&pitch=&action=&at=
    GET  /api/models/{id}/frames?action=&frames=&size=&yaw=&pitch=      what a move's sheet holds
    GET  /api/models/{id}/sheet.png | frames/{n}.png (same query)       all frames on one sheet, or one
    Each of these is also under /api/v1/models/{name}/. One not yet drawn answers 202; ask again.

A model's file, still and export also take `detail=full`, `medium` or `low`. Every `model.glb` route also takes `?colour=red&colour.<part>=green` (`etch.colours`); stills and exports are as made.
With none asked for, a file is sent medium
(it is for a web viewer), and a still or an export is made from the full model."""

from collections.abc import Callable
from typing import Annotated, Any, Literal, cast

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import Base64Bytes, BaseModel, Field
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from strata_python.colours import ColourRequest, Part
from strata_python.contracts import ApiModel, Page
from strata_python.db.web import DbSession
from strata_python.model3d import still as thumbs
from strata_python.model3d.detail import Level
from strata_python.model3d.export import Options
from strata_python.model3d.quake2 import Kind

from etch import colours
from etch.models import Model
from etch.solid import export, importer, lamplit, library

FOREVER = "public, max-age=31536000, immutable"  # a model's id never comes to mean other bytes
BY_NAME = "public, max-age=300"  # a name's answer can change when a person prefers another model
GLB, PNG, ZIP = "model/gltf-binary", "image/png", "application/zip"


def _binary(media_type: str) -> dict[int | str, dict[str, Any]]:
    return {200: {"content": {media_type: {"schema": {"type": "string", "format": "binary"}}}}}


class ModelDecisionIn(BaseModel):
    action: library.Action
    note: str = ""


class ModelSubmitIn(BaseModel):
    name: importer.Name
    variant: str = Field(default="", max_length=60)
    category: importer.Name = "object"
    source: str = Field(min_length=1, max_length=300)  # who made it, shown on its page
    key: str = Field(min_length=1, max_length=160)  # the run that made it: sending it again changes nothing
    glb: Base64Bytes = Field(max_length=40_000_000)


class ModelSubmitted(ApiModel):
    id: int


def _zipped(s: Session, model_id: int, format: str, options: Options, level: Level) -> Response:
    out = export.of_model(s, model_id, format, options, level)
    name = options.name or export.slug(library.detail(s, model_id).name)
    # The kind, not the format: this name wins over the page's `download`, and a player and a monster must not collide.
    suffix = options.kind if format == "md2" else format
    headers = {"Content-Disposition": f'attachment; filename="{name}-{suffix}.zip"'}
    return Response(out.zip(), media_type=ZIP, headers=headers)


def _asked(http: Request, colour: str | None) -> ColourRequest:
    # `colour` is in each signature for the API's schema; `colour.<part>` cannot be, so both are read from the query.
    return colours.request({**http.query_params, **({"colour": colour} if colour else {})})


def _glb(s: Session, model_id: int, detail: Level | None, cache: str, asked: ColourRequest) -> Response:
    """The model's file, painted as asked. A painted one is never kept for good: its parts can be declared again."""
    m = s.get_one(Model, model_id)
    path = library.web_glb_path(m.sha256, detail)
    if not asked.asked():
        return FileResponse(path, media_type=GLB, headers={"Cache-Control": cache})
    with open(path, "rb") as f:
        body, key = colours.paint_model(m, f.read(), asked)
    return Response(body, media_type=GLB, headers={"Cache-Control": BY_NAME, "X-Etch-Colours": key})


def _named_glb(s: Session, model_id: int, detail: Level | None, asked: ColourRequest) -> Response:
    if asked.asked():
        model_id = colours.model_that_can(s, model_id, asked).id
    return _glb(s, model_id, detail, BY_NAME, asked)


def _still(sha256: str, look: thumbs.Look, size: int | None, detail: Level, cache: str) -> FileResponse:
    path = library.still_path(sha256, look, size, detail)
    return FileResponse(path, media_type=PNG, headers={"Cache-Control": cache})


Look = Literal[thumbs.Look, "lamplit"]
waiting: dict[int | str, dict[str, Any]] = {202: {"model": lamplit.Drawing}}


def _png(path: str, cache: str) -> FileResponse:
    return FileResponse(path, media_type=PNG, headers={"Cache-Control": cache})


def _or_wait(s: Session, a: lamplit.Ask, ready: Callable[[], Response]) -> Response:
    """The answer once it is drawn; until then a 202 that says it is on its way. Ask again for the same URL."""
    job = lamplit.ready_or_queued(cast("Engine", s.get_bind()), a)
    if job is None:
        return ready()
    headers = {"Cache-Control": "no-store", "Retry-After": "10"}
    return JSONResponse(job.model_dump(mode="json"), status_code=202, headers=headers)


def _move(
    sha: str,
    size: int | None,
    yaw: float | None,
    pitch: float | None,
    action: str,
    frames: int,
    detail: Level,
) -> lamplit.Ask:
    if frames < 1:
        raise ValueError(f"A move is drawn in 1 to {lamplit.MAX_FRAMES} frames; not {frames}.")
    return lamplit.ask(sha, size, yaw, pitch, action, frames=frames, level=detail)


def _frame(s: Session, a: lamplit.Ask, n: int, cache: str) -> Response:
    if not 0 <= n < a.frames:
        raise KeyError(f"The frames are 0 to {a.frames - 1}; not {n}.")
    return _or_wait(s, a, lambda: _png(lamplit.frame_path(a, n), cache))


def _a_still(
    s: Session,
    sha: str,
    look: Look,
    size: int | None,
    detail: Level,
    cache: str,
    yaw: float | None,
    pitch: float | None,
    action: str,
    at: float,
) -> Response:
    if look == "lamplit":
        a = lamplit.ask(sha, size, yaw, pitch, action, at, level=detail)
        return _or_wait(s, a, lambda: _png(lamplit.frame_path(a), cache))
    if yaw is not None or pitch is not None or action or at:
        raise ValueError("Only the lamplit look takes yaw, pitch, action or at.")
    return _png(library.still_path(sha, look, size, detail), cache)


def add_models(app: FastAPI) -> None:
    @app.get("/api/models")
    def get_models(
        s: DbSession,
        q: str = "",
        category: str = "",
        pack: str = "",
        status: library.Status = "approved",
        after: int | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 60,
    ) -> Page[library.ModelSummary]:
        return library.page(s, q, category, pack, status, after, limit)

    @app.get("/api/models/facets")
    def get_model_facets(s: DbSession) -> library.ModelFacets:
        return library.facets(s)

    @app.get("/api/compare")
    def get_compare(s: DbSession) -> list[library.Contested]:
        return library.contested(s)

    @app.get("/api/models/{model_id}/candidates")
    def get_candidates(model_id: int, s: DbSession) -> list[library.Candidate]:
        return library.candidates(s, model_id)

    @app.get("/api/models/{model_id}")
    def get_model(model_id: int, s: DbSession) -> library.ModelDetail:
        return library.detail(s, model_id)

    @app.get("/api/models/{model_id}/model.glb", response_class=FileResponse, responses=_binary(GLB))
    def get_model_glb(
        model_id: int, http: Request, s: DbSession, detail: Level | None = None, colour: str | None = None
    ) -> Response:
        library.sha_of(s, model_id)  # a 404 before anything else
        return _glb(s, model_id, detail, FOREVER, _asked(http, colour))

    @app.put("/api/models/{model_id}/parts")
    def put_model_parts(model_id: int, parts: list[Part], s: DbSession) -> list[Part]:
        colours.of_kind(s, model_id, "model")
        return colours.set_parts(s, model_id, parts)

    @app.get("/api/models/{model_id}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_model_still(
        model_id: int,
        s: DbSession,
        look: Look = "standard",
        size: int | None = None,
        detail: Level = "full",
        yaw: float | None = None,
        pitch: float | None = None,
        action: str = "",
        at: float = 0.0,
    ) -> Response:
        sha = library.sha_of(s, model_id)
        return _a_still(s, sha, look, size, detail, FOREVER, yaw, pitch, action, at)

    @app.get("/api/models/{model_id}/frames", response_model=lamplit.Sheet, responses=waiting)
    def get_frames(
        model_id: int,
        s: DbSession,
        action: str,
        frames: int = 8,
        size: int | None = None,
        yaw: float | None = None,
        pitch: float | None = None,
        detail: Level = "full",
    ) -> Response:
        a = _move(library.sha_of(s, model_id), size, yaw, pitch, action, frames, detail)
        return _or_wait(s, a, lambda: JSONResponse(lamplit.sheet(a).model_dump(mode="json")))

    @app.get("/api/models/{model_id}/sheet.png", response_class=Response, responses={**_binary(PNG), **waiting})
    def get_sheet(
        model_id: int,
        s: DbSession,
        action: str,
        frames: int = 8,
        size: int | None = None,
        yaw: float | None = None,
        pitch: float | None = None,
        detail: Level = "full",
    ) -> Response:
        a = _move(library.sha_of(s, model_id), size, yaw, pitch, action, frames, detail)
        return _or_wait(s, a, lambda: _png(lamplit.sheet_path(a), FOREVER))

    @app.get("/api/models/{model_id}/frames/{n}.png", response_class=Response, responses={**_binary(PNG), **waiting})
    def get_frame(
        model_id: int,
        n: int,
        s: DbSession,
        action: str,
        frames: int = 8,
        size: int | None = None,
        yaw: float | None = None,
        pitch: float | None = None,
        detail: Level = "full",
    ) -> Response:
        a = _move(library.sha_of(s, model_id), size, yaw, pitch, action, frames, detail)
        return _frame(s, a, n, FOREVER)

    @app.post("/api/v1/models")
    def post_model(b: ModelSubmitIn, s: DbSession) -> ModelSubmitted:
        data = b.model_dump(exclude={"glb"})
        return ModelSubmitted(id=importer.submit(s, glb=b.glb, **data))

    @app.post("/api/models/{model_id}/decision")
    def post_decision(model_id: int, b: ModelDecisionIn, s: DbSession) -> library.ModelDetail:
        return library.decide(s, model_id, b.action, b.note)

    @app.get("/api/models/{model_id}/export", response_class=Response, responses=_binary(ZIP))
    def get_export(
        model_id: int,
        s: DbSession,
        format: str = "md2",
        kind: Kind = "model",
        name: str = "",
        skin: str = "skin",
        height: float | None = None,
        detail: Level = "full",
    ) -> Response:
        return _zipped(s, model_id, format, Options(name=name, kind=kind, skin=skin, height=height), detail)

    @app.get("/api/v1/models/{name}/export", response_class=Response, responses=_binary(ZIP))
    def get_named_export(
        name: str,
        s: DbSession,
        variant: str = "",
        format: str = "md2",
        kind: Kind = "model",
        skin: str = "skin",
        height: float | None = None,
        detail: Level = "full",
    ) -> Response:
        m = library.find(s, name, variant)
        return _zipped(s, m.id, format, Options(name="", kind=kind, skin=skin, height=height), detail)

    @app.get("/api/v1/models/{name}/meta")
    def get_named(name: str, s: DbSession, variant: str = "") -> library.ModelDetail:
        return library.find(s, name, variant)

    @app.get("/api/v1/models/{name}/model.glb", response_class=FileResponse, responses=_binary(GLB))
    def get_named_file(
        name: str,
        http: Request,
        s: DbSession,
        variant: str = "",
        detail: Level | None = None,
        colour: str | None = None,
    ) -> Response:
        return _named_glb(s, library.find(s, name, variant).id, detail, _asked(http, colour))

    @app.get("/api/v1/models/{name}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_named_still(
        name: str,
        s: DbSession,
        variant: str = "",
        look: Look = "standard",
        size: int | None = None,
        detail: Level = "full",
        yaw: float | None = None,
        pitch: float | None = None,
        action: str = "",
        at: float = 0.0,
    ) -> Response:
        sha = library.find(s, name, variant).sha256
        return _a_still(s, sha, look, size, detail, BY_NAME, yaw, pitch, action, at)

    @app.get("/api/v1/models/{name}/frames", response_model=lamplit.Sheet, responses=waiting)
    def get_named_frames(
        name: str,
        s: DbSession,
        action: str,
        variant: str = "",
        frames: int = 8,
        size: int | None = None,
        yaw: float | None = None,
        pitch: float | None = None,
        detail: Level = "full",
    ) -> Response:
        a = _move(library.find(s, name, variant).sha256, size, yaw, pitch, action, frames, detail)
        return _or_wait(s, a, lambda: JSONResponse(lamplit.sheet(a).model_dump(mode="json")))

    @app.get("/api/v1/models/{name}/sheet.png", response_class=Response, responses={**_binary(PNG), **waiting})
    def get_named_sheet(
        name: str,
        s: DbSession,
        action: str,
        variant: str = "",
        frames: int = 8,
        size: int | None = None,
        yaw: float | None = None,
        pitch: float | None = None,
        detail: Level = "full",
    ) -> Response:
        a = _move(library.find(s, name, variant).sha256, size, yaw, pitch, action, frames, detail)
        return _or_wait(s, a, lambda: _png(lamplit.sheet_path(a), BY_NAME))

    @app.get("/api/v1/models/{name}/frames/{n}.png", response_class=Response, responses={**_binary(PNG), **waiting})
    def get_named_frame(
        name: str,
        n: int,
        s: DbSession,
        action: str,
        variant: str = "",
        frames: int = 8,
        size: int | None = None,
        yaw: float | None = None,
        pitch: float | None = None,
        detail: Level = "full",
    ) -> Response:
        a = _move(library.find(s, name, variant).sha256, size, yaw, pitch, action, frames, detail)
        return _frame(s, a, n, BY_NAME)

    @app.get("/api/v1/match")
    def get_match(
        s: DbSession,
        name: Annotated[str, Query(max_length=120)],
        limit: Annotated[int, Query(ge=1, le=20)] = 5,
    ) -> list[library.ModelMatch]:
        return library.match(s, name, limit)

    @app.get("/api/v1/concepts/{concept_id}/model/meta")
    def get_model_concept_meta(concept_id: int, s: DbSession, variant: str = "") -> library.ModelDetail:
        return library.of_concept(s, concept_id, variant)

    @app.get("/api/v1/concepts/{concept_id}/model.glb", response_class=FileResponse, responses=_binary(GLB))
    def get_concept_file(
        concept_id: int,
        http: Request,
        s: DbSession,
        variant: str = "",
        detail: Level | None = None,
        colour: str | None = None,
    ) -> Response:
        model_id = library.of_concept(s, concept_id, variant).id
        return _named_glb(s, model_id, detail, _asked(http, colour))

    @app.get("/api/v1/concepts/{concept_id}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_concept_still(
        concept_id: int,
        s: DbSession,
        variant: str = "",
        look: thumbs.Look = "standard",
        size: int | None = None,
        detail: Level = "full",
    ) -> FileResponse:
        return _still(library.of_concept(s, concept_id, variant).sha256, look, size, detail, BY_NAME)

    @app.get("/api/v1/instances/{model_id}/model/meta")
    def get_model_instance_meta(model_id: int, s: DbSession) -> library.ModelDetail:
        return library.instance(s, model_id)

    @app.get("/api/v1/instances/{model_id}/model.glb", response_class=FileResponse, responses=_binary(GLB))
    def get_instance_file(
        model_id: int, http: Request, s: DbSession, detail: Level | None = None, colour: str | None = None
    ) -> Response:
        library.instance(s, model_id)
        return _glb(s, model_id, detail, FOREVER, _asked(http, colour))

    @app.get("/api/v1/instances/{model_id}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_instance_still(
        model_id: int,
        s: DbSession,
        look: thumbs.Look = "standard",
        size: int | None = None,
        detail: Level = "full",
    ) -> FileResponse:
        return _still(library.instance(s, model_id).sha256, look, size, detail, FOREVER)
