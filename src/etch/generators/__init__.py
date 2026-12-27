"""Procedural 3D building and townscape generators driven by strata-taxonomy world facts and strata-python model3d."""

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
from etch.generators.taxonomy import BuildingWorldProfile, MaterialVisual, TaxonomyWorldSource
from etch.generators.town import GeneratedTown, generate_town
from etch.generators.town_params import BuildingPlacement, TownLayout, TownParams, sample_town_params

__all__ = [
    "BUILDING_TYPES",
    "CURATED_BUILDINGS",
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
    "GeneratedTown",
    "MassingParams",
    "MaterialParams",
    "MaterialVisual",
    "RoofParams",
    "StyleRegion",
    "TaxonomyWorldSource",
    "TownLayout",
    "TownParams",
    "build_curated_pack",
    "generate_building",
    "generate_town",
    "modify_building_params",
    "sample_building_params",
    "sample_town_params",
]
