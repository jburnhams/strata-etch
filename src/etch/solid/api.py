"""The HTTP routes for 3D models, beside the pictures'. They are strata-threedee's, unchanged, with two differences an
app porting from it sees: the metadata by id is at `.../model/meta` (the pictures have `.../meta`), and a model's id is
its asset id, the old number being kept as `legacy_id` and answered at `/from-threedee/`.

    GET  /api/models?q=&category=&pack=&status=&after=&limit=   one page of the models (a Page: items, next)
    GET  /api/models/facets                 counts and packs, for the filters
    GET  /api/models/{id}                   one model, with its maker, licence, size and levels of detail
    GET  /api/models/{id}/choices           the parts, colours and materials a person can pick for it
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

    GET  /api/v1/canopy.png?leaf=name[:variant]&leaf=...&normals=&size=&across=&layers=&light=&seed=
                                              tileable foliage heaped from those models (`generators/canopy.py`)

    Looks (`solid/looks.py`): still.png?look=<name>&size=&yaw=&pitch=&action=&at=&ground=
    GET  /api/models/{id}/frames?action=&frames=&look=&size=&yaw=&pitch=  what a move's sheet holds
    GET  /api/models/{id}/sheet.png | frames/{n}.png (same query)          all frames on one sheet, or one
    Each of these is also under /api/v1/models/{name}/. One not yet drawn answers 202; ask again.
    GET  /api/v1/looks | looks/files/{file}                  the looks, and the files a browser runs them from
    GET  /api/v1/models/{id}/scene.json | scene.bin?action=&at=            the arrays a look draws
    GET  /api/v1/scenes | scenes/{name}/still.png?look=&size= | scene.json | scene.bin
    GET | POST /api/models/{id}/render?look=&size=&yaw=&pitch=&action=&at=  a render on request, up to 4096
    GET  /api/models/{id}/render.png (same query)                           the finished picture, to keep

    Buildings to measure (`solid/measured.py`)
    GET  /api/v1/buildings/{name}/model.glb?width=&depth=&height=&variant=&joined=&colour.<part>=&material.<part>=&texture=
         an approved town building with walls that size in metres, to the centimetre; the roof is above them, and 0 is in their middle.
         `joined=true` for one in a row: no windows in its sides, and no eaves over them

    Kits (`solid/kits.py`): things made to measure out of pieces, with others inside
    GET  /api/v1/kits                                        the kits, and what may be asked of each
    GET  /api/v1/kits/{name}/meta | model.glb                a lorry, van, cage or glass case as asked: one GLB, one answer
         ?<parameter>=&inside=<name>[/<variant>]&colour.<part>=&material.<part>=&texture=
         (the parameters are the kit's own, as /api/v1/kits lists them; `colour.2.fur` is a part of the second thing inside)

A model's file, still and export also take `detail=full`, `medium` or `low`. Every `model.glb` route also takes `?colour=red&colour.<part>=green` (`etch.colours`), and `?texture=N` bakes procedural material textures at size `N`. The four model routes (`/api/models/{id}/model.glb`, `/api/v1/models/{name}/model.glb`, `/api/v1/concepts/{id}/model.glb`, and `/api/v1/instances/{id}/model.glb`, not `/api/v1/kits/{name}/model.glb`) also accept `?normalize=true` and `?max_texture=N` (`64..2048`, downsampling/compressing embedded textures via `strata_python.model3d.normalize`) and `?textures=webp`, `jpeg` or `png`, the format of every texture in the file (`solid/shrink.py`; they are WebP unless asked otherwise, 1024 pixels at medium and half that at each level below). Stills and exports are as made.
With none asked for, a file is sent medium
(it is for a web viewer), and a still or an export is made from the full model."""

import hashlib
import os
import re
from collections.abc import Callable
from typing import Annotated, Any, cast, get_args

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import Base64Bytes, BaseModel, Field
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from strata_python.colours import ColourRequest, Part
from strata_python.contracts import ApiModel, Page
from strata_python.db.web import DbSession
from strata_python.model3d import looks as library_looks
from strata_python.model3d import still as thumbs
from strata_python.model3d.detail import Level
from strata_python.model3d.export import Options
from strata_python.model3d.normalize import compress_textures, normalize_glb
from strata_python.model3d.quake2 import Kind

from etch import browse, colours, materials
from etch import cache as cached
from etch.generators import canopy
from etch.models import Model
from etch.solid import ahead, export, importer, kits, library, looks, measured, shrink
from etch.words import VOCABULARY

# For a model asked for by its number: a browser keeps its copy and never asks again. The number always means the same
# model. The file sent may still be made differently later (a lighter mesh, smaller textures, or one lost and made
# again), and a copy kept from before stays good to use.
FOREVER = "public, max-age=31536000, immutable"
BY_NAME = "public, max-age=300"  # a name's answer can change when a person prefers another model
# A prepared file's name is made from everything in it. Private: it is behind the same login as the pages.
KEPT = "private, max-age=31536000, immutable"
ASKED_AGAIN = "private, no-cache"  # kept, but checked with its ETag each time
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


def _made_of(http: Request, material: str | None) -> dict[str | None, str]:
    # As with `colour`: `material` is in the signature for the schema, `material.<part>` is read from the query.
    return materials.asked({**http.query_params, **({"material": material} if material else {})})


def _glb(
    s: Session,
    model_id: int,
    detail: Level | None,
    cache: str,
    asked: ColourRequest,
    wanted: dict[str | None, str] | None = None,
    texture: int | None = None,
    normalize: bool = False,
    max_texture: int | None = None,
    textures: shrink.Format | None = None,
) -> Response:
    """The model's file, painted and/or normalized as asked. A painted one is never kept for good: its parts can be declared again."""
    m = s.get_one(Model, model_id)
    sha256 = m.sha256
    plan = (
        materials.plan_paint(s, m, asked, wanted or {}, texture)
        if (asked.asked() or wanted or texture is not None)
        else None
    )
    # Release the pooled DB connection before any disk I/O, mesh simplification, painting, or texture work.
    s.rollback()
    path = library.web_glb_path(sha256, detail)
    if plan is None and not normalize and max_texture is None and not textures:
        return FileResponse(path, media_type=GLB, headers={"Cache-Control": cache})
    with open(path, "rb") as f:
        body = f.read()
    headers = {"Cache-Control": BY_NAME}
    if plan is not None:
        body, headers["X-Etch-Colours"] = materials.apply_paint(body, plan)
    if normalize:
        body = normalize_glb(body, max_texture_size=max_texture or 512).glb
    elif max_texture is not None:
        body = compress_textures(body, max_texture_size=max_texture).glb
    if textures:
        body = shrink.in_format(body, textures)
    return Response(body, media_type=GLB, headers=headers)


def _named_glb(
    s: Session,
    model_id: int,
    detail: Level | None,
    asked: ColourRequest,
    wanted: dict[str | None, str],
    texture: int | None = None,
    normalize: bool = False,
    max_texture: int | None = None,
    textures: shrink.Format | None = None,
) -> Response:
    if asked.asked():
        model_id = colours.model_that_can(s, model_id, asked).id
    return _glb(s, model_id, detail, BY_NAME, asked, wanted, texture, normalize, max_texture, textures)


def _still(sha256: str, look: thumbs.Look, size: int | None, detail: Level, cache: str) -> FileResponse:
    path = library.still_path(sha256, look, size, detail)
    return FileResponse(cached.used(path), media_type=PNG, headers={"Cache-Control": cache})


waiting: dict[int | str, dict[str, Any]] = {202: {"model": looks.Drawing}}


def _png(path: str, cache: str) -> FileResponse:
    return FileResponse(path, media_type=PNG, headers={"Cache-Control": cache})


def _or_wait(s: Session, a: looks.Ask, ready: Callable[[], Response]) -> Response:
    """The answer once it is drawn; until then a 202 that says it is on its way. Ask again for the same URL."""
    job = looks.ready_or_queued(cast("Engine", s.get_bind()), a)
    if job is None:
        return ready()
    headers = {"Cache-Control": "no-store", "Retry-After": "10"}
    return JSONResponse(job.model_dump(mode="json"), status_code=202, headers=headers)


def _move(
    sha: str,
    look: str,
    size: int | None,
    yaw: float | None,
    pitch: float | None,
    action: str,
    frames: int,
    detail: Level,
) -> looks.Ask:
    if frames < 1:
        raise ValueError(f"A move is drawn in 1 to {looks.MAX_FRAMES} frames; not {frames}.")
    return looks.ask(sha, look, size, yaw, pitch, action, frames=frames, level=detail)


def _frame(s: Session, a: looks.Ask, n: int, cache: str) -> Response:
    if not 0 <= n < a.frames:
        raise KeyError(f"The frames are 0 to {a.frames - 1}; not {n}.")
    return _or_wait(s, a, lambda: _png(looks.frame_path(a, n), cache))


def _a_still(
    s: Session,
    sha: str,
    look: str,
    size: int | None,
    detail: Level,
    cache: str,
    yaw: float | None,
    pitch: float | None,
    action: str,
    at: float,
    ground: bool,
) -> Response:
    if look not in get_args(thumbs.Look):
        a = looks.ask(sha, look, size, yaw, pitch, action, at, level=detail, ground=ground)
        return _or_wait(s, a, lambda: _png(looks.frame_path(a), cache))
    if yaw is not None or pitch is not None or action or at or ground:
        raise ValueError(f"The {look} picture takes no yaw, pitch, action, at or ground.")
    return _png(library.still_path(sha, cast("thumbs.Look", look), size, detail), cache)


def _scene_file(a: looks.Ask, which: int, cache: str, detail: ahead.Detail = "medium") -> FileResponse:
    """The file for `a`, made now if it is not there. A scene or model at rest is the one prepared ahead."""
    if a.scene or a == looks.ask(a.sha256, "lamplit"):
        name = ahead.build(ahead.Target(f"scene-{a.scene}" if a.scene else f"model-{a.sha256}", a), detail)
    else:
        name = ahead.make(a, detail)
    kind = "application/json" if which == 0 else "application/octet-stream"
    return FileResponse(
        cached.used(ahead.path(name, ahead.FILES[which])), media_type=kind, headers={"Cache-Control": cache}
    )


def _prepared(request: Request, name: str, file: str) -> FileResponse:
    """A prepared file, gzipped for whoever takes that; the copy was made with the file."""
    if not re.fullmatch("[0-9a-f]{32}", name) or file not in ahead.FILES or not os.path.isfile(ahead.path(name, file)):
        raise KeyError("There is no such prepared file.")
    path = cached.used(ahead.path(name, file))
    cached.used(path + ".gz")
    headers = {"Cache-Control": KEPT, "Vary": "Accept-Encoding"}
    if "gzip" in request.headers.get("accept-encoding", "") and os.path.isfile(path + ".gz"):
        path, headers["Content-Encoding"] = path + ".gz", "gzip"
    kind = "application/json" if file.endswith(".json") else "application/octet-stream"
    return FileResponse(path, media_type=kind, headers=headers)


def _asked_again(request: Request, said: BaseModel) -> Response:
    """`said` with an ETag: a browser that has this answer already is told so and sent nothing."""
    body = said.model_dump_json().encode()
    tag = f'"{hashlib.sha256(body).hexdigest()[:32]}"'
    headers = {"Cache-Control": ASKED_AGAIN, "ETag": tag}
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


def _moment(s: Session, model_id: int, action: str, at: float) -> looks.Ask:
    return looks.ask(library.sha_of(s, model_id), "lamplit", action=action, at=at)


def add_looks(app: FastAPI) -> None:
    @app.get("/api/v1/canopy.png", response_class=FileResponse, responses=_binary(PNG))
    def get_canopy(
        s: DbSession,
        leaf: Annotated[list[str], Query(min_length=1, max_length=8, description="name, or name:variant")],
        normals: bool = False,
        size: int = 512,
        across: float = 3.0,
        layers: int = 7,
        light: float = 1.0,
        seed: int = 1,
    ) -> FileResponse:
        """A tileable picture of dense foliage heaped from these approved models, or its normal map."""
        shas = [library.find_row(s, name, variant).sha256 for name, _, variant in (x.partition(":") for x in leaf)]
        s.rollback()
        cfg = canopy.Settings(size=size, across=across, layers=layers, light=light, seed=seed)
        return _png(library.canopy_path(shas, cfg, normals), BY_NAME)

    @app.get("/api/v1/looks", response_model=looks.Looks)
    def get_looks(request: Request) -> Response:
        return _asked_again(request, looks.listing())

    @app.get("/api/v1/looks/bundle/{name}.json", response_class=Response)
    def get_look_bundle(name: str, request: Request) -> Response:
        if name != looks.bundle_name():
            raise KeyError("The looks have changed; ask for them again.")
        headers = {"Cache-Control": KEPT, "Vary": "Accept-Encoding"}
        body = library_looks.bundle().encode()
        if "gzip" in request.headers.get("accept-encoding", ""):
            body, headers["Content-Encoding"] = looks.bundle_gzipped(), "gzip"
        return Response(body, media_type="application/json", headers=headers)

    @app.get("/api/v1/looks/files/{file}", response_class=Response)
    def get_look_file(file: str) -> Response:
        kind = "application/json" if file.endswith(".json") else "text/plain"
        return Response(library_looks.text(file), media_type=kind, headers={"Cache-Control": BY_NAME})

    @app.get("/api/v1/looks/ahead/{name}/{file}", response_class=FileResponse)
    def get_prepared(name: str, file: str, request: Request) -> FileResponse:
        return _prepared(request, name, file)

    @app.get("/api/v1/models/{model_id}/viewed", response_model=ahead.Viewed)
    def get_model_viewed(
        model_id: int,
        s: DbSession,
        request: Request,
        colour: str | None = None,
        material: str | None = None,
        texture: int | None = None,
    ) -> Response:
        sha = library.sha_of(s, model_id)
        asked, wanted = _asked(request, colour), _made_of(request, material)
        if asked.asked() or wanted or texture is not None:
            plan = materials.plan_paint(s, s.get_one(Model, model_id), asked, wanted, texture)
            s.rollback()
            with open(library.web_glb_path(sha, None), "rb") as f:
                body, _ = materials.apply_paint(f.read(), plan)
            return _asked_again(request, ahead.painted(body))
        target = ahead.of_model(sha)
        return _asked_again(request, ahead.viewed(cast("Engine", s.get_bind()), target, f"/api/v1/models/{model_id}"))

    @app.get("/api/v1/models/{model_id}/scene.json", response_class=FileResponse)
    def get_scene_json(
        model_id: int, s: DbSession, action: str = "", at: float = 0.0, detail: ahead.Detail = "medium"
    ) -> FileResponse:
        return _scene_file(_moment(s, model_id, action, at), 0, BY_NAME, detail)

    @app.get("/api/v1/models/{model_id}/scene.bin", response_class=FileResponse)
    def get_scene_bin(
        model_id: int, s: DbSession, action: str = "", at: float = 0.0, detail: ahead.Detail = "medium"
    ) -> FileResponse:
        return _scene_file(_moment(s, model_id, action, at), 1, BY_NAME, detail)

    @app.get("/api/v1/scenes", response_model=ahead.Scenes)
    def get_scenes(s: DbSession, request: Request) -> Response:
        return _asked_again(request, ahead.scenes(s))

    @app.get("/api/v1/scenes/{name}/still.png", response_class=Response, responses={**_binary(PNG), **waiting})
    def get_scene_still(name: str, s: DbSession, look: str = "lamplit", size: int | None = None) -> Response:
        a = looks.scene_ask(s, name, look, size)
        # The scene can change (a model comes or goes), so its picture is asked after again.
        return _or_wait(s, a, lambda: _png(looks.frame_path(a), BY_NAME))

    @app.get("/api/v1/scenes/{name}/scene.json", response_class=FileResponse)
    def get_named_scene_json(name: str, s: DbSession, detail: ahead.Detail = "medium") -> FileResponse:
        return _scene_file(looks.scene_ask(s, name, "lamplit"), 0, BY_NAME, detail)

    @app.get("/api/v1/scenes/{name}/scene.bin", response_class=FileResponse)
    def get_named_scene_bin(name: str, s: DbSession, detail: ahead.Detail = "medium") -> FileResponse:
        return _scene_file(looks.scene_ask(s, name, "lamplit"), 1, BY_NAME, detail)

    def asked(
        s: Session,
        model_id: int,
        look: str,
        size: int,
        yaw: float | None,
        pitch: float | None,
        action: str,
        at: float,
    ) -> looks.Ask:
        sha = library.sha_of(s, model_id)
        return looks.ask(sha, look, size, yaw, pitch, action, at, ground=True, render=True)

    @app.get("/api/models/{model_id}/render")
    def get_render(
        model_id: int,
        s: DbSession,
        look: str,
        size: int = 2048,
        yaw: float | None = None,
        pitch: float | None = None,
        action: str = "",
        at: float = 0.0,
    ) -> looks.Render:
        a = asked(s, model_id, look, size, yaw, pitch, action, at)
        return looks.render_state(cast("Engine", s.get_bind()), a)

    @app.post("/api/models/{model_id}/render")
    def post_render(
        model_id: int,
        s: DbSession,
        look: str,
        size: int = 2048,
        yaw: float | None = None,
        pitch: float | None = None,
        action: str = "",
        at: float = 0.0,
    ) -> looks.Render:
        a = asked(s, model_id, look, size, yaw, pitch, action, at)
        return looks.render(cast("Engine", s.get_bind()), a)

    @app.get("/api/models/{model_id}/render.png", response_class=FileResponse, responses=_binary(PNG))
    def get_render_png(
        model_id: int,
        s: DbSession,
        look: str,
        size: int = 2048,
        yaw: float | None = None,
        pitch: float | None = None,
        action: str = "",
        at: float = 0.0,
    ) -> FileResponse:
        a = asked(s, model_id, look, size, yaw, pitch, action, at)
        if not looks.drawn(a):
            raise KeyError("That render has not been made; ask for it first.")
        name = f"model-{model_id}-{a.look}-{a.size}.png"
        return FileResponse(
            cached.used(looks.frame_path(a)), media_type=PNG, filename=name, headers={"Cache-Control": FOREVER}
        )


KIT_QUERY = (
    "The kit's own parameters, as `/api/v1/kits` lists them, are query parameters too (`length=2`), and so are "
    "`colour.<part>` and `material.<part>`. One that the kit does not have is a 400."
)


def add_kits(app: FastAPI) -> None:
    def made(http: Request, s: Session, name: str, texture: int | None) -> kits.Made:
        return kits.make(s, name, kits.read(name, http.query_params.multi_items(), texture))

    # `inside`, `colour` and `material` are in the signatures for the schema; they are read from the query with the rest.
    @app.get("/api/v1/kits")
    def get_kits() -> list[kits.KitOut]:
        return kits.listing()

    @app.get("/api/v1/kits/{name}/meta", description=KIT_QUERY)
    def get_kit(
        name: str,
        http: Request,
        s: DbSession,
        inside: Annotated[list[str] | None, Query()] = None,
        colour: str | None = None,
        material: str | None = None,
        texture: int | None = None,
    ) -> kits.KitMade:
        return made(http, s, name, texture).about()

    @app.get(
        "/api/v1/kits/{name}/model.glb", response_class=FileResponse, responses=_binary(GLB), description=KIT_QUERY
    )
    def get_kit_file(
        name: str,
        http: Request,
        s: DbSession,
        inside: Annotated[list[str] | None, Query()] = None,
        colour: str | None = None,
        material: str | None = None,
        texture: int | None = None,
    ) -> Response:
        out = made(http, s, name, texture)
        # The same request can mean another file later (a piece made again), so it is asked after as a name is.
        headers = {"Cache-Control": BY_NAME, "ETag": f'"{out.etag[:32]}"', "X-Etch-Colours": out.said}
        if http.headers.get("if-none-match") == headers["ETag"]:
            return Response(status_code=304, headers=headers)
        return FileResponse(out.path, media_type=GLB, headers=headers)


def add_buildings(app: FastAPI) -> None:
    @app.get("/api/v1/buildings/{name}/model.glb", response_class=Response, responses=_binary(GLB))
    def get_building_file(
        name: str,
        http: Request,
        s: DbSession,
        width: Annotated[float, Query(ge=2, le=28, description="Metres across the front, wall to wall.")],
        depth: Annotated[float, Query(ge=2, le=24, description="Metres from front to back.")],
        height: Annotated[float, Query(ge=2.3, le=20, description="Metres from the ground to the top of the walls.")],
        variant: str = "",
        joined: Annotated[bool, Query(description="Another building stands against its side.")] = False,
        colour: str | None = None,
        material: str | None = None,
        texture: int | None = None,
    ) -> Response:
        m, body = measured.building(s, name, variant, width, depth, height, joined)
        asked, wanted = _asked(http, colour), _made_of(http, material)
        headers = {"Cache-Control": BY_NAME}
        if asked.asked() or wanted or texture is not None:
            body, headers["X-Etch-Colours"] = materials.paint_model(s, m, body, asked, wanted, texture)
        return Response(body, media_type=GLB, headers=headers)


def add_models(app: FastAPI) -> None:
    add_looks(app)
    add_kits(app)
    add_buildings(app)

    @app.get("/api/models")
    def get_models(
        s: DbSession,
        q: str = "",
        category: str = "",
        pack: str = "",
        status: library.Status = "approved",
        after: int | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 60,
        node: str | None = None,
        fold: Annotated[int, Query(ge=0)] = 0,
    ) -> Page[library.ModelSummary]:
        at = None if node is None else browse.concepts_at(s, node, fold, status, None, "models")
        return library.page(s, q, category, pack, status, after, limit, at)

    @app.get("/api/v1/materials")
    def get_materials(s: DbSession) -> list[materials.Offer]:
        return materials.listed(s)

    @app.get("/api/materials")
    def get_material_page(
        s: DbSession,
        q: str = "",
        family: str = "",
        status: materials.Status = "approved",
        after: int | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 48,
        node: str | None = None,
        fold: Annotated[int, Query(ge=0)] = 0,
    ) -> Page[materials.Offer]:
        if node is None:
            return materials.page(s, q, family, status, after, limit)
        known = VOCABULARY.client.materials()  # once, for the families and for the names
        at = browse.concepts_at(s, node, fold, status, None, "materials", known)
        return materials.page(s, q, family, status, after, limit, at, known)

    @app.get("/api/materials/facets")
    def get_material_facets(s: DbSession) -> materials.MaterialFacets:
        return materials.facets(s)

    @app.get("/api/materials/{look_id}")
    def get_material_detail(look_id: int, s: DbSession) -> materials.MaterialDetail:
        return materials.detail(s, look_id)

    @app.post("/api/materials/{look_id}/decision")
    def post_material_decision(
        look_id: int, ask: materials.MaterialDecisionIn, s: DbSession
    ) -> materials.MaterialDetail:
        return materials.decide(s, look_id, ask.action)

    @app.get("/api/materials/{look_id}/swatch.png", response_class=FileResponse, responses=_binary(PNG))
    def get_swatch_png(look_id: int, s: DbSession, size: int = materials.SWATCH_TEXTURE_SIZE) -> FileResponse:
        return FileResponse(
            materials.swatch_png(s, look_id, size), media_type=PNG, headers={"Cache-Control": ASKED_AGAIN}
        )

    @app.get("/api/materials/{look_id}/swatch.glb", response_class=Response, responses=_binary(GLB))
    def get_swatch_glb(look_id: int, s: DbSession) -> Response:
        return Response(materials.swatch_glb(s, look_id), media_type=GLB, headers={"Cache-Control": ASKED_AGAIN})

    @app.get("/api/v1/materials/{look_id}/viewed", response_model=ahead.Viewed)
    def get_material_viewed(look_id: int, s: DbSession, request: Request) -> Response:
        return _asked_again(request, ahead.painted(materials.swatch_glb(s, look_id)))

    @app.get("/api/models/facets")
    def get_model_facets(s: DbSession) -> library.ModelFacets:
        return library.facets(s)

    @app.get("/api/compare")
    def get_compare(s: DbSession) -> list[library.Contested]:
        return library.contested(s)

    @app.get("/api/models/{model_id}/choices")
    def get_model_choices(model_id: int, s: DbSession) -> materials.Choices:
        return materials.choices(s, s.get_one(Model, model_id))

    @app.get("/api/models/{model_id}/candidates")
    def get_candidates(model_id: int, s: DbSession) -> list[library.Candidate]:
        return library.candidates(s, model_id)

    @app.get("/api/models/{model_id}")
    def get_model(model_id: int, s: DbSession) -> library.ModelDetail:
        return library.described(s, library.detail(s, model_id))

    @app.get("/api/models/{model_id}/model.glb", response_class=FileResponse, responses=_binary(GLB))
    def get_model_glb(
        model_id: int,
        http: Request,
        s: DbSession,
        detail: Level | None = None,
        colour: str | None = None,
        material: str | None = None,
        texture: int | None = None,
        normalize: bool = False,
        max_texture: Annotated[int | None, Query(ge=64, le=2048)] = None,
        textures: shrink.Format | None = None,
    ) -> Response:
        library.sha_of(s, model_id)  # a 404 before anything else
        return _glb(
            s,
            model_id,
            detail,
            FOREVER,
            _asked(http, colour),
            _made_of(http, material),
            texture,
            normalize,
            max_texture,
            textures,
        )

    @app.put("/api/models/{model_id}/parts")
    def put_model_parts(model_id: int, parts: list[Part], s: DbSession) -> list[Part]:
        colours.of_kind(s, model_id, "model")
        return colours.set_parts(s, model_id, parts)

    @app.get("/api/models/{model_id}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_model_still(
        model_id: int,
        s: DbSession,
        look: str = "standard",
        size: int | None = None,
        detail: Level = "full",
        yaw: float | None = None,
        pitch: float | None = None,
        action: str = "",
        at: float = 0.0,
        ground: bool = False,
    ) -> Response:
        sha = library.sha_of(s, model_id)
        s.rollback()
        return _a_still(s, sha, look, size, detail, FOREVER, yaw, pitch, action, at, ground)

    @app.get("/api/models/{model_id}/frames", response_model=looks.Sheet, responses=waiting)
    def get_frames(
        model_id: int,
        s: DbSession,
        action: str,
        frames: int = 8,
        size: int | None = None,
        yaw: float | None = None,
        pitch: float | None = None,
        detail: Level = "full",
        look: str = "lamplit",
    ) -> Response:
        a = _move(library.sha_of(s, model_id), look, size, yaw, pitch, action, frames, detail)
        s.rollback()
        return _or_wait(s, a, lambda: JSONResponse(looks.sheet(a).model_dump(mode="json")))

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
        look: str = "lamplit",
    ) -> Response:
        a = _move(library.sha_of(s, model_id), look, size, yaw, pitch, action, frames, detail)
        s.rollback()
        return _or_wait(s, a, lambda: _png(looks.sheet_path(a), FOREVER))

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
        look: str = "lamplit",
    ) -> Response:
        a = _move(library.sha_of(s, model_id), look, size, yaw, pitch, action, frames, detail)
        s.rollback()
        return _frame(s, a, n, FOREVER)

    @app.post("/api/v1/models")
    def post_model(b: ModelSubmitIn, s: DbSession) -> ModelSubmitted:
        data = b.model_dump(exclude={"glb"})
        return ModelSubmitted(id=importer.submit(s, glb=b.glb, **data))

    @app.post("/api/models/{model_id}/decision")
    def post_decision(model_id: int, b: ModelDecisionIn, s: DbSession) -> library.ModelDetail:
        return library.described(s, library.decide(s, model_id, b.action, b.note))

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
        m = library.find_row(s, name, variant)
        return _zipped(s, m.id, format, Options(name="", kind=kind, skin=skin, height=height), detail)

    @app.get("/api/v1/models/{name}/meta")
    def get_named(name: str, s: DbSession, variant: str = "") -> library.ModelDetail:
        return library.described(s, library.find(s, name, variant))

    @app.get("/api/v1/models/{name}/model.glb", response_class=FileResponse, responses=_binary(GLB))
    def get_named_file(
        name: str,
        http: Request,
        s: DbSession,
        variant: str = "",
        detail: Level | None = None,
        colour: str | None = None,
        material: str | None = None,
        texture: int | None = None,
        normalize: bool = False,
        max_texture: Annotated[int | None, Query(ge=64, le=2048)] = None,
        textures: shrink.Format | None = None,
    ) -> Response:
        return _named_glb(
            s,
            library.find_row(s, name, variant).id,
            detail,
            _asked(http, colour),
            _made_of(http, material),
            texture,
            normalize,
            max_texture,
            textures,
        )

    @app.get("/api/v1/models/{name}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_named_still(
        name: str,
        s: DbSession,
        variant: str = "",
        look: str = "standard",
        size: int | None = None,
        detail: Level = "full",
        yaw: float | None = None,
        pitch: float | None = None,
        action: str = "",
        at: float = 0.0,
        ground: bool = False,
    ) -> Response:
        sha = library.find_row(s, name, variant).sha256
        s.rollback()
        return _a_still(s, sha, look, size, detail, BY_NAME, yaw, pitch, action, at, ground)

    @app.get("/api/v1/models/{name}/frames", response_model=looks.Sheet, responses=waiting)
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
        look: str = "lamplit",
    ) -> Response:
        a = _move(library.find_row(s, name, variant).sha256, look, size, yaw, pitch, action, frames, detail)
        s.rollback()
        return _or_wait(s, a, lambda: JSONResponse(looks.sheet(a).model_dump(mode="json")))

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
        look: str = "lamplit",
    ) -> Response:
        a = _move(library.find_row(s, name, variant).sha256, look, size, yaw, pitch, action, frames, detail)
        s.rollback()
        return _or_wait(s, a, lambda: _png(looks.sheet_path(a), BY_NAME))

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
        look: str = "lamplit",
    ) -> Response:
        a = _move(library.find_row(s, name, variant).sha256, look, size, yaw, pitch, action, frames, detail)
        s.rollback()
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
        return library.described(s, library.of_concept(s, concept_id, variant))

    @app.get("/api/v1/concepts/{concept_id}/model.glb", response_class=FileResponse, responses=_binary(GLB))
    def get_concept_file(
        concept_id: int,
        http: Request,
        s: DbSession,
        variant: str = "",
        detail: Level | None = None,
        colour: str | None = None,
        material: str | None = None,
        texture: int | None = None,
        normalize: bool = False,
        max_texture: Annotated[int | None, Query(ge=64, le=2048)] = None,
        textures: shrink.Format | None = None,
    ) -> Response:
        model_id = library.of_concept_row(s, concept_id, variant).id
        return _named_glb(
            s,
            model_id,
            detail,
            _asked(http, colour),
            _made_of(http, material),
            texture,
            normalize,
            max_texture,
            textures,
        )

    @app.get("/api/v1/concepts/{concept_id}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_concept_still(
        concept_id: int,
        s: DbSession,
        variant: str = "",
        look: thumbs.Look = "standard",
        size: int | None = None,
        detail: Level = "full",
    ) -> FileResponse:
        sha = library.of_concept_row(s, concept_id, variant).sha256
        s.rollback()
        return _still(sha, look, size, detail, BY_NAME)

    @app.get("/api/v1/instances/{model_id}/model/meta")
    def get_model_instance_meta(model_id: int, s: DbSession) -> library.ModelDetail:
        return library.described(s, library.instance(s, model_id))

    @app.get("/api/v1/instances/{model_id}/model.glb", response_class=FileResponse, responses=_binary(GLB))
    def get_instance_file(
        model_id: int,
        http: Request,
        s: DbSession,
        detail: Level | None = None,
        colour: str | None = None,
        material: str | None = None,
        texture: int | None = None,
        normalize: bool = False,
        max_texture: Annotated[int | None, Query(ge=64, le=2048)] = None,
        textures: shrink.Format | None = None,
    ) -> Response:
        library.instance_row(s, model_id)
        return _glb(
            s,
            model_id,
            detail,
            FOREVER,
            _asked(http, colour),
            _made_of(http, material),
            texture,
            normalize,
            max_texture,
            textures,
        )

    @app.get("/api/v1/instances/{model_id}/still.png", response_class=FileResponse, responses=_binary(PNG))
    def get_instance_still(
        model_id: int,
        s: DbSession,
        look: thumbs.Look = "standard",
        size: int | None = None,
        detail: Level = "full",
    ) -> FileResponse:
        sha = library.instance_row(s, model_id).sha256
        s.rollback()
        return _still(sha, look, size, detail, FOREVER)
