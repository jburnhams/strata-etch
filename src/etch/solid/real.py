"""Making a model its real size, and saying how it behaves as a solid.

Packs are drawn to look right beside each other, not to scale, so `sizes.txt` says how big each thing really is and
`fit` rewrites the file in metres, standing on the floor, with the draft glTF physics extensions
(KHR_physics_rigid_bodies over KHR_implicit_shapes, https://github.com/KhronosGroup/glTF/pull/2424; still a draft, so
neither is listed as required and a reader that does not know them shows the model as before)."""

from dataclasses import dataclass
from importlib import resources
from typing import Any

from strata_python.model3d import gltf

SHAPES, PHYSICS = "KHR_implicit_shapes", "KHR_physics_rigid_bodies"
MEASURES = frozenset({"h", "l", "d"})  # height, longest side, diameter (round: the collider is a sphere)
# One surface for everything until something needs its own: wood on wood, hardly bouncing. Balls bounce.
SURFACE = {"staticFriction": 0.6, "dynamicFriction": 0.5, "restitution": 0.2}
BOUNCY = {"staticFriction": 0.6, "dynamicFriction": 0.5, "restitution": 0.7}


@dataclass(frozen=True)
class Size:
    measure: str
    metres: float
    kg: float  # 0: it never moves


def sizes(text: str | None = None) -> dict[tuple[str, str], Size]:
    """(name, variant) -> size, from `sizes.txt`. ("flag:*", "") stands for every flag."""
    if text is None:
        text = (resources.files("etch.solid") / "sizes.txt").read_text("utf-8")
    out: dict[tuple[str, str], Size] = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        head, _, names = line.partition(" = ")
        measure, metres, kg = head.split()
        size = Size(measure, float(metres), float(kg))
        if measure not in MEASURES or size.metres <= 0 or size.kg < 0 or not names:
            raise ValueError(f"sizes.txt: cannot read {line!r}")
        for entry in names.split("; "):
            name, _, variant = entry.partition("|")
            if (name, variant) in out:
                raise ValueError(f"sizes.txt names {entry!r} twice")
            out[name, variant] = size
    return out


def size_of(table: dict[tuple[str, str], Size], name: str, variant: str) -> Size | None:
    if name.startswith("flag:"):
        return table.get(("flag:*", ""))
    return table.get((name, variant))


def _round(v: float) -> float:
    return float(f"{v:.6g}")  # the same input gives the same bytes on every machine


def fit(data: bytes, size: Size) -> bytes:
    """`data` (a self-contained GLB) scaled to `size`, centred on the origin with its lowest point on the floor.

    The nodes become: `model` (moves, when it has a mass) holding `scaled` (the file's own roots) and `collider`.
    Skinned meshes stay at the root, as glTF asks: their joints are under `scaled`, so they follow it."""
    doc, binary = gltf.split_glb(data)
    if PHYSICS in doc.get("extensionsUsed", []):
        raise gltf.ModelError("The model already has physics of its own.")
    low, high = gltf.Glb(data).bounds
    w, h, d = (hi - lo for lo, hi in zip(low, high, strict=True))
    now = h if size.measure == "h" else max(w, h, d)
    if not now > 1e-9:
        raise gltf.ModelError("The model is flat, so it cannot be given a height.")
    f = size.metres / now
    nodes: list[dict[str, Any]] = doc["nodes"]
    if not doc.get("scenes"):  # allowed by glTF: `Glb` then draws every node, so the ones without a parent are roots
        children = {c for n in nodes for c in n.get("children", [])}
        doc.update(scenes=[{"nodes": [i for i in range(len(nodes)) if i not in children]}], scene=0)
    scene: dict[str, Any] = doc["scenes"][doc.get("scene", 0)]
    reached: list[int] = list(scene["nodes"])
    for i in reached:  # grows as it is walked: only the scene that is drawn, not the others
        reached += nodes[i].get("children", [])
    skinned: list[int] = []
    for i in [i for i in reached if "skin" in nodes[i] and "mesh" in nodes[i]]:
        if "children" in nodes[i]:  # its joints may be under it: move the mesh out, leave the hierarchy be
            nodes.append({key: nodes[i].pop(key) for key in ("mesh", "skin", "weights") if key in nodes[i]})
            skinned.append(len(nodes) - 1)
        else:
            skinned.append(i)
    for n in nodes:
        if "children" in n:
            n["children"] = [c for c in n["children"] if c not in skinned]
            if not n["children"]:
                del n["children"]
    roots = [r for r in scene["nodes"] if r not in skinned]
    centre = ((low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2)
    scaled = len(nodes)
    nodes.append(
        {"name": "scaled", "scale": [_round(f)] * 3, "translation": [_round(-c * f) for c in centre], "children": roots}
    )
    box = [_round(v * f) for v in (w, h, d)]
    if size.measure == "d":
        shape: dict[str, Any] = {"type": "sphere", "sphere": {"radius": _round(size.metres / 2)}}
    else:
        shape = {"type": "box", "box": {"size": [max(v, 0.001) for v in box]}}  # a flat thing is still a solid
    collider = {"collider": {"geometry": {"shape": 0}, "physicsMaterial": 0}}
    nodes.append({"name": "collider", "translation": [0.0, _round(h * f / 2), 0.0], "extensions": {PHYSICS: collider}})
    model: dict[str, Any] = {"name": "model", "children": [scaled, scaled + 1]}
    if size.kg:
        model["extensions"] = {PHYSICS: {"motion": {"mass": size.kg}}}
    nodes.append(model)
    scene["nodes"] = [scaled + 2, *skinned]
    extensions = doc.setdefault("extensions", {})
    extensions[SHAPES] = {"shapes": [shape]}
    extensions[PHYSICS] = {"physicsMaterials": [BOUNCY if size.measure == "d" else SURFACE]}
    doc["extensionsUsed"] = sorted({*doc.get("extensionsUsed", []), SHAPES, PHYSICS})
    return gltf.join_glb(doc, binary)
