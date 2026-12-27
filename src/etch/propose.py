"""A first pass at which part of a picture can be repainted, by rule, for a person to look over.

Two questions, answered apart. What colours the thing may be is a fact about the thing, so strata-taxonomy answers it
(`colouring`). Which shades of this drawing are its body is read off the drawing: shades are grouped by hue, each group is
measured by how much of the picture changes when it is repainted, and one group has to clearly stand out. Anything less
clear is left without parts, which is safe: it is only ever offered as drawn."""

import html
import io
import re
from base64 import b64encode
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from itertools import batched

from PIL import Image, ImageChops
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python import colours
from strata_python.clients.taxonomy import Colouring
from strata_python.svg.render import render_svg_to_png

from etch.colours import names, parts_of, set_parts
from etch.models import Concept, Look, Picture

_SIZE = 96
_BEHIND = "#ff00fe"  # a colour no drawing uses, so what was drawn can be told from what was not
_GREY = 0.06  # OKLCh chroma below this is trim: outlines, highlights, metal
_SAME_HUE = 25.0  # degrees
# Further than this from the body's own shade, a shade of the group may as well be another thing (toast in a red toaster,
# the arrow over a tray), so nothing is offered: half a thing repainted is as wrong as two.
_ONE_THING = 12.0  # degrees
_MOSTLY = 0.35  # of the drawn pixels, for a group to be the body
_RIVAL = 0.5  # of the body's share: a second colour this large means neither is "the" colour
# A hex colour, not an id that happens to read as one (`url(#abc)`, `href="#abc"`).
_HEX = re.compile(r"""(?<!url\()(?<!url\(["'])(?<!href=["'])#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b""")
# Looks whose colours are the fact being shown.
_KEPT_LOOKS = frozenset(("official",))


@dataclass(frozen=True)
class Proposal:
    asset_id: int
    name: str
    part: colours.Part | None
    why: str  # the share of the picture the part covers, or why there is none
    svg: str


def _pixels(svg: str) -> Image.Image:
    return Image.open(io.BytesIO(render_svg_to_png(svg, width=_SIZE, background=_BEHIND))).convert("RGB")


def _count(mask: Image.Image) -> int:
    return mask.histogram()[255]


def _over(one: Image.Image, other: Image.Image) -> Image.Image:
    """Where two renders differ enough to see."""
    r, g, b = ImageChops.difference(one, other).split()
    return ImageChops.add(ImageChops.add(r, g), b).point([255 if i > 30 else 0 for i in range(256)])


def _share(svg: str, base: Image.Image, drawn: Image.Image, shades: Sequence[str]) -> float:
    """How much of what is drawn changes when these shades do."""
    trial = "#00ff00" if shades[0] != "#00ff00" else "#0000ff"
    part = colours.Part(id="trial", default=shades[0], shades=list(shades[1:]), any_colour=True)
    changed = ImageChops.multiply(_over(base, _pixels(colours.recolour_svg(svg, [part], {"trial": trial}))), drawn)
    return _count(changed) / max(1, _count(drawn))


def _apart(one: float, other: float) -> float:
    return min(abs(one - other) % 360, 360 - abs(one - other) % 360)


def body(svg: str) -> tuple[list[str], str]:
    """The shades of the drawing's main colour, largest first, and what share they cover; no shades, and why, when no
    colour clearly is the main one."""
    shades = sorted({colours.hex_value(m) for m in _HEX.findall(svg)})
    groups: list[tuple[float, list[str]]] = []
    for shade in sorted(shades, key=lambda s: -colours._lch(s)[1]):  # pyright: ignore[reportPrivateUsage]
        _, chroma, hue = colours._lch(shade)  # pyright: ignore[reportPrivateUsage]
        if chroma < _GREY:
            continue
        near = next((g for h, g in groups if _apart(hue, h) < _SAME_HUE), None)
        if near is None:
            groups.append((hue, [shade]))
        else:
            near.append(shade)
    if not groups:
        return [], "no coloured area"
    base = _pixels(svg)
    drawn = _over(base, Image.new("RGB", base.size, _BEHIND))
    sized = sorted(((_share(svg, base, drawn, g), g) for _, g in groups), reverse=True)
    share, main = sized[0]
    second = sized[1][0] if len(sized) > 1 else 0.0
    if share < _MOSTLY:
        return [], f"its main colour covers only {share:.0%}"
    if second > share * _RIVAL:
        return [], f"two colours are as large ({share:.0%} and {second:.0%})"
    main = sorted(main, key=lambda s: -_share(svg, base, drawn, [s]))
    hues = [colours._lch(s)[2] for s in main]  # pyright: ignore[reportPrivateUsage]
    if any(_apart(hue, hues[0]) > _ONE_THING for hue in hues):
        return [], "its shades differ in hue, so some may be another thing"
    return main, f"{share:.0%}"


def part_for(svg: str, thing: Colouring) -> tuple[colours.Part | None, str]:
    palette = names()
    usual = [colours.Colour(name=c, value=palette[c]) for c in thing.usual if c in palette]
    if not thing.any_colour and not usual:
        return None, "keeps the colour it is drawn in"
    shades, why = body(svg)
    if not shades:
        return None, why
    return (
        colours.Part(
            id="body",
            main=True,
            default=shades[0],
            shades=shades[1:],
            any_colour=thing.any_colour,
            colours=[] if thing.any_colour else usual,
        ),
        why,
    )


def propose(
    db: Session, colouring: Callable[[Sequence[int]], Sequence[Colouring]], concept_ids: Collection[int] | None = None
) -> list[Proposal]:
    """A proposal for every approved picture that declares no parts yet, of `concept_ids` (strata-taxonomy's) or of all.
    Maps are left alone, their regions being what is coloured, and so are flags."""
    rows = db.execute(
        select(Picture, Concept, Look.name)
        .join(Concept, Picture.concept_id == Concept.id)
        .join(Look, Picture.look_id == Look.id)
        .where(Picture.status == "approved")
        .order_by(Picture.id)
    )
    # Read what is needed and end the transaction: measuring the drawings takes minutes, and the database closes a
    # connection left idle in one.
    wanted = [
        (p.id, c.said.id, c.said.name, p.svg)
        for p, c, look in rows
        if not parts_of(p)
        and not p.regions
        and look not in _KEPT_LOOKS
        and (concept_ids is None or {c.said.id, *c.said.merged} & set(concept_ids))
    ]
    db.commit()
    things: dict[int, Colouring] = {}
    for some in batched(sorted({concept for _, concept, _, _ in wanted}), 100, strict=False):
        things.update({t.concept_id: t for t in colouring(some)})
    out: list[Proposal] = []
    for asset_id, concept, name, svg in wanted:
        try:
            part, why = part_for(svg, things[concept])
        except ValueError as e:  # a drawing the painter cannot take apart
            part, why = None, str(e)
        out.append(Proposal(asset_id=asset_id, name=name, part=part, why=why, svg=svg))
    return out


def apply(
    db: Session, proposals: Sequence[Proposal], leave: Collection[int] = (), only: Collection[int] | None = None
) -> list[int]:
    """Declare the proposed parts, except for the assets in `leave`, and of `only` when given: the ones somebody has
    looked over, so that a proposal made since is not declared unseen. The ids changed."""
    done: list[int] = []
    for p in proposals:
        if p.part is not None and p.asset_id not in leave and (only is None or p.asset_id in only):
            set_parts(db, p.asset_id, [p.part])
            done.append(p.asset_id)
    return done


def _img(svg: str) -> str:
    return f'<img width="96" height="96" src="data:image/svg+xml;base64,{b64encode(svg.encode()).decode()}">'


def sheet(proposals: Sequence[Proposal]) -> str:
    """A page to look over: each proposed picture as drawn and in the colours it would offer."""
    rows: list[str] = []
    for p in proposals:
        if p.part is None:
            continue
        palette = names()
        tries = [c.value for c in p.part.colours] or [palette[n] for n in ("red", "green", "blue")]
        shown = [p.svg, *(colours.recolour_svg(p.svg, [p.part], {"body": c}) for c in tries)]
        rows.append(f"<p><b>{p.asset_id}</b> {html.escape(p.name)}<br>{''.join(map(_img, shown))}</p>")
    return f"<!doctype html><meta charset=utf-8><title>Proposed parts</title><body>{''.join(rows)}"
