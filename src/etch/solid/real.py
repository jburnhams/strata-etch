"""Making a model its real size, and saying how it behaves as a solid.

Packs are drawn to look right beside each other, not to scale, so `sizes.txt` says how big each thing really is and
`fit` rewrites the file in metres, standing on the floor, with the draft glTF physics extensions
(KHR_physics_rigid_bodies over KHR_implicit_shapes, https://github.com/KhronosGroup/glTF/pull/2424; still a draft, so
neither is listed as required and a reader that does not know them shows the model as before)."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib import resources
from typing import Any

from strata_python.assets.referenced import Vocabulary
from strata_python.client import Rejected, Unavailable
from strata_python.clients.taxonomy import Concept, TaxonomyClient, WorldFacts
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
    friction: float | None = None
    restitution: float | None = None


@dataclass(frozen=True)
class SeedReport:
    matched: int = 0
    seeded: int = 0
    skipped_measured: int = 0
    skipped_wildcards: int = 0
    missing: list[str] = field(default_factory=list[str])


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


def sizes_from_concepts(concepts: Iterable[Concept]) -> dict[tuple[str, str], Size]:
    """Extract valid `(name, variant) -> Size` entries from `strata-taxonomy` concepts' world facts."""
    out: dict[tuple[str, str], Size] = {}
    for concept in concepts:
        records: list[tuple[str, WorldFacts]] = []
        if concept.world is not None:
            records.append(("", concept.world))
        for variant, facts in concept.world_variants.items():
            records.append((variant, facts))
        for variant, facts in records:
            if (
                facts.measure in MEASURES
                and facts.size_m is not None
                and facts.size_m > 0
                and facts.mass_kg is not None
                and facts.mass_kg >= 0
            ):
                size = Size(
                    measure=facts.measure,
                    metres=facts.size_m,
                    kg=facts.mass_kg,
                    friction=facts.friction,
                    restitution=facts.restitution,
                )
                out[(concept.name, variant)] = size
                var_tags = set(variant.split())
                for alias in concept.names:
                    if alias.source in {"keyword", "merged-word"}:
                        continue
                    alias_tags = set(alias.tags.split())
                    if alias_tags <= var_tags:
                        remaining = " ".join(sorted(var_tags - alias_tags))
                        out.setdefault((alias.text, remaining), size)
    return out


def sizes_with_taxonomy(
    vocabulary: Vocabulary | None = None,
    *,
    text: str | None = None,
) -> dict[tuple[str, str], Size]:
    """Load `sizes.txt` (including wildcards like `flag:*`), then overlay live `strata-taxonomy` world facts.
    Falls back cleanly to `sizes.txt` when Taxonomy is unavailable."""
    table = sizes(text)
    if vocabulary is None:
        from etch.words import VOCABULARY

        vocabulary = VOCABULARY
    try:
        overlay = sizes_from_concepts(vocabulary.all())
    except (Unavailable, Rejected, OSError, ValueError):  # ValueError: an answer that cannot be read
        return table
    return table | overlay


def seed_taxonomy_sizes(
    client: TaxonomyClient,
    *,
    text: str | None = None,
    source: str = "sizes.txt",
    create_missing: bool = False,
    apply: bool = False,
) -> SeedReport:
    """Seed `sizes.txt` dimensions and masses into `strata-taxonomy`, preserving existing `measured` records."""
    table = sizes(text)
    book = client.concepts()
    by_id = {c.id: c for c in book.concepts}
    matched = seeded = skipped_measured = skipped_wildcards = 0
    missing: list[str] = []

    for (name, variant), size in table.items():
        if "*" in name:
            skipped_wildcards += 1
            continue
        label = f"{name}|{variant}" if variant else name
        hit = book.called.get(name.strip().lower())
        if hit is not None:
            concept: Concept | None = by_id.get(hit[0])
            resolved_tags = hit[1]
        else:
            concept = None
            resolved_tags = ""
        if concept is None:
            if not create_missing:
                missing.append(label)
                continue
            if apply:
                ensured = client.ensure_concept(name)
                concept = ensured.concept
                resolved_tags = ensured.tags
                by_id[concept.id] = concept
            else:
                seeded += 1
                continue
        matched += 1
        effective_variant = " ".join(sorted({*resolved_tags.split(), *variant.split()})) if resolved_tags else variant
        existing = concept.world if effective_variant == "" else concept.world_variants.get(effective_variant)
        if existing is not None and existing.basis == "measured":
            skipped_measured += 1
            continue
        facts = WorldFacts(
            variant=effective_variant,
            measure=size.measure,
            size_m=size.metres,
            mass_kg=size.kg,
            shape_hint=existing.shape_hint
            if existing and existing.shape_hint
            else ("sphere" if size.measure == "d" else None),
            restitution=size.restitution
            if size.restitution is not None
            else (
                existing.restitution
                if existing and existing.restitution is not None
                else (BOUNCY["restitution"] if size.measure == "d" else None)
            ),
            friction=size.friction if size.friction is not None else (existing.friction if existing else None),
            typical_materials=existing.typical_materials if existing else (),
            affordances=tuple(
                sorted({*(existing.affordances if existing else ()), *(("immovable",) if size.kg == 0 else ())})
            ),
            sound_actions=existing.sound_actions if existing else {},
            basis="typical",
            source=source,
        )
        if apply:
            client.set_world(concept.id, facts, variant=effective_variant, parts=None)
        seeded += 1

    return SeedReport(
        matched=matched,
        seeded=seeded,
        skipped_measured=skipped_measured,
        skipped_wildcards=skipped_wildcards,
        missing=missing,
    )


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
    base_material = BOUNCY if size.measure == "d" else SURFACE
    material = dict(base_material)
    if size.friction is not None:
        material["dynamicFriction"] = size.friction
        material["staticFriction"] = size.friction
    if size.restitution is not None:
        material["restitution"] = size.restitution
    extensions[PHYSICS] = {"physicsMaterials": [material]}
    doc["extensionsUsed"] = sorted({*doc.get("extensionsUsed", []), SHAPES, PHYSICS})
    return gltf.join_glb(doc, binary)
