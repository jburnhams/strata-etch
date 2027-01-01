"""Maps and drawn objects as ordinary assets: the name says what to draw, so any app can ask for one as it asks for any
picture, and nothing has to be filed or approved first. Both are drawn by code from data (Natural Earth, strata-react),
so the same name always gives the same drawing. An approved picture stored under the name wins; this answers the rest.

    map:europe
    map:uk tap_seas=irish sea,north sea
    map:world by=continents view=globe
    map:world by=continents view=globe centre=-25,134 dot=true
    diagram:clock hours=3 minutes=15
    diagram:ruler length=10 unit=cm
    map:uk+highlight=irish+sea
"""

import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from etch import coded, mapdraw
from etch.geo import MapRequest
from etch.specs import PictureRegion

# What a map's name may say after its area. Markers are not here: they use other pictures, which change.
MAP_FLAGS = ("countries", "seas", "capitals", "click_seas", "click_capitals", "dot")
MAP_VALUES = ("view", "by", "cities", "click_cities", "width", "label_order", "label_spacing")
MAP_LISTS = ("tap_seas", "names", "highlight")
_KEY = re.compile(r"(?:^|\s)([a-z_]+)=")


@dataclass(frozen=True)
class Asset:
    name: str
    kind: str  # "map" or "diagram"
    look: str
    svg: str
    sha256: str
    alt: str
    attribution: str
    regions: tuple[PictureRegion, ...]


def _split(text: str) -> tuple[str, dict[str, str]]:
    """The subject and the `key=value` words after it; a value runs to the next key, so it may hold spaces."""
    found = list(_KEY.finditer(text))
    if not found:
        return text.strip(), {}
    values = {
        m[1]: text[m.end() : (found[i + 1].start() if i + 1 < len(found) else len(text))].strip()
        for i, m in enumerate(found)
    }
    return text[: found[0].start()].strip(), values


def map_request(said: str, look: str) -> MapRequest:
    area, values = _split(said)
    asked: dict[str, Any] = {"area": area or "world", "look": look}
    for key, value in values.items():
        if key in MAP_FLAGS:
            asked[key] = value.lower() == "true"
        elif key in MAP_VALUES:
            asked[key] = value
        elif key == "centre":  # "lat,lon": which way a globe looks, and where its dot goes
            asked[key] = [v.strip() for v in value.split(",")]
        elif key in MAP_LISTS:
            asked[key] = [v.strip() for v in value.split(",") if v.strip()]
        else:
            raise ValueError(
                f"A map's name cannot say {key!r}; it can say {', '.join(MAP_FLAGS + MAP_VALUES + MAP_LISTS + ('centre',))}."
            )
    return MapRequest(**asked)


def drawn_request(said: str, look: str) -> coded.DrawnRequest:
    subject, values = _split(said)
    kind = "_".join(subject.split())
    known = [k.kind for k in coded.kinds()]
    if kind not in known:
        raise ValueError(f"Etch draws no {subject!r}; it draws {', '.join(known)}.")
    params: dict[str, Any] = {}
    for key, value in values.items():
        try:
            params[_param(kind, key)] = json.loads(value)
        except ValueError:
            params[_param(kind, key)] = value
    return coded.DrawnRequest(kind=kind, params=params, look=look)


def _param(kind: str, said: str) -> str:
    """A name is lower case, so a parameter such as `labelEvery` is matched without its capitals."""
    spec = next(k for k in coded.kinds() if k.kind == kind)
    return next((p for p in (*spec.required, *spec.optional) if p.lower() == said), said)


def is_named(name: str) -> bool:
    return name.strip().lower().startswith(("map:", "diagram:"))


@lru_cache(maxsize=256)
def draw(name: str, look: str = "") -> Asset:
    """The asset of that name. ValueError says what is wrong with it."""
    # "+" stands for a space where a name must be one word (a list of pictures split on spaces).
    clean = " ".join(name.replace("+", " ").split()).lower()
    prefix, _, said = clean.partition(":")
    if prefix == "map":
        chosen = look if look in mapdraw.STYLES else "educational"
        out = mapdraw.draw(map_request(said, chosen), chosen)
        svg, alt, credit, regions = out.svg, out.alt, mapdraw.ATTRIBUTION, tuple(out.regions)
        kind = "map"
    elif prefix == "diagram":
        chosen = look if look in coded.LOOKS else coded.DEFAULT_LOOK
        made = coded.draw(drawn_request(said, chosen))
        svg, alt, credit, regions = made.svg, made.alt, coded.ATTRIBUTION, ()
        kind = "diagram"
    else:
        raise ValueError(f"{name!r} is not a map or a diagram.")
    sha = hashlib.sha256(svg.encode()).hexdigest()
    return Asset(clean, kind, chosen, svg, sha, alt, credit, regions)
