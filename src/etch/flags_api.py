"""The flag routes and MCP tool. Only approved flags are served; fetching them is `etch import flags`."""

import json
from typing import Annotated, Literal

from fastapi import FastAPI, Query, Response
from pydantic import Field
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel
from strata_python.db.web import Database, DbSession
from strata_python.mcp import McpServer
from strata_python.svg.render import render_svg_to_png

from etch import flags, library

MIN_WIDTH, MAX_WIDTH, DEFAULT_WIDTH = 16, 2000, 600


class FlagToolIn(ApiModel):
    country: str = Field(description='A country by name or ISO 3166 code: "France", "Holland", "JP", "GBR"')
    svg: bool = Field(default=False, description="Also return the SVG source, to place in your own SVG")


def add_flags(app: FastAPI) -> None:
    @app.get("/api/v1/flags/{country}/meta")
    def get_flag_meta(country: str, s: DbSession) -> flags.Flag:
        return flags.get(s, country)

    @app.get(
        "/api/v1/flags/{country}",
        response_class=Response,
        responses={200: {"content": {"image/svg+xml": {}, "image/png": {}}}},
    )
    def get_flag(
        country: str,
        s: DbSession,
        format: Literal["svg", "png"] = "svg",
        width: Annotated[int, Query(ge=MIN_WIDTH, le=MAX_WIDTH)] = DEFAULT_WIDTH,  # PNG only; the height follows
    ) -> Response:
        flag = flags.get(s, country)
        # The terms travel with the image, for a caller that never asks for the metadata.
        headers = {
            "Link": f'<{flag.source_url}>; rel="source"',
            "X-Licence": flag.licence.encode("ascii", "replace").decode(),
        }
        if format == "png":
            png = render_svg_to_png(flag.svg, width=width, font_files=library.FONTS)
            return Response(png, media_type="image/png", headers=headers)
        return Response(flag.svg, media_type="image/svg+xml", headers=headers)


def add_flag_tools(mcp: McpServer, records: Database) -> None:
    @mcp.tool(input=FlagToolIn, errors=(ValueError, KeyError))
    def get_flag(args: FlagToolIn) -> str:
        """Get a country's official flag, with its source page and licence. Never draw a national flag yourself: ask
        here. Set `svg` only when you need the source."""
        with Session(records.engine()) as s:
            flag = flags.get(s, args.country)
        return json.dumps(flag.model_dump(mode="json", exclude=None if args.svg else {"svg"}))
