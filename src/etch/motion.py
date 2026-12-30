"""Moving parts held still at the ends of their movement, so that a check can look at them: the preview's CSS keyframes are
only visible to something that plays them."""

import io
import xml.etree.ElementTree as ET

import numpy as np
import resvg_py
from PIL import Image

from etch import pieces
from etch.tags import Part, Tags

SIZE = 256
_STILL = ("body", "attached", "still")


def moving(tags: Tags) -> list[Part]:
    return [p for p in tags.parts if p.moves not in _STILL]


def _transform(part: Part, phase: int) -> str:
    """`phase` 1 or -1: the two ends of a swing or slide, or an eighth turn of a wheel each way."""
    x, y = part.pivot or (0.0, 0.0)
    if part.moves == "wheel":
        return f"rotate({45 * phase} {x:g} {y:g})"
    if part.moves == "slider" and part.travel:
        scale = 1.0 if phase > 0 else 0.5
        return f"translate({part.travel[0] * scale:g} {part.travel[1] * scale:g})"
    low, high = part.limits or (-10.0, 10.0)
    return f"rotate({(high if phase > 0 else low) / 1:g} {x:g} {y:g})"


def posed(drawing: str, tags: Tags, phase: int) -> str:
    root, found = pieces.cut(drawing)
    by_name = {p.name: p for p in tags.parts}
    parents = {child: parent for parent in root.iter() for child in parent}
    of = {n: part for part in tags.parts for n in part.elements}
    for n, element in enumerate(found):
        chain: list[str] = []
        part: Part | None = of.get(n)
        while part is not None and part.moves != "still":
            if part.moves not in _STILL:
                chain.append(_transform(part, phase))
            part = by_name[part.parent] if part.parent else None
        if not chain:
            continue
        parent = parents[element]
        at = list(parent).index(element)
        parent.remove(element)
        wrapped = element
        for transform in chain:  # nearest first, so the body's side ends up outermost
            group = ET.Element(f"{{{pieces.SVG}}}g", {"transform": transform})
            group.append(wrapped)
            wrapped = group
        parent.insert(at, wrapped)
    return ET.tostring(root, encoding="unicode")


def _image(svg: str, size: int = SIZE) -> Image.Image:
    return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=size, height=size)))).convert("RGBA")


def strip(drawing: str, tags: Tags, size: int = SIZE) -> bytes:
    """A PNG of three panels side by side: as drawn, and posed at each end of the movement."""
    out = Image.new("RGB", (size * 3 + 16, size), (128, 128, 128))
    for i, svg in enumerate((drawing, posed(drawing, tags, 1), posed(drawing, tags, -1))):
        panel = Image.new("RGB", (size, size), "white")
        image = _image(svg, size)
        panel.paste(image, (0, 0), image)
        out.paste(panel, (i * (size + 8), 0))
    buffer = io.BytesIO()
    out.save(buffer, "PNG")
    return buffer.getvalue()


def _solid(svg: str) -> "np.ndarray":
    return np.asarray(_image(svg))[..., 3] > 127


def _islands(mask: "np.ndarray") -> int:
    """How many separate shapes of more than a speck the mask holds."""
    height, width = mask.shape
    left = set(np.flatnonzero(mask).tolist())
    count = 0
    while left:
        stack = [left.pop()]
        size = 0
        while stack:
            at = stack.pop()
            size += 1
            x = at % width
            sides = (at - width, at + width, at - 1 if x else -1, at + 1 if x < width - 1 else height * width)
            for side in sides:
                if side in left:
                    left.remove(side)
                    stack.append(side)
        count += size > 12
    return count


def wheels_turn_cleanly(drawing: str, tags: Tags, tolerance: float = 0.02) -> bool:
    """Whether turning the wheels uncovers nothing and breaks nothing off: a round part about its own centre leaves the
    outline as it was, so this holds for a well-tagged wheel and fails for a wrong centre or a wrong set of elements."""
    root, found = pieces.cut(drawing)
    ids = {n for p in moving(tags) for n in p.elements}
    parents = {child: parent for parent in root.iter() for child in parent}
    for n, element in enumerate(found):
        if n not in ids:
            parents[element].remove(element)
    area = int(_solid(ET.tostring(root, encoding="unicode")).sum()) or 1
    rest = _solid(drawing)
    for phase in (1, -1):
        turned = _solid(posed(drawing, tags, phase))
        if (rest & ~turned).sum() / area > tolerance or _islands(turned) > _islands(rest):
            return False
    return True
