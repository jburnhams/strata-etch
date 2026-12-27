"""Typed parameter and layout models for procedural townscape generation."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator
from strata_python.contracts import ApiModel
from strata_python.model3d.params import ComplexityTier, SeededRNG, parse_complexity

from etch.generators.building_params import BuildingParams, BuildingType, StyleRegion

TownLayoutKind = Literal["square", "high_street", "crossroads", "riverside"]
TownPreset = Literal["turn_the_day", "village_green", "harbour_row", "market_cross"]


class TownParams(ApiModel):
    seed: int = 0
    preset: TownPreset | None = None
    layout: TownLayoutKind = "square"
    style_region: StyleRegion = "market_town"
    building_count: int = Field(10, ge=3, le=20)
    complexity: ComplexityTier = 3
    coherence: float = Field(0.75, ge=0.0, le=1.0)
    include_river: bool = False
    include_trees: bool = True
    include_lamps: bool = True
    include_street_furniture: bool = True

    @model_validator(mode="after")
    def _validate_preset_capacity(self) -> TownParams:
        if self.preset == "turn_the_day" and self.layout == "square" and self.building_count > 14:
            raise ValueError(
                f"Preset 'turn_the_day' with layout 'square' supports at most 14 buildings, got {self.building_count}."
            )
        return self


class BuildingPlacement(ApiModel):
    """One building placed in town coordinates (metres, Y up, `+Z` facing town front before yaw)."""

    id: str
    label: str
    building_type: BuildingType
    x: float
    z: float
    yaw_deg: float
    width_m: float
    depth_m: float
    height_m: float
    door_world: tuple[float, float, float]
    stand_spot: tuple[float, float, float]
    camera_spot: tuple[float, float, float]
    params: BuildingParams


class PropPlacement(ApiModel):
    """One street-furniture, sign, kerb, park, rail, or riverside prop placed in town coordinates."""

    id: str
    label: str
    prop_type: str
    x: float
    z: float
    yaw_deg: float = 0.0
    y: float = 0.0


class GroundZone(ApiModel):
    name: str
    kind: Literal["grass", "cobble", "road", "water", "bridge", "park", "pitch"]
    x: float
    z: float
    width_m: float
    depth_m: float
    y: float = 0.0


class TownLayout(ApiModel):
    """JSON-serializable townscape layout ready for `strata-game` or future MCP tools."""

    seed: int
    layout: TownLayoutKind
    style_region: StyleRegion
    size_m: tuple[float, float]
    zones: list[GroundZone]
    placements: list[BuildingPlacement]
    props: list[PropPlacement] = Field(default_factory=list[PropPlacement])


def sample_town_params(
    *,
    seed: int = 0,
    preset: TownPreset | None = "turn_the_day",
    layout: TownLayoutKind | None = None,
    style_region: StyleRegion | None = None,
    building_count: int | None = None,
    complexity: int | str = 3,
    coherence: float = 0.78,
) -> TownParams:
    tier = parse_complexity(complexity)
    rng = SeededRNG(seed)
    if preset == "turn_the_day":
        return TownParams(
            seed=seed,
            preset=preset,
            layout=layout or "square",
            style_region=style_region or "market_town",
            building_count=14 if building_count is None else building_count,
            complexity=tier,
            coherence=coherence,
            include_river=True,
        )
    if preset == "harbour_row":
        return TownParams(
            seed=seed,
            preset=preset,
            layout=layout or "riverside",
            style_region=style_region or "harbour",
            building_count=9 if building_count is None else building_count,
            complexity=tier,
            coherence=coherence,
            include_river=True,
        )
    chosen_layout: TownLayoutKind = layout or rng.choice(("square", "high_street", "crossroads", "riverside"))
    chosen_region: StyleRegion = style_region or rng.choice(
        ("english_village", "market_town", "georgian", "tudor", "storybook")
    )
    return TownParams(
        seed=seed,
        preset=preset,
        layout=chosen_layout,
        style_region=chosen_region,
        building_count=(10 if preset == "market_cross" else 8) if building_count is None else building_count,
        complexity=tier,
        coherence=coherence,
        include_river=chosen_layout == "riverside",
    )
