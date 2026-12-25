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
    POST /api/models/{id}/decision {action, note}   approve, reject or reopen it, or prefer it for its name
    GET  /api/sounds/{id}.wav               a sound of a model's thing (the model's record lists them)
    GET  /api/models/{id}/export?format=md2&kind=&name=&skin=&height=   a zip of it in another format

For the other apps, by name (404 when there is none, so the caller can use a picture instead):

    GET  /api/v1/models/{name}/meta | model.glb | still.png | export   ?variant=
    GET  /api/v1/match?name=&limit=                        things with a model nearest a name; [] when none
    GET  /api/v1/concepts/{id}/model/meta | model.glb | still.png      by strata-taxonomy's concept id
    GET  /api/v1/instances/{id}/model/meta | model.glb | still.png     one exact model

A model's file, still and export also take `detail=full`, `medium` or `low`. With none asked for, a file is sent medium
(it is for a web viewer), and a still or an export is made from the full model."""

from typing import Annotated, Any

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from strata_python.contracts import Page
from strata_python.db.web import DbSession
from strata_python.model3d import still as thumbs
from strata_python.model3d.detail import Level
from strata_python.model3d.export import Options
from strata_python.model3d.quake2 import Kind

from etch.solid import export, library, sounds

FOREVER = "public, max-age=31536000, immutable"  # a model's id never comes to mean other bytes
BY_NAME = "public, max-age=300"  # a name's answer can change when a person prefers another model
GLB, PNG, ZIP, WAV = "model/gltf-binary", "image/png", "application/zip", "audio/wav"


def _binary(media_type: str) -> dict[int | str, dict[str, Any]]:
    return {200: {"content": {media_type: {"schema": {"type": "string", "format": "binary"}}}}}


class ModelDecisionIn(BaseModel):
    action: library.Action
    note: str = ""


def _zipped(s: Session, model_id: int, format: str, options: Options, level: Level) -> Response:
    out = export.of_model(s, model_id, format, options, level)
    name = options.name or export.slug(library.detail(s, model_id).name)
    # The kind, not the format: this name wins over the page's `download`, and a player and a monster must not collide.
    suffix = options.kind if format == "md2" else format
    headers = {"Content-Disposition": f'attachment; filename="{name}-{suffix}.zip"'}
    return Response(out.zip(), media_type=ZIP, headers=headers)


def _glb(sha256: str, detail: Level | None, cache: str) -> FileResponse:
    return FileResponse(library.web_glb_path(sha256, detail), media_type=GLB, headers={"Cache-Control": cache})


def _still(sha256: str, look: thumbs.Look, size: int | None, detail: Level, cache: str) -> FileResponse:
    path = library.still_path(sha256, look, size, detail)
    return FileResponse(path, media_type=PNG, headers={"Cache-Control": cache})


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
    def get_model_glb(model_id: int, s: DbSession, detail: Level | None = None) -> FileResponse:
        path = library.web_glb_path(library.sha_of(s, model_id), detail)
        return FileResponse(path, media_type=GLB, headers={"Cache-Control": FOREVER})

    @app.get("/api/models/{model_id}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_model_still(
        model_id: int,
        s: DbSession,
        look: thumbs.Look = "standard",
        size: int | None = None,
        detail: Level = "full",
    ) -> FileResponse:
        path = library.still_path(library.sha_of(s, model_id), look, size, detail)
        return FileResponse(path, media_type=PNG, headers={"Cache-Control": FOREVER})

    @app.get("/api/sounds/{sound_id}.wav", response_class=FileResponse, responses=_binary(WAV))
    def get_sound(sound_id: int, s: DbSession) -> FileResponse:
        return FileResponse(sounds.path(s, sound_id), media_type=WAV)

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
    def get_named_file(name: str, s: DbSession, variant: str = "", detail: Level | None = None) -> FileResponse:
        path = library.web_glb_path(library.find(s, name, variant).sha256, detail)
        return FileResponse(path, media_type=GLB, headers={"Cache-Control": BY_NAME})

    @app.get("/api/v1/models/{name}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_named_still(
        name: str,
        s: DbSession,
        variant: str = "",
        look: thumbs.Look = "standard",
        size: int | None = None,
        detail: Level = "full",
    ) -> FileResponse:
        path = library.still_path(library.find(s, name, variant).sha256, look, size, detail)
        return FileResponse(path, media_type=PNG, headers={"Cache-Control": BY_NAME})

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
    def get_concept_file(concept_id: int, s: DbSession, variant: str = "", detail: Level | None = None) -> FileResponse:
        return _glb(library.of_concept(s, concept_id, variant).sha256, detail, BY_NAME)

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
    def get_instance_file(model_id: int, s: DbSession, detail: Level | None = None) -> FileResponse:
        return _glb(library.instance(s, model_id).sha256, detail, FOREVER)

    @app.get("/api/v1/instances/{model_id}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_instance_still(
        model_id: int,
        s: DbSession,
        look: thumbs.Look = "standard",
        size: int | None = None,
        detail: Level = "full",
    ) -> FileResponse:
        return _still(library.instance(s, model_id).sha256, look, size, detail, FOREVER)
