"""A `MapRequest` drawn as SVG by code: projection, simplification, the look's colours, labels that do not overlap, and
tap regions made from the very shapes that are drawn, so the two cannot disagree.

A look only sets this file's `STYLES` (colours, line width, how much detail). Each shape and label has a stable id, so
whoever builds on the picture can address it."""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from html import escape
from pathlib import Path

from PIL import ImageFont
from strata_python.contracts import ApiModel

from etch import geo
from etch.geo import MapRequest, Ring
from etch.specs import PictureRegion

FONT = Path(__file__).resolve().parent / "geodata" / "InstrumentSans.ttf"
FONT_FAMILY = "Instrument Sans"
ATTRIBUTION = "Made with Natural Earth."
MAX_HEIGHT_RATIO = 1.4
SPACING = {"tight": 0.0, "normal": 0.15, "roomy": 0.6}  # padding round a label, in text heights
FIT_SLACK = 1.15  # a name may hang a little over its country's edges
SHORT_NAMES = {"United Kingdom": "UK", "United States of America": "USA", "People's Republic of China": "China"}


@cache
def _font() -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), 100)


def text_width(text: str, size: float) -> float:
    """The width the bundled font draws it, so labels are spaced by what is seen and not by a guess per letter."""
    return _font().getlength(text) * size / 100


@dataclass(frozen=True)
class Style:
    sea: str
    land: tuple[str, ...]  # one per neighbour-friendly hue
    other: str  # land that is not the subject
    highlight: str
    ink: str
    sea_ink: str
    line: float  # stroke width at 800 px wide
    tolerance: float  # simplification, in pixels
    min_area: float  # islands under this many square pixels are left out
    text: float  # label size at 800 px wide


VIVID = Style(
    "#ddeeff", ("#ff7d76", "#62c466", "#60b0ff", "#f68c35", "#e6c229", "#b18cff", "#2fc4bc"),
    "#f4f1ea", "#ffd23f", "#1b2b3a", "#1c5d99", 3.0, 2.4, 90, 18,
)  # fmt: skip
EDUCATIONAL = Style(
    "#dbeefd", ("#cd756f", "#5ba56b", "#5199d0", "#c27f48", "#b39b3e", "#9a7fc4", "#3fa39d"),
    "#fbfaf7", "#f2c14e", "#1d2733", "#2a5f8a", 1.4, 0.8, 14, 14,
)  # fmt: skip
STYLES = {"child-vivid": VIVID, "educational": EDUCATIONAL}


def style_for(look: str) -> Style:
    return STYLES.get(look, VIVID if "vivid" in look or look == "noto" else EDUCATIONAL)


class MapLabel(ApiModel):
    name: str
    kind: str
    x: float  # 0..1 of the width and height
    y: float


class MapOut(ApiModel):
    """A drawn map. `regions` are the tappable areas (`points` is the largest part, `more` the others); `dropped` are
    labels asked for that did not fit."""

    area: str
    title: str
    look: str
    width: int
    height: int
    svg: str
    alt: str
    regions: list[PictureRegion]
    labels: list[MapLabel]
    dropped: list[str]
    attribution: str = ATTRIBUTION


Point = tuple[float, float]
Projected = tuple[Point, bool]  # where, and whether it faces the viewer
Projection = Callable[[float, float], Projected]
Inverse = Callable[[float, float], Point | None]  # pixels back to (lon, lat); None off the Earth


def _equal_earth(lon: float, lat: float) -> Point:
    a1, a2, a3, a4, m = 1.340264, -0.081106, 0.000893, 0.003796, math.sqrt(3) / 2
    th = math.asin(m * math.sin(math.radians(lat)))
    t2 = th * th
    t6 = t2 * t2 * t2
    x = math.radians(lon) * math.cos(th) / (m * (a1 + 3 * a2 * t2 + t6 * (7 * a3 + 9 * a4 * t2)))
    return x, -th * (a1 + a2 * t2 + t6 * (a3 + a4 * t2))


def _projection(a: geo.Area, req: MapRequest) -> tuple[Projection, int, int, Inverse]:
    width = req.width
    if req.view == "globe":
        lat0, lon0 = req.centre or geo.middle(a)
        c0, radius = math.radians(lat0), width * 0.47

        def globe(lon: float, lat: float) -> Projected:
            p, d = math.radians(lat), math.radians(lon - lon0)
            x = math.cos(p) * math.sin(d)
            y = -(math.cos(c0) * math.sin(p) - math.sin(c0) * math.cos(p) * math.cos(d))
            z = math.sin(c0) * math.sin(p) + math.cos(c0) * math.cos(p) * math.cos(d)
            if z < 0:  # behind the Earth: pressed onto the rim
                n = math.hypot(x, y) or 1.0
                x, y = x / n, y / n
            return (width / 2 + radius * x, width / 2 + radius * y), z > 0

        def back_globe(px: float, py: float) -> Point | None:
            x, up = (px - width / 2) / radius, -(py - width / 2) / radius
            if x * x + up * up > 1:
                return None
            z = math.sqrt(1 - x * x - up * up)
            lat = math.asin(max(-1.0, min(1.0, up * math.cos(c0) + z * math.sin(c0))))
            lon = lon0 + math.degrees(math.atan2(x, z * math.cos(c0) - up * math.sin(c0)))
            return (lon + 180) % 360 - 180, math.degrees(lat)

        return globe, width, width, back_globe

    w, s, e, n = a.window
    k = 1.0
    if a.key == "world" and req.by == "continents":
        s, n = -90, 86  # Antarctica is one of them
    if a.key == "world":
        raw: Callable[[float, float], Point] = _equal_earth
    else:
        k = math.cos(math.radians(max(-65.0, min(65.0, (s + n) / 2))))

        def plain(lon: float, lat: float) -> Point:
            return lon * k, -lat

        raw = plain
    edge = [raw(w + (e - w) * i / 20, lat) for i in range(21) for lat in (s, n)]
    edge += [raw(lon, s + (n - s) * i / 20) for i in range(21) for lon in (w, e)]
    x0, x1 = min(p[0] for p in edge), max(p[0] for p in edge)
    y0, y1 = min(p[1] for p in edge), max(p[1] for p in edge)
    height = max(1, round(min(width * (y1 - y0) / (x1 - x0), width * MAX_HEIGHT_RATIO)))
    scale = min(width / (x1 - x0), height / (y1 - y0))
    ox, oy = (width - scale * (x1 - x0)) / 2, (height - scale * (y1 - y0)) / 2

    def flat(lon: float, lat: float) -> Projected:
        x, y = raw(lon, lat)
        return (ox + scale * (x - x0), oy + scale * (y - y0)), True

    def back(px: float, py: float) -> Point | None:
        x, y = (px - ox) / scale + x0, (py - oy) / scale + y0
        if a.key != "world":
            lon, lat = x / k, -y
        else:  # Equal Earth: y grows with latitude, so halve the range onto it, then x is linear in longitude
            low, high = -90.0, 90.0
            for _ in range(50):
                mid = (low + high) / 2
                low, high = (mid, high) if _equal_earth(0, mid)[1] > y else (low, mid)
            lat = low
            lon = x / _equal_earth(1, lat)[0]
        return (lon, lat) if -180 <= lon <= 180 and -90 <= lat <= 90 else None

    return flat, width, height, back


def _simplify(pts: list[Point], tol: float) -> list[Point]:
    """Douglas-Peucker on an open line, without recursion."""
    if len(pts) < 3:
        return pts
    keep = {0, len(pts) - 1}
    todo = [(0, len(pts) - 1)]
    while todo:
        i, j = todo.pop()
        (x1, y1), (x2, y2) = pts[i], pts[j]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        far, at = 0.0, i
        for k in range(i + 1, j):
            x, y = pts[k]
            d = abs(dy * (x - x1) - dx * (y - y1)) / length if length else math.hypot(x - x1, y - y1)
            if d > far:
                far, at = d, k
        if far > tol:
            keep.add(at)
            todo += [(i, at), (at, j)]
    return [pts[k] for k in sorted(keep)]


def _area(r: list[Point]) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:] + r[:1], strict=True))) / 2


def _shape(rings: list[Ring], proj: Projection, width: int, height: int, style: Style) -> list[list[Point]]:
    """The rings as they are drawn, largest first; the largest is always kept so a small country does not vanish."""
    out: list[list[Point]] = []
    scale = width / 800
    for ring in rings:
        dense: list[tuple[float, float]] = []
        for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
            # Long edges are split so they bend with the projection. A jump over half the world is the date line.
            step = max(abs(b[0] - a[0]), abs(b[1] - a[1]))
            n = 1 if step > 180 else max(1, math.ceil(step / 3))
            dense += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
        projected = [proj(*c) for c in dense]
        if not any(front for _, front in projected):
            continue
        pts = [p for p, _ in projected]
        if max(p[0] for p in pts) < 0 or min(p[0] for p in pts) > width:
            continue
        if max(p[1] for p in pts) < 0 or min(p[1] for p in pts) > height:
            continue
        half = len(pts) // 2
        pts = _simplify(pts[: half + 1], style.tolerance * scale)[:-1] + _simplify(pts[half:], style.tolerance * scale)
        if len(pts) > 2:
            out.append(pts)
    out.sort(key=_area, reverse=True)
    return [r for i, r in enumerate(out) if i == 0 or _area(r) >= style.min_area * scale * scale]


def _path(rings: list[list[Point]]) -> str:
    return "".join("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in r) + "Z" for r in rings)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "place"


def _region(rid: str, label: str, rings: list[list[Point]], width: int, height: int) -> PictureRegion:
    def unit(r: list[Point]) -> list[tuple[float, float]]:
        pts = [(round(min(1, max(0, x / width)), 4), round(min(1, max(0, y / height)), 4)) for x, y in r]
        # Points off the frame are all pinned to its edge, hundreds on one corner for an ocean: keep one of each run.
        kept = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
        return kept if len(kept) >= 3 else pts  # a speck stays a polygon

    return PictureRegion(
        id=rid, label=label, shape="polygon", points=unit(rings[0]), more=[unit(r) for r in rings[1:]] or None
    )


CONTINENT_LABELS = {  # (lon, lat): somewhere on the land of each, clear of the others
    "Africa": (20.0, 5.0),
    "Asia": (95.0, 45.0),
    "Europe": (25.0, 52.0),
    "North America": (-100.0, 45.0),
    "South America": (-60.0, -12.0),
    "Oceania": (134.0, -25.0),
    "Antarctica": (20.0, -80.0),
}


@dataclass
class _Wanted:
    name: str
    kind: str
    at: tuple[float, float]  # (lon, lat)
    priority: float
    capital: bool = False


def _wanted(req: MapRequest, a: geo.Area) -> list[_Wanted]:
    """The labels asked for, most important first: named ones, countries, seas, capitals, then cities."""
    d = geo.data()
    w, s, e, n = a.window

    def within(at: tuple[float, float]) -> bool:
        return req.view == "globe" or (w <= at[0] <= e and s <= at[1] <= n)

    subject = set(a.countries)
    codes = {c["code"] for c in d["countries"] if c["name"] in subject or c["continent"] == a.continent}
    every = a.key == "world" or (req.view == "globe" and a.key == "world")
    out: list[_Wanted] = []
    for i, name in enumerate(req.names):
        p = geo.find(name)
        out.append(_Wanted(p.name, p.kind, p.at, i / 1000, p.capital))
    if req.countries and req.by == "continents":
        for i, (name, at) in enumerate(CONTINENT_LABELS.items()):
            if within(at) or a.key == "world":
                out.append(_Wanted(name, "continent", at, 1 + i / 100))
    elif req.countries:
        if a.key == "uk":
            out += [_Wanted(x["name"], "nation", (x["label"][0], x["label"][1]), 1) for x in d["nations"]]
        else:
            for c in d["countries"]:
                # On a continent's map the neighbours drawn in grey stay unnamed.
                if c["name"] in subject if subject else not a.continent or c["continent"] == a.continent:
                    out.append(_Wanted(c["name"], "country", (c["label"][0], c["label"][1]), 1 + c["rank"] / 10))
    if req.seas:
        for sea in d["seas"]:
            rank = 0 if "Ocean" in sea["name"] else sea["rank"]
            # A world map has room for oceans and the biggest seas only.
            if not every or rank <= 1:
                out.append(_Wanted(sea["name"], "sea", (sea["label"][0], sea["label"][1]), 2 + rank / 10))
    cities = [p for p in geo.places() if p.kind == "city"]
    in_area = [p for p in cities if every or (within(p.at) and (not codes or _code(p.country) in codes))]
    if req.capitals:
        out += [_Wanted(p.name, "city", p.at, 3 - p.pop / 1e9, True) for p in in_area if p.capital]
    if req.cities:
        biggest = sorted((p for p in in_area if not (req.capitals and p.capital)), key=lambda p: -p.pop)
        out += [_Wanted(p.name, "city", p.at, 4 - p.pop / 1e9, p.capital) for p in biggest[: req.cities]]
    seen: set[tuple[str, str]] = set()
    unique: list[_Wanted] = []
    for item in sorted(out, key=lambda x: x.priority):
        if within(item.at) and (item.name, item.kind) not in seen:
            seen.add((item.name, item.kind))
            unique.append(item)
    return unique


def _click_cities(req: MapRequest, a: geo.Area) -> list[_Wanted]:
    if not req.click_capitals and not req.click_cities:
        return []
    ask = MapRequest(area=req.area, view=req.view, capitals=req.click_capitals, cities=req.click_cities)
    return _wanted(ask, a)


def _code(country: str) -> str:
    return next((c["code"] for c in geo.data()["countries"] if c["name"] == country), "")


def _by_size(wanted: list[_Wanted], shapes: dict[str, list[Point]]) -> list[_Wanted]:
    """Countries and nations reordered among themselves by drawn area. Named labels and markers stay first, and seas and
    cities (already by size of town) keep their places."""
    lands = [
        i for i, x in enumerate(wanted) if x.priority >= 1 and x.name in shapes and x.kind in ("country", "nation")
    ]
    biggest = sorted((wanted[i] for i in lands), key=lambda x: -_area(shapes[x.name]))
    out = list(wanted)
    for i, item in zip(lands, biggest, strict=True):
        out[i] = item
    return out


def _place_labels(
    wanted: list[_Wanted],
    proj: Projection,
    width: int,
    height: int,
    style: Style,
    req: MapRequest,
    shapes: dict[str, list[Point]],
) -> tuple[list[str], list[MapLabel], list[str]]:
    """Greedy: each label takes the first free spot by its place, or is reported as dropped."""
    size = float(req.label_size or style.text * max(0.75, width / 800))
    pad = SPACING[req.label_spacing] * size
    taken: list[tuple[float, float, float, float]] = []
    parts: list[str] = []
    placed: list[MapLabel] = []
    dropped: list[str] = []

    def free(box: tuple[float, float, float, float]) -> bool:
        return not any(box[0] < t[2] and t[0] < box[2] and box[1] < t[3] and t[1] < box[3] for t in taken)

    if req.label_order == "size":
        wanted = _by_size(wanted, shapes)
    for item in wanted:
        (x, y), front = proj(*item.at)
        if not front or not (0 <= x <= width and 0 <= y <= height):
            continue
        shown = item.name
        h = size * 1.1
        dot = size * 0.28
        full = req.max_labels is not None and len(placed) >= req.max_labels
        # A named label (priority below 1) was asked for by name, so it is not held to fitting on its land.
        shape = shapes.get(item.name) if item.kind in ("country", "nation") and item.priority >= 1 else None
        if req.label_order == "size" and shape:
            xs, ys = [p[0] for p in shape], [p[1] for p in shape]
            room = (max(xs) - min(xs)) * FIT_SLACK
            if text_width(shown, size) > room:
                shown = SHORT_NAMES.get(shown, shown)
            full = full or text_width(shown, size) > room or h > (max(ys) - min(ys)) * FIT_SLACK
        w = text_width(shown, size)
        if item.kind == "city":
            spots = [
                (x + dot * 1.8, y - h / 2),
                (x - dot * 1.8 - w, y - h / 2),
                (x - w / 2, y - dot - h),
                (x - w / 2, y + dot),
            ]
            full = full or not free((x - dot, y - dot, x + dot, y + dot))
        else:
            spots = [(x - w / 2, y - h / 2), (x - w / 2, y - h * 1.5), (x - w / 2, y + h / 2)]
        for bx, by in [] if full else spots:
            if bx < 2 or by < 2 or bx + w > width - 2 or by + h > height - 2:
                continue
            if not free((bx - pad, by - pad, bx + w + pad, by + h + pad)):
                continue
            taken.append((bx, by, bx + w, by + h))
            colour = style.sea_ink if item.kind == "sea" else style.ink
            extra = ' font-style="italic"' if item.kind == "sea" else ""
            mark = ""
            if item.kind == "city":
                taken.append((x - dot, y - dot, x + dot, y + dot))
                fill = style.ink if item.capital else "#ffffff"
                mark = f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{dot:.1f}" fill="{fill}" stroke="{style.ink}" stroke-width="1.5"/>'
            text = (
                f'x="{bx + w / 2:.1f}" y="{by + h * 0.76:.1f}" text-anchor="middle" font-size="{size:.1f}" '
                f'font-family="{FONT_FAMILY}, sans-serif"{extra}'
            )
            name = escape(shown)
            # The halo is a copy underneath: paint-order is not honoured by every renderer.
            parts.append(
                f'<g id="label-{item.kind}-{slug(item.name)}" pointer-events="none">{mark}<text {text} fill="none" stroke="#ffffff" '
                f'stroke-width="{size * 0.28:.1f}" stroke-linejoin="round" opacity="0.85">{name}</text>'
                f'<text {text} fill="{colour}">{name}</text></g>'
            )
            placed.append(MapLabel(name=item.name, kind=item.kind, x=round(x / width, 4), y=round(y / height, 4)))
            break
        else:
            dropped.append(item.name)
    return parts, placed, dropped


def draw(req: MapRequest, look: str, picture_svg: Callable[[str], str] | None = None) -> MapOut:
    """Draw the map. `picture_svg` answers a marker's picture by name (the library); without it such a marker is refused."""
    a = geo.area(req.area)
    style = style_for(look)
    proj, width, height, _ = _projection(a, req)
    stroke = style.line * max(0.5, width / 800)
    d = geo.data()
    highlight = {geo.find(name).name for name in req.highlight}

    units: list[tuple[str, list[Ring], str]] = []  # name, rings, fill
    others: list[Ring] = []
    subject = list(d["countries"])
    if req.by == "continents" and a.key != "uk":
        for i, (name, rings) in enumerate(geo.continent_land().items()):
            if not a.continent or name == a.continent:
                units.append((name, rings, style.land[i % len(style.land)]))
            else:
                others += rings
    elif a.key == "uk":
        others = [r for c in d["countries"] if c["name"] != "United Kingdom" for r in c["rings"]]
        units = [(n["name"], n["rings"], style.land[i]) for i, n in enumerate(d["nations"])]
    else:
        for i, c in enumerate(subject):
            wanted_here = c["name"] in a.countries if a.countries else not a.continent or c["continent"] == a.continent
            if wanted_here:
                # The land-wide look: one colour per country, stepping so neighbours in the list differ.
                units.append((c["name"], c["rings"], style.land[(i * 3) % len(style.land)]))
            else:
                others += c["rings"]

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">'
    ]
    if req.view == "globe":
        parts.append(f'<circle id="sea" cx="{width / 2}" cy="{width / 2}" r="{width * 0.47:.1f}" fill="{style.sea}"/>')
    else:
        parts.append(f'<rect id="sea" width="{width}" height="{height}" fill="{style.sea}"/>')
    regions: list[PictureRegion] = []
    tapped = {geo.fold(n) for n in req.tap_seas}
    if unknown := tapped - {geo.fold(sea["name"]) for sea in d["seas"]}:
        raise ValueError(f"There is no sea called {', '.join(sorted(unknown))}.")
    # A sea that is highlighted is coloured even where nothing is tapped ("which sea is this?").
    lit_seas = {geo.fold(name) for name in highlight} & {geo.fold(sea["name"]) for sea in d["seas"]}
    clickable = req.click_seas or bool(tapped)
    if clickable or lit_seas:  # under the land, so the coast wins and a click on water finds its sea
        for sea in d["seas"]:
            folded = geo.fold(sea["name"])
            if folded not in lit_seas and (not clickable or (tapped and folded not in tapped)):
                continue
            shape = _shape(sea["rings"], proj, width, height, style)
            if not shape:
                continue
            rid = f"sea_{slug(sea['name'])}"
            fill = style.highlight if folded in lit_seas else style.sea
            parts.append(f'<path id="{rid}" d="{_path(shape)}" fill="{fill}" stroke="none"/>')
            if clickable and (not tapped or folded in tapped):
                regions.append(_region(rid, sea["name"], shape, width, height))
    background = _shape(others, proj, width, height, style)
    if background:
        parts.append(
            f'<path id="other-land" d="{_path(background)}" fill="{style.other}" stroke="{style.ink}" '
            f'stroke-width="{stroke * 0.4:.2f}" stroke-linejoin="round"/>'
        )
    # Neighbours are simplified apart, leaving slivers up to the tolerance wide: a merged fill is widened to cover them.
    seam = 2 * style.tolerance * width / 800
    shapes = [(name, _shape(rings, proj, width, height, style), fill) for name, rings, fill in units]
    merged = req.by == "continents" and a.key != "uk"
    if merged:  # every outline first, then every fill over it: the coast keeps its line and inner borders vanish
        parts.append(
            f'<path id="coast" d="{"".join(_path(s) for _, s, _ in shapes)}" fill="none" stroke="{style.ink}" '
            f'stroke-width="{seam + stroke * 1.6:.2f}" stroke-linejoin="round"/>'
        )
    # Biggest first, so an enclave (Lesotho) is painted over the country round it, and in the data the last region
    # holding a point is the one seen there.
    shapes.sort(key=lambda x: -_area(x[1][0]) if x[1] else 0)
    lit_any = any(name in highlight for name, _, _ in shapes)
    for name, shape, fill in shapes:
        if not shape:
            continue
        lit = name in highlight
        colour = style.highlight if lit else style.other if lit_any else fill
        line = colour if merged else style.ink
        parts.append(
            f'<path id="{slug(name)}" d="{_path(shape)}" fill="{colour}" stroke="{line}" '
            f'stroke-width="{seam if merged else stroke * (1.4 if lit else 0.8):.2f}" stroke-linejoin="round"/>'
        )
        if not tapped:
            regions.append(_region(slug(name), name, shape, width, height))
    if tapped and len(regions) != len(tapped):
        raise ValueError("Not every one of those seas is on this map.")
    if req.view == "globe":
        parts.append(
            f'<circle cx="{width / 2}" cy="{width / 2}" r="{width * 0.47:.1f}" fill="none" stroke="{style.ink}" '
            f'stroke-width="{stroke:.2f}"/>'
        )

    if req.dot:  # a spot to ask about ("which continent is the dot on?"), with no words of its own
        lat, lon = req.centre or geo.middle(a)
        (x, y), front = proj(lon, lat)
        if front and 0 <= x <= width and 0 <= y <= height:
            parts.append(
                f'<circle id="dot" cx="{x:.1f}" cy="{y:.1f}" r="{max(4.0, width * 0.022):.1f}" fill="#e53935" '
                f'stroke="#ffffff" stroke-width="{max(1.5, width * 0.006):.1f}"/>'
            )

    markers: list[_Wanted] = []
    for i, m in enumerate(req.markers):
        at = (m.lon, m.lat) if m.lat is not None and m.lon is not None else geo.find(m.place).at
        (x, y), front = proj(*at)
        if not front:
            continue
        if m.picture:
            if picture_svg is None:
                raise ValueError("Markers with pictures need the library.")
            parts.append(_nested(picture_svg(m.picture), f"marker-{i}", x, y, m.size * width / 800))
        if m.label:
            markers.append(_Wanted(m.label, "marker", (at[0], at[1]), 0))

    dot = max(5.0, style.text * 0.45 * width / 800)
    for item in _click_cities(req, a):
        (x, y), front = proj(*item.at)
        if not front or not (0 <= x <= width and 0 <= y <= height):
            continue
        rid = f"city_{slug(item.name)}"
        if any(r.id == rid for r in regions):
            continue
        parts.append(
            f'<circle id="{rid}" cx="{x:.1f}" cy="{y:.1f}" r="{dot:.1f}" fill="{style.ink if item.capital else "#ffffff"}" '
            f'stroke="{style.ink}" stroke-width="1.5"/>'
        )
        ring = [(x + dot * math.cos(i * math.pi / 4), y + dot * math.sin(i * math.pi / 4)) for i in range(8)]
        regions.append(_region(rid, item.name, [ring], width, height))

    labels, placed, dropped = _place_labels(
        markers + _wanted(req, a), proj, width, height, style, req, {n: s[0] for n, s, _ in shapes if s}
    )
    parts += labels
    parts.append("</svg>")
    shown = ", ".join(x.name for x in placed[:12])
    alt = f"{'Globe' if req.view == 'globe' else 'Map'} of {a.title}" + (
        f", labelling {shown}" if shown else ", with no names"
    )
    return MapOut(
        area=a.key,
        title=a.title,
        look=look,
        width=width,
        height=height,
        svg="".join(parts),
        alt=alt,
        regions=regions,
        labels=placed,
        dropped=dropped,
    )


def _nested(svg: str, prefix: str, x: float, y: float, size: float) -> str:
    """Another picture set down at a point, its ids renamed so two copies cannot collide."""
    body = re.sub(r"<\?xml[^>]*\?>|<!DOCTYPE[^>]*>", "", svg).strip()
    body = re.sub(r'\bid="([^"]+)"', rf'id="{prefix}-\1"', body)
    body = re.sub(r'(url\(#|href="#)', rf"\g<1>{prefix}-", body)
    head = re.match(r"<svg\b[^>]*>", body)
    if head is None:
        raise ValueError("The marker's picture is not an SVG.")
    box = re.search(r'viewBox="([^"]+)"', head.group(0))
    if box is None:
        raise ValueError("The marker's picture has no viewBox to scale by.")
    open_tag = (
        f'<svg x="{x - size / 2:.1f}" y="{y - size / 2:.1f}" width="{size:.1f}" height="{size:.1f}" '
        f'viewBox="{box.group(1)}">'
    )
    return f'<g id="{prefix}">{open_tag}{body[head.end() :]}</g>'


class NearPlace(ApiModel):
    name: str
    country: str
    lat: float
    lon: float
    distance_km: float
    x: float | None = None  # 0..1 on this map, None when not on it
    y: float | None = None


class Located(ApiModel):
    """What is at a clicked spot, how far it is from the target, and the nearest cities."""

    lat: float
    lon: float
    country: str
    continent: str
    sea: str
    target: NearPlace | None
    nearest: list[NearPlace]


def locate(req: MapRequest, x: float, y: float, target: str = "", kind: str = "city", limit: int = 3) -> Located:
    """A click at (x, y), each 0..1 of the map `req` draws, as a place on Earth. ValueError off the Earth."""
    a = geo.area(req.area)
    proj, width, height, back = _projection(a, req)
    point = back(x * width, y * height)
    if point is None:
        raise ValueError("That click is not on the Earth.")
    lon, lat = point

    def near(p: geo.Place, km: float) -> NearPlace:
        (px, py), front = proj(*p.at)
        on = front and 0 <= px <= width and 0 <= py <= height
        return NearPlace(
            name=p.name,
            country=p.country,
            lat=p.at[1],
            lon=p.at[0],
            distance_km=round(km, 1),
            x=round(px / width, 4) if on else None,
            y=round(py / height, 4) if on else None,
        )

    country, continent, sea = geo.at(lon, lat)
    sought = geo.find(target) if target else None
    return Located(
        lat=round(lat, 4),
        lon=round(lon, 4),
        country=country,
        continent=continent,
        sea=sea,
        # To a country or sea the distance is to its middle, and 0 once the click is inside it.
        target=near(sought, 0.0 if geo.holds(sought, lon, lat) else geo.distance_km(point, sought.at))
        if sought
        else None,
        nearest=[near(p, km) for p, km in geo.nearest(lon, lat, kind, limit)],
    )
