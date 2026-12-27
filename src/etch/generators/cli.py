"""`etch generate ...`: procedural 3D building, townscape and curated pack generation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from etch.generators.building import generate_building
from etch.generators.building_params import BUILDING_TYPES, STYLE_REGIONS, sample_building_params
from etch.generators.curated import build_curated_pack
from etch.generators.taxonomy import TaxonomyWorldSource
from etch.generators.town import generate_town
from etch.generators.town_params import sample_town_params


def _cmd_building(args: argparse.Namespace) -> int:
    overrides = json.loads(args.overrides) if args.overrides else None
    world = TaxonomyWorldSource(use_live=args.live_taxonomy)
    params = sample_building_params(
        args.type,
        seed=args.seed,
        complexity=args.complexity,
        style_region=args.region,
        overrides=overrides,
        world=world,
    )
    built = generate_building(params, world=world, include_move_clip=args.animate)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(built.glb)
    summary = {
        "file": str(out),
        "building_type": params.building_type,
        "style_region": params.style_region,
        "complexity": params.complexity,
        "size_m": [built.width_m, built.height_m, built.depth_m],
        "triangles": built.triangles,
        "physics_parts": len(built.physics_parts),
        "joints": built.joint_count,
        "bytes": len(built.glb),
    }
    if args.meta:
        Path(args.meta).write_text(
            json.dumps(summary | {"params": params.model_dump(mode="json")}, indent=1), encoding="utf-8"
        )
    print(
        json.dumps(summary, indent=1)
        if args.json
        else f"made {out} ({built.triangles} tris, {len(built.physics_parts)} parts, {built.joint_count} joints)"
    )
    return 0


def _cmd_town(args: argparse.Namespace) -> int:
    world = TaxonomyWorldSource(use_live=args.live_taxonomy)
    params = sample_town_params(
        seed=args.seed,
        preset=args.preset,
        layout=args.layout,
        style_region=args.region,
        building_count=args.count,
        complexity=args.complexity,
    )
    town = generate_town(params, world=world)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(town.glb)
    if args.layout_out:
        Path(args.layout_out).write_text(town.layout.model_dump_json(indent=1), encoding="utf-8")
    print(f"made town ({town.layout.layout}, {len(town.layout.placements)} buildings, {town.triangles} tris)")
    return 0


def _cmd_pack(args: argparse.Namespace) -> int:
    world = TaxonomyWorldSource(use_live=args.live_taxonomy)
    built = build_curated_pack(
        Path(args.out) if args.out else None,
        write_pack=args.write_pack,
        only=args.only,
        world=world,
    )
    for preset, g in built:
        print(
            f"  {preset.file:20} {g.triangles:6} tris  {len(g.physics_parts):3} parts  {g.joint_count:3} joints  {len(g.glb) // 1024:4} KB"
        )
    print(f"{len(built)} curated building(s) generated")
    return 0


def add_commands(commands: Any) -> None:
    gen = commands.add_parser("generate", help="procedural 3D buildings, townscapes and curated packs")
    sub = gen.add_subparsers(dest="gen_cmd", required=True)

    b = sub.add_parser("building", help="generate one multi-part physics-enabled building GLB")
    b.add_argument("type", choices=BUILDING_TYPES)
    b.add_argument("--seed", type=int, default=0)
    b.add_argument("--complexity", default="3", help="1..5 or simple..showcase")
    b.add_argument("--region", choices=STYLE_REGIONS, default=None)
    b.add_argument("--overrides", default="", help="JSON object of parameter overrides")
    b.add_argument("--animate", action="store_true", help="include move clip exercising hinged/spinning joints")
    b.add_argument("--live-taxonomy", action="store_true", help="overlay live strata-taxonomy world facts")
    b.add_argument("--meta", default="", help="optional JSON output path for summary + resolved params")
    b.add_argument("--json", action="store_true")
    b.add_argument("-o", "--out", required=True)
    b.set_defaults(fn=_cmd_building)

    t = sub.add_parser("town", help="generate a procedural townscape layout and preview GLB")
    t.add_argument(
        "--preset", choices=("turn_the_day", "village_green", "harbour_row", "market_cross"), default="turn_the_day"
    )
    t.add_argument("--layout", choices=("square", "high_street", "crossroads", "riverside"), default=None)
    t.add_argument("--region", choices=STYLE_REGIONS, default=None)
    t.add_argument("--seed", type=int, default=0)
    t.add_argument("--count", type=int, default=None)
    t.add_argument("--complexity", default="3")
    t.add_argument("--live-taxonomy", action="store_true")
    t.add_argument("--layout-out", default="", help="optional JSON path for TownLayout")
    t.add_argument("-o", "--out", default="", help="optional GLB output path")
    t.set_defaults(fn=_cmd_town)

    pk = sub.add_parser("pack", help="build the curated buildings showcase pack (and optionally buildings.toml)")
    pk.add_argument("--out", default="", help="output folder for generated GLBs")
    pk.add_argument("--write-pack", action="store_true", help="write src/etch/solid/packs/buildings.toml")
    pk.add_argument("--only", nargs="*", default=[])
    pk.add_argument("--live-taxonomy", action="store_true")
    pk.set_defaults(fn=_cmd_pack)
