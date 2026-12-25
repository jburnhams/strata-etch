"""Pictures drawn from code: a clock at a given time, a fraction of a square, a coin, a number line and the like are drawn
by strata-react's own components, never traced from a photo or asked of a model, so they are exactly right.

The drawing code stays in strata-react. `web/render/render.tsx` renders one component to a standalone SVG and is built
into this package (`npm run build`), so a server needs only `node`. Maps are the other kind drawn from code (mapdraw.py).

This module asks the renderer, reads a request's words (`detect`) for one; coded_saved.py files the result as a candidate to approve."""

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import Field
from strata_python.contracts import ApiModel

RENDERER = Path(__file__).resolve().parent / "coded_render" / "render.mjs"
DEFAULT_LOOK = "child-vivid"
LOOKS = ("child-vivid", "educational")  # the themes render.tsx has colours for
TIMEOUT_S = 30
ATTRIBUTION = "Drawn by Etch from strata-react."


class DrawnRequest(ApiModel):
    kind: str
    params: dict[str, Any] = Field(default_factory=dict)
    look: str | None = None


class Drawn(ApiModel):
    kind: str
    look: str
    name: str
    svg: str
    alt: str
    picture_id: int | None = None


class DrawnKind(ApiModel):
    kind: str
    required: list[str]
    optional: list[str]


def _run(ask: dict[str, Any]) -> Any:
    node = os.environ.get("ETCH_NODE") or shutil.which("node")
    if not node:
        raise RuntimeError("Drawing from code needs Node: install it, or set ETCH_NODE to the node program.")
    if not RENDERER.is_file():
        raise RuntimeError("The picture renderer is not built: cd web && npm ci && npm run build:render")
    done = subprocess.run(  # noqa: S603 - our own script, the request goes in on stdin
        [node, str(RENDERER)],
        input=json.dumps(ask),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=TIMEOUT_S,
        check=False,
    )
    if done.returncode == 2:  # the request is wrong, and the renderer says how
        raise ValueError(done.stderr.strip())
    if done.returncode:
        raise RuntimeError(f"The picture renderer failed: {done.stderr.strip()[:500]}")
    return json.loads(done.stdout)


@cache
def kinds() -> tuple[DrawnKind, ...]:
    return tuple(DrawnKind(kind=name, **body) for name, body in _run({"list": True}).items())


def canonical_name(kind: str, params: dict[str, Any]) -> str:
    """One name per drawing, so the same ask finds the same picture: "diagram:clock hours=3 minutes=15"."""
    said = " ".join(f"{k}={json.dumps(v, separators=(',', ':')).strip(chr(34))}" for k, v in sorted(params.items()))
    return f"diagram:{kind.replace('_', ' ')} {said}".lower()


def draw(req: DrawnRequest) -> Drawn:
    look = req.look or DEFAULT_LOOK
    name = canonical_name(req.kind, req.params)
    if len(name) > 120:
        raise ValueError("That is too much to file as one drawing.")
    made = _run({"kind": req.kind, "params": req.params, "look": look})
    return Drawn(kind=req.kind, look=look, name=name, svg=made["svg"], alt=made["alt"])


# Reading words. Only a whole name is read ("a clock showing half past three"), never part of one: "a cat under a clock"
# is a picture to be drawn by someone, not a clock.

_NUMBERS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]
_N = r"(\d{1,4}|" + "|".join(sorted(_NUMBERS, key=len, reverse=True)) + ")"


def _num(text: str) -> int:
    return _NUMBERS.index(text) if text in _NUMBERS else int(text)


def _time(text: str) -> dict[str, int] | None:
    if m := re.fullmatch(r"(\d{1,2})[:.](\d{2})", text):
        return {"hours": int(m[1]), "minutes": int(m[2])}
    if m := re.fullmatch(rf"{_N} o'?clock", text):
        return {"hours": _num(m[1]), "minutes": 0}
    if m := re.fullmatch(rf"(half past|quarter past|quarter to) {_N}", text):
        hour = _num(m[2])
        if m[1] == "quarter to":
            return {"hours": (hour - 2) % 12 + 1, "minutes": 45}
        return {"hours": hour, "minutes": 30 if m[1] == "half past" else 15}
    if m := re.fullmatch(rf"{_N}[- ]thirty", text):
        return {"hours": _num(m[1]), "minutes": 30}
    return None


Found = tuple[str, dict[str, Any]]

# Shape names that can only mean the shape. "kite", "star", "cone" and "diamond" are also things, so they need "shape".
_FLAT = {
    "circle": "circle",
    "square": "square",
    "triangle": "triangle",
    "rectangle": "rectangle",
    "oval": "ellipse",
    "ellipse": "ellipse",
    "semicircle": "semicircle",
    "rhombus": "rhombus",
    "parallelogram": "parallelogram",
    "trapezium": "trapezium",
    "right triangle": "right_triangle",
    "kite shape": "kite",
    "star shape": "star",
}
_SIDES = {"pentagon": 5, "hexagon": 6, "heptagon": 7, "octagon": 8}
_SOLIDS = {"cube": "cube", "cuboid": "cuboid", "sphere": "sphere", "cylinder": "cylinder", "cone shape": "cone"}

_PATTERNS: list[tuple[str, Callable[[re.Match[str]], Found]]] = [
    (rf"(?:fraction )?(circle|square|rectangle|triangle)(?: with)? {_N}/{_N}(?: shaded)?",
     lambda m: ("fraction", {"shape": m[1], "parts": _num(m[3]), "shaded": _num(m[2])})),
    (rf"number line(?: from)? {_N} to {_N}(?: (?:marking|with a mark at) {_N})?",
     lambda m: ("number_line", {"min": _num(m[1]), "max": _num(m[2])} | ({"marks": [_num(m[3])]} if m[3] else {}))),
    (rf"(ten frame|rekenrek|tally marks)(?: (?:showing|with|for|of))? {_N}",
     lambda m: ({"ten frame": "ten_frame", "rekenrek": "rekenrek", "tally marks": "tally"}[m[1]], {"count": _num(m[2])})),
    (r"base[- ]ten blocks(?: (?:showing|for))? (\d)(\d)",
     lambda m: ("base_ten", {"tens": int(m[1]), "ones": int(m[2])})),
    (rf"{_N} (?:by|x) {_N} array|array(?: of)? {_N} (?:by|x) {_N}",
     lambda m: ("array", {"rows": _num(m[1] or m[3]), "columns": _num(m[2] or m[4])})),
    (rf"{_N} groups of {_N}", lambda m: ("equal_groups", {"groups": _num(m[1]), "perGroup": _num(m[2])})),
    (r"(\d{1,3})p coin", lambda m: ("money", {"pence": int(m[1])})),
    (r"£(\d{1,2}) (coin|note)", lambda m: ("money", {"pence": int(m[1]) * 100})),
    (r"thermometer(?: (?:showing|at|reading))? (\d{1,2})(?: ?(?:degrees(?: celsius)?|°c))?",
     lambda m: ("thermometer", {"value": int(m[1])})),
    (r"(?:straight )?ruler", lambda m: ("ruler", {"length": 15})),
    (r"(\d{1,2}) ?(cm|centimetre|inch) ruler",
     lambda m: ("ruler", {"length": int(m[1])} | ({"unit": "in"} if m[2] == "inch" else {}))),
    ("|".join(_FLAT), lambda m: ("flat_shape", {"shape": _FLAT[m[0]]})),
    ("|".join(_SIDES), lambda m: ("flat_shape", {"shape": "regular", "sides": _SIDES[m[0]]})),
    ("|".join(_SOLIDS), lambda m: ("solid", {"shape": _SOLIDS[m[0]]})),
]  # fmt: skip


def detect(text: str) -> DrawnRequest | None:
    """The drawing a name asks for, or None when it is not entirely one of them."""
    words = " ".join(text.lower().replace("\u2019", "'").split()).strip(" .")
    words = re.sub(r"^(?:(?:a|an|the) )?(?:(?:picture|drawing|image|illustration) of )?(?:(?:a|an|the) )?", "", words)
    if m := re.fullmatch(
        r"(digital )?clock(?: face)?(?: (?:showing|saying|reading|at|with))?(?: the time)? (.+)", words
    ):
        time = _time(m[2])
        if time is None:
            return None
        if not m[1]:
            return DrawnRequest(kind="clock", params=time)
        params = time | ({"hour12": False} if time["hours"] > 12 else {})
        return DrawnRequest(kind="digital_clock", params=params)
    # The bare names of the emoji clock faces: "one o'clock", "twelve-thirty".
    if re.fullmatch(rf"{_N}(?: o'?clock|-thirty)", words) and (time := _time(words)):
        return DrawnRequest(kind="clock", params=time)
    for pattern, build in _PATTERNS:
        if m := re.fullmatch(pattern, words):
            kind, params = build(m)
            return DrawnRequest(kind=kind, params=params)
    return None
