"""Curated showcase streetscape props forming the `streetscape` pack manifest in Etch (`review = true`)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from strata_python.files import write_text_atomic

from etch.generators.building_params import StyleRegion
from etch.generators.street import GeneratedStreetProp, generate_street_prop
from etch.generators.street_params import StreetPropType, sample_street_prop_params
from etch.generators.taxonomy import TaxonomyWorldSource

STREET_PACK_MANIFEST = Path(__file__).resolve().parent.parent / "solid" / "packs" / "streetscape.toml"


@dataclass(frozen=True)
class CuratedStreetPreset:
    name: str
    file: str
    prop_type: StreetPropType
    style_region: StyleRegion = "market_town"
    seed: int = 1
    variant: str = ""
    complexity: int = 4
    category: str = "streetscape"
    overrides: dict[str, Any] | None = None


# Colliding names across existing packs (`pavement`, `postbox`, `bench`, `fountain`) use `variant="town"`.
# Note: `"park bench"` is an alias of `kaykit-city.toml`'s `bench`, so we use `name="bench", variant="town"`.
CURATED_STREET_PROPS: tuple[CuratedStreetPreset, ...] = (
    CuratedStreetPreset("kerb stone", "kerb-straight", "kerb_straight", seed=101),
    CuratedStreetPreset("kerb stone", "kerb-corner", "kerb_corner", seed=102, variant="corner"),
    CuratedStreetPreset("kerb stone", "kerb-dropped", "kerb_dropped", seed=103, variant="dropped"),
    CuratedStreetPreset("pavement", "pavement-town", "pavement_section", seed=104, variant="town"),
    CuratedStreetPreset("zebra crossing", "zebra-crossing", "zebra_crossing", seed=105),
    CuratedStreetPreset("road drain", "road-drain", "road_drain", seed=106),
    CuratedStreetPreset("manhole cover", "manhole-cover", "manhole_cover", seed=107),
    CuratedStreetPreset("stone bridge", "stone-bridge", "stone_bridge", seed=108, category="infrastructure"),
    CuratedStreetPreset("river jetty", "river-jetty", "river_jetty", seed=109, category="infrastructure"),
    CuratedStreetPreset("fingerpost", "fingerpost", "fingerpost", seed=110),
    CuratedStreetPreset("street sign", "street-sign", "street_sign", seed=111),
    CuratedStreetPreset("road sign", "road-sign", "road_sign", seed=112, overrides={"style_variant": "circle"}),
    CuratedStreetPreset("village sign", "village-sign", "village_sign", seed=113, style_region="english_village"),
    CuratedStreetPreset("noticeboard", "noticeboard", "noticeboard", seed=114),
    CuratedStreetPreset("a frame sign", "a-frame-sign", "a_frame_sign", seed=115),
    CuratedStreetPreset("bus shelter", "bus-shelter", "bus_shelter", seed=116),
    CuratedStreetPreset("postbox", "postbox-town", "postbox", seed=117, variant="town"),
    CuratedStreetPreset("phone box", "phone-box", "phone_box", seed=118),
    CuratedStreetPreset("street lamp", "street-lamp", "street_lamp", seed=119),
    CuratedStreetPreset("bollard", "bollard", "bollard", seed=120),
    CuratedStreetPreset("bollard", "bollard-row", "bollard_row", seed=121, variant="row"),
    CuratedStreetPreset("litter bin", "litter-bin", "litter_bin", seed=122),
    CuratedStreetPreset("bench", "bench-town", "park_bench", seed=123, variant="town"),
    CuratedStreetPreset("picnic table", "picnic-table", "picnic_table", seed=124),
    CuratedStreetPreset("planter box", "planter-box", "planter_box", seed=125),
    CuratedStreetPreset("fountain", "fountain-town", "fountain", seed=126, variant="town"),
    CuratedStreetPreset("bike rack", "bike-rack", "bike_rack", seed=127),
    CuratedStreetPreset("picket fence", "picket-fence", "picket_fence", seed=128),
    CuratedStreetPreset("iron railing", "iron-railing", "iron_railing", seed=129),
    CuratedStreetPreset("stone wall", "stone-wall", "stone_wall", seed=130),
    CuratedStreetPreset("garden gate", "garden-gate", "garden_gate", seed=131),
    CuratedStreetPreset("hedgerow", "hedgerow", "hedgerow", seed=132),
    CuratedStreetPreset("village pump", "village-pump", "village_pump", seed=133, style_region="english_village"),
    CuratedStreetPreset("handcart", "handcart", "handcart", seed=134),
    CuratedStreetPreset("football goal", "football-goal", "football_goal", seed=135, category="park"),
    CuratedStreetPreset(
        "railway track", "railway-track", "railway_track", seed=136, variant="town", category="infrastructure"
    ),
    CuratedStreetPreset("duck pond", "duck-pond", "duck_pond", seed=137, category="park"),
)


def _fmt_toml(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(_fmt_toml(v) for v in cast("list[Any]", value)) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{k} = {_fmt_toml(v)}" for k, v in cast("dict[str, Any]", value).items()) + " }"
    return str(value)


def render_street_manifest_toml(entries: Sequence[dict[str, Any]]) -> str:
    lines = [
        "# Generated by `etch generate street-pack --write-pack` — build GLBs to a folder and import with",
        "# `etch models import streetscape --folder <dir>`. Review candidates before preferring them.",
        'title = "Procedural town streetscape"',
        'author = "strata-etch generators"',
        'licence = "CC0-1.0"',
        'home = "https://github.com/jburnhams/strata-etch/tree/main/src/etch/generators"',
        'ext = ".glb"',
        "real_size = true",
        "own_physics = true",
        "review = true",
        "",
        "models = [",
    ]
    for entry in entries:
        lines.append("    { " + ", ".join(f"{k} = {_fmt_toml(v)}" for k, v in entry.items()) + " },")
    lines.append("]")
    lines.append("")
    return "\n".join(lines)


def build_curated_street_pack(
    out_dir: Path | None = None,
    *,
    write_pack: bool = False,
    only: Sequence[str] = (),
    world: TaxonomyWorldSource | None = None,
    manifest_path: Path = STREET_PACK_MANIFEST,
    texture_size: int | None = None,
) -> list[tuple[CuratedStreetPreset, GeneratedStreetProp]]:
    """Generate the curated streetscape pack, optionally writing GLBs and updating `streetscape.toml`."""
    from etch.solid.importer import validate_glb_parts

    src = world or TaxonomyWorldSource()
    wanted = set(only)
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
    built_all: list[tuple[CuratedStreetPreset, GeneratedStreetProp]] = []
    manifest_entries: list[dict[str, Any]] = []

    for preset in CURATED_STREET_PROPS:
        is_selected = not wanted or preset.file in wanted or preset.name in wanted
        if not write_pack and not is_selected:
            continue
        params = sample_street_prop_params(
            preset.prop_type,
            seed=preset.seed,
            complexity=preset.complexity,
            style_region=preset.style_region,
            overrides=preset.overrides,
        )
        generated = generate_street_prop(params, world=src, include_move_clip=True, texture_size=texture_size)
        part_dicts = validate_glb_parts(
            generated.glb, [p.model_dump(mode="json", exclude_defaults=True) for p in generated.parts]
        )
        entry: dict[str, Any] = {
            "name": preset.name,
            "file": preset.file,
            "category": preset.category,
            "tags": f"procedural town streetscape {preset.style_region.replace('_', '-')} physics",
            "parts": part_dicts,
        }
        if preset.variant:
            entry["variant"] = preset.variant
        manifest_entries.append(entry)
        if not is_selected:
            continue
        if out_dir is not None:
            (out_dir / f"{preset.file}.glb").write_bytes(generated.glb)
        built_all.append((preset, generated))

    if write_pack:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(manifest_path, render_street_manifest_toml(manifest_entries))
    return built_all
