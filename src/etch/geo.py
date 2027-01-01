"""The world as data: countries, the UK's nations, seas and cities from Natural Earth, what a person may call them, the
`MapRequest` that says which map is wanted, and finding such a request in ordinary words.

Geography comes only from here: a model never draws a coast or a border (it invents them, and a judge rarely notices).
`tools/build_geodata.py` rebuilds the data file. Borders are Natural Earth's de facto ones."""

import gzip
import json
import math
import re
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field
from strata_python.clients import taxonomy
from strata_python.contracts import ApiModel

from etch import words as vocabulary

DATA = Path(__file__).resolve().parent / "geodata" / "geodata.json.gz"
Ring = list[list[float]]

CONTINENTS = ("Africa", "Antarctica", "Asia", "Europe", "North America", "Oceania", "South America")
# (west, south, east, north). Countries spill over a continent's edge (Russia, France's far islands), so a continent is
# a fixed window rather than the extent of its countries.
WINDOWS: dict[str, tuple[float, float, float, float]] = {
    "Africa": (-20, -36, 53, 38),
    "Antarctica": (-180, -90, 180, -60),
    "Asia": (25, -11, 150, 75),
    "Europe": (-25, 34, 45, 72),
    "North America": (-170, 5, -50, 75),
    "Oceania": (110, -48, 180, 0),
    "South America": (-83, -57, -33, 14),
}
NATIONS = ("England", "Scotland", "Wales", "Northern Ireland")
# Natural Earth files a few capitals under their own language's spelling.
CITY_NAMES = {"København": "Copenhagen"}
UK_NAMES = {"uk", "united kingdom", "britain", "great britain", "british isles"}
MAX_CITIES = 60


class Marker(ApiModel):
    """Something to put on a map at a place: an Etch picture (by name), a printed label, or both."""

    place: str = ""  # a city, country or sea by name; or give lat and lon
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    picture: str = ""
    label: str = ""
    size: int = Field(default=48, ge=8, le=256)


class MapRequest(ApiModel):
    """Which map to draw. Nothing is labelled unless asked for, because a map in a quiz must not give the answer away."""

    area: str = Field(default="world", max_length=200)  # "world", a continent, "uk", or country names joined by commas
    view: Literal["flat", "globe"] = "flat"
    by: Literal["countries", "continents"] = "countries"  # what each tappable region is
    centre: tuple[float, float] | None = None  # (lat, lon) a globe looks at; default: the middle of the area
    dot: bool = False  # a plain dot at `centre`, or the middle of the area
    countries: bool = False
    seas: bool = False
    capitals: bool = False
    cities: int = Field(default=0, ge=0, le=MAX_CITIES)  # this many of the area's largest
    names: list[str] = Field(default_factory=list, max_length=60)  # label just these, of any kind
    highlight: list[str] = Field(default_factory=list, max_length=60)
    markers: list[Marker] = Field(default_factory=list[Marker], max_length=40)
    # Which labels win when there is not room for all: the biggest on the picture (countries by drawn area, cities by
    # people), or the atlas's own ranking. With "size" a country is only named if its name fits on it.
    label_order: Literal["size", "importance"] = "size"
    label_size: int | None = Field(
        default=None, ge=8, le=64
    )  # text height in pixels; default follows the look and width
    label_spacing: Literal["tight", "normal", "roomy"] = "normal"  # clear space kept round each label
    max_labels: int | None = Field(default=None, ge=1, le=300)
    # Extra tap areas, unnamed on the picture: the seas, and dots for capitals or the biggest cities.
    click_seas: bool = False
    # Only these seas are tap regions, and nothing else is (a lesson on seas must not offer the land).
    tap_seas: list[str] = Field(default_factory=list[str], max_length=40)
    click_capitals: bool = False
    click_cities: int = Field(default=0, ge=0, le=MAX_CITIES)
    look: str | None = None
    width: int = Field(default=800, ge=200, le=2000)


@dataclass(frozen=True)
class Place:
    """One gazetteer entry: `kind` is country, nation, sea, continent or city; `at` is (lon, lat)."""

    name: str
    kind: str
    at: tuple[float, float]
    country: str = ""
    capital: bool = False
    pop: int = 0


def fold(name: str) -> str:
    return " ".join(name.lower().replace("_", " ").replace("the ", " ").split())


@cache
def data() -> dict[str, Any]:
    with gzip.open(DATA, "rt", encoding="utf-8") as f:
        return json.load(f)


@cache
def places() -> tuple[Place, ...]:
    d = data()
    codes = {c["code"]: c["name"] for c in d["countries"]}
    out = [Place(c["name"], "country", (c["label"][0], c["label"][1])) for c in d["countries"]]
    out += [Place(n["name"], "nation", (n["label"][0], n["label"][1]), country="United Kingdom") for n in d["nations"]]
    out += [Place(s["name"], "sea", (s["label"][0], s["label"][1])) for s in d["seas"]]
    out += [Place(n, "continent", ((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)) for n, w in WINDOWS.items()]
    out += [
        Place(
            CITY_NAMES.get(str(p["name"]), str(p["name"])),
            "city",
            (p["at"][0], p["at"][1]),
            codes.get(p["code"], ""),
            p["capital"],
            p["pop"],
        )
        for p in d["places"]
    ]
    return tuple(out)


@cache
def _named() -> dict[str, list[Place]]:
    """The gazetteer's own names."""
    index: dict[str, list[Place]] = {}
    for p in places():
        index.setdefault(fold(p.name), []).append(p)
    for c in data()["countries"]:
        short = fold(c["short"])
        if short not in index:
            index[short] = index[fold(c["name"])]
    return index


@lru_cache(maxsize=1)
def _with_common(listed: tuple[taxonomy.Place, ...]) -> dict[str, list[Place]]:
    """With the everyday words for a country ("America", "Holland"), which are strata-taxonomy's."""
    index = dict(_named())
    codes = {c["code"]: c["name"] for c in data()["countries"]}
    for p in listed:
        if not p.common:
            continue
        ours = next((fold(w) for w in (*p.preferred, *p.short, *p.official) if fold(w) in index), "")
        ours = ours or fold(codes.get(p.iso3, ""))
        if ours:
            for word in p.common:
                index.setdefault(fold(word), index[ours])
    return index


def _by_name() -> dict[str, list[Place]]:
    try:
        return _with_common(vocabulary.places())
    except taxonomy.Unavailable:
        return _named()  # a map can still be drawn by its proper names; ask again next time


def find(name: str) -> Place:
    """The best entry of that name (a country before a sea or city; the biggest city). KeyError says it is unknown."""
    hits = _by_name().get(fold(name))
    if not hits:
        raise KeyError(f"There is no place called {name!r}.")
    order = ("continent", "nation", "country", "sea", "city")
    return min(hits, key=lambda p: (order.index(p.kind), -p.pop))


def search(query: str, limit: int = 20) -> list[Place]:
    q = fold(query)
    if not q:
        return []
    hits = [p for p in places() if q in fold(p.name)]
    return sorted(hits, key=lambda p: (not fold(p.name).startswith(q), -p.pop, p.name))[:limit]


@dataclass(frozen=True)
class Area:
    key: str  # canonical: "world", "europe", "uk", "france,spain"
    title: str
    window: tuple[float, float, float, float]  # west, south, east, north
    countries: tuple[str, ...]  # the named countries, when the area is countries
    continent: str = ""


def _ring_box(ring: Ring) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _extent(rings: list[Ring]) -> tuple[float, float, float, float]:
    """The box round a country's main land: the largest ring and whatever lies near it, not far-off islands."""
    boxes = [_ring_box(r) for r in rings]
    main = max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    pad = max(main[2] - main[0], main[3] - main[1]) * 0.35 + 1
    near = [
        b
        for b in boxes
        if b[0] > main[0] - pad and b[2] < main[2] + pad and b[1] > main[1] - pad and b[3] < main[3] + pad
    ]
    return min(b[0] for b in near), min(b[1] for b in near), max(b[2] for b in near), max(b[3] for b in near)


def area(name: str) -> Area:
    """What `MapRequest.area` means. ValueError with the sentence when it names nothing that can be mapped."""
    clean = fold(name.removeprefix("map:").removesuffix("-continents"))
    if clean in ("", "world", "earth", "globe"):
        return Area("world", "the world", (-180, -58, 180, 84), ())
    if clean in UK_NAMES or clean == "uk-countries":
        return Area("uk", "the United Kingdom", (-8.7, 49.8, 1.9, 60.9), ("United Kingdom",))
    for continent in CONTINENTS:
        if clean == fold(continent):
            return Area(clean, continent, WINDOWS[continent], (), continent)
    by_country = {c["name"]: c for c in data()["countries"]}
    names: list[str] = []
    for part in re.split(r",|\band\b", clean):
        if not part.strip():
            continue
        try:
            place = find(part)
        except KeyError as e:
            raise ValueError(f"{e.args[0]} Use world, a continent, uk, or country names.") from e
        if place.name not in by_country:
            raise ValueError(f"{place.name} is a {place.kind}; use world, a continent, uk, or country names.")
        names.append(place.name)
    if not names:
        raise ValueError("Say which area the map should show.")
    boxes = [_extent(by_country[n]["rings"]) for n in names]
    w, s = min(b[0] for b in boxes), min(b[1] for b in boxes)
    e, n_ = max(b[2] for b in boxes), max(b[3] for b in boxes)
    mx, my = max((e - w) * 0.08, 0.5), max((n_ - s) * 0.08, 0.5)
    window = (max(w - mx, -180), max(s - my, -90), min(e + mx, 180), min(n_ + my, 90))
    return Area(",".join(sorted(x.lower() for x in names)), " and ".join(names), window, tuple(names))


def _clip_lon(ring: Ring, edge: float, keep_below: bool) -> Ring:
    """The part of a ring on one side of a meridian."""

    def inside(p: list[float]) -> bool:
        return (p[0] <= edge) == keep_below

    out: Ring = []
    for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
        if inside(a):
            out.append(a)
        if inside(a) != inside(b):
            out.append([edge, a[1] + (b[1] - a[1]) * (edge - a[0]) / (b[0] - a[0])])
    return out


URALS = 60.0


@cache
def continent_land() -> dict[str, list[Ring]]:
    """The land of each continent as schools teach it, not as countries are filed: Russia is split at the Urals, and
    France's Guiana belongs to South America."""
    out: dict[str, list[Ring]] = {c: [] for c in CONTINENTS}
    for country in data()["countries"]:
        home = country["continent"]
        for ring in country["rings"]:
            lon = sum(p[0] for p in ring) / len(ring)
            if country["name"] == "Russia":
                for part, continent in (
                    (_clip_lon(ring, URALS, True), "Europe"),
                    (_clip_lon(ring, URALS, False), "Asia"),
                ):
                    # Chukotka's tip lies past the date line, at the far west of the map: still Asia.
                    if len(part) > 2:
                        out["Asia" if lon < -30 else continent].append(part)
            elif country["name"] == "France" and lon < -30:
                out["South America"].append(ring)
            elif home in out:
                out[home].append(ring)
            elif lon > 100 or lon < -140:  # open-ocean islands
                out["Oceania"].append(ring)
    return out


def middle(a: Area) -> tuple[float, float]:
    """(lat, lon) a globe of this area looks at."""
    if a.key == "world":
        return (25.0, 15.0)
    w, s, e, n = a.window
    return (max(-60.0, min(60.0, (s + n) / 2)), (w + e) / 2)


_WANTS_MAP = re.compile(r"\b(maps?|globe|atlas)\b", re.IGNORECASE)
# "a treasure map" or "mind map" is a drawing, not geography.
_NOT_GEOGRAPHY = re.compile(r"\b(treasure|mind|concept|road|site|star|heat)[ -]maps?\b", re.IGNORECASE)
_UNLABELLED = re.compile(r"\b(unlabell?ed|blank|no (labels|names)|without (any )?(labels|names))\b", re.IGNORECASE)


def _mentioned(text: str) -> list[Place]:
    """Gazetteer names in the text, longest first so "South America" is not read as "America". A city must be written
    with a capital and have 100,000 people, or "reading" and "bath" would be places."""
    words = list(re.finditer(r"[^\W\d_][\w'\u2019.-]*", text))
    found: list[Place] = []
    i = 0
    while i < len(words):
        for length in range(min(5, len(words) - i), 0, -1):
            chunk = text[words[i].start() : words[i + length - 1].end()].strip(".'\u2019")
            hits = _by_name().get(fold(chunk))
            if not hits or (length == 1 and fold(chunk) in ("us", "see")):
                continue
            place = find(chunk)
            if place.kind == "city" and (not chunk[0].isupper() or (place.pop < 100_000 and not place.capital)):
                continue
            found.append(place)
            i += length - 1
            break
        i += 1
    return found


def detect(text: str) -> MapRequest | None:
    """The map a sentence or brief asks for, or None when it asks for none. Rules only, so the same words always give the
    same map: it must say map, globe or atlas. Areas are what follows "map of"; other places named are highlighted."""
    if not _WANTS_MAP.search(text) or _NOT_GEOGRAPHY.search(text):
        return None
    low = text.lower()
    by_continent = bool(re.search(r"\bcontinents\b", low))
    of = re.search(r"\b(?:map|globe|atlas)\s+(?:of|showing)\s+(.*)", text, re.IGNORECASE | re.DOTALL)
    subject = re.split(r"[.;:]|\b(?:with|showing|label\w*|highlight\w*|and mark\w*)\b", of.group(1))[0] if of else ""
    mentioned = _mentioned(text)
    # A city after "showing" is something on the map, not the area of it.
    of_places = [p for p in _mentioned(subject) if p.kind in ("continent", "country", "nation")]
    whole = bool(re.search(r"\b(world|earth)\b", subject.lower()))
    if not of_places and not whole:  # "a UK map", "a map for our Europe story"
        of_places = [p for p in mentioned if p.kind in ("continent", "country", "nation")][:1]
    countries = [p.name for p in of_places if p.kind == "country"]
    if re.search(r"\b(uk|british isles|united kingdom)\b", subject.lower() or low) or any(
        p.kind == "nation" for p in of_places
    ):
        where = "uk"
    elif continents := [p.name for p in of_places if p.kind == "continent"]:
        where = continents[0].lower() if len(continents) == 1 else "world"
    elif countries:
        where = ",".join(countries)
    else:
        where = "world"
    plain = bool(_UNLABELLED.search(text))
    asks_labels = bool(re.search(r"\b(label\w*|named?|names|show\w*|mark\w*|with)\b", low)) and not plain

    def asked(words: str) -> bool:
        return asks_labels and bool(re.search(rf"\b(?:{words})\b", low))

    cities = 0
    low = re.sub(r"\bcapital (cit\w+|towns)\b", "capitals", low)
    if asked("cities|towns"):
        count = re.search(r"\b(\d{1,2})\s+(?:\w+\s+)?(?:cities|towns)\b", low)
        cities = min(int(count.group(1)), MAX_CITIES) if count else 8
    others = [p for p in mentioned if p.name not in {x.name for x in of_places} and p.kind != "continent"]
    highlight = [p.name for p in others if p.kind in ("country", "nation")]
    return MapRequest(
        area=where,
        view="globe" if re.search(r"\bglobe\b", low) else "flat",
        countries=asked("countries|country names|nations|continents"),
        by="continents" if by_continent else "countries",
        seas=asked("seas|oceans"),
        capitals=asked("capitals?|capital cit\\w+"),
        cities=cities,
        names=[] if plain else [p.name for p in others if p.kind in ("city", "sea")],
        highlight=highlight,
    )


def distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance between two (lon, lat) points."""
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(min(1.0, h)))


def _inside(rings: list[Ring], lon: float, lat: float) -> bool:
    """Even-odd over every ring, so a hole (an island in a sea, an enclave) counts as outside."""
    inside = False
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
            if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) / (y2 - y1) * (x2 - x1):
                inside = not inside
    return inside


def at(lon: float, lat: float) -> tuple[str, str, str]:
    """(country, continent, sea) at a point, each "" when none. The exact outlines, not a drawing's simplified ones."""
    d = data()
    country = next((c["name"] for c in d["countries"] if _inside(c["rings"], lon, lat)), "")
    continent = next((n for n, rings in continent_land().items() if _inside(rings, lon, lat)), "")
    sea = "" if country else next((s["name"] for s in d["seas"] if _inside(s["rings"], lon, lat)), "")
    return country, continent, sea


def holds(place: Place, lon: float, lat: float) -> bool:
    """Whether a point is inside a country, nation, continent or sea (never a city, which is a point)."""
    d = data()
    if place.kind == "continent":
        return _inside(continent_land()[place.name], lon, lat)
    shapes = {"country": d["countries"], "nation": d["nations"], "sea": d["seas"]}.get(place.kind, [])
    return any(s["name"] == place.name and _inside(s["rings"], lon, lat) for s in shapes)


def nearest(lon: float, lat: float, kind: str, limit: int) -> list[tuple[Place, float]]:
    """The closest cities or capitals to a point, with their distance in km."""
    pool = (p for p in places() if p.kind == "city" and (kind != "capital" or p.capital))
    return sorted(((p, distance_km((lon, lat), p.at)) for p in pool), key=lambda x: x[1])[:limit]
