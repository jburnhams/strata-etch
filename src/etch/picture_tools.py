"""MCP tools that get an authoring agent a picture: from the library, or drawn from code (a clock, a map). The agent says
what it wants and need not know which of those it is. Nothing here starts another model, and nothing is filed."""

import json
import re

from pydantic import Field
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel
from strata_python.db.web import Database
from strata_python.mcp import McpServer

from etch import coded, geo, library, maps_saved

SIZE = re.compile(r'<svg\b[^>]*?viewBox="[\d.-]+ [\d.-]+ ([\d.]+) ([\d.]+)"')


class FindPictureIn(ApiModel):
    description: str = Field(description='What the picture shows: "fox", "a clock showing half past two"')
    look: str | None = None
    limit: int = Field(default=8, ge=1, le=20)


class GetPictureIn(ApiModel):
    picture: str = Field(
        description='A handle from find_picture ("#42"), or a description of something drawn from code'
    )
    look: str | None = None
    svg: bool = Field(
        default=False, description="Also return the SVG source, to copy or edit (for example to change a pose)"
    )


def find(db: Session, args: FindPictureIn) -> dict[str, object]:
    out: dict[str, object] = {}
    if coded.detect(args.description) or geo.detect(args.description):
        out["drawn_from_code"] = args.description  # get_picture takes the same words
    page = library.search(db, args.description, "approved", args.look, None, None, args.limit)
    out["library"] = [
        {"picture": f"#{p.id}", "name": p.name, "look": p.look, "tags": p.picture_tags} for p in page.items
    ]
    if not out["library"] and "drawn_from_code" not in out:
        kinds = ", ".join(k.kind for k in coded.kinds())
        out["nothing_found"] = (
            "Etch has no such picture: draw it yourself, or search for a simpler name. "
            f"It also draws maps and these from code: {kinds}."
        )
    return out


def _picture(svg: str, include_svg: bool, **about: object) -> dict[str, object]:
    size = SIZE.search(svg)
    if size:
        about |= {"width": float(size[1]), "height": float(size[2])}
    return about | ({"svg": svg} if include_svg else {})


def get(db: Session, args: GetPictureIn) -> dict[str, object]:
    words = args.picture.strip()
    if m := re.fullmatch(r"#?(\d+)", words):
        d = library.detail(db, int(m[1]))
        if d.status != "approved":
            raise KeyError(f"Picture {words} is not approved, so it cannot be used.")
        return _picture(
            library.svg(db, d.id), args.svg,
            picture=f"#{d.id}", name=d.name, look=d.look, alt=d.spec.alt if d.spec else "", attribution=d.attribution,
        )  # fmt: skip
    if drawn := coded.detect(words):
        drawn.look = args.look if args.look in coded.LOOKS else None
        made = coded.draw(drawn)
        return _picture(
            made.svg,
            args.svg,
            picture=words,
            name=made.name,
            look=made.look,
            alt=made.alt,
            attribution=coded.ATTRIBUTION,
        )
    if wanted := geo.detect(words):
        wanted.look = args.look
        chart = maps_saved.draw(db, wanted)
        return _picture(
            chart.svg, args.svg,
            picture=words, name=f"map:{chart.area}", look=chart.look, alt=chart.alt, attribution=chart.attribution,
        )  # fmt: skip
    p, _, _ = library.resolve_picture(db, words, args.look)
    return get(db, args.model_copy(update={"picture": f"#{p.id}"}))


def add_picture_tools(mcp: McpServer, records: Database) -> None:
    @mcp.tool(input=FindPictureIn, errors=(ValueError, KeyError))
    def find_picture(args: FindPictureIn) -> str:
        """Find a picture for a scene or diagram before drawing your own: approved pictures in the library (animals,
        objects and so on), and whether Etch can draw it exactly from code (clocks, fractions, coins, maps...)."""
        with Session(records.engine()) as s:
            return json.dumps(find(s, args))

    @mcp.tool(input=GetPictureIn, errors=(ValueError, KeyError))
    def get_picture(args: GetPictureIn) -> str:
        """Get one picture by its handle or description: its size, alt text and attribution. Set `svg` only when you
        need the source, to place it in your own SVG or to start from it (the same fox in another pose)."""
        with Session(records.engine()) as s:
            return json.dumps(get(s, args))
