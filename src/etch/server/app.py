"""The application server: `./etch serve` starts the FastAPI backend and serves the built React app.

    ./etch serve [--host 127.0.0.1] [--port 8375]

From strata-python: GET /api/health, GET and PUT /api/settings, GET /api/system, /api/docs, /api/openapi.json, the
error answers ({detail, payload}) and the web app's pages. This app's own routes:

    GET    /api/pictures?q=&status=&look=&category=&after=&limit=   one page of the library (a Page of PictureSummary)
    GET    /api/pictures/facets                                      what the library holds, for its filters
    GET    /api/pictures/{id}                                        one picture with where it came from
    GET    /api/pictures/{id}/svg                                    its SVG (image/svg+xml)
    GET    /api/pictures/{id}/png?size=                              the same as a PNG, 16 to 1024 px wide (image/png)
    POST   /api/pictures/{id}/approve | /unapprove                   set its status
    GET    /api/concepts/match?name=&limit=                          concepts nearest a name in meaning (needs `etch embed`)
    GET    /api/requests?after=&limit=                               requests, newest first, with their answers
    POST   /api/requests {name, audience?, note?}                    ask for a picture
    DELETE /api/requests/{id}                                        remove a request

The two image routes answer bytes, not an `ApiModel`, so they are not in the generated types: the web app puts their
URL (`api.url`) in an `<img>`. A picture's drawn content never changes, so they are cached for a year per id and size.

Every other path serves the web app (`src/etch/server/static/index.html` when built with `cd web && npm run build`,
else the plain stand-in `landing.html`), so a reload or a shared link opens that screen. The routes are typed (response
models from `library` and `requests`), so `./etch openapi` writes `web/openapi.json` and the web app's types come from it."""

import os
from collections.abc import Sequence
from typing import Annotated

from fastapi import FastAPI, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from strata_python import web
from strata_python.contracts import Page
from strata_python.db.web import DbSession, add_database

from etch import __version__, db, embeddings, library, settings, system
from etch import requests as asks

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
LANDING = os.path.join(HERE, "landing.html")
COMMIT = web.source_commit(__file__)  # None when installed from a wheel
FOREVER = {"Cache-Control": "public, max-age=31536000, immutable"}  # a picture's drawn content never changes


class RequestIn(BaseModel):
    name: str
    audience: str | None = None
    note: str = ""


def create_app() -> FastAPI:
    app = web.base_app("etch", __version__, settings.SETTINGS, commit=COMMIT)
    # ValueError answers 400 and KeyError 404, each with its sentence: no try/except in the routes.
    web.add_error_handlers(app)
    # Opened and migrated on the first request that needs it, so a server nobody uses makes no database.
    records = add_database(app, db.PROJECT, default=db.default_url)

    # Annotated with its model, so the schema's EtchSystemInfo lists these fields and the web types have them.
    def numbers() -> system.AppNumbers:
        with Session(records.engine()) as s:
            facets = library.facets(s)
            approved = next((c.count for c in facets.statuses if c.name == "approved"), 0)
            return system.AppNumbers(
                pictures=facets.total,
                approved=approved,
                requests=asks.count(s),
                home_bytes=system.folder_bytes(settings.SETTINGS.home()),
            )

    web.add_system(app, __version__, commit=COMMIT, folders={"home": settings.SETTINGS.home}, extra=numbers)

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
    ) -> Page[library.PictureSummary]:
        return library.search(s, q, status, look, category, after, limit)

    @app.get("/api/pictures/facets")
    def get_facets(s: DbSession) -> library.Facets:
        return library.facets(s)

    @app.get("/api/pictures/{picture_id}")
    def get_picture(picture_id: int, s: DbSession) -> library.PictureDetail:
        return library.detail(s, picture_id)

    @app.get(
        "/api/pictures/{picture_id}/svg", response_class=Response, responses={200: {"content": {"image/svg+xml": {}}}}
    )
    def get_picture_svg(picture_id: int, s: DbSession) -> Response:
        return Response(library.svg(s, picture_id), media_type="image/svg+xml", headers=FOREVER)

    @app.get("/api/pictures/{picture_id}/png", response_class=Response, responses={200: {"content": {"image/png": {}}}})
    def get_picture_png(picture_id: int, s: DbSession, size: Annotated[int, Query()] = 256) -> Response:
        return Response(library.png(s, picture_id, size), media_type="image/png", headers=FOREVER)

    @app.post("/api/pictures/{picture_id}/approve")
    def approve_picture(picture_id: int, s: DbSession) -> library.PictureDetail:
        return library.set_status(s, picture_id, "approved")

    @app.post("/api/pictures/{picture_id}/unapprove")
    def unapprove_picture(picture_id: int, s: DbSession) -> library.PictureDetail:
        return library.set_status(s, picture_id, "candidate")

    @app.get("/api/concepts/match")
    def get_concept_matches(
        s: DbSession, name: str, limit: Annotated[int, Query(ge=1, le=20)] = 5
    ) -> list[embeddings.Match]:
        return embeddings.match(s, name, limit)

    @app.get("/api/requests")
    def get_requests(
        s: DbSession, after: int | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 20
    ) -> Page[asks.RequestOut]:
        return asks.page(s, after, limit)

    @app.post("/api/requests")
    def post_request(b: RequestIn, s: DbSession) -> asks.RequestOut:
        return asks.create(s, b.name, b.audience, b.note)

    @app.delete("/api/requests/{request_id}")
    def delete_request(request_id: int, s: DbSession) -> asks.RequestOut:
        return asks.remove(s, request_id)

    web.add_web(app, STATIC, LANDING)  # last: its catch-all serves the web app at every other path
    return app


def main(argv: Sequence[str] | None = None) -> None:
    web.serve(create_app(), argv, default_port=8375, banner=f"settings and records: {settings.SETTINGS.home()}")
