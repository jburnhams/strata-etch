"""MCP tools that get an authoring agent a picture: from the library, or drawn from code (a clock, a map). The agent says
what it wants and need not know which of those it is. Nothing here starts another model. The one write is `save_variant`,
which files an edited picture (the same fox, sitting) as a candidate for a person to approve."""

import json
import re

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.names import parse_tags
from strata_python.contracts import ApiModel
from strata_python.db.web import Database
from strata_python.mcp import McpServer
from strata_python.svg.guard import validate_and_measure_svg

from etch import coded, geo, library, maps_saved
from etch.assets import PICTURES
from etch.iconsets import SETS
from etch.models import Look, Picture
from etch.specs import put_picture

MAX_SVG = 200_000  # what a drawing can place (strata-python svg.drawing)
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


class SaveVariantIn(ApiModel):
    picture: str = Field(description='The handle of the picture you started from ("#42")')
    svg: str = Field(description="Your edited SVG, whole")
    tags: list[str] = Field(min_length=1, max_length=4, description='What is different: ["sitting"]')


def _edited_look(db: Session, look: Look) -> str:
    """The look an edit of a picture in `look` is filed in. An imported set's look holds only that set's own pictures,
    so an edit goes to a look beside it that keeps its licence and credit."""
    if look.name not in SETS:
        return look.name
    name = f"{look.name}-edited"
    if db.scalar(select(Look.id).where(Look.name == name)) is None:
        credit = f"{look.attribution} Edited by Etch.".strip()
        # Not importer.add_look: it commits, which would drop the caller's locks before the variant is in.
        db.add(Look(name=name, title=f"{look.title}, edited"[:120], licence=look.licence, attribution=credit[:300]))
        db.flush()
    return name


def save_variant_of(db: Session, args: SaveVariantIn) -> dict[str, object]:
    m = re.fullmatch(r"#?(\d+)", args.picture.strip())
    if not m:
        raise ValueError('Say which picture you started from by its handle, such as "#42".')
    source, concept = PICTURES.locked(db, int(m[1]))
    if source.status != "approved":
        raise KeyError(f"Picture {args.picture} is not approved, so it cannot be edited.")
    tags = parse_tags(args.tags)
    if not tags:
        raise ValueError("Say what is different, such as sitting.")
    svg = args.svg.strip()
    if len(svg) > MAX_SVG:
        raise ValueError(f"The SVG is over {MAX_SVG} characters; simplify it.")
    validate_and_measure_svg(svg)
    merged = " ".join(sorted({*source.tags.split(), *tags.split()}))
    same = db.scalar(select(Picture).where(Picture.concept_id == concept.id, Picture.svg_sha256 == library.digest(svg)))
    if same is None:
        same = put_picture(
            db, concept.name, _edited_look(db, db.get_one(Look, source.look_id)), svg, source_ref=f"derived:{source.id}"
        )
        same.tags = merged
        db.commit()
    return {"picture": f"#{same.id}", "name": concept.name, "tags": same.tags.split(), "status": same.status}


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

    @mcp.tool(input=SaveVariantIn, errors=(ValueError, KeyError))
    def save_variant(args: SaveVariantIn) -> str:
        """Keep your edit of a library picture (a new pose, say) so it is found next time. A person approves it before
        anyone else is given it."""
        with Session(records.engine()) as s:
            return json.dumps(save_variant_of(s, args))
