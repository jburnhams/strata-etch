"""Which elements of a drawing move, and how.

Every element (`pieces`) belongs to one part, and the parts make a tree from one root, the body. A part is `attached` (no
motion of its own: it goes where its parent goes), `still` (fixed to the stage, whatever else moves) or moves on its parent
about its pivot. Tags are proposed (by a person, a model or the drawing agent) and approved like a picture; the newest
approved set is the drawing's. How heavy and how big the thing is belongs to the thing (`animation.PhysicsBody`), not here."""

import copy
import datetime
import math
import xml.etree.ElementTree as ET
from typing import Literal

from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch import pieces
from etch.models import PartTags, Picture

Moves = Literal["body", "attached", "still", "wheel", "hinge", "slider", "chain", "soft"]
Turn = Literal["clockwise", "anticlockwise", "either"]
_PIVOTED = ("wheel", "hinge", "soft", "chain")
STATUSES = ("candidate", "approved", "rejected")


class Part(ApiModel):
    name: str = Field(min_length=1, max_length=60)
    moves: Moves
    elements: list[int] = Field(default_factory=list[int], max_length=2000)
    parent: str | None = None
    pivot: tuple[float, float] | None = Field(default=None, description="drawing units; where it turns about")
    limits: tuple[float, float] | None = Field(default=None, description="degrees from the drawn pose, hinge and soft")
    travel: tuple[float, float] | None = Field(default=None, description="a slider's far end, from where it is drawn")
    turn: Turn = Field(default="either", description="which way a wheel goes round, as seen on screen")

    @model_validator(mode="after")
    def _has_what_it_needs(self) -> "Part":
        if self.moves in _PIVOTED and self.pivot is None:
            raise ValueError(f"The {self.moves} {self.name!r} needs a pivot.")
        if self.moves == "slider" and self.travel is None:
            raise ValueError(f"The slider {self.name!r} needs its travel.")
        return self


class Tags(ApiModel):
    parts: list[Part] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _one_tree(self) -> "Tags":
        by_name = {p.name: p for p in self.parts}
        if len(by_name) != len(self.parts):
            raise ValueError("Two parts have the same name.")
        roots = [p.name for p in self.parts if p.parent is None]
        if len(roots) != 1 or by_name[roots[0]].moves != "body":
            raise ValueError("Exactly one part is the body, with no parent.")
        for part in self.parts:
            if part.parent is not None and part.moves == "body":
                raise ValueError(f"Only the root is the body; {part.name!r} has a parent.")
            seen = {part.name}
            up = part.parent
            while up is not None:
                if up not in by_name:
                    raise ValueError(f"{part.name!r} hangs from {up!r}, which is not a part.")
                if up in seen:
                    raise ValueError(f"The parts hang from each other in a loop at {up!r}.")
                seen.add(up)
                up = by_name[up].parent
        return self


class TagsIn(ApiModel):
    tags: Tags
    source: str = Field(default="person", max_length=120, description='who says so: "person", a model, an agent run')


class TagsOut(ApiModel):
    id: int
    picture_id: int
    tags: Tags
    status: str
    source: str
    note: str
    created: datetime.datetime


class Element(ApiModel):
    n: int
    tag: str
    box: tuple[float, float, float, float] | None


class Elements(ApiModel):
    """A drawing's elements by number, for whoever is tagging it. `sheet` shows each one picked out."""

    view_box: str
    elements: list[Element]


def _picture(db: Session, picture_id: int) -> Picture:
    found = db.get(Picture, picture_id)
    if found is None:
        raise KeyError(f"There is no picture {picture_id}.")
    return found


def _box(element: ET.Element) -> tuple[float, float, float, float] | None:
    """Around a shape in its own coordinates."""

    def number(name: str) -> float:
        return float(element.get(name, "0"))

    tag = element.tag.rpartition("}")[2]
    if tag == "path":
        found = [box for _, box in pieces.subpaths(element.get("d", ""))]
        if not found:
            return None
        return (min(b[0] for b in found), min(b[1] for b in found), max(b[2] for b in found), max(b[3] for b in found))
    if tag in ("circle", "ellipse"):
        rx = number("r") or number("rx")
        ry = number("r") or number("ry")
        return (number("cx") - rx, number("cy") - ry, number("cx") + rx, number("cy") + ry)
    if tag == "rect":
        return (number("x"), number("y"), number("x") + number("width"), number("y") + number("height"))
    return None


def elements(drawing: str) -> Elements:
    root, found = pieces.cut(drawing)
    return Elements(
        view_box=root.get("viewBox", "0 0 512 512"),
        elements=[Element(n=n, tag=e.tag.rpartition("}")[2], box=_box(e)) for n, e in enumerate(found)],
    )


def _leaves(copied: ET.Element, found: list[ET.Element], root: ET.Element) -> list[ET.Element]:
    """The elements of a copied drawing that stand where ``found`` stands in the original."""
    at = {id(e): i for i, e in enumerate(root.iter())}
    every = list(copied.iter())
    return [every[at[id(e)]] for e in found]


def sheet(drawing: str, cell: int = 200) -> str:
    """One cell per element, with that element in magenta and the rest faint."""
    root, found = pieces.cut(drawing)
    for element in found:
        element.attrib.pop("style", None)
    count = len(found)
    across = math.ceil(math.sqrt(count)) or 1
    out: list[str] = []
    for n in range(count):
        cut = copy.deepcopy(root)
        for m, element in enumerate(_leaves(cut, found, root)):
            if m == n:
                element.set("fill", "#ff00ff")
                element.set("stroke", "#ff00ff")
            else:
                element.set("opacity", "0.2")
        x, y = (n % across) * cell, (n // across) * (cell + 20)
        cut.attrib.update({"x": str(x), "y": str(y + 20), "width": str(cell), "height": str(cell)})
        out.append(f'<text x="{x + 4}" y="{y + 16}" font-size="16">{n}</text>{ET.tostring(cut, encoding="unicode")}')
    width, height = across * cell, math.ceil(count / across) * (cell + 20)
    return (
        f'<svg xmlns="{pieces.SVG}" viewBox="0 0 {width} {height}" width="{width}" height="{height}">'
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>{"".join(out)}</svg>'
    )


def _complete(tags: Tags, count: int) -> Tags:
    """Every element in exactly one part. One left out goes to the body, which is what not moving means."""
    named = [n for part in tags.parts for n in part.elements]
    wrong = sorted({n for n in named if not 0 <= n < count})
    if wrong:
        raise ValueError(f"The drawing has elements 0 to {count - 1}, so there is no element {wrong[0]}.")
    twice = sorted({n for n in named if named.count(n) > 1})
    if twice:
        raise ValueError(f"Element {twice[0]} is in two parts.")
    rest = sorted(set(range(count)) - set(named))
    return Tags(
        parts=[
            p.model_copy(update={"elements": sorted(p.elements + rest)}) if p.parent is None else p for p in tags.parts
        ]
    )


def _out(row: PartTags) -> TagsOut:
    return TagsOut(
        id=row.id,
        picture_id=row.asset_id,
        tags=Tags.model_validate(row.tags),
        status=row.status,
        source=row.source,
        note=row.note,
        created=row.created,
    )


def propose(db: Session, picture_id: int, ask: TagsIn) -> TagsOut:
    picture = _picture(db, picture_id)
    complete = _complete(ask.tags, len(pieces.cut(picture.svg)[1]))
    row = PartTags(asset_id=picture.id, tags=complete.model_dump(mode="json"), pieces=pieces.VERSION, source=ask.source)
    db.add(row)
    db.commit()
    return _out(row)


def get(db: Session, tags_id: int) -> TagsOut:
    return _out(_row(db, tags_id))


def declared(drawing: str) -> Tags | None:
    """The parts a drawing says it has, or None when it says nothing: how the drawing agent tags as it draws.

    `data-moves` on a shape or `<g>` marks a part named by its `id`, with `data-pivot="x y"`, `data-limits="low high"` and
    `data-travel="dx dy"` as the way of moving needs; a wheel may say `data-turn="clockwise"` or "anticlockwise". It hangs from the marked element around it, or from the id in
    `data-on`, else from the body. Coordinates are the drawing's. ValueError when what it says does not make sense."""
    root, found = pieces.cut(drawing)
    marked = [e for e in root.iter() if e.get("data-moves")]
    if not marked:
        return None
    up = {child: parent for parent in root.iter() for child in parent}

    def nearest(element: ET.Element | None) -> ET.Element | None:
        while element is not None and not element.get("data-moves"):
            element = up.get(element)
        return element

    def pair(element: ET.Element, name: str) -> tuple[float, float] | None:
        words = element.get(name, "").replace(",", " ").split()
        if words and len(words) != 2:
            raise ValueError(f"{name} is two numbers, not {element.get(name)!r}.")
        return (float(words[0]), float(words[1])) if words else None

    names = {e: e.get("id") or f"part {n + 1}" for n, e in enumerate(marked)}
    body = "body" if "body" not in names.values() else "the body"
    holds = [nearest(e) for e in found]
    parts = [Part(name=body, moves="body", elements=[n for n, held in enumerate(holds) if held is None])]
    for element in marked:
        outer = nearest(up.get(element))
        parts.append(
            Part.model_validate(
                {
                    "name": names[element],
                    "moves": element.get("data-moves"),
                    "elements": [n for n, held in enumerate(holds) if held is element],
                    "parent": element.get("data-on") or (names[outer] if outer is not None else body),
                    "pivot": pair(element, "data-pivot"),
                    "limits": pair(element, "data-limits"),
                    "travel": pair(element, "data-travel"),
                    "turn": element.get("data-turn") or "either",
                }
            )
        )
    return Tags(parts=parts)


def every(db: Session, picture_id: int | None = None, status: str | None = None) -> list[TagsOut]:
    """Newest first."""
    query = select(PartTags).order_by(PartTags.id.desc())
    if picture_id is not None:
        query = query.where(PartTags.asset_id == picture_id)
    if status is not None:
        query = query.where(PartTags.status == status)
    return [_out(row) for row in db.scalars(query)]


def _row(db: Session, tags_id: int) -> PartTags:
    found = db.get(PartTags, tags_id)
    if found is None:
        raise KeyError(f"There are no tags {tags_id}.")
    return found


def set_status(db: Session, tags_id: int, status: str, note: str = "") -> TagsOut:
    if status not in STATUSES:
        raise ValueError(f"A status is one of {', '.join(STATUSES)}.")
    row = _row(db, tags_id)
    row.status, row.note = status, note
    db.commit()
    return _out(row)


def _frames(part: Part) -> str:
    """One second of each way of moving, for looking at: not physics."""
    if part.moves == "wheel":
        if part.turn == "either":  # round one way and back
            return "0%,100%{transform:rotate(0deg)}50%{transform:rotate(360deg)}"
        degrees = 360 if part.turn == "clockwise" else -360
        return f"from{{transform:rotate(0deg)}}to{{transform:rotate({degrees}deg)}}"
    if part.moves == "slider" and part.travel:
        return (
            f"0%,100%{{transform:translate(0,0)}}50%{{transform:translate({part.travel[0]:g}px,{part.travel[1]:g}px)}}"
        )
    low, high = part.limits or (-10.0, 10.0)
    return (
        f"0%,50%,100%{{transform:rotate(0deg)}}25%{{transform:rotate({high / 2:g}deg)}}"
        f"75%{{transform:rotate({low / 2:g}deg)}}"
    )


def preview(db: Session, tags_id: int, seconds: float = 2.0) -> str:
    """The drawing with every moving part moving, as one SVG with CSS keyframes."""
    row = _row(db, tags_id)
    return animate(_picture(db, row.asset_id).svg, Tags.model_validate(row.tags), seconds)


def animate(drawing: str, tags: Tags, seconds: float = 2.0) -> str:
    """`preview` for a drawing and tags that are not stored."""
    root, found = pieces.cut(drawing)
    by_name = {p.name: p for p in tags.parts}
    moving = {
        p.name: f"etch-part-{i}" for i, p in enumerate(tags.parts) if p.moves not in ("body", "attached", "still")
    }
    css: list[str] = []
    for part in tags.parts:
        if part.name not in moving:
            continue
        name = moving[part.name]
        px, py = part.pivot or (0.0, 0.0)
        css.append(f".{name}{{transform-origin:{px:g}px {py:g}px;animation:{name} {seconds:g}s linear infinite}}")
        css.append(f"@keyframes {name}{{{_frames(part)}}}")
    parents = {child: parent for parent in root.iter() for child in parent}
    of = {n: part for part in tags.parts for n in part.elements}
    for n, element in enumerate(found):
        chain: list[str] = []
        part: Part | None = of[n]
        while part is not None and part.moves != "still":
            if part.name in moving:
                chain.append(moving[part.name])
            part = by_name[part.parent] if part.parent else None
        if not chain:
            continue
        parent = parents[element]
        at = list(parent).index(element)
        parent.remove(element)
        wrapped = element
        for name in chain:  # nearest first, so the body's side ends up outermost
            group = ET.Element(f"{{{pieces.SVG}}}g", {"class": name})
            group.append(wrapped)
            wrapped = group
        parent.insert(at, wrapped)
    if css:
        style = ET.Element(f"{{{pieces.SVG}}}style")
        style.text = "".join(css) + "@media (prefers-reduced-motion:reduce){[class^=etch-part]{animation:none}}"
        root.insert(0, style)
    return ET.tostring(root, encoding="unicode")
