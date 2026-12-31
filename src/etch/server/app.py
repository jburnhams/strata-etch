"""The application server: `./etch serve` starts the FastAPI backend and serves the built React app.

    ./etch serve [--host 127.0.0.1] [--port 8376]

From strata-python: GET /api/health, GET and PUT /api/settings, GET /api/system, /api/docs, /api/openapi.json, the
error answers ({detail, payload}) and the web app's pages. This app's own routes:

    GET    /api/pictures?q=&status=&look=&category=&after=&limit=   one page of the library (a Page of PictureSummary)
    GET    /api/pictures/facets                                      what the library holds, for its filters
    GET    /api/browse?kind=&node=&fold=&status=&look=                     the library as a tree (`browse.py`)
    GET    /api/pictures?node=&fold=                                  the pictures under a node, or (fold) only those in no branch
    GET    /api/pictures?moving|recolour|animated|sound|physics=yes|no  the library narrowed by what a picture has
    GET    /api/review[/{kind}]                                      what waits for approval, by kind (`review.py`)
    POST   /api/review/{kind}/{id} {action, note?, reason?}          approve or reject one of them
    GET    /api/pictures/{id}                                        one picture with where it came from
    GET    /api/pictures/{id}/svg                                    its SVG (image/svg+xml)
    GET    /api/pictures/{id}/png?size=                              the same as a PNG, 16 to 1024 px wide (image/png)
    GET    /api/pictures/{id}/decisions                            immutable review audit history
    POST   /api/pictures/{id}/approve | /unapprove | /reject        approve/reopen candidates or reject pending ones {note?, reason?}
    GET    /api/pictures/{id}/check                                  what matching it against the library found (`etch check`), or null
    GET    /api/concepts/match?name=&limit=                          concepts nearest a name in meaning (asks strata-taxonomy)
    GET    /api/concepts?q=&show=several|waiting|gaps&after=&limit=       concepts by name, with how many pictures each has
    GET    /api/concepts/{id}                                        one concept with every picture it has
    POST   /api/pictures/{id}/prefer                                 make it the concept's preferred picture
    PUT    /api/pictures/{id}/tags {tags}                            what sets it apart from the concept's others
    GET    /api/requests?after=&limit=                               requests, newest first, with their answers
    POST   /api/requests {name, audience?, note?, spec?}             ask for a picture
    DELETE /api/requests/{id}                                        remove a request
    PUT    /api/pictures/{id}/rig                                    where the moving body is in the drawing
    GET    /api/assets/{id}/physics, PUT                             how it behaves when it moves
    POST   /api/animations {picture_id, name, scene?}                bake a picture's motion, to approve (`animation.py`)
    GET    /api/animations?picture_id=, /api/animations/{id}         what was baked
    GET    /api/animations/{id}/svg                                  the moving SVG
    POST   /api/animations/{id}/approve | /reject
    GET    /api/animations/{id}/mp4                                  video with the thing's impact sound (`animation_media.py`)
    POST   /api/assets/{id}/impact-sound {prompt, seed?}             generate that sound
    GET    /api/jobs?state=&kind=, /api/jobs/counts                  the render queue (strata-python's routes)
    GET    /api/v1/manifest?look=                                    content-addressed approved manifest
    GET    /api/v1/concepts/{id}/picture?look=&tag=&format=&size=     by strata-taxonomy's concept id (and /meta)
    GET    /api/v1/instances/{id}/picture?format=&size=               one exact drawing, never changes (and /meta)
    POST   /api/v1/status {items: [{picture_id|concept_id|name, look?, tags?}]}  which would be served
    GET    /api/v1/sources/{ref}/meta                                 the picture imported as "noto:cat"
    (the picture routes take ?colour=red&colour.<part>=green; a colour a part cannot be is a 400 saying what it can)
    GET    /api/v1/colours?colour=red[&concept=ID...][&part=NAME]     concepts that are or could be that colour (&kind=model)
    PUT    /api/pictures/{id}/parts                                    what can be recoloured in a picture
    GET    /api/v1/pictures/{name}/meta?look=&tag=                     metadata and regions resolved by name
    GET    /api/v1/pictures/{name}?look=&tag=&format=svg|png&size=     SVG or PNG resolved by descriptive name
    POST   /api/v1/requests {name, audience?, note?, spec?}          ask for an illustration, diagram or map
    POST   /api/v1/maps {area, view?, by?, countries?, seas?, capitals?, cities?, names?, highlight?, markers?, label_order?, label_size?,
           label_spacing?, max_labels?, look?,
           width?, save?}                                            draw a map: SVG, tap regions, labels
    GET    /api/v1/maps?area=&countries=&capitals=...&format=svg|png  the same as an image
    POST   /api/v1/maps/detect {text}                                the map a sentence asks for, or null
    POST   /api/v1/maps/locate {map, x, y, target?, nearest?}        the place clicked, distance to target, nearest cities
    GET    /api/v1/places?q=                                         countries, seas and cities by name
    GET    /api/v1/flags/{country}?format=svg|png&width=             a country's official flag, by name or ISO code
    GET    /api/v1/flags/{country}/meta                              its source page, licence, author and SVG
    GET    /api/v1/drawings                                          what can be drawn from code, with parameter names
    POST   /api/v1/drawings {kind, params, look?, save?}             a clock, fraction, coin, number line...: SVG and alt
    POST   /mcp                                                      MCP tools `find_picture`, `get_picture`, `save_variant`, `find_places`, `make_map`, `get_flag`

The two image routes answer bytes, not an `ApiModel`, so they are not in the generated types: the web app puts their
URL (`api.url`) in an `<img>`. A picture's drawn content never changes, so they are cached for a year per id and size.

3D models have their own routes, listed in `solid/api.py`, and sounds have theirs in `sounds_api.py`.

Every other path serves the web app (`src/etch/server/static/index.html` when built with `cd web && npm run build`,
else the plain stand-in `landing.html`), so a reload or a shared link opens that screen. The routes are typed (response
models from `library` and `requests`), so `./etch openapi` writes `web/openapi.json` and the web app's types come from it."""

import os
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from strata_python import web
from strata_python.client import Unavailable
from strata_python.colours import ColourRequest, Part
from strata_python.contracts import Page
from strata_python.db.web import DbSession, add_database, database
from strata_python.tasks.ticker import Ticker
from strata_python.tasks.web import add_jobs

from etch import (
    __version__,
    animation,
    animation_media,
    autoapprove,
    browse,
    coded,
    coded_saved,
    colours,
    concepts,
    db,
    embeddings,
    features,
    library,
    named,
    picmatch,
    review,
    settings,
    specs,
    system,
    tags,
    verdicts,
)
from etch import requests as asks
from etch.bundle_api import add_bundle
from etch.flags_api import add_flags
from etch.maps_api import add_maps
from etch.solid import ahead, looks
from etch.solid.api import add_models
from etch.solid.legacy import add_legacy
from etch.solid.library import facets as model_facets
from etch.sounds_api import add_sounds

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
LANDING = os.path.join(HERE, "landing.html")
COMMIT = web.source_commit(__file__)  # None when installed from a wheel
FOREVER = {"Cache-Control": "public, max-age=31536000, immutable"}  # a picture's drawn content never changes
Tags = Annotated[Sequence[str], Query()]  # ?tag=flying&tag=side-view: the picture must have them all
BY_NAME_CACHE = "public, max-age=300"  # a concept name may gain a newer approved picture: shown within five minutes
BY_ID_CACHE = "public, max-age=300"  # by concept id: an approval shows within five minutes


class ReviewDecisionIn(BaseModel):
    """An explicit rejection, optionally explained. The caller's HTTP identity is not a model/user claim."""

    note: str = Field(default="", max_length=500)
    reason: verdicts.Reason = ""


class TagsIn(BaseModel):
    tags: list[str]


class ImpactSoundIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=300)
    seed: int = 1


class RequestIn(BaseModel):
    name: str
    audience: str | None = None
    note: str = ""
    spec: specs.PictureSpec | None = None


class DrawingIn(coded.DrawnRequest):
    save: bool = False  # file it in the library as a candidate to approve


def create_app() -> FastAPI:
    app = web.base_app("etch", __version__, settings.SETTINGS, commit=COMMIT)
    # ValueError answers 400 and KeyError 404, each with its sentence: no try/except in the routes.
    # A strata service that is down, strata-taxonomy above all, answers 503.
    web.add_error_handlers(app, {Unavailable: 503, animation.AnimationFailed: 503})
    # Opened and migrated on the first request that needs it, so a server nobody uses makes no database.
    records = add_database(app, db.PROJECT, default=db.default_url)

    # Runs only while `main` serves (`run_deliveries`), so an app made in a test or by `openapi` calls nobody.
    deliveries = app.state.deliveries = Ticker(
        verdicts.EVERY_S, verdicts.sender(lambda: Session(records.engine())), name="verdicts", immediately=True
    )

    def approve_passing() -> None:
        with Session(records.engine()) as s:
            autoapprove.sweep(s)

    app.state.approvals = Ticker(verdicts.EVERY_S, approve_passing, name="approvals", immediately=True)

    def tell_agent() -> None:
        deliveries.poke()  # on its own thread: the review never waits on strata-agent

    # Annotated with its model, so the schema's EtchSystemInfo lists these fields and the web types have them.
    def numbers() -> system.AppNumbers:
        with Session(records.engine()) as s:
            facets = library.facets(s)
            approved = next((c.count for c in facets.statuses if c.name == "approved"), 0)
            return system.AppNumbers(
                pictures=facets.total,
                approved=approved,
                requests=asks.count(s),
                models=model_facets(s).models,
                home_bytes=system.folder_bytes(settings.SETTINGS.home()),
            )

    web.add_system(app, __version__, commit=COMMIT, folders={"home": settings.SETTINGS.home}, extra=numbers)

    @app.get("/api/review")
    def get_review_kinds(s: DbSession) -> list[review.ReviewKind]:
        return review.kinds(s)

    @app.get("/api/review/{kind}")
    def get_review_queue(
        kind: str, s: DbSession, after: int | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 24
    ) -> Page[review.ReviewItem]:
        return review.queue(s, kind, after, limit)

    @app.post("/api/review/{kind}/{item_id}", status_code=204)
    def post_review(kind: str, item_id: int, b: review.ReviewIn, s: DbSession) -> None:
        review.decide(s, kind, item_id, b)

    # /facets before /{picture_id}: the literal path must be tried first.
    @app.get("/api/pictures")
    def get_pictures(
        s: DbSession,
        q: str = "",
        status: str | None = None,
        look: str | None = None,
        category: str | None = None,
        after: int | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 40,
        moving: features.Answer | None = None,
        recolour: features.Answer | None = None,
        animated: features.Answer | None = None,
        sound: features.Answer | None = None,
        physics: features.Answer | None = None,
        node: str | None = None,
        fold: Annotated[int, Query(ge=0)] = 0,
    ) -> Page[library.PictureSummary]:
        asked: dict[str, features.Answer | None] = {
            "moving": moving,
            "recolour": recolour,
            "animated": animated,
            "sound": sound,
            "physics": physics,
        }
        at = None if node is None else browse.concepts_at(s, node, fold, status, look)
        return library.search(s, q, status, look, category, after, limit, asked, at)

    @app.get("/api/browse")
    def get_browse(
        s: DbSession,
        node: str = "",
        fold: Annotated[int, Query(ge=1)] = browse.FOLD,
        status: str | None = None,
        look: str | None = None,
        kind: browse.Kind = "pictures",
    ) -> browse.BrowseView:
        return browse.view(s, node, fold, status, look, kind)

    @app.get("/api/pictures/facets")
    def get_facets(s: DbSession) -> library.Facets:
        return library.facets(s)

    @app.get("/api/pictures/{picture_id}")
    def get_picture(picture_id: int, s: DbSession) -> library.PictureDetail:
        return library.detail(s, picture_id)

    @app.get(
        "/api/pictures/{picture_id}/svg", response_class=Response, responses={200: {"content": {"image/svg+xml": {}}}}
    )
    def get_picture_svg(picture_id: int, s: DbSession, background: library.Background = "white") -> Response:
        return Response(library.svg(s, picture_id, background=background), media_type="image/svg+xml", headers=FOREVER)

    @app.get("/api/pictures/{picture_id}/png", response_class=Response, responses={200: {"content": {"image/png": {}}}})
    def get_picture_png(
        picture_id: int,
        s: DbSession,
        size: Annotated[int, Query()] = 256,
        background: library.Background = "white",
    ) -> Response:
        return Response(
            library.png(s, picture_id, size, background=background), media_type="image/png", headers=FOREVER
        )

    @app.post("/api/pictures/{picture_id}/approve")
    def approve_picture(picture_id: int, s: DbSession) -> library.PictureDetail:
        done = library.set_status(s, picture_id, "approved")
        tell_agent()
        return done

    @app.post("/api/pictures/{picture_id}/unapprove")
    def unapprove_picture(picture_id: int, s: DbSession) -> library.PictureDetail:
        return library.set_status(s, picture_id, "candidate")

    @app.get("/api/pictures/{picture_id}/decisions")
    def get_picture_decisions(picture_id: int, s: DbSession) -> list[library.DecisionOut]:
        return library.decisions(s, picture_id)

    @app.post("/api/pictures/{picture_id}/reject")
    def reject_picture(picture_id: int, b: ReviewDecisionIn, s: DbSession) -> library.PictureDetail:
        done = library.reject_picture(s, picture_id, b.note, b.reason)
        tell_agent()
        return done

    @app.get("/api/pictures/{picture_id}/check")
    def get_picture_check(picture_id: int, s: DbSession) -> picmatch.CheckOut | None:
        return picmatch.kept(s, picture_id)

    @app.get("/api/concepts/match")
    def get_concept_matches(
        s: DbSession, name: str, limit: Annotated[int, Query(ge=1, le=20)] = 5
    ) -> list[embeddings.Match]:
        return embeddings.match(s, name, limit)

    # After /match: the literal path must be tried first.
    @app.get("/api/concepts")
    def get_concepts(
        s: DbSession,
        q: str = "",
        show: Literal["several", "waiting", "gaps"] | None = None,
        after: str | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 40,
    ) -> Page[concepts.ConceptSummary]:
        return concepts.page(s, q, show, after, limit)

    @app.get("/api/concepts/{concept_id}")
    def get_concept(concept_id: int, s: DbSession) -> concepts.ConceptDetail:
        return concepts.detail(s, concept_id)

    @app.post("/api/pictures/{picture_id}/prefer")
    def prefer_picture(picture_id: int, s: DbSession) -> concepts.ConceptDetail:
        return concepts.prefer(s, picture_id)

    @app.put("/api/pictures/{picture_id}/tags")
    def put_picture_tags(picture_id: int, b: TagsIn, s: DbSession) -> concepts.ConceptDetail:
        return concepts.set_tags(s, picture_id, b.tags)

    @app.put("/api/pictures/{picture_id}/shows")
    def put_picture_shows(picture_id: int, b: specs.Shows, s: DbSession) -> concepts.ConceptDetail:
        return concepts.set_shows(s, picture_id, b)

    @app.put("/api/pictures/{picture_id}/regions")
    def put_picture_regions(
        picture_id: int, regions: list[specs.PictureRegion], s: DbSession
    ) -> list[specs.PictureRegion]:
        return concepts.set_regions(s, picture_id, regions)

    @app.get("/api/requests")
    def get_requests(
        s: DbSession, after: int | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 20
    ) -> Page[asks.RequestOut]:
        return asks.page(s, after, limit)

    @app.post("/api/requests")
    def post_request(b: RequestIn, s: DbSession) -> asks.RequestOut:
        return asks.create(s, b.name, b.audience, b.note, spec=b.spec)

    @app.delete("/api/requests/{request_id}")
    def delete_request(request_id: int, s: DbSession) -> asks.RequestOut:
        return asks.remove(s, request_id)

    @app.get("/api/v1/manifest")
    def get_manifest(s: DbSession, look: str | None = None) -> specs.Manifest:
        return library.manifest(s, look)

    def picture_response(
        name: str,
        s: Session,
        look: str | None,
        format: Literal["svg", "png"],
        size: int,
        tags: Sequence[str],
        asked: ColourRequest,
        background: library.Background = "white",
    ) -> Response:
        try:
            p = library.resolve_picture(s, name, look, tags)[0]
        except KeyError:
            if tags or not named.is_named(name) or not library.has_look(s, look):
                raise
            return drawn_response(named.draw(name, look or ""), format, size, background)
        response = bytes_response(p, format, size, s, {"Cache-Control": BY_NAME_CACHE}, asked, background)
        bg_tag = ":transparent" if background == "transparent" else ""
        response.headers["ETag"] = (
            f'"{response.headers["X-Etch-Sha256"]}{response.headers.get("X-Etch-Colours", "")}{bg_tag}"'
        )
        return response

    def drawn_response(
        a: named.Asset, format: Literal["svg", "png"], size: int, background: library.Background
    ) -> Response:
        data = (
            library.render(a.svg, size, background=background)
            if format == "png"
            else library.apply_background(a.svg, background)
        )
        bg_tag = ":transparent" if background == "transparent" else ""
        headers = {"Cache-Control": BY_NAME_CACHE, "X-Etch-Sha256": a.sha256, "ETag": f'"{a.sha256}{bg_tag}"'}
        return Response(data, media_type="image/png" if format == "png" else "image/svg+xml", headers=headers)

    def meta_of(name: str, s: Session, look: str | None, tags: Sequence[str]) -> specs.PictureMeta:
        try:
            return library.meta_by_name(s, name, look, tags)
        except KeyError:
            if tags or not named.is_named(name) or not library.has_look(s, look):
                raise
        a = named.draw(name, look or "")
        width, height = library.size_of(a.svg)
        return specs.PictureMeta(
            picture_id=0,  # drawn from its name, not stored
            concept_id=0,
            source_ref="drawn",
            status="approved",
            name=a.name,
            heading=a.name,
            kind=a.kind,
            look=a.look,
            svg_sha256=a.sha256,
            spec_version=None,
            regions=list(a.regions) or None,
            width=width,
            height=height,
            alt=a.alt,
            licence="",
            attribution=a.attribution,
            tags=[],
        )

    # Query forms avoid the ambiguity between a slash-bearing name ending `/meta` and the metadata suffix.
    @app.get("/api/v1/picture/meta")
    def get_picture_meta_by_query(
        name: Annotated[str, Query(min_length=1)], s: DbSession, look: str | None = None, tag: Tags = ()
    ) -> specs.PictureMeta:
        return meta_of(name, s, look, tag)

    @app.get(
        "/api/v1/picture",
        response_class=Response,
        responses={200: {"content": {"image/svg+xml": {}, "image/png": {}}}},
    )
    def get_picture_by_query(
        name: Annotated[str, Query(min_length=1)],
        s: DbSession,
        http: Request,
        look: str | None = None,
        format: Literal["svg", "png"] = "svg",
        size: Annotated[int, Query()] = 256,
        tag: Tags = (),
        colour: str | None = None,
        background: library.Background = "white",
    ) -> Response:
        return picture_response(name, s, look, format, size, tag, asked_colours(http, colour), background)

    @app.get("/api/v1/pictures/{name:path}/meta")
    def get_picture_meta_by_name(name: str, s: DbSession, look: str | None = None, tag: Tags = ()) -> specs.PictureMeta:
        return meta_of(name, s, look, tag)

    @app.get(
        "/api/v1/pictures/{name:path}",
        response_class=Response,
        responses={200: {"content": {"image/svg+xml": {}, "image/png": {}}}},
    )
    def get_picture_by_name(
        name: str,
        s: DbSession,
        http: Request,
        look: str | None = None,
        format: Literal["svg", "png"] = "svg",
        size: Annotated[int, Query()] = 256,
        tag: Tags = (),
        colour: str | None = None,
        background: library.Background = "white",
    ) -> Response:
        return picture_response(name, s, look, format, size, tag, asked_colours(http, colour), background)

    # By id. A concept's answer changes when a picture is approved, so it is held only briefly; one drawing never does.
    # `colour` is in each signature for the API's schema; `colour.<part>` cannot be, so both are read from the query.
    def asked_colours(http: Request, colour: str | None) -> ColourRequest:
        return colours.request({**http.query_params, **({"colour": colour} if colour else {})})

    def bytes_response(
        p: library.Picture,
        format: Literal["svg", "png"],
        size: int,
        s: Session,
        headers: dict[str, str],
        asked: ColourRequest,
        background: library.Background = "white",
    ) -> Response:
        svg_text, key = colours.paint(p, asked) if asked.asked() else (p.svg, "")
        data = (
            library.render(svg_text, size, background=background)
            if format == "png"
            else library.apply_background(svg_text, background)
        )
        media = "image/png" if format == "png" else "image/svg+xml"
        if asked.asked():
            # A picture's parts can be corrected, so a repainted one is not for ever.
            headers = {**headers, "Cache-Control": BY_ID_CACHE, "X-Etch-Colours": key}
        return Response(data, media_type=media, headers={**headers, "X-Etch-Sha256": p.sha256})

    images: dict[int | str, dict[str, Any]] = {200: {"content": {"image/svg+xml": {}, "image/png": {}}}}

    @app.get("/api/v1/concepts/{concept_id}/meta")
    def get_concept_meta(
        concept_id: int, s: DbSession, look: str | None = None, tag: Tags = (), fallback: str | None = None
    ) -> specs.PictureMeta:
        return library.concept_meta(s, concept_id, look, tag, fallback)

    @app.get("/api/v1/concepts/{concept_id}/picture", response_class=Response, responses=images)
    def get_concept_picture(
        concept_id: int,
        s: DbSession,
        http: Request,
        look: str | None = None,
        format: Literal["svg", "png"] = "svg",
        size: Annotated[int, Query()] = 256,
        tag: Tags = (),
        fallback: str | None = None,
        colour: str | None = None,
        background: library.Background = "white",
    ) -> Response:
        asked = asked_colours(http, colour)
        p = library.resolve_concept_picture(s, concept_id, look, tag, fallback, asked)[0]
        return bytes_response(p, format, size, s, {"Cache-Control": BY_ID_CACHE}, asked, background)

    @app.get("/api/v1/instances/{picture_id}/meta")
    def get_instance_meta(picture_id: int, s: DbSession) -> specs.PictureMeta:
        return library.instance_meta(s, picture_id)

    @app.get("/api/v1/instances/{picture_id}/picture", response_class=Response, responses=images)
    def get_instance_picture(
        picture_id: int,
        s: DbSession,
        http: Request,
        format: Literal["svg", "png"] = "svg",
        size: Annotated[int, Query()] = 256,
        colour: str | None = None,
        background: library.Background = "white",
    ) -> Response:
        p = library.instance(s, picture_id)[0]
        return bytes_response(p, format, size, s, FOREVER, asked_colours(http, colour), background)

    @app.get("/api/v1/colours")
    def get_coloured(
        colour: str,
        s: DbSession,
        concept: Annotated[Sequence[int], Query()] = (),
        part: str | None = None,
        kind: colours.Kind = "picture",
    ) -> list[colours.Coloured]:
        return colours.offering(s, colour, set(concept) if concept else None, part, kind)

    @app.put("/api/pictures/{picture_id}/parts")
    def put_parts(picture_id: int, parts: list[Part], s: DbSession) -> list[Part]:
        colours.of_kind(s, picture_id, "picture")
        return colours.set_parts(s, picture_id, parts)

    @app.post("/api/v1/status")
    def post_status(b: specs.StatusIn, s: DbSession) -> specs.StatusOut:
        return specs.StatusOut(available=library.available(s, b.items))

    @app.get("/api/v1/sources/{source_ref:path}/meta")
    def get_source_meta(source_ref: str, s: DbSession) -> specs.PictureMeta:
        return library.source_meta(s, source_ref)

    @app.post("/api/v1/requests")
    def post_v1_request(b: RequestIn, s: DbSession) -> asks.RequestOut:
        return asks.create(s, b.name, b.audience, b.note, spec=b.spec)

    @app.put("/api/pictures/{picture_id}/rig")
    def put_rig(picture_id: int, rig: animation.Rig, s: DbSession) -> animation.Rig:
        return animation.set_rig(s, picture_id, rig)

    @app.put("/api/assets/{asset_id}/physics")
    def put_physics(asset_id: int, body: animation.PhysicsBody, s: DbSession) -> animation.PhysicsBody:
        return animation.set_physics(s, asset_id, body)

    @app.get("/api/assets/{asset_id}/physics")
    def get_physics(asset_id: int, s: DbSession) -> animation.PhysicsBody:
        return animation.physics_of(s, asset_id)

    @app.get("/api/pictures/{picture_id}/elements")
    def get_elements(picture_id: int, s: DbSession) -> tags.Elements:
        return tags.elements(animation.drawing_of(s, picture_id))

    @app.get("/api/pictures/{picture_id}/elements.svg")
    def get_element_sheet(picture_id: int, s: DbSession) -> Response:
        return Response(tags.sheet(animation.drawing_of(s, picture_id)), media_type="image/svg+xml")

    @app.post("/api/pictures/{picture_id}/tags")
    def post_tags(picture_id: int, b: tags.TagsIn, s: DbSession) -> tags.TagsOut:
        saved = tags.propose(s, picture_id, b)
        autoapprove.moving_parts(s, only=saved.id)
        return tags.get(s, saved.id)

    @app.get("/api/tags")
    def get_tags(s: DbSession, picture_id: int | None = None, status: str | None = None) -> list[tags.TagsOut]:
        return tags.every(s, picture_id, status)

    @app.get("/api/tags/{tags_id}/svg")
    def get_tags_preview(tags_id: int, s: DbSession) -> Response:
        return Response(tags.preview(s, tags_id), media_type="image/svg+xml")

    @app.post("/api/tags/{tags_id}/approve")
    def approve_tags(tags_id: int, s: DbSession) -> tags.TagsOut:
        return tags.set_status(s, tags_id, "approved")

    @app.post("/api/tags/{tags_id}/reject")
    def reject_tags(tags_id: int, s: DbSession) -> tags.TagsOut:
        return tags.set_status(s, tags_id, "rejected")

    @app.post("/api/animations")
    def post_animation(b: animation.AnimationIn, s: DbSession) -> animation.AnimationOut:
        return animation.create(s, b)

    @app.get("/api/animations")
    def get_animations(s: DbSession, picture_id: int | None = None) -> list[animation.AnimationOut]:
        return animation.every(s, picture_id)

    @app.get("/api/animations/{animation_id}")
    def get_animation(animation_id: int, s: DbSession) -> animation.AnimationOut:
        return animation.get(s, animation_id)

    @app.get(
        "/api/animations/{animation_id}/svg",
        response_class=Response,
        responses={200: {"content": {"image/svg+xml": {}}}},
    )
    def get_animation_svg(animation_id: int, s: DbSession) -> Response:
        return Response(animation.svg(s, animation_id), media_type="image/svg+xml", headers=FOREVER)

    @app.get(
        "/api/animations/{animation_id}/mp4",
        response_class=FileResponse,
        responses={200: {"content": {"video/mp4": {}}}},
    )
    def get_animation_mp4(animation_id: int, s: DbSession) -> FileResponse:
        return FileResponse(animation_media.video(s, animation_id), media_type="video/mp4")

    @app.post("/api/assets/{asset_id}/impact-sound")
    def post_impact_sound(asset_id: int, b: ImpactSoundIn, s: DbSession) -> animation_media.ImpactSound:
        return animation_media.generate(s, asset_id, b.prompt, b.seed)

    @app.post("/api/animations/{animation_id}/approve")
    def approve_animation(animation_id: int, s: DbSession) -> animation.AnimationOut:
        return animation.set_status(s, animation_id, "approved")

    @app.post("/api/animations/{animation_id}/reject")
    def reject_animation(animation_id: int, s: DbSession, b: ReviewDecisionIn | None = None) -> animation.AnimationOut:
        return animation.set_status(s, animation_id, "rejected", b.note if b else "")

    add_maps(app, records, __version__)
    add_flags(app)
    add_models(app)
    add_sounds(app)
    add_bundle(app)
    add_legacy(app)
    # The render queue at /api/jobs: app-refresh asks what is running there before it restarts Etch. Work done inside a
    # request (ffmpeg, Blender, node) shows to it as a process of its own.
    add_jobs(app, lambda: looks.queue(database(app).engine()))

    @app.get("/api/v1/drawings")
    def get_drawings() -> list[coded.DrawnKind]:
        return list(coded.kinds())

    @app.post("/api/v1/drawings")
    def post_drawing(b: DrawingIn, s: DbSession) -> coded.Drawn:
        req = coded.DrawnRequest(kind=b.kind, params=b.params, look=b.look)
        return coded_saved.save(s, req) if b.save else coded.draw(req)

    web.add_web(app, STATIC, LANDING)  # last: its catch-all serves the web app at every other path
    return app


def run_deliveries(app: FastAPI) -> FastAPI:
    """Send waiting verdicts to strata-agent while `app` serves (`verdicts.py`): at start, after each decision and every
    quarter of an hour. New assets that pass the checks are approved (`autoapprove.py`) on the same clock."""
    inner = app.router.lifespan_context
    deliveries: Ticker = app.state.deliveries
    approvals: Ticker = app.state.approvals

    @asynccontextmanager
    async def lifespan(a: Any) -> AsyncGenerator[Any]:
        async with inner(a) as state:
            with deliveries, approvals:
                yield state

    app.router.lifespan_context = lifespan
    return app


def run_renders(app: FastAPI) -> FastAPI:
    """Draw the looks that are asked for while `app` serves (`solid/looks.py`): stills and renders each have a worker, and
    so does preparing what viewers read (`solid/ahead.py`)."""
    inner = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(a: Any) -> AsyncGenerator[Any]:
        async with inner(a) as state:
            engine = database(app).engine()
            running = [w.start() for w in [*looks.workers(engine), ahead.worker(engine)]]

            # What viewers read is made ahead: at start, then whatever was added or changed since.
            def prepare() -> None:  # a Ticker takes a returned number as its next wait, and `sweep` returns a count
                ahead.sweep(engine)

            sweeper = Ticker(ahead.SWEEP_S, prepare, name="prepare", immediately=True)
            try:
                with sweeper:
                    yield state
            finally:
                for w in running:
                    w.stop()

    app.router.lifespan_context = lifespan
    return app


def main(argv: Sequence[str] | None = None) -> None:
    web.serve(
        run_renders(run_deliveries(create_app())),
        argv,
        default_port=8376,
        banner=f"settings and records: {settings.SETTINGS.home()}",
    )
