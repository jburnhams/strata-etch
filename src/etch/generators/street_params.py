"""Typed parameter models and correlated sampling for street furniture, signs, kerbstones, park & rail props."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field
from strata_python.contracts import ApiModel
from strata_python.model3d.params import ComplexityTier, SeededRNG, parse_complexity

from etch.generators.building_params import StyleRegion

StreetPropType = Literal[
    "kerb_straight",
    "kerb_corner",
    "kerb_dropped",
    "pavement_section",
    "zebra_crossing",
    "road_drain",
    "manhole_cover",
    "stone_bridge",
    "river_jetty",
    "fingerpost",
    "street_sign",
    "road_sign",
    "village_sign",
    "noticeboard",
    "a_frame_sign",
    "bus_shelter",
    "postbox",
    "phone_box",
    "street_lamp",
    "bollard",
    "bollard_row",
    "litter_bin",
    "park_bench",
    "picnic_table",
    "planter_box",
    "fountain",
    "bike_rack",
    "picket_fence",
    "iron_railing",
    "stone_wall",
    "garden_gate",
    "hedgerow",
    "village_pump",
    "handcart",
    "football_goal",
    "railway_track",
    "duck_pond",
]

STREET_PROP_TYPES: tuple[StreetPropType, ...] = (
    "kerb_straight",
    "kerb_corner",
    "kerb_dropped",
    "pavement_section",
    "zebra_crossing",
    "road_drain",
    "manhole_cover",
    "stone_bridge",
    "river_jetty",
    "fingerpost",
    "street_sign",
    "road_sign",
    "village_sign",
    "noticeboard",
    "a_frame_sign",
    "bus_shelter",
    "postbox",
    "phone_box",
    "street_lamp",
    "bollard",
    "bollard_row",
    "litter_bin",
    "park_bench",
    "picnic_table",
    "planter_box",
    "fountain",
    "bike_rack",
    "picket_fence",
    "iron_railing",
    "stone_wall",
    "garden_gate",
    "hedgerow",
    "village_pump",
    "handcart",
    "football_goal",
    "railway_track",
    "duck_pond",
)


class StreetPropParams(ApiModel):
    """Parameters describing one procedural streetscape, signage, park, rail, or riverside prop."""

    prop_type: StreetPropType
    seed: int = 0
    style_region: StyleRegion = "market_town"
    complexity: ComplexityTier = 3
    length_m: float = Field(default=2.4, ge=0.3, le=20.0)
    width_m: float = Field(default=1.2, ge=0.1, le=12.0)
    height_m: float = Field(default=1.2, ge=0.05, le=6.0)
    style_variant: str = "default"
    count: int = Field(default=3, ge=1, le=8)
    chained: bool = False
    lit: bool = True
    primary_material: str = "cast iron"
    primary_colour: str = "#2e3136"
    secondary_material: str = "limestone"
    secondary_colour: str = "#d8d1c2"
    accent_material: str = "enamel"
    accent_colour: str = "#b8332a"
    damage_level: float = Field(default=0.0, ge=0.0, le=1.0)
    missing_parts: tuple[str, ...] = ()


def _region_stone(region: StyleRegion) -> tuple[str, str]:
    if region == "english_village":
        return ("sandstone", "#c8a97e")
    if region == "georgian":
        return ("limestone", "#dfd8c8")
    if region == "harbour":
        return ("granite", "#8a8683")
    if region == "industrial":
        return ("brick", "#9a4b38")
    return ("limestone", "#cfc8b8")


def _region_wood(region: StyleRegion) -> tuple[str, str]:
    if region == "alpine":
        return ("cedar", "#8f5534")
    if region == "storybook":
        return ("oak", "#7d5133")
    if region == "english_village":
        return ("oak", "#8a603a")
    return ("timber", "#6b472c")


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            nested_base: dict[str, Any] = out[k]
            nested_patch: dict[str, Any] = v  # type: ignore[assignment]
            out[k] = _deep_merge(nested_base, nested_patch)
        else:
            out[k] = v
    return out


def sample_street_prop_params(
    prop_type: StreetPropType,
    *,
    seed: int = 0,
    complexity: int | str = 3,
    style_region: StyleRegion = "market_town",
    overrides: dict[str, Any] | None = None,
) -> StreetPropParams:
    """Create sensible, region-coherent parameters for `prop_type`."""
    tier = parse_complexity(complexity)
    rng = SeededRNG(seed + sum(ord(ch) for ch in prop_type) * 17)
    stone_mat, stone_col = _region_stone(style_region)
    wood_mat, wood_col = _region_wood(style_region)

    defaults: dict[str, Any] = {
        "prop_type": prop_type,
        "seed": seed,
        "style_region": style_region,
        "complexity": tier,
        "primary_material": "cast iron",
        "primary_colour": "#2e3136",
        "secondary_material": stone_mat,
        "secondary_colour": stone_col,
        "accent_material": "enamel",
        "accent_colour": "#b8332a",
    }

    if prop_type in ("kerb_straight", "kerb_dropped"):
        defaults.update(
            length_m=2.7,
            width_m=0.18,
            height_m=0.14,
            primary_material="granite",
            primary_colour="#8e8c88",
            secondary_material="asphalt",
            secondary_colour="#3c3e42",
        )
    elif prop_type == "kerb_corner":
        defaults.update(
            length_m=1.8,
            width_m=0.18,
            height_m=0.14,
            primary_material="granite",
            primary_colour="#8e8c88",
            secondary_material="asphalt",
            secondary_colour="#3c3e42",
        )
    elif prop_type == "pavement_section":
        defaults.update(
            length_m=3.0,
            width_m=2.2,
            height_m=0.13,
            primary_material="flagstone",
            primary_colour="#9b968c",
            secondary_material="concrete",
            secondary_colour="#6f6e6a",
        )
    elif prop_type == "zebra_crossing":
        defaults.update(
            length_m=2.8,
            width_m=5.0,
            height_m=2.5,
            primary_material="asphalt",
            primary_colour="#35373b",
            secondary_material="enamel",
            secondary_colour="#f0ede4",
            accent_material="enamel",
            accent_colour="#ffbe32",
        )
    elif prop_type == "road_drain":
        defaults.update(length_m=0.52, width_m=0.38, height_m=0.06)
    elif prop_type == "manhole_cover":
        defaults.update(length_m=0.68, width_m=0.68, height_m=0.05)
    elif prop_type == "stone_bridge":
        defaults.update(
            length_m=7.5,
            width_m=5.6,
            height_m=1.35,
            primary_material=stone_mat,
            primary_colour=stone_col,
            secondary_material="granite",
            secondary_colour="#c8c2b4",
            accent_material="asphalt",
            accent_colour="#484a4f",
        )
    elif prop_type == "river_jetty":
        defaults.update(
            length_m=4.2,
            width_m=2.4,
            height_m=1.8,
            primary_material=wood_mat,
            primary_colour=wood_col,
            secondary_material="oak",
            secondary_colour="#543822",
            accent_material="brass",
            accent_colour="#c9a94f",
        )
    elif prop_type == "fingerpost":
        defaults.update(
            height_m=2.75,
            secondary_material="enamel",
            secondary_colour="#f2eee4",
            accent_material="cast iron",
            accent_colour="#26282c",
        )
    elif prop_type == "street_sign":
        defaults.update(
            style_variant="nameplate",
            height_m=2.2,
            secondary_material="enamel",
            secondary_colour="#f4f1ea",
            accent_material="cast iron",
            accent_colour="#26282c",
        )
    elif prop_type == "road_sign":
        variant = rng.choice(("circle", "triangle", "octagon"))
        defaults.update(
            style_variant=variant,
            height_m=2.25,
            primary_material="steel",
            primary_colour="#8d9196",
            secondary_material="enamel",
            secondary_colour="#f4f1ea" if variant != "octagon" else "#b82924",
            accent_material="enamel",
            accent_colour="#c42b26",
        )
    elif prop_type == "village_sign":
        defaults.update(
            style_variant="village_welcome",
            height_m=2.5,
            primary_material="oak",
            primary_colour="#6f4a2d",
            secondary_material="enamel",
            secondary_colour="#f2ebd8",
            accent_material="enamel",
            accent_colour="#2f5e3e",
        )
    elif prop_type == "noticeboard":
        defaults.update(
            height_m=2.1,
            primary_material="oak",
            primary_colour="#634128",
            secondary_material="slate",
            secondary_colour="#48505a",
            accent_material="bark",
            accent_colour="#9a6e44",
        )
    elif prop_type == "a_frame_sign":
        defaults.update(
            height_m=0.92,
            primary_material="pine",
            primary_colour="#825735",
            secondary_material="enamel",
            secondary_colour="#24272b",
            accent_material="brass",
            accent_colour="#c9a94f",
        )
    elif prop_type == "bus_shelter":
        defaults.update(
            length_m=3.4,
            width_m=1.85,
            height_m=2.8,
            primary_material="cast iron",
            primary_colour="#2d4c3b",
            secondary_material="zinc",
            secondary_colour="#5f676e",
            accent_material="enamel",
            accent_colour="#b8332a",
        )
    elif prop_type == "postbox":
        defaults.update(
            height_m=1.62,
            primary_material="enamel",
            primary_colour="#ba2222",
            secondary_material="cast iron",
            secondary_colour="#222428",
            accent_material="cast iron",
            accent_colour="#181a1e",
        )
    elif prop_type == "phone_box":
        defaults.update(
            height_m=2.66,
            primary_material="enamel",
            primary_colour="#ba2222",
            secondary_material="cast iron",
            secondary_colour="#282a2e",
            accent_material="brass",
            accent_colour="#d4b358",
        )
    elif prop_type == "street_lamp":
        defaults.update(
            height_m=3.4,
            primary_material="cast iron",
            primary_colour="#282a2f",
            secondary_material="glass",
            secondary_colour="#ffe19e",
        )
    elif prop_type == "bollard":
        defaults.update(
            height_m=0.92,
            style_variant=rng.choice(("cast_iron", "bell_top")),
            accent_material="brass",
            accent_colour="#c9a94f",
        )
    elif prop_type == "bollard_row":
        defaults.update(
            height_m=0.92,
            count=3,
            length_m=3.6,
            chained=True,
            style_variant="cast_iron",
            accent_material="brass",
            accent_colour="#c9a94f",
        )
    elif prop_type == "litter_bin":
        defaults.update(
            height_m=0.98,
            style_variant="cast_iron",
            primary_material="cast iron",
            primary_colour="#2c4435",
            accent_material="brass",
            accent_colour="#c9a94f",
        )
    elif prop_type == "park_bench":
        defaults.update(
            length_m=1.8,
            primary_material=wood_mat,
            primary_colour=wood_col,
            secondary_material="cast iron",
            secondary_colour="#2a2c30",
        )
    elif prop_type == "picnic_table":
        defaults.update(
            length_m=1.8,
            primary_material="pine",
            primary_colour="#9a6b42",
            secondary_material="oak",
            secondary_colour="#694528",
        )
    elif prop_type == "planter_box":
        defaults.update(
            length_m=1.1,
            width_m=0.65,
            height_m=0.55,
            primary_material=wood_mat,
            primary_colour=wood_col,
            secondary_material=stone_mat,
            secondary_colour=stone_col,
            accent_material="enamel",
            accent_colour="#d6546e",
        )
    elif prop_type == "fountain":
        defaults.update(
            length_m=3.6,
            width_m=3.6,
            height_m=2.22,
            primary_material=stone_mat,
            primary_colour=stone_col,
            secondary_material="marble",
            secondary_colour="#e4ded2",
        )
    elif prop_type == "bike_rack":
        defaults.update(
            count=4,
            length_m=2.8,
            primary_material="steel",
            primary_colour="#586068",
            secondary_material="concrete",
            secondary_colour="#9a9892",
        )
    elif prop_type == "picket_fence":
        defaults.update(
            length_m=2.4,
            height_m=1.08,
            primary_material="pine",
            primary_colour="#ede7da",
            secondary_material="oak",
            secondary_colour="#dfd8c8",
        )
    elif prop_type == "iron_railing":
        defaults.update(
            length_m=2.4,
            height_m=1.15,
            primary_material="cast iron",
            primary_colour="#26282c",
            secondary_material="cast iron",
            secondary_colour="#32353b",
        )
    elif prop_type == "stone_wall":
        defaults.update(
            length_m=2.4,
            height_m=1.05,
            primary_material=stone_mat,
            primary_colour=stone_col,
            secondary_material="granite",
            secondary_colour="#b9b2a4",
        )
    elif prop_type == "garden_gate":
        defaults.update(
            width_m=1.05,
            height_m=1.15,
            primary_material="pine",
            primary_colour="#ede7da",
            secondary_material="cast iron",
            secondary_colour="#282a2e",
        )
    elif prop_type == "hedgerow":
        defaults.update(
            length_m=2.4,
            height_m=1.25,
            primary_material="bark",
            primary_colour="#3b6334",
            secondary_material="soil",
            secondary_colour="#4f3a29",
        )
    elif prop_type == "village_pump":
        defaults.update(
            height_m=1.44,
            primary_material="cast iron",
            primary_colour="#2b3832",
            secondary_material=stone_mat,
            secondary_colour=stone_col,
        )
    elif prop_type == "handcart":
        defaults.update(
            length_m=1.6,
            primary_material=wood_mat,
            primary_colour=wood_col,
            secondary_material="iron",
            secondary_colour="#383a3f",
        )
    elif prop_type == "football_goal":
        defaults.update(
            width_m=3.2,
            height_m=1.85,
            length_m=1.1,
            primary_material="steel",
            primary_colour="#eceae4",
            secondary_material="cotton",
            secondary_colour="#d8d6cf",
        )
    elif prop_type == "railway_track":
        defaults.update(
            length_m=8.0,
            width_m=1.435,
            primary_material="gravel",
            primary_colour="#8d877d",
            secondary_material="timber",
            secondary_colour="#563c28",
            accent_material="steel",
            accent_colour="#8c9298",
        )
    elif prop_type == "duck_pond":
        defaults.update(
            length_m=5.2,
            width_m=4.0,
            height_m=0.4,
            primary_material="granite",
            primary_colour="#888682",
            secondary_material="bark",
            secondary_colour="#4c7a42",
        )

    if overrides:
        defaults = _deep_merge(defaults, overrides)
    return StreetPropParams.model_validate(defaults)


def modify_street_prop_params(params: StreetPropParams, changes: dict[str, Any]) -> StreetPropParams:
    """Return a validated copy of `params` with `changes` merged in."""
    merged = _deep_merge(params.model_dump(mode="python"), changes)
    return StreetPropParams.model_validate(merged)
