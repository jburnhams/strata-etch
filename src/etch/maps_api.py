"""The maps routes and the `/mcp` tools, so a person, an app and an authoring agent ask for a map the same way."""

import json
from typing import Annotated, Literal, cast

from fastapi import FastAPI, Query, Response
from pydantic import Field
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel
from strata_python.db.web import Database, DbSession
from strata_python.mcp import McpServer
from strata_python.svg.render import render_svg_to_png

from etch import geo, library, mapdraw, maps_saved
from etch.flags_api import add_flag_tools
from etch.geo import MapRequest
from etch.picture_tools import add_picture_tools


class MapIn(MapRequest):
    save: bool = False  # file it in the library as a candidate to approve


class MapResult(mapdraw.MapOut):
    name: str | None = None  # set when saved
    picture_id: int | None = None


class DetectIn(ApiModel):
    text: str = Field(max_length=4000)


class DetectOut(ApiModel):
    request: MapRequest | None


class LocateIn(ApiModel):
    map: MapRequest  # the same request the map was drawn from
    x: float = Field(ge=0, le=1)  # where on it, as shares of its width and height
    y: float = Field(ge=0, le=1)
    target: str = ""  # a place to measure to
    nearest: Literal["city", "capital"] = "city"
    limit: int = Field(default=3, ge=1, le=20)


class PlaceOut(ApiModel):
    name: str
    kind: str
    country: str
    capital: bool
    lat: float
    lon: float
    population: int


class PlacesOut(ApiModel):
    items: list[PlaceOut]


class MapToolIn(MapRequest):
    text: str = Field(
        default="", description="The map in words; used for what the map shows; look, width and label_* still apply"
    )


class FindIn(ApiModel):
    query: str
    limit: int = Field(default=10, ge=1, le=50)


def places(query: str, limit: int) -> PlacesOut:
    return PlacesOut(
        items=[
            PlaceOut(
                name=p.name,
                kind=p.kind,
                country=p.country,
                capital=p.capital,
                lat=p.at[1],
                lon=p.at[0],
                population=p.pop,
            )
            for p in geo.search(query, limit)
        ]
    )


def produce(db: Session, req: MapRequest, save: bool) -> MapResult:
    if save:
        saved = maps_saved.save(db, req)
        return MapResult(**saved.map.model_dump(), name=saved.name, picture_id=saved.picture_id)
    return MapResult(**maps_saved.draw(db, req).model_dump())


def add_maps(app: FastAPI, records: Database, version: str) -> None:
    @app.post("/api/v1/maps")
    def post_map(b: MapIn, s: DbSession) -> MapResult:
        return produce(s, MapRequest(**b.model_dump(exclude={"save"})), b.save)

    @app.get(
        "/api/v1/maps", response_class=Response, responses={200: {"content": {"image/svg+xml": {}, "image/png": {}}}}
    )
    def get_map(
        s: DbSession,
        area: str = "world",
        view: Literal["flat", "globe"] = "flat",
        by: Literal["countries", "continents"] = "countries",
        centre: str = "",  # "lat,lon": which way a globe looks, and where its dot goes
        dot: bool = False,
        countries: bool = False,
        seas: bool = False,
        capitals: bool = False,
        cities: Annotated[int, Query(ge=0, le=geo.MAX_CITIES)] = 0,
        name: Annotated[list[str], Query()] = [],  # noqa: B006 - FastAPI copies it
        highlight: Annotated[list[str], Query()] = [],  # noqa: B006
        label_order: Literal["size", "importance"] = "size",
        label_size: Annotated[int | None, Query(ge=8, le=64)] = None,
        label_spacing: Literal["tight", "normal", "roomy"] = "normal",
        max_labels: Annotated[int | None, Query(ge=1, le=300)] = None,
        click_seas: bool = False,
        tap_seas: Annotated[list[str], Query()] = [],  # noqa: B006
        click_capitals: bool = False,
        click_cities: Annotated[int, Query(ge=0, le=geo.MAX_CITIES)] = 0,
        look: str | None = None,
        width: Annotated[int, Query(ge=200, le=2000)] = 800,
        format: Literal["svg", "png"] = "svg",
    ) -> Response:
        req = MapRequest(
            area=area,
            view=view,
            by=by,
            centre=cast("tuple[float, float]", centre.split(",")) if centre else None,
            dot=dot,
            countries=countries,
            seas=seas,
            capitals=capitals,
            cities=cities,
            names=name,
            highlight=highlight,
            label_order=label_order,
            label_size=label_size,
            label_spacing=label_spacing,
            max_labels=max_labels,
            click_seas=click_seas,
            tap_seas=tap_seas,
            click_capitals=click_capitals,
            click_cities=click_cities,
            look=look,
            width=width,
        )
        svg = maps_saved.draw(s, req).svg
        if format == "png":
            return Response(render_svg_to_png(svg, font_files=library.FONTS), media_type="image/png")
        return Response(svg, media_type="image/svg+xml")

    @app.post("/api/v1/maps/detect")
    def detect_map(b: DetectIn) -> DetectOut:
        return DetectOut(request=geo.detect(b.text))

    @app.post("/api/v1/maps/locate")
    def locate_click(b: LocateIn) -> mapdraw.Located:
        return mapdraw.locate(b.map, b.x, b.y, b.target, b.nearest, b.limit)

    @app.get("/api/v1/places")
    def get_places(q: str, limit: Annotated[int, Query(ge=1, le=50)] = 20) -> PlacesOut:
        return places(q, limit)

    mcp = McpServer(name="etch", version=version)

    @mcp.tool(input=FindIn)
    def find_places(args: FindIn) -> str:
        """Look up countries, seas, continents and cities by part of a name, with their latitude and longitude."""
        return places(args.query, args.limit).model_dump_json()

    @mcp.tool(input=MapToolIn, errors=(ValueError, KeyError))
    def make_map(args: MapToolIn) -> str:
        """Draw an accurate map or globe from real geography, for a picture, story or diagram. Never draw coasts or
        borders yourself: ask for them here. Say the area ("world", a continent, "uk", or country names) and what to
        label (countries, seas, capitals, cities, names), how big and how
        spaced the text is (label_size, label_spacing, max_labels, label_order), or describe it in `text`. Markers put Etch pictures or words
        at places. Answers with the SVG (each shape has an id), its alt text, the region ids and what was labelled."""
        if args.text:
            found = geo.detect(args.text)
            if found is None:
                raise ValueError("No map or globe is asked for in that text; say which area and what to label.")
            # How it is drawn comes from the fields; what it shows comes from the words.
            for field in (
                "look",
                "width",
                "label_order",
                "label_size",
                "label_spacing",
                "max_labels",
                "click_seas",
                "tap_seas",
                "click_capitals",
                "click_cities",
            ):
                setattr(found, field, getattr(args, field))
            req = found
        else:
            req = MapRequest(**args.model_dump(exclude={"text"}))
        with Session(records.engine()) as s:
            out = maps_saved.draw(s, req)
        return json.dumps(
            {
                "svg": out.svg,
                "alt": out.alt,
                "width": out.width,
                "height": out.height,
                "regions": [{"id": r.id, "label": r.label} for r in out.regions],
                "labelled": [x.name for x in out.labels],
                "dropped": out.dropped,
                "attribution": out.attribution,
            }
        )

    add_picture_tools(mcp, records)
    add_flag_tools(mcp, records)
    mcp.mount(app)
