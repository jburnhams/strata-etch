"""Reads building types, part dimensions, material densities and visual defaults from strata-taxonomy and Etch.

Tests run hermetically without live HTTP; when `strata-taxonomy` is reachable (via `etch.words.VOCABULARY` or an
explicit `TaxonomyClient`), live `size_m`, `density_kg_m3`, `typical_materials`, `usual_colours`, `parts` and
`plausible_materials` overlay the deterministic offline defaults."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from strata_python.client import Rejected, Unavailable
from strata_python.clients.taxonomy import Concept, Material, TaxonomyClient

SEED_MATERIALS_FILE = Path(__file__).resolve().parent.parent / "seeds" / "materials.json"


@dataclass(frozen=True)
class MaterialVisual:
    """Visual and physical properties for one material name."""

    name: str
    family: str
    colour: str
    metallic: float = 0.0
    roughness: float = 0.8
    density_kg_m3: float = 1500.0
    recipe: str | None = None


@dataclass(frozen=True)
class BuildingWorldProfile:
    """World facts for one building type, pulled from strata-taxonomy with offline fallbacks."""

    name: str
    height_m: float
    typical_materials: tuple[str, ...]
    usual_colours: tuple[str, ...]
    part_materials: Mapping[str, tuple[str, ...]] = field(default_factory=dict[str, tuple[str, ...]])
    part_sizes: Mapping[str, float] = field(default_factory=dict[str, float])
    part_joints: Mapping[str, str] = field(default_factory=dict[str, str])


# Offline defaults mirroring `strata-taxonomy` `materials.SEED` densities and `world.BUILDING_*_FACTS`.
DEFAULT_DENSITIES: dict[str, tuple[str, float]] = {
    "oak": ("wood", 700.0),
    "pine": ("wood", 500.0),
    "walnut": ("wood", 650.0),
    "birch": ("wood", 650.0),
    "plywood": ("wood", 600.0),
    "cedar": ("wood", 450.0),
    "timber": ("wood", 650.0),
    "steel": ("metal", 7850.0),
    "iron": ("metal", 7870.0),
    "aluminium": ("metal", 2700.0),
    "brass": ("metal", 8500.0),
    "copper": ("metal", 8960.0),
    "zinc": ("metal", 7140.0),
    "gold metal": ("metal", 19300.0),
    "silver metal": ("metal", 10490.0),
    "cotton": ("fabric", 1540.0),
    "wool": ("fabric", 1300.0),
    "leather": ("leather", 860.0),
    "plastic": ("plastic", 950.0),
    "rubber": ("rubber", 1100.0),
    "glass": ("glass", 2500.0),
    "marble": ("stone", 2700.0),
    "granite": ("stone", 2700.0),
    "slate": ("stone", 2700.0),
    "limestone": ("stone", 2500.0),
    "sandstone": ("stone", 2300.0),
    "concrete": ("stone", 2400.0),
    "cobblestone": ("stone", 2600.0),
    "brick": ("stone", 1900.0),
    "terracotta": ("ceramic", 2000.0),
    "porcelain": ("ceramic", 2400.0),
    "plaster": ("plaster", 1800.0),
    "thatch": ("plant", 250.0),
    "cardboard": ("paper", 700.0),
}

DEFAULT_PART_SIZES: dict[str, float] = {
    "door": 2.1,
    "window": 1.3,
    "chimney": 1.6,
    "awning": 3.0,
    "signboard": 1.2,
    "shutter": 1.3,
    "balcony": 2.4,
    "porch": 2.6,
    "dormer": 1.5,
    "spire": 8.0,
    "clock face": 1.8,
    "pillar": 3.5,
    "steps": 2.0,
}

DEFAULT_PART_MATERIALS: dict[str, tuple[str, ...]] = {
    "roof": ("slate", "terracotta", "thatch", "zinc", "cedar"),
    "door": ("oak", "pine", "timber", "iron"),
    "window": ("timber", "pine", "oak", "steel"),
    "chimney": ("brick", "limestone", "sandstone", "terracotta"),
    "awning": ("cotton",),
    "shutter": ("pine", "oak", "timber"),
    "pillar": ("limestone", "marble", "sandstone", "timber"),
    "steps": ("limestone", "granite", "brick", "cobblestone"),
    "spire": ("slate", "copper", "zinc", "limestone"),
}

DEFAULT_BUILDING_SPECS: dict[str, tuple[float, tuple[str, ...], tuple[str, ...]]] = {
    "house": (8.0, ("brick", "plaster", "limestone", "timber"), ("red", "orange", "white", "yellow", "grey")),
    "cottage": (6.5, ("plaster", "limestone", "sandstone", "brick"), ("white", "yellow", "orange", "grey")),
    "terrace house": (9.0, ("brick", "plaster", "limestone"), ("red", "orange", "brown", "white", "grey")),
    "townhouse": (11.0, ("brick", "limestone", "plaster"), ("red", "white", "grey", "yellow", "orange")),
    "bakery": (8.5, ("brick", "plaster", "sandstone"), ("orange", "red", "yellow", "white")),
    "shop": (8.0, ("brick", "plaster", "timber"), ("red", "blue", "green", "white", "yellow")),
    "corner shop": (8.5, ("brick", "plaster", "limestone"), ("green", "blue", "red", "white")),
    "cafe": (7.8, ("plaster", "brick", "timber"), ("white", "yellow", "green", "orange", "red")),
    "potion shop": (9.0, ("plaster", "timber", "brick", "sandstone"), ("purple", "blue", "brown", "grey")),
    "school": (10.0, ("brick", "sandstone", "limestone"), ("red", "orange", "brown", "grey")),
    "post office": (9.5, ("brick", "limestone", "sandstone"), ("red", "orange", "white", "grey")),
    "library": (10.5, ("limestone", "sandstone", "brick"), ("white", "grey", "brown", "orange")),
    "clock tower": (18.0, ("limestone", "sandstone", "brick"), ("grey", "orange", "brown", "white")),
    "theatre": (12.5, ("limestone", "brick", "plaster"), ("red", "white", "gold", "grey")),
    "station": (9.5, ("brick", "sandstone", "steel"), ("red", "brown", "grey", "white")),
    "church": (22.0, ("limestone", "sandstone", "granite"), ("grey", "white", "brown")),
    "barn": (8.5, ("timber", "cedar", "brick", "pine"), ("red", "brown", "orange")),
    "windmill": (15.0, ("brick", "plaster", "limestone", "timber"), ("white", "grey", "brown", "red")),
    "lighthouse": (20.0, ("concrete", "brick", "plaster"), ("white", "red")),
    "castle": (18.0, ("limestone", "granite", "sandstone"), ("grey", "brown", "white")),
    "town hall": (13.5, ("limestone", "sandstone", "brick"), ("white", "grey", "orange", "red")),
    "inn": (9.0, ("plaster", "timber", "brick"), ("white", "brown", "green", "orange")),
    "bank": (11.5, ("limestone", "granite", "marble"), ("grey", "white")),
    "hotel": (14.0, ("brick", "limestone", "plaster"), ("white", "yellow", "red", "grey")),
    "museum": (12.0, ("limestone", "marble", "sandstone"), ("white", "grey")),
    "factory": (12.0, ("brick", "concrete", "steel"), ("red", "brown", "grey")),
    "warehouse": (10.0, ("brick", "concrete", "timber"), ("red", "brown", "grey")),
    "market stall": (3.4, ("timber", "pine", "cotton"), ("brown", "red", "green", "blue", "yellow")),
    "bandstand": (5.5, ("timber", "iron", "limestone", "zinc"), ("white", "green", "grey", "gold")),
    "boathouse": (6.0, ("timber", "cedar", "pine"), ("brown", "blue", "white", "green")),
    "shed": (3.2, ("timber", "pine", "cedar"), ("brown", "green", "grey")),
    "cabin": (4.5, ("timber", "cedar", "pine"), ("brown", "orange")),
    "hut": (3.3, ("timber", "plaster", "thatch"), ("brown", "yellow", "white")),
    "toll hut": (3.8, ("limestone", "brick", "timber"), ("grey", "red", "white")),
}

DEFAULT_COLOURS: dict[str, str] = {
    "red": "#b44338",
    "orange": "#c97a46",
    "yellow": "#d8bc68",
    "green": "#4a7352",
    "blue": "#3a5f82",
    "purple": "#5f436e",
    "pink": "#c97a8c",
    "brown": "#6f4f38",
    "black": "#2b2c30",
    "white": "#e9e3d5",
    "grey": "#8d9094",
    "silver": "#b8bec6",
    "gold": "#cfa43c",
}


def _plain_material(name: str) -> str:
    return name.strip().lower().removesuffix(" material")


def _load_seed_visuals() -> dict[str, MaterialVisual]:
    rows: list[dict[str, Any]] = json.loads(SEED_MATERIALS_FILE.read_text(encoding="utf-8"))
    out: dict[str, MaterialVisual] = {}
    for row in rows:
        name = _plain_material(str(row["name"]))
        family, density = DEFAULT_DENSITIES.get(name, ("stone", 1600.0))
        out[name] = MaterialVisual(
            name=name,
            family=family,
            colour=str(row["colour"]),
            metallic=float(row.get("metallic", 0.0)),
            roughness=float(row.get("roughness", 0.8)),
            density_kg_m3=density,
            recipe=str(row["recipe"]) if row.get("recipe") else None,
        )
    return out


class TaxonomyWorldSource:
    """Facade combining live `strata-taxonomy` facts with Etch seed visuals and offline defaults."""

    def __init__(self, client: TaxonomyClient | None = None, *, use_live: bool = False) -> None:
        self._client = client
        self._use_live = use_live
        self._materials = _load_seed_visuals()
        self._colours = dict(DEFAULT_COLOURS)
        self._concepts: dict[str, Concept] = {}
        self._loaded_live = False

    def _ensure_live(self) -> None:
        if self._loaded_live or (self._client is None and not self._use_live):
            return
        self._loaded_live = True
        client = self._client
        if client is None:
            from etch.words import VOCABULARY

            client = VOCABULARY.client
        try:
            for col in client.colours():
                self._colours[col.name.lower()] = col.hex
            for mat in client.materials():
                self._overlay_material(mat)
            book = client.concepts()
            for concept in book.concepts:
                self._concepts[concept.name.lower()] = concept
        except (Unavailable, Rejected, OSError, ValueError):
            return

    def _overlay_material(self, mat: Material) -> None:
        key = _plain_material(mat.name)
        existing = self._materials.get(key)
        if existing is not None:
            self._materials[key] = MaterialVisual(
                name=key,
                family=mat.family or existing.family,
                colour=existing.colour,
                metallic=existing.metallic,
                roughness=existing.roughness,
                density_kg_m3=mat.density_kg_m3 or existing.density_kg_m3,
                recipe=existing.recipe,
            )
        else:
            self._materials[key] = MaterialVisual(
                name=key,
                family=mat.family or "stone",
                colour="#9e9b95",
                density_kg_m3=mat.density_kg_m3 or 1600.0,
            )

    def material(self, name: str) -> MaterialVisual:
        self._ensure_live()
        key = _plain_material(name)
        found = self._materials.get(key)
        if found is not None:
            return found
        return MaterialVisual(name=key, family="stone", colour="#9e9b95", density_kg_m3=1600.0)

    def materials(self) -> dict[str, MaterialVisual]:
        self._ensure_live()
        return dict(self._materials)

    def colour_hex(self, word: str, fallback: str = "#8d9094") -> str:
        self._ensure_live()
        return self._colours.get(word.strip().lower(), fallback)

    def part_size(self, part_name: str) -> float:
        self._ensure_live()
        key = part_name.strip().lower()
        concept = self._concepts.get(key)
        if concept is not None and concept.world is not None and concept.world.size_m is not None:
            return concept.world.size_m
        return DEFAULT_PART_SIZES.get(key, 1.0)

    def building_profile(self, building_type: str) -> BuildingWorldProfile:
        """Resolve world facts for `building_type` (snake_case or spaced name)."""
        self._ensure_live()
        key = building_type.replace("_", " ").strip().lower()
        default_h, default_mats, default_cols = DEFAULT_BUILDING_SPECS.get(
            key, (8.0, ("brick", "plaster", "limestone"), ("red", "orange", "white"))
        )
        concept = self._concepts.get(key)
        height_m = default_h
        typical = default_mats
        usual = default_cols
        part_mats = dict(DEFAULT_PART_MATERIALS)
        part_joints: dict[str, str] = {}
        part_sizes = {p: self.part_size(p) for p in DEFAULT_PART_SIZES}

        if concept is not None and concept.world is not None:
            w = concept.world
            if w.size_m is not None and w.size_m > 0:
                height_m = w.size_m
            if w.typical_materials:
                typical = tuple(_plain_material(m) for m in w.typical_materials)
            if w.usual_colours:
                usual = tuple(w.usual_colours)
            for pf in w.parts:
                p_key = pf.name.strip().lower()
                if pf.joint:
                    part_joints[p_key] = pf.joint
                p_concept = self._concepts.get(p_key)
                if p_concept is not None and p_concept.world is not None and p_concept.world.typical_materials:
                    part_mats[p_key] = tuple(_plain_material(m) for m in p_concept.world.typical_materials)

        return BuildingWorldProfile(
            name=key,
            height_m=height_m,
            typical_materials=typical,
            usual_colours=usual,
            part_materials=part_mats,
            part_sizes=part_sizes,
            part_joints=part_joints,
        )
