"""The town's buildings made to a measured size: the approved building's own looks, with its walls as wide, deep and high
as asked (`GET /api/v1/buildings/{name}/model.glb`).

A world says how big each of its buildings is, and has rooms inside it. Scaling a finished model to fit would shrink its
doors and windows with it and match one side at most, so the building is generated again from its preset instead. Only a
preset whose own model a person has approved is made, as that is the look they agreed to."""

from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.names import clean_name

from etch.generators.building import generate_building
from etch.generators.building_params import BuildingParams, sample_building_params
from etch.generators.curated import CURATED_BUILDINGS, CuratedPreset
from etch.models import Model, Pack

PACK = "buildings"
# Their shapes are fixed, or round, so a width, a depth and a height of walls mean nothing certain.
FIXED = ("clock_tower", "windmill", "lighthouse", "castle", "bandstand", "market_stall", "church")
STOREY_M = 2.9  # the height of floor aimed for when there is a choice of how many
FOUNDATIONS_M = (0.45, 0.3, 0.2, 0.0)  # the first that lets the walls come out right
CLOSE_M = 0.011  # sizes are kept to the centimetre


def _preset(name: str, variant: str) -> CuratedPreset:
    asked = clean_name(name), clean_name(variant) if variant else ""
    found = next((p for p in CURATED_BUILDINGS if (p.name, p.variant) == asked), None)
    if found is None:
        raise KeyError(f"There is no building {' '.join(filter(None, asked))!r} made to measure.")
    if found.building_type in FIXED:
        raise ValueError(f"A {found.name} has one shape and is not made to measure; ask for its model.")
    return found


def _params(preset: CuratedPreset, width: float, depth: float, height: float) -> BuildingParams:
    """The preset with walls of that size, in as many floors as come nearest to an ordinary height. The generator raises a
    floor that its door or shop window needs higher, so what it settled on is read back and the rest shared out again."""

    def sampled(**massing: float | str) -> BuildingParams:
        # One rectangle: a wing would stand outside the size asked.
        sizes = {"width_m": width, "depth_m": depth, "footprint": "rectangle", **massing}
        return sample_building_params(
            preset.building_type,
            seed=preset.seed,
            complexity=preset.complexity,
            style_region=preset.style_region,
            overrides={**(preset.overrides or {}), "massing": sizes},
        )

    for foundation in FOUNDATIONS_M:
        for floors in sorted(range(1, 6), key=lambda n: abs((height - foundation) / n - STOREY_M)):
            each = round((height - foundation) / floors, 3)
            if not 2.3 <= each <= (5.5 if floors == 1 else 4.2):
                continue
            made = sampled(foundation_height_m=foundation, floors=floors, ground_floor_height_m=each)
            ground = made.massing.ground_floor_height_m
            above = round((height - foundation - ground) / (floors - 1), 3) if floors > 1 else 2.7
            if not 2.2 <= above <= 4.2:
                continue
            made = sampled(
                foundation_height_m=foundation,
                floors=floors,
                ground_floor_height_m=ground,
                upper_floor_height_m=above,
            )
            m = made.massing
            top = m.foundation_height_m + m.ground_floor_height_m + (m.floors - 1) * m.upper_floor_height_m
            if m.floors == floors and abs(top - height) <= CLOSE_M:
                return made
    raise ValueError(f"A {preset.name} cannot have walls {height:g} m high.")


@lru_cache(maxsize=32)
def _made(preset_file: str, width: float, depth: float, height: float) -> bytes:
    preset = next(p for p in CURATED_BUILDINGS if p.file == preset_file)
    params = _params(preset, width, depth, height)
    return generate_building(params, include_move_clip=True, centre_on_walls=True).glb


def building(db: Session, name: str, variant: str, width: float, depth: float, height: float) -> tuple[Model, bytes]:
    """The approved model whose looks these are, and its building at that size, standing at 0 in the middle of its walls."""
    preset = _preset(name, variant)
    model = db.scalar(
        select(Model)
        .join(Pack, Pack.id == Model.pack_id)
        .where(Pack.slug == PACK, Model.source_ref == preset.file, Model.status == "approved")
    )
    if model is None:
        raise KeyError(f"The {preset.name} is not approved yet, or the pack {PACK!r} is not imported.")
    return model, _made(preset.file, round(width, 2), round(depth, 2), round(height, 2))
