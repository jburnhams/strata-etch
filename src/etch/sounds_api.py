"""HTTP routes for the sounds library, review workflow, sound requests and public `/api/v1/` sound contract.

Operator routes:
    GET    /api/sounds/actions
    GET    /api/sounds?q=&action=&family=&category=&status=&asset_id=&after=&limit=
    GET    /api/sounds/facets
    POST   /api/sounds
    GET    /api/sounds/{id}
    GET    /api/sounds/{id}.wav
    GET    /api/sounds/{id}/decisions
    POST   /api/sounds/{id}/approve | /reject | /reopen | /prefer
    PUT    /api/sounds/{id}/tags
    DELETE /api/sounds/{id}
    GET    /api/sound-requests
    POST   /api/sound-requests
    DELETE /api/sound-requests/{id}

Public `/api/v1/` contract:
    GET    /api/v1/sound-actions
    GET    /api/v1/sounds?name=&action=&asset_id=&clip=&tag=
    GET    /api/v1/sounds/best.wav?name=&action=&asset_id=&clip=&tag=
    GET    /api/v1/sounds/{id}/meta
    GET    /api/v1/sounds/{id}.wav
    GET    /api/v1/concepts/{concept_id}/sounds?action=&asset_id=&clip=&tag=
    GET    /api/v1/assets/{asset_id}/sounds?action=&clip=&tag=&include_concept=
    POST   /api/v1/sound-requests"""

import base64
import binascii
from typing import Annotated, Any

from fastapi import FastAPI, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from strata_python.contracts import Page
from strata_python.db.web import DbSession

from etch import sounds, verdicts, words

WAV = "audio/wav"
FOREVER = "public, max-age=31536000, immutable"
BY_NAME = "public, max-age=300"


def _binary(media_type: str) -> dict[int | str, dict[str, Any]]:
    return {200: {"content": {media_type: {"schema": {"type": "string", "format": "binary"}}}}}


class SoundIn(BaseModel):
    wav_base64: str
    action: str
    source: str
    licence: str
    name: str = ""
    concept_id: int | None = None
    at: float = 0.0
    asset_id: int | None = None
    clip: str = ""
    tags: list[str] = []
    origin: str = "imported"
    source_ref: str = ""
    approve: bool = False


class SoundDecisionNoteIn(BaseModel):
    note: str = ""


class SoundRejectIn(BaseModel):
    reason: verdicts.Reason = ""
    note: str = ""


class SoundTagsIn(BaseModel):
    tags: list[str]


class SoundRequestIn(BaseModel):
    name: str
    action: str
    asset_id: int | None = None
    clip: str = ""
    tags: list[str] = []
    note: str = ""


def _wav_response(path: str, sha256: str, cache: str, sound_id: int | None = None) -> FileResponse:
    headers = {"Cache-Control": cache, "X-Etch-Sha256": sha256}
    if sound_id is not None:
        headers["X-Etch-Sound-Id"] = str(sound_id)
    return FileResponse(path, media_type=WAV, headers=headers)


def _decode_wav(encoded: str) -> bytes:
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("wav_base64 is not valid base64 data.") from exc
    if not data:
        raise ValueError("wav_base64 is empty.")
    return data


def add_sounds(app: FastAPI) -> None:
    # Literal paths before /{sound_id} so FastAPI never parses "actions", "facets" or "best" as ints.
    @app.get("/api/sounds/actions")
    def get_sound_actions(family: str = "") -> list[words.SoundAction]:
        items = words.sound_actions()
        return [a for a in items if not family or a.family == family]

    @app.get("/api/sounds/facets")
    def get_sound_facets(s: DbSession) -> sounds.SoundFacets:
        return sounds.facets(s)

    @app.get("/api/sounds")
    def get_sounds(
        s: DbSession,
        q: str = "",
        action: str = "",
        family: str = "",
        category: str = "",
        status: str | None = "approved",
        asset_id: int | None = None,
        after: int | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 60,
    ) -> Page[sounds.SoundSummary]:
        return sounds.page(
            s,
            q,
            action=action,
            family=family,
            category=category,
            status=status,
            asset_id=asset_id,
            after=after,
            limit=limit,
        )

    @app.post("/api/sounds")
    def post_sound(b: SoundIn, s: DbSession) -> sounds.SoundDetail:
        data = _decode_wav(b.wav_base64)
        status = "approved" if b.approve else "candidate"
        if b.concept_id is not None:
            row = sounds.add(
                s,
                b.concept_id,
                b.action,
                data,
                b.source,
                b.licence,
                at=b.at,
                asset_id=b.asset_id,
                clip=b.clip,
                tags=b.tags,
                origin=b.origin,
                source_ref=b.source_ref,
                status=status,
                record_decision=b.approve,
            )
        else:
            row = sounds.add_by_name(
                s,
                b.name,
                b.action,
                data,
                b.source,
                b.licence,
                at=b.at,
                asset_id=b.asset_id,
                clip=b.clip,
                tags=b.tags,
                origin=b.origin,
                source_ref=b.source_ref,
                status=status,
                record_decision=b.approve,
            )
        s.commit()
        return sounds.detail(s, row.id)

    @app.get("/api/sounds/{sound_id}.wav", response_class=FileResponse, responses=_binary(WAV))
    def get_sound_wav(sound_id: int, s: DbSession) -> FileResponse:
        return _wav_response(sounds.path(s, sound_id), sounds.sha_of(s, sound_id), FOREVER, sound_id)

    @app.get("/api/sounds/{sound_id}")
    def get_sound_detail(sound_id: int, s: DbSession) -> sounds.SoundDetail:
        return sounds.detail(s, sound_id)

    @app.get("/api/sounds/{sound_id}/decisions")
    def get_sound_decisions(sound_id: int, s: DbSession) -> list[sounds.SoundDecisionOut]:
        return sounds.decisions(s, sound_id)

    @app.post("/api/sounds/{sound_id}/approve")
    def post_sound_approve(sound_id: int, s: DbSession, b: SoundDecisionNoteIn | None = None) -> sounds.SoundDetail:
        return sounds.approve(s, sound_id, b.note if b else "")

    @app.post("/api/sounds/{sound_id}/reject")
    def post_sound_reject(sound_id: int, s: DbSession, b: SoundRejectIn | None = None) -> sounds.SoundDetail:
        return sounds.reject(s, sound_id, b.reason if b else "", b.note if b else "")

    @app.post("/api/sounds/{sound_id}/reopen")
    def post_sound_reopen(sound_id: int, s: DbSession, b: SoundDecisionNoteIn | None = None) -> sounds.SoundDetail:
        return sounds.reopen(s, sound_id, b.note if b else "")

    @app.post("/api/sounds/{sound_id}/prefer")
    def post_sound_prefer(sound_id: int, s: DbSession) -> sounds.SoundDetail:
        return sounds.prefer(s, sound_id)

    @app.put("/api/sounds/{sound_id}/tags")
    def put_sound_tags(sound_id: int, b: SoundTagsIn, s: DbSession) -> sounds.SoundDetail:
        return sounds.set_tags(s, sound_id, b.tags)

    @app.delete("/api/sounds/{sound_id}", status_code=204)
    def delete_sound(sound_id: int, s: DbSession) -> Response:
        sounds.remove(s, sound_id)
        s.commit()
        return Response(status_code=204)

    @app.get("/api/sound-requests")
    def get_sound_requests(
        s: DbSession,
        after: int | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 60,
    ) -> Page[sounds.SoundRequestOut]:
        return sounds.list_requests(s, after=after, limit=limit)

    @app.post("/api/sound-requests")
    def post_sound_request(b: SoundRequestIn, s: DbSession) -> sounds.SoundRequestOut:
        return sounds.create_request(s, b.name, b.action, asset_id=b.asset_id, clip=b.clip, tags=b.tags, note=b.note)

    @app.delete("/api/sound-requests/{request_id}")
    def delete_sound_request(request_id: int, s: DbSession) -> sounds.SoundRequestOut:
        return sounds.delete_request(s, request_id)

    # Public /api/v1/ contract
    @app.get("/api/v1/sound-actions")
    def get_v1_sound_actions(family: str = "") -> list[words.SoundAction]:
        items = words.sound_actions()
        return [a for a in items if not family or a.family == family]

    @app.get("/api/v1/sounds/best.wav", response_class=FileResponse, responses=_binary(WAV))
    def get_v1_best_sound_wav(
        s: DbSession,
        name: str,
        action: str = "",
        asset_id: int | None = None,
        clip: str = "",
        tag: Annotated[list[str], Query()] = [],  # noqa: B006
    ) -> FileResponse:
        chosen = sounds.best(s, name, action=action, asset_id=asset_id, clip=clip, tags=tag)
        return _wav_response(sounds.path(s, chosen.id), chosen.sha256, BY_NAME, chosen.id)

    @app.get("/api/v1/sounds")
    def get_v1_sounds(
        s: DbSession,
        name: str,
        action: str = "",
        asset_id: int | None = None,
        clip: str = "",
        tag: Annotated[list[str], Query()] = [],  # noqa: B006
    ) -> list[sounds.SoundSummary]:
        return sounds.find_by_name(s, name, action=action, asset_id=asset_id, clip=clip, tags=tag)

    @app.get("/api/v1/sounds/{sound_id}/meta")
    def get_v1_sound_meta(sound_id: int, s: DbSession) -> sounds.SoundSummary:
        d = sounds.detail(s, sound_id)
        return sounds.SoundSummary(**{k: getattr(d, k) for k in sounds.SoundSummary.model_fields})

    @app.get("/api/v1/sounds/{sound_id}.wav", response_class=FileResponse, responses=_binary(WAV))
    def get_v1_sound_wav(sound_id: int, s: DbSession) -> FileResponse:
        return _wav_response(sounds.path(s, sound_id), sounds.sha_of(s, sound_id), FOREVER, sound_id)

    @app.get("/api/v1/concepts/{concept_id}/sounds")
    def get_v1_concept_sounds(
        concept_id: int,
        s: DbSession,
        action: str = "",
        asset_id: int | None = None,
        clip: str = "",
        tag: Annotated[list[str], Query()] = [],  # noqa: B006
    ) -> list[sounds.SoundSummary]:
        return sounds.for_taxonomy_concept(s, concept_id, action=action, asset_id=asset_id, clip=clip, tags=tag)

    @app.get("/api/v1/assets/{asset_id}/sounds")
    def get_v1_asset_sounds(
        asset_id: int,
        s: DbSession,
        action: str = "",
        clip: str = "",
        tag: Annotated[list[str], Query()] = [],  # noqa: B006
        include_concept: bool = True,
    ) -> list[sounds.SoundSummary]:
        return sounds.for_asset(s, asset_id, action=action, clip=clip, tags=tag, include_concept=include_concept)

    @app.post("/api/v1/sound-requests")
    def post_v1_sound_request(b: SoundRequestIn, s: DbSession) -> sounds.SoundRequestOut:
        return sounds.create_request(s, b.name, b.action, asset_id=b.asset_id, clip=b.clip, tags=b.tags, note=b.note)
