"""Procedural 3D building, streetscape, material, and townscape generators built on `strata_python.model3d`."""

from strata_python.model3d.town import TownDocument

from etch.generators.building import BuildingAnchors, GeneratedBuilding, generate_building
from etch.generators.building_params import (
    BUILDING_TYPES,
    STYLE_REGIONS,
    BuildingParams,
    BuildingType,
    DamageParams,
    DetailParams,
    EntranceParams,
    FacadeParams,
    MassingParams,
    MaterialParams,
    RoofParams,
    StyleRegion,
    modify_building_params,
    sample_building_params,
)
from etch.generators.curated import CURATED_BUILDINGS, build_curated_pack
from etch.generators.curated_street import CURATED_STREET_PROPS, build_curated_street_pack
from etch.generators.street import GeneratedStreetProp, bake_scene_procedural_textures, generate_street_prop
from etch.generators.street_params import (
    STREET_PROP_TYPES,
    StreetPropParams,
    StreetPropType,
    modify_street_prop_params,
    sample_street_prop_params,
)
from etch.generators.taxonomy import (
    BuildingWorldProfile,
    MaterialVisual,
    StreetPropWorldProfile,
    TaxonomyWorldSource,
    procedural_generator_for,
)
from etch.generators.town import GeneratedTown, generate_town
from etch.generators.town_params import BuildingPlacement, PropPlacement, TownLayout, TownParams, sample_town_params

__all__ = [
    "BUILDING_TYPES",
    "CURATED_BUILDINGS",
    "CURATED_STREET_PROPS",
    "STREET_PROP_TYPES",
    "STYLE_REGIONS",
    "BuildingAnchors",
    "BuildingParams",
    "BuildingPlacement",
    "BuildingType",
    "BuildingWorldProfile",
    "DamageParams",
    "DetailParams",
    "EntranceParams",
    "FacadeParams",
    "GeneratedBuilding",
    "GeneratedStreetProp",
    "GeneratedTown",
    "MassingParams",
    "MaterialParams",
    "MaterialVisual",
    "PropPlacement",
    "RoofParams",
    "StreetPropParams",
    "StreetPropType",
    "StreetPropWorldProfile",
    "StyleRegion",
    "TaxonomyWorldSource",
    "TownDocument",
    "TownLayout",
    "TownParams",
    "bake_scene_procedural_textures",
    "build_curated_pack",
    "build_curated_street_pack",
    "generate_building",
    "generate_street_prop",
    "generate_town",
    "modify_building_params",
    "modify_street_prop_params",
    "procedural_generator_for",
    "sample_building_params",
    "sample_street_prop_params",
    "sample_town_params",
]
