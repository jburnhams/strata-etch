"""A drawing's elements, one for each thing that could move on its own.

A path that holds separate pieces (a robot's two feet, two wheels' spokes) is cut into one path a piece; pieces that touch,
as a shape and its hole do, stay together. The stored drawing is never changed: this is worked out from it, the same way
every time, so an element's number is its name for as long as the drawing lasts. `VERSION` changes if the numbering would."""

import math
import re
import xml.etree.ElementTree as ET

VERSION = 1
SVG = "http://www.w3.org/2000/svg"
_DRAWN = {f"{{{SVG}}}{t}" for t in ("path", "circle", "ellipse", "rect", "polygon", "polyline", "line", "use")}
_UNDRAWN = {f"{{{SVG}}}{t}" for t in ("defs", "clipPath", "mask", "pattern", "symbol", "marker")}
_TOKEN = re.compile(r"[a-zA-Z]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_ARGS = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "t": 2, "a": 7, "z": 0}

Box = tuple[float, float, float, float]


def _arc_flags(tokens: list[str], at: int) -> None:
    """An arc's two flags may be written against what follows ("0010" is 0, 0, 10): cut them apart."""
    for flag in (3, 4):
        if at + flag >= len(tokens):
            return  # cut off; the caller says so
        word = tokens[at + flag]
        if len(word) > 1 and word[0] in "01":
            tokens[at + flag : at + flag + 1] = [word[0], word[1:]]


def _arc(start: tuple[float, float], a: list[float], end: tuple[float, float]) -> list[tuple[float, float]]:
    """Points along an arc (the SVG rule for finding its centre), for a box that hugs it."""
    rx, ry, turned = abs(a[0]), abs(a[1]), math.radians(a[2])
    if not rx or not ry or start == end:
        return [end]
    cos, sin = math.cos(turned), math.sin(turned)
    hx, hy = (start[0] - end[0]) / 2, (start[1] - end[1]) / 2
    u, v = cos * hx + sin * hy, -sin * hx + cos * hy
    grow = max(1.0, math.sqrt(u * u / (rx * rx) + v * v / (ry * ry)))  # radii too small to reach are scaled up
    rx, ry = rx * grow, ry * grow
    below = rx * rx * v * v + ry * ry * u * u
    k = math.sqrt(max(0.0, rx * rx * ry * ry - below) / below) * (-1 if a[3] == a[4] else 1)
    cu, cv = k * rx * v / ry, -k * ry * u / rx
    cx = cos * cu - sin * cv + (start[0] + end[0]) / 2
    cy = sin * cu + cos * cv + (start[1] + end[1]) / 2
    first = math.atan2((v - cv) / ry, (u - cu) / rx)
    sweep = math.atan2((-v - cv) / ry, (-u - cu) / rx) - first
    sweep %= math.tau
    if not a[4]:
        sweep -= math.tau
    angles = (first + sweep * n / 32 for n in range(33))
    return [
        (cx + rx * math.cos(t) * cos - ry * math.sin(t) * sin, cy + rx * math.cos(t) * sin + ry * math.sin(t) * cos)
        for t in angles
    ]


def subpaths(d: str) -> list[tuple[str, Box]]:
    """Each subpath as path data that stands alone, with a box around its points and control points."""
    tokens = _TOKEN.findall(d)
    out: list[tuple[list[str], list[tuple[float, float]]]] = []
    x = y = start_x = start_y = 0.0
    command, i = "", 0
    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
        kind = command.lower()
        relative = command == kind
        if kind == "z":
            if out:
                out[-1][0].append("z")
            x, y = start_x, start_y
            command = ""
            continue
        if kind not in _ARGS:
            raise ValueError(f"The path has a command this cannot read: {command!r}.")
        if kind == "a":
            _arc_flags(tokens, i)
        a = [float(t) for t in tokens[i : i + _ARGS[kind]]]
        if len(a) < _ARGS[kind]:
            raise ValueError("The path ends in the middle of a command.")
        i += _ARGS[kind]
        if kind == "m":
            x, y = (x + a[0], y + a[1]) if relative else (a[0], a[1])
            start_x, start_y = x, y
            out.append(([f"M{x:g} {y:g}"], [(x, y)]))
            command = "l" if relative else "L"
            continue
        if not out or out[-1][0][-1] == "z":  # drawing again after closing starts at the same place
            out.append(([f"M{x:g} {y:g}"], [(x, y)]))
        words, points = out[-1]
        words.append(command + " ".join(f"{v:g}" for v in a))
        if kind == "h":
            x = x + a[0] if relative else a[0]
        elif kind == "v":
            y = y + a[0] if relative else a[0]
        else:
            ox, oy = (x, y) if relative else (0.0, 0.0)
            if kind == "a":
                end = (ox + a[5], oy + a[6])
                points += _arc((x, y), a, end)
                x, y = end
                points.append(end)
                continue
            points += [(ox + a[j], oy + a[j + 1]) for j in range(0, len(a), 2)]
            x, y = ox + a[-2], oy + a[-1]
        points.append((x, y))
    return [
        ("".join(w), (min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q)))
        for w, q in out
    ]


def _touch(a: Box, b: Box) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _pieces(d: str) -> list[str]:
    """The path's data cut where its pieces do not touch, in drawing order."""
    groups: list[list[tuple[int, str, Box]]] = []
    for n, (words, box) in enumerate(subpaths(d)):
        hit = [g for g in groups if any(_touch(box, other) for _, _, other in g)]
        groups = [g for g in groups if g not in hit]
        groups.append([item for g in hit for item in g] + [(n, words, box)])
    if len(groups) < 2:
        return [d]
    ordered = sorted((sorted(g) for g in groups), key=lambda g: g[0][0])
    return ["".join(words for _, words, _ in g) for g in ordered]


def cut(drawing: str) -> tuple[ET.Element, list[ET.Element]]:
    """The drawing's tree with its joined paths cut apart, and its elements in order, without the background."""
    ET.register_namespace("", SVG)
    root = ET.fromstring(drawing)  # noqa: S314 - a drawing this library stored
    elements: list[ET.Element] = []

    def walk(parent: ET.Element) -> None:
        for child in list(parent):
            if child.tag in _UNDRAWN or child.get("data-bg") is not None:
                continue
            if child.tag not in _DRAWN:
                walk(child)
                continue
            data = child.get("d")
            found = _pieces(data) if child.tag == f"{{{SVG}}}path" and data else [data]
            if len(found) == 1:
                elements.append(child)
                continue
            at = list(parent).index(child)
            parent.remove(child)
            for n, piece in enumerate(found):
                part = ET.Element(child.tag, dict(child.attrib))  # not copy(): that shares the attributes
                part.extend(list(child))
                part.tail = child.tail
                part.set("d", piece or "")
                if n:
                    part.attrib.pop("id", None)
                parent.insert(at + n, part)
                elements.append(part)

    walk(root)
    return root, elements
