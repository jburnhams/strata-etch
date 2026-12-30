"""Typed, correlated parameter system for procedural 3D buildings (34 types, 5 complexity tiers, damage & overrides)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Literal, cast

from pydantic import Field, model_validator
from strata_python.contracts import ApiModel
from strata_python.model3d.builder import RoofStyle
from strata_python.model3d.kit import jitter_hex, shift_lightness
from strata_python.model3d.params import ComplexityTier, SeededRNG, parse_complexity

from etch.generators.taxonomy import TaxonomyWorldSource

BuildingType = Literal[
    "house",
    "cottage",
    "terrace_house",
    "townhouse",
    "bakery",
    "shop",
    "corner_shop",
    "cafe",
    "potion_shop",
    "school",
    "post_office",
    "library",
    "clock_tower",
    "theatre",
    "station",
    "church",
    "barn",
    "windmill",
    "lighthouse",
    "castle",
    "town_hall",
    "inn",
    "bank",
    "hotel",
    "museum",
    "factory",
    "warehouse",
    "market_stall",
    "bandstand",
    "boathouse",
    "shed",
    "cabin",
    "hut",
    "toll_hut",
]

BUILDING_TYPES: tuple[BuildingType, ...] = (
    "house",
    "cottage",
    "terrace_house",
    "townhouse",
    "bakery",
    "shop",
    "corner_shop",
    "cafe",
    "potion_shop",
    "school",
    "post_office",
    "library",
    "clock_tower",
    "theatre",
    "station",
    "church",
    "barn",
    "windmill",
    "lighthouse",
    "castle",
    "town_hall",
    "inn",
    "bank",
    "hotel",
    "museum",
    "factory",
    "warehouse",
    "market_stall",
    "bandstand",
    "boathouse",
    "shed",
    "cabin",
    "hut",
    "toll_hut",
)

StyleRegion = Literal[
    "english_village",
    "market_town",
    "georgian",
    "tudor",
    "harbour",
    "alpine",
    "industrial",
    "civic",
    "storybook",
]

STYLE_REGIONS: tuple[StyleRegion, ...] = (
    "english_village",
    "market_town",
    "georgian",
    "tudor",
    "harbour",
    "alpine",
    "industrial",
    "civic",
    "storybook",
)

FootprintKind = Literal["rectangle", "l_shape", "t_shape", "octagon", "cylinder"]
WindowStyle = Literal["sash", "casement", "arched", "lancet", "round", "display"]
DoorStyle = Literal["panel", "arched", "double", "glazed", "barn"]
RoofChoice = Literal["gable", "hip", "gambrel", "mansard", "shed", "pyramid", "conical", "dome", "flat"]


class MassingParams(ApiModel):
    footprint: FootprintKind = "rectangle"
    width_m: float = Field(default=7.2, ge=2.0, le=28.0)
    depth_m: float = Field(default=6.0, ge=2.0, le=24.0)
    wing_ratio: float = Field(default=0.45, ge=0.25, le=0.7)
    floors: int = Field(default=2, ge=1, le=5)
    ground_floor_height_m: float = Field(default=3.1, ge=2.3, le=5.5)
    upper_floor_height_m: float = Field(default=2.7, ge=2.2, le=4.2)
    foundation_height_m: float = Field(default=0.45, ge=0.0, le=1.4)
    wall_thickness_m: float = Field(default=0.28, ge=0.14, le=0.6)
    # Another building may stand against either side: no windows there, and nothing that sticks out past the walls.
    party_walls: bool = False


def porch_width(door_m: float) -> float:
    """How wide a porch is at its widest, its roof."""
    return door_m + 0.85 + 0.3


class RoofParams(ApiModel):
    style: RoofChoice = "gable"
    pitch_deg: float = Field(default=35.0, ge=0.0, le=68.0)
    axis: Literal["x", "z"] = "x"
    overhang_m: float = Field(default=0.32, ge=0.0, le=0.9)
    thickness_m: float = Field(default=0.16, ge=0.08, le=0.36)
    dormer_count: int = Field(default=0, ge=0, le=4)
    parapet: bool = False
    parapet_height_m: float = Field(default=0.55, ge=0.25, le=1.2)
    ridge_cresting: bool = False


class FacadeParams(ApiModel):
    front_bays: int = Field(default=3, ge=0, le=7)
    side_bays: int = Field(default=2, ge=0, le=6)
    window_width_m: float = Field(default=1.05, ge=0.45, le=2.4)
    window_height_m: float = Field(default=1.35, ge=0.45, le=2.8)
    window_style: WindowStyle = "sash"
    mullions_x: int = Field(default=1, ge=0, le=3)
    mullions_y: int = Field(default=1, ge=0, le=3)
    lintel_style: Literal["flat", "keystone", "pediment"] = "flat"
    shutters: bool = False
    flower_boxes: bool = False
    lit_ratio: float = Field(default=0.45, ge=0.0, le=1.0)
    shopfront: bool = False
    shop_fascia: bool = False
    awning: bool = False
    awning_stripes: int = Field(default=5, ge=1, le=9)
    hanging_sign: bool = False


class EntranceParams(ApiModel):
    style: DoorStyle = "panel"
    offset_ratio: float = Field(default=0.0, ge=-0.38, le=0.38)
    width_m: float = Field(default=1.08, ge=0.85, le=3.4)
    height_m: float = Field(default=2.15, ge=2.0, le=3.8)
    arch_height_m: float = Field(default=0.0, ge=0.0, le=0.9)
    fanlight: bool = False
    steps: int = Field(default=1, ge=0, le=5)
    porch: bool = False
    porch_depth_m: float = Field(default=1.2, ge=0.7, le=2.2)


class DetailParams(ApiModel):
    timber_frame: bool = False
    quoins: bool = False
    belt_courses: bool = False
    cornice: bool = False
    pilasters: bool = False
    buttresses: bool = False
    balcony: bool = False
    gutters: bool = False
    wall_lanterns: bool = False
    chimney_count: int = Field(default=1, ge=0, le=3)
    chimney_pots: int = Field(default=2, ge=0, le=3)
    props: bool = True
    clock_hour: int = Field(default=10, ge=0, le=23)
    clock_minute: int = Field(default=10, ge=0, le=59)


class MaterialParams(ApiModel):
    wall: str = "brick"
    upper_wall: str = "brick"
    roof: str = "slate"
    foundation: str = "granite"
    trim: str = "limestone"
    door: str = "oak"
    frame: str = "pine"
    shutter: str = "pine"
    awning: str = "cotton"
    metal: str = "iron"
    wall_colour: str = "#a4503a"
    upper_wall_colour: str = "#a4503a"
    roof_colour: str = "#4c545e"
    foundation_colour: str = "#7b7874"
    trim_colour: str = "#dfd8c9"
    door_colour: str = "#5b3b28"
    frame_colour: str = "#e8e3d6"
    shutter_colour: str = "#3c5f48"
    awning_a_colour: str = "#b44338"
    awning_b_colour: str = "#f0eadc"
    accent_colour: str = "#c9a94f"


class DamageParams(ApiModel):
    """Non-destructive modification/damage state (0.0 intact .. 1.0 heavily damaged)."""

    level: float = Field(default=0.0, ge=0.0, le=1.0)
    missing_parts: tuple[str, ...] = ()
    seed: int = 0


class BuildingParams(ApiModel):
    building_type: BuildingType = "house"
    style_region: StyleRegion = "market_town"
    seed: int = 0
    complexity: ComplexityTier = 3
    massing: MassingParams = Field(default_factory=MassingParams)
    roof: RoofParams = Field(default_factory=RoofParams)
    facade: FacadeParams = Field(default_factory=FacadeParams)
    entrance: EntranceParams = Field(default_factory=EntranceParams)
    detail: DetailParams = Field(default_factory=DetailParams)
    materials: MaterialParams = Field(default_factory=MaterialParams)
    damage: DamageParams = Field(default_factory=DamageParams)

    @model_validator(mode="after")
    def _validate_footprint_and_door(self) -> BuildingParams:
        if self.building_type not in ("lighthouse", "windmill", "bandstand") and self.massing.footprint in (
            "octagon",
            "cylinder",
        ):
            raise ValueError(
                f"Footprint {self.massing.footprint!r} is not supported for building type {self.building_type!r}."
            )
        return self


# Type archetypes: (width_range, depth_range, floor_range, roof_choices, shopfront, regions)
_ARCHETYPES: dict[
    BuildingType,
    tuple[
        tuple[float, float], tuple[float, float], tuple[int, int], tuple[RoofChoice, ...], bool, tuple[StyleRegion, ...]
    ],
] = {
    "house": ((6.6, 9.2), (5.8, 7.6), (2, 2), ("gable", "hip"), False, ("english_village", "market_town", "georgian")),
    "cottage": ((5.6, 7.6), (4.8, 6.2), (1, 2), ("gable", "gambrel"), False, ("english_village", "storybook")),
    "terrace_house": ((4.6, 5.6), (6.6, 8.2), (2, 3), ("gable", "mansard"), False, ("market_town", "georgian")),
    "townhouse": ((5.8, 7.4), (7.4, 9.4), (3, 4), ("mansard", "hip", "gable"), False, ("georgian", "market_town")),
    "bakery": ((6.4, 8.2), (5.8, 7.2), (2, 2), ("gable", "hip"), True, ("market_town", "english_village", "storybook")),
    "shop": ((5.8, 8.0), (5.6, 7.2), (2, 3), ("gable", "mansard", "flat"), True, ("market_town", "georgian")),
    "corner_shop": ((6.6, 8.4), (6.2, 7.8), (2, 2), ("hip", "mansard", "gable"), True, ("market_town", "georgian")),
    "cafe": ((6.4, 8.6), (5.4, 6.8), (2, 2), ("gable", "hip", "mansard"), True, ("market_town", "storybook")),
    "potion_shop": ((5.8, 7.2), (5.4, 6.6), (2, 3), ("gable", "gambrel"), True, ("storybook", "tudor")),
    "school": ((10.8, 13.8), (6.6, 8.2), (2, 2), ("hip", "gable"), False, ("civic", "market_town")),
    "post_office": ((7.8, 10.2), (6.0, 7.4), (2, 2), ("hip", "gable"), True, ("civic", "market_town")),
    "library": ((10.4, 13.6), (7.4, 9.2), (2, 2), ("hip", "mansard", "gable"), False, ("civic", "georgian")),
    "clock_tower": ((4.2, 5.2), (4.2, 5.2), (4, 5), ("pyramid", "gable"), False, ("civic", "market_town")),
    "theatre": ((11.2, 14.0), (8.4, 10.6), (2, 3), ("hip", "mansard", "flat"), False, ("civic", "georgian")),
    "station": ((11.0, 14.2), (6.2, 7.6), (1, 2), ("gable", "hip"), False, ("industrial", "civic")),
    "church": ((8.8, 11.4), (12.0, 15.6), (2, 2), ("gable",), False, ("english_village", "civic")),
    "barn": ((8.8, 11.8), (6.4, 8.0), (1, 2), ("gambrel", "gable"), False, ("english_village", "alpine")),
    "windmill": ((4.8, 6.0), (4.8, 6.0), (3, 4), ("dome", "conical"), False, ("english_village", "storybook")),
    "lighthouse": ((4.0, 5.0), (4.0, 5.0), (4, 5), ("dome",), False, ("harbour",)),
    "castle": ((9.4, 12.2), (8.4, 10.6), (3, 4), ("flat",), False, ("civic", "storybook")),
    "town_hall": ((11.4, 14.6), (7.8, 9.8), (2, 3), ("hip", "mansard"), False, ("civic", "georgian")),
    "inn": ((8.6, 11.4), (6.4, 7.8), (2, 3), ("gable", "hip"), True, ("tudor", "english_village", "market_town")),
    "bank": ((9.6, 12.4), (7.2, 8.8), (2, 3), ("flat", "hip"), False, ("civic", "georgian")),
    "hotel": ((11.0, 14.2), (7.4, 9.4), (3, 4), ("mansard", "hip"), False, ("georgian", "market_town")),
    "museum": ((11.6, 14.8), (8.0, 10.0), (2, 2), ("hip", "flat"), False, ("civic", "georgian")),
    "factory": ((11.4, 15.0), (7.4, 9.6), (2, 3), ("shed", "gable"), False, ("industrial",)),
    "warehouse": ((10.4, 14.0), (7.2, 9.4), (2, 3), ("gable", "flat"), False, ("industrial", "harbour")),
    "market_stall": ((3.0, 4.2), (2.2, 2.8), (1, 1), ("shed", "gable"), False, ("market_town", "english_village")),
    "bandstand": ((5.2, 6.4), (5.2, 6.4), (1, 1), ("conical",), False, ("civic", "english_village")),
    "boathouse": ((5.8, 7.8), (6.4, 8.6), (1, 2), ("gable",), False, ("harbour",)),
    "shed": ((2.8, 4.0), (2.4, 3.2), (1, 1), ("shed", "gable"), False, ("english_village", "alpine")),
    "cabin": ((4.8, 6.6), (4.0, 5.4), (1, 1), ("gable",), False, ("alpine", "english_village")),
    "hut": ((3.2, 4.4), (3.0, 4.0), (1, 1), ("conical", "gable"), False, ("english_village", "storybook")),
    "toll_hut": ((3.2, 4.0), (2.8, 3.6), (1, 1), ("pyramid", "hip", "gable"), False, ("market_town", "civic")),
}

_REGION_WALLS: dict[StyleRegion, tuple[str, ...]] = {
    "english_village": ("plaster", "limestone", "brick", "sandstone"),
    "market_town": ("brick", "plaster", "sandstone"),
    "georgian": ("brick", "limestone", "plaster"),
    "tudor": ("plaster", "brick"),
    "harbour": ("plaster", "cedar", "timber", "brick"),
    "alpine": ("timber", "cedar", "plaster"),
    "industrial": ("brick", "concrete"),
    "civic": ("limestone", "sandstone", "brick"),
    "storybook": ("plaster", "sandstone", "brick"),
}

_REGION_ROOFS: dict[StyleRegion, tuple[str, ...]] = {
    "english_village": ("thatch", "terracotta", "slate"),
    "market_town": ("slate", "terracotta"),
    "georgian": ("slate", "zinc"),
    "tudor": ("terracotta", "slate", "thatch"),
    "harbour": ("slate", "zinc", "cedar"),
    "alpine": ("cedar", "slate"),
    "industrial": ("zinc", "slate"),
    "civic": ("slate", "copper", "zinc"),
    "storybook": ("terracotta", "slate", "thatch"),
}


def _roof_style_for_pitch(style: RoofChoice) -> RoofStyle:
    if style in ("gable", "hip", "gambrel", "mansard", "shed", "pyramid"):
        return style
    raise ValueError(f"Unsupported pitched roof style: {style!r}.")


def _clamp_bays(width_m: float, win_w: float, desired: int, min_pier: float = 0.68) -> int:
    if desired <= 0:
        return 0
    max_fit = math.floor((width_m - min_pier) / (win_w + min_pier))
    return max(0, min(desired, max_fit))


def _sync_override_colours(
    merged: dict[str, Any],
    overrides: Mapping[str, Any],
    world: TaxonomyWorldSource,
) -> None:
    mat_ov = overrides.get("materials")
    mat_ov_map: Mapping[str, Any] = cast("Mapping[str, Any]", mat_ov) if isinstance(mat_ov, Mapping) else {}
    mats = cast("dict[str, Any]", merged["materials"])
    for slot in ("wall", "upper_wall", "roof", "foundation", "trim", "door", "frame", "shutter"):
        if slot in mat_ov_map and f"{slot}_colour" not in mat_ov_map:
            mats[f"{slot}_colour"] = world.material(str(mat_ov_map[slot])).colour
    det_ov = overrides.get("detail")
    if (
        isinstance(det_ov, Mapping)
        and cast("Mapping[str, Any]", det_ov).get("timber_frame") is False
        and "upper_wall" not in mat_ov_map
    ):
        mats["upper_wall"] = mats["wall"]
        if "upper_wall_colour" not in mat_ov_map:
            mats["upper_wall_colour"] = mats["wall_colour"]


def _merge_dict(base: dict[str, Any], patch: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, Mapping) and isinstance(out.get(k), Mapping):
            out[k] = _merge_dict(dict(out[k]), cast("Mapping[str, Any]", v))
        else:
            out[k] = v
    return out


def _apply_dependencies(
    params: BuildingParams,
    world: TaxonomyWorldSource,
) -> BuildingParams:
    """Enforce realistic geometric, material, and taxonomic invariants across all parameter groups."""
    btype = params.building_type
    m = params.massing.model_copy()
    r = params.roof.model_copy()
    f = params.facade.model_copy()
    e = params.entrance.model_copy()
    d = params.detail.model_copy()
    mat = params.materials.model_copy()

    # Taxonomy door clearance ensures standing animals always fit through entrances.
    min_door_h = max(2.0, world.part_size("door") - 0.1)
    e.height_m = max(e.height_m, min_door_h)
    if e.height_m > m.ground_floor_height_m - 0.35:
        m.ground_floor_height_m = round(e.height_m + 0.45, 2)

    # Thatch requires steep pitch so rain sheds realistically.
    if mat.roof == "thatch" and r.style not in ("flat", "conical", "dome"):
        r.pitch_deg = max(46.0, r.pitch_deg)
    if r.style == "flat":
        r.pitch_deg = 0.0
        r.overhang_m = min(r.overhang_m, 0.15)
        r.dormer_count = 0
        r.parapet = True
    elif r.style in ("shed", "conical", "dome"):
        r.dormer_count = 0

    # Dormers only fit on pitched roofs with sufficient span and steep enough pitch.
    if r.dormer_count > 0 and (
        m.width_m < 5.4
        or r.pitch_deg < 30.0
        or btype in ("clock_tower", "lighthouse", "windmill", "market_stall", "bandstand", "shed", "hut", "toll_hut")
    ):
        r.dormer_count = 0
    if r.dormer_count > 0:
        max_dormers = max(1, int(m.width_m / 2.9))
        r.dormer_count = min(r.dormer_count, max_dormers)

    # Concrete walls discourage half-timbering; plaster + timber encourages it.
    if mat.wall in ("concrete", "granite", "marble"):
        d.timber_frame = False
    if d.timber_frame and mat.upper_wall in ("brick", "concrete"):
        mat.upper_wall = "plaster"
        mat.upper_wall_colour = world.material("plaster").colour

    # Clamp window bays so openings never overlap or clip wall corners.
    f.front_bays = _clamp_bays(m.width_m, f.window_width_m, f.front_bays)
    f.side_bays = _clamp_bays(m.depth_m, f.window_width_m, f.side_bays)

    # Shopfronts need awning/fascia coherence and generous ground floor height.
    if f.shopfront:
        m.ground_floor_height_m = max(m.ground_floor_height_m, 3.35)
        f.shop_fascia = True
    else:
        f.awning = False
        f.shop_fascia = False

    if btype in ("barn", "boathouse"):
        e.width_m = max(e.width_m, min(3.0, m.width_m * 0.42))
        e.height_m = max(e.height_m, 2.7)
        if m.ground_floor_height_m < e.height_m + 0.5:
            m.ground_floor_height_m = round(e.height_m + 0.6, 2)

    # Round/octagonal towers keep clean cylindrical/octagonal footprints.
    if btype == "lighthouse":
        m.footprint = "cylinder"
        r.style = "dome"
        d.chimney_count = 0
    elif btype == "windmill":
        m.footprint = "octagon"
        r.style = "dome"
        d.chimney_count = 0
    elif btype == "bandstand":
        m.footprint = "octagon"
        r.style = "conical"
        d.chimney_count = 0
    elif btype == "market_stall":
        m.floors = 1
        d.chimney_count = 0
        e.porch = False
    elif btype == "clock_tower":
        m.floors = max(3, m.floors)
        d.chimney_count = 0
        d.balcony = False

    # Keep door comfortably inside front wall, accounting for its horizontal offset.
    edge_clearance = m.width_m * (0.5 - abs(e.offset_ratio))
    max_by_offset = 2.0 * (edge_clearance - 0.25)
    if max_by_offset < 0.85:
        raise ValueError(f"Door offset_ratio={e.offset_ratio} leaves insufficient clearance on width_m={m.width_m}.")
    max_door_w = min(max(0.85, m.width_m * 0.48), max_by_offset)
    e.width_m = round(min(e.width_m, max_door_w), 3)
    if e.arch_height_m >= e.height_m * 0.5:
        e.arch_height_m = round(e.height_m * 0.3, 2)

    if m.party_walls:
        # A rear wing, a cone and a dome all reach past the side walls, so none of them can stand in a row.
        if m.footprint != "rectangle" or r.style in ("conical", "dome"):
            raise ValueError(
                f"A building with party walls needs a rectangular footprint and no conical or dome roof, not "
                f"footprint={m.footprint!r} and roof={r.style!r}."
            )
        if e.porch and porch_width(e.width_m) > 2.0 * edge_clearance:
            e.porch = False

    # Complexity 1 stays visually clean while preserving massing and entrance footprint.
    if params.complexity == 1:
        r.dormer_count = 0
        d.chimney_pots = 0

    return params.model_copy(
        update={
            "massing": m,
            "roof": r,
            "facade": f,
            "entrance": e,
            "detail": d,
            "materials": mat,
        }
    )


def sample_building_params(
    building_type: BuildingType = "house",
    *,
    seed: int = 0,
    complexity: int | str = 3,
    style_region: StyleRegion | None = None,
    overrides: Mapping[str, Any] | None = None,
    world: TaxonomyWorldSource | None = None,
) -> BuildingParams:
    """Sample correlated, taxonomy-grounded parameters for a realistic procedural building."""
    tier: ComplexityTier = parse_complexity(complexity)
    src = world or TaxonomyWorldSource()
    profile = src.building_profile(building_type)
    rng = SeededRNG(seed)

    w_rng, d_rng = rng.fork("width"), rng.fork("depth")
    f_rng, r_rng = rng.fork("floors"), rng.fork("roof")
    m_rng, fac_rng = rng.fork("materials"), rng.fork("facade")
    ent_rng, det_rng = rng.fork("entrance"), rng.fork("detail")

    w_range, d_range, fl_range, roofs, is_shop, valid_regions = _ARCHETYPES[building_type]
    region: StyleRegion = style_region or rng.fork("region").choice(valid_regions)

    width_m = round(w_rng.uniform(*w_range), 2)
    depth_m = round(d_rng.uniform(*d_range), 2)
    floors = f_rng.randint(*fl_range)

    # Derive floor heights gently toward taxonomy target building height when applicable.
    target_h = profile.height_m
    foundation_h = (
        0.0 if building_type in ("market_stall", "shed", "hut", "boathouse") else round(w_rng.uniform(0.32, 0.62), 2)
    )
    if building_type in ("clock_tower", "lighthouse", "windmill"):
        gf_h = 3.2
        uf_h = 3.0
    elif building_type in ("church", "castle"):
        gf_h = 4.2
        uf_h = 3.4
    elif building_type == "market_stall":
        gf_h, uf_h = 2.65, 2.5
    elif building_type == "bandstand":
        gf_h, uf_h = 3.2, 2.5
    elif building_type in ("shed", "hut", "toll_hut"):
        gf_h, uf_h = round(min(2.75, max(2.35, target_h * 0.72)), 2), 2.4
    else:
        gf_h = round(f_rng.uniform(3.25 if is_shop else 2.85, 3.85 if is_shop else 3.35), 2)
        uf_h = round(f_rng.uniform(2.55, 2.95), 2)

    footprint: FootprintKind = "rectangle"
    if building_type == "lighthouse":
        footprint = "cylinder"
    elif building_type in ("windmill", "bandstand"):
        footprint = "octagon"
    elif building_type in ("house", "cottage", "inn", "school") and w_rng.chance(0.28):
        footprint = "l_shape"

    roof_style = r_rng.choice(roofs)
    roof_pitch = 0.0 if roof_style == "flat" else round(r_rng.uniform(30.0, 44.0), 1)
    if building_type in ("cottage", "potion_shop", "hut"):
        roof_pitch = round(r_rng.uniform(42.0, 52.0), 1)
    roof_axis: Literal["x", "z"] = "x" if width_m >= depth_m * 0.85 else "z"
    if building_type == "barn":
        roof_axis = "x"
    elif building_type in ("church", "boathouse"):
        roof_axis = "z"

    # Materials chosen from intersection of taxonomy typical materials & style region.
    region_walls = _REGION_WALLS[region]
    tax_walls = [m for m in profile.typical_materials if src.material(m).family not in ("fabric", "glass")]
    wall_pool = [m for m in tax_walls if m in region_walls] or list(region_walls)
    wall_mat = m_rng.choice(wall_pool)

    timber_frame = (
        region in ("tudor", "storybook", "english_village")
        and building_type in ("cottage", "inn", "bakery", "potion_shop", "cafe", "house", "shop")
        and m_rng.chance(0.65 if region in ("tudor", "storybook") else 0.35)
    )
    upper_wall_mat = "plaster" if timber_frame else wall_mat

    roof_pool = list(_REGION_ROOFS[region])
    if building_type == "lighthouse":
        roof_pool = ["copper", "zinc"]
    elif building_type == "barn":
        roof_pool = ["cedar", "terracotta", "slate"]
    roof_mat = m_rng.choice(roof_pool)

    foundation_mat = "granite" if m_rng.chance(0.55) else "cobblestone"
    trim_mat = "limestone" if wall_mat in ("brick", "sandstone", "timber", "cedar") else "sandstone"
    door_mat = "oak" if m_rng.chance(0.65) else "pine"
    shutter_mat = "pine"
    metal_mat = "brass" if building_type in ("clock_tower", "bank", "theatre", "potion_shop") else "iron"

    # Cohesive OKLCh-jittered colours grounded in taxonomy material colours & usual colours.
    wall_base = src.material(wall_mat).colour
    if building_type == "lighthouse":
        wall_colour = "#f2eee6"
    elif wall_mat == "plaster" and profile.usual_colours:
        warm_choice = m_rng.choice(
            [c for c in profile.usual_colours if c in ("white", "yellow", "orange", "pink", "purple", "blue", "green")]
            or ["white"]
        )
        wall_colour = shift_lightness(
            src.colour_hex(warm_choice, wall_base), 0.14 if warm_choice in ("blue", "green", "purple") else 0.08
        )
    else:
        wall_colour = jitter_hex(wall_base, m_rng, lightness=0.05, chroma=0.02, hue_deg=6.0)

    upper_wall_colour = jitter_hex("#eee6d6", m_rng, lightness=0.04) if timber_frame else wall_colour
    roof_colour = jitter_hex(src.material(roof_mat).colour, m_rng, lightness=0.04, chroma=0.015, hue_deg=5.0)
    if building_type == "church" and roof_mat == "copper":
        roof_colour = "#5e8f7e"
    elif building_type == "lighthouse":
        roof_colour = "#9c322b"
    foundation_colour = jitter_hex(src.material(foundation_mat).colour, m_rng, lightness=0.04)
    trim_colour = jitter_hex(src.material(trim_mat).colour, m_rng, lightness=0.03)
    door_palette = ("#5c3824", "#2f5d42", "#2b4668", "#7c2824", "#3d312c")
    door_colour = jitter_hex(m_rng.choice(door_palette), m_rng, lightness=0.03)
    shutter_colour = jitter_hex(m_rng.choice(("#2f5841", "#314b6e", "#6d3b2b", "#4c545e")), m_rng, lightness=0.03)
    awning_a = m_rng.choice(("#b43e34", "#2d6448", "#2d5278", "#9e5e26", "#6b385e"))
    if building_type == "bakery":
        awning_a = m_rng.choice(("#b84735", "#9c5928", "#b83f35"))
    elif building_type == "potion_shop":
        awning_a = "#5c336b"
    awning_b = "#f3ecdc"
    frame_colour = "#ebe6da" if not timber_frame else "#4c3220"

    # Windows and facade rhythm.
    win_style: WindowStyle = "sash"
    if building_type in ("church",):
        win_style = "lancet"
    elif building_type in ("library", "bank", "museum", "town_hall", "castle"):
        win_style = "arched"
    elif timber_frame or building_type in ("cottage", "cabin", "potion_shop"):
        win_style = "casement"

    win_w = round(fac_rng.uniform(0.95, 1.25), 2)
    win_h = round(fac_rng.uniform(1.22, 1.58), 2)
    if building_type in ("church", "library", "bank", "museum"):
        win_h = round(fac_rng.uniform(1.65, 2.15), 2)
    front_bays = max(2, round(width_m / (win_w + 1.1)))
    side_bays = max(1, round(depth_m / (win_w + 1.35)))
    if building_type in ("shed", "hut", "toll_hut"):
        front_bays, side_bays = 1, 1
        win_w, win_h = 0.78, 0.85
    elif building_type in ("market_stall", "bandstand"):
        front_bays, side_bays = 0, 0

    shutters = (
        building_type in ("house", "cottage", "bakery", "cafe", "inn", "townhouse", "cabin")
        and not is_shop
        and fac_rng.chance(0.55)
    ) or (building_type == "cottage")
    flower_boxes = building_type in ("cottage", "bakery", "cafe", "inn", "house", "potion_shop") and fac_rng.chance(0.6)
    awning = is_shop or building_type == "theatre"
    hanging_sign = building_type in ("bakery", "shop", "corner_shop", "cafe", "potion_shop", "inn", "post_office")
    lintel_style: Literal["flat", "keystone", "pediment"] = (
        "pediment"
        if building_type in ("library", "bank", "museum", "town_hall", "theatre")
        else ("keystone" if wall_mat == "brick" else "flat")
    )

    # Entrance.
    door_style: DoorStyle = "panel"
    if building_type in ("church", "castle"):
        door_style = "arched"
    elif building_type in ("theatre", "town_hall", "library", "museum", "bank", "school", "station", "hotel"):
        door_style = "double"
    elif building_type in ("bakery", "shop", "corner_shop", "cafe", "potion_shop", "post_office"):
        door_style = "glazed"
    elif building_type in ("barn", "boathouse", "warehouse", "shed"):
        door_style = "barn"

    door_w = 1.08
    if door_style == "double":
        door_w = 1.75
    elif door_style == "barn":
        door_w = 2.6 if building_type in ("barn", "boathouse", "warehouse") else 1.25
    door_h = max(2.15, src.part_size("door"))
    if building_type in ("church", "castle", "theatre"):
        door_h = 2.8
    elif building_type in ("barn", "boathouse", "warehouse"):
        door_h = 3.0
    door_arch = 0.42 if door_style == "arched" else 0.0
    steps = max(0, round(foundation_h / 0.18))
    porch = building_type in ("cottage", "cabin", "inn", "house") and ent_rng.chance(
        0.5 if building_type in ("cottage", "cabin") else 0.3
    )

    # Detail features.
    dormers = 0
    if roof_style in ("gable", "mansard", "gambrel") and floors <= 3 and width_m >= 5.6:
        if building_type in ("cottage", "inn", "townhouse", "hotel", "bakery", "potion_shop"):
            dormers = det_rng.randint(1, 2)
        elif building_type in ("house", "library", "school"):
            dormers = det_rng.randint(0, 2)

    chimney_count = (
        0
        if building_type
        in (
            "clock_tower",
            "lighthouse",
            "windmill",
            "market_stall",
            "bandstand",
            "church",
            "castle",
            "warehouse",
            "boathouse",
            "shed",
        )
        else (1 if width_m < 8.5 else det_rng.randint(1, 2))
    )
    if building_type == "cabin":
        chimney_count = 1
    balcony = building_type in ("townhouse", "hotel", "cafe", "theatre") and floors >= 2 and det_rng.chance(0.65)
    pilasters = building_type in ("bank", "museum", "library", "town_hall", "theatre", "school", "post_office")
    buttresses = building_type in ("church", "castle")
    wall_lanterns = building_type not in ("shed", "hut", "barn", "factory", "warehouse", "market_stall", "bandstand")

    params = BuildingParams(
        building_type=building_type,
        style_region=region,
        seed=seed,
        complexity=tier,
        massing=MassingParams(
            footprint=footprint,
            width_m=width_m,
            depth_m=depth_m,
            wing_ratio=round(w_rng.uniform(0.36, 0.54), 2),
            floors=floors,
            ground_floor_height_m=gf_h,
            upper_floor_height_m=uf_h,
            foundation_height_m=foundation_h,
        ),
        roof=RoofParams(
            style=roof_style,
            pitch_deg=roof_pitch,
            axis=roof_axis,
            overhang_m=round(r_rng.uniform(0.28, 0.44), 2) if roof_style != "flat" else 0.1,
            dormer_count=dormers,
            parapet=roof_style == "flat",
            ridge_cresting=building_type in ("town_hall", "school", "library", "inn"),
        ),
        facade=FacadeParams(
            front_bays=front_bays,
            side_bays=side_bays,
            window_width_m=win_w,
            window_height_m=win_h,
            window_style=win_style,
            mullions_x=1 if win_w < 1.3 else 2,
            mullions_y=1 if win_h < 1.65 else 2,
            lintel_style=lintel_style,
            shutters=shutters,
            flower_boxes=flower_boxes,
            lit_ratio=round(fac_rng.uniform(0.35, 0.72), 2),
            shopfront=is_shop,
            shop_fascia=is_shop,
            awning=awning,
            awning_stripes=fac_rng.choice((5, 7)),
            hanging_sign=hanging_sign,
        ),
        entrance=EntranceParams(
            style=door_style,
            offset_ratio=0.0
            if (not is_shop or building_type == "bakery")
            else round(ent_rng.choice((-0.24, 0.0, 0.24)), 2),
            width_m=door_w,
            height_m=door_h,
            arch_height_m=door_arch,
            fanlight=door_style in ("panel", "double", "glazed") and ent_rng.chance(0.55),
            steps=steps,
            porch=porch,
        ),
        detail=DetailParams(
            timber_frame=timber_frame,
            quoins=wall_mat == "brick" and building_type not in ("factory", "warehouse", "shed"),
            belt_courses=floors >= 2,
            cornice=building_type
            in ("town_hall", "bank", "museum", "library", "theatre", "hotel", "townhouse", "post_office", "school"),
            pilasters=pilasters,
            buttresses=buttresses,
            balcony=balcony,
            gutters=roof_style not in ("flat", "conical", "dome"),
            wall_lanterns=wall_lanterns,
            chimney_count=chimney_count,
            chimney_pots=det_rng.randint(1, 3) if chimney_count else 0,
            props=True,
            clock_hour=det_rng.randint(0, 11),
            clock_minute=det_rng.choice((0, 10, 15, 20, 30, 40, 45, 50)),
        ),
        materials=MaterialParams(
            wall=wall_mat,
            upper_wall=upper_wall_mat,
            roof=roof_mat,
            foundation=foundation_mat,
            trim=trim_mat,
            door=door_mat,
            frame="timber" if timber_frame else "pine",
            shutter=shutter_mat,
            awning="cotton",
            metal=metal_mat,
            wall_colour=wall_colour,
            upper_wall_colour=upper_wall_colour,
            roof_colour=roof_colour,
            foundation_colour=foundation_colour,
            trim_colour=trim_colour,
            door_colour=door_colour,
            frame_colour=frame_colour,
            shutter_colour=shutter_colour,
            awning_a_colour=awning_a,
            awning_b_colour=awning_b,
            accent_colour=src.material(metal_mat).colour,
        ),
    )

    if overrides:
        merged = _merge_dict(params.model_dump(mode="python"), overrides)
        _sync_override_colours(merged, overrides, src)
        params = BuildingParams.model_validate(merged)
    return _apply_dependencies(params, src)


def modify_building_params(
    params: BuildingParams,
    overrides: Mapping[str, Any],
    *,
    world: TaxonomyWorldSource | None = None,
) -> BuildingParams:
    """Return a modified copy of `params` with dependent invariants cleanly re-applied."""
    src = world or TaxonomyWorldSource()
    merged = _merge_dict(params.model_dump(mode="python"), overrides)
    _sync_override_colours(merged, overrides, src)
    updated = BuildingParams.model_validate(merged)
    return _apply_dependencies(updated, src)


def roof_style_for(choice: RoofChoice) -> RoofStyle:
    return _roof_style_for_pitch(choice)
