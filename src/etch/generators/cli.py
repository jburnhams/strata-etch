"""`etch generate ...`: procedural 3D buildings, street furniture, materials, townscapes and curated packs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from strata_python.model3d.textures import generate_pbr, list_procedural_materials, render_material_swatch_glb
from strata_python.model3d.town import TownDocument

from etch.generators import canopy
from etch.generators.building import generate_building
from etch.generators.building_params import BUILDING_TYPES, STYLE_REGIONS, sample_building_params
from etch.generators.curated import build_curated_pack
from etch.generators.curated_street import build_curated_street_pack
from etch.generators.foliage import build_hedge_pack
from etch.generators.street import generate_street_prop
from etch.generators.street_params import STREET_PROP_TYPES, sample_street_prop_params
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
    built = generate_building(params, world=world, include_move_clip=args.animate, texture_size=args.texture_size)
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


def _cmd_prop(args: argparse.Namespace) -> int:
    overrides = json.loads(args.overrides) if args.overrides else None
    world = TaxonomyWorldSource(use_live=args.live_taxonomy)
    params = sample_street_prop_params(
        args.type,
        seed=args.seed,
        complexity=args.complexity,
        style_region=args.region or "market_town",
        overrides=overrides,
    )
    built = generate_street_prop(params, world=world, include_move_clip=args.animate, texture_size=args.texture_size)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(built.glb)
    summary = {
        "file": str(out),
        "prop_type": params.prop_type,
        "style_region": params.style_region,
        "complexity": params.complexity,
        "size_m": [built.width_m, built.height_m, built.depth_m],
        "triangles": built.triangles,
        "physics_parts": len(built.physics_parts),
        "joints": built.joint_count,
        "bytes": len(built.glb),
    }
    print(
        json.dumps(summary, indent=1)
        if args.json
        else f"made {out} ({built.triangles} tris, {len(built.physics_parts)} parts, {built.joint_count} joints)"
    )
    return 0


def _cmd_material(args: argparse.Namespace) -> int:
    if args.list:
        for name in list_procedural_materials():
            print(name)
        return 0
    if not args.name:
        raise ValueError("Specify a procedural material name or pass --list.")
    maps = generate_pbr(
        args.name,
        args.size,
        colour=args.colour or None,
        scale=args.scale,
        wear=args.wear,
        seed=args.seed,
    )
    if args.maps_dir:
        folder = Path(args.maps_dir)
        folder.mkdir(parents=True, exist_ok=True)
        maps.albedo_image().save(folder / f"{args.name}_albedo.png")
        maps.normal_image().save(folder / f"{args.name}_normal.png")
        maps.roughness_image().save(folder / f"{args.name}_roughness.png")
        maps.metallic_image().save(folder / f"{args.name}_metallic.png")
        maps.ao_image().save(folder / f"{args.name}_ao.png")
        maps.metallic_roughness_image().save(folder / f"{args.name}_orm.png")
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(render_material_swatch_glb(maps, shape=args.shape))
    print(f"made material {args.name} ({args.size}x{args.size})")
    return 0


def _cmd_town(args: argparse.Namespace) -> int:
    world = TaxonomyWorldSource(use_live=args.live_taxonomy)
    if args.from_doc:
        doc = TownDocument.from_json(Path(args.from_doc).read_text(encoding="utf-8"))
        town = generate_town(world=world, document=doc)
    else:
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
    if args.doc_out:
        Path(args.doc_out).write_text(town.document.to_json(indent=1), encoding="utf-8")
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


def _cmd_street_pack(args: argparse.Namespace) -> int:
    world = TaxonomyWorldSource(use_live=args.live_taxonomy)
    built = build_curated_street_pack(
        Path(args.out) if args.out else None,
        write_pack=args.write_pack,
        only=args.only,
        world=world,
        texture_size=args.texture_size,
    )
    for preset, g in built:
        print(
            f"  {preset.file:20} {g.triangles:6} tris  {len(g.physics_parts):3} parts  {g.joint_count:3} joints  {len(g.glb) // 1024:4} KB"
        )
    print(f"{len(built)} curated streetscape prop(s) generated")
    return 0


def _cmd_hedge_pack(args: argparse.Namespace) -> int:
    built = build_hedge_pack(Path(args.out) if args.out else None, write_pack=args.write_pack)
    for part, glb in built:
        print(f"{part.file}: {len(glb)} bytes")
    print(f"{len(built)} hedge part(s) generated")
    return 0


def _cmd_canopy(args: argparse.Namespace) -> int:
    cfg = canopy.Settings(size=args.size, across=args.across, layers=args.layers, light=args.light, seed=args.seed)
    colour, relief = canopy.render([Path(f).read_bytes() for f in args.glb], cfg)
    Path(args.out).write_bytes(colour)
    if args.normals:
        Path(args.normals).write_bytes(relief)
    print(f"made {args.size} px of foliage from {len(args.glb)} model(s)")
    return 0


def add_commands(commands: Any) -> None:
    gen = commands.add_parser("generate", help="procedural 3D buildings, streetscape props, materials and townscapes")
    sub = gen.add_subparsers(dest="gen_cmd", required=True)

    b = sub.add_parser("building", help="generate one multi-part physics-enabled building GLB")
    b.add_argument("type", choices=BUILDING_TYPES)
    b.add_argument("--seed", type=int, default=0)
    b.add_argument("--complexity", default="3", help="1..5 or simple..showcase")
    b.add_argument("--region", choices=STYLE_REGIONS, default=None)
    b.add_argument("--overrides", default="", help="JSON object of parameter overrides")
    b.add_argument("--animate", action="store_true", help="include move clip exercising hinged/spinning joints")
    b.add_argument("--texture-size", type=int, choices=(128, 256, 512, 1024), default=None)
    b.add_argument("--live-taxonomy", action="store_true", help="overlay live strata-taxonomy world facts")
    b.add_argument("--meta", default="", help="optional JSON output path for summary + resolved params")
    b.add_argument("--json", action="store_true")
    b.add_argument("-o", "--out", required=True)
    b.set_defaults(fn=_cmd_building)

    pr = sub.add_parser("prop", help="generate one street furniture, sign, kerbstone, park, rail, or river prop GLB")
    pr.add_argument("type", choices=STREET_PROP_TYPES)
    pr.add_argument("--seed", type=int, default=0)
    pr.add_argument("--complexity", default="3", help="1..5 or simple..showcase")
    pr.add_argument("--region", choices=STYLE_REGIONS, default=None)
    pr.add_argument("--overrides", default="", help="JSON object of parameter overrides")
    pr.add_argument("--animate", action="store_true")
    pr.add_argument("--texture-size", type=int, choices=(128, 256, 512, 1024), default=None)
    pr.add_argument("--live-taxonomy", action="store_true")
    pr.add_argument("--json", action="store_true")
    pr.add_argument("-o", "--out", required=True)
    pr.set_defaults(fn=_cmd_prop)

    hp = sub.add_parser("hedge-pack", help="generate the animated parts of a living hedge")
    hp.add_argument("-o", "--out", default="", help="folder to write the GLBs to")
    hp.add_argument("--write-pack", action="store_true", help="rewrite packs/hedge.toml")
    hp.set_defaults(fn=_cmd_hedge_pack)

    c = sub.add_parser("canopy", help="heap leaf models into a tileable foliage texture")
    c.add_argument("glb", nargs="+", help="leaf model GLB files")
    c.add_argument("--size", type=int, default=512)
    c.add_argument("--across", type=float, default=3.0, help="how many models wide the tile is")
    c.add_argument("--layers", type=int, default=7)
    c.add_argument("--light", type=float, default=1.0)
    c.add_argument("--seed", type=int, default=1)
    c.add_argument("--normals", default="", help="optional PNG path for the normal map")
    c.add_argument("-o", "--out", required=True)
    c.set_defaults(fn=_cmd_canopy)

    m = sub.add_parser("material", help="generate a seamless pure-Python procedural PBR material swatch or maps")
    m.add_argument("name", nargs="?", default="")
    m.add_argument("--list", action="store_true", help="list built-in procedural material generator names")
    m.add_argument("--size", type=int, default=256)
    m.add_argument("--seed", type=int, default=0)
    m.add_argument("--colour", default="")
    m.add_argument("--scale", type=float, default=1.0)
    m.add_argument("--wear", type=float, default=0.2)
    m.add_argument("--shape", choices=("sphere", "cube"), default="sphere")
    m.add_argument(
        "--maps-dir", default="", help="optional folder to write albedo/normal/roughness/metallic/ao/orm PNGs"
    )
    m.add_argument("-o", "--out", default="", help="optional GLB swatch output path")
    m.set_defaults(fn=_cmd_material)

    t = sub.add_parser("town", help="generate a procedural townscape layout, TownDocument, and preview GLB")
    t.add_argument(
        "--preset", choices=("turn_the_day", "village_green", "harbour_row", "market_cross"), default="turn_the_day"
    )
    t.add_argument("--layout", choices=("square", "high_street", "crossroads", "riverside"), default=None)
    t.add_argument("--region", choices=STYLE_REGIONS, default=None)
    t.add_argument("--seed", type=int, default=0)
    t.add_argument("--count", type=int, default=None)
    t.add_argument("--complexity", default="3")
    t.add_argument("--live-taxonomy", action="store_true")
    t.add_argument("--from", dest="from_doc", default="", help="optional path to a TownDocument JSON to preview as GLB")
    t.add_argument("--layout-out", default="", help="optional JSON path for TownLayout")
    t.add_argument("--doc-out", default="", help="optional JSON path for 6-layer TownDocument")
    t.add_argument("-o", "--out", default="", help="optional GLB output path")
    t.set_defaults(fn=_cmd_town)

    pk = sub.add_parser("pack", help="build the curated buildings showcase pack (and optionally buildings.toml)")
    pk.add_argument("--out", default="", help="output folder for generated GLBs")
    pk.add_argument("--write-pack", action="store_true", help="write src/etch/solid/packs/buildings.toml")
    pk.add_argument("--only", nargs="*", default=[])
    pk.add_argument("--live-taxonomy", action="store_true")
    pk.set_defaults(fn=_cmd_pack)

    sp = sub.add_parser("street-pack", help="build the curated streetscape pack (and optionally streetscape.toml)")
    sp.add_argument("--out", default="", help="output folder for generated GLBs")
    sp.add_argument("--write-pack", action="store_true", help="write src/etch/solid/packs/streetscape.toml")
    sp.add_argument("--only", nargs="*", default=[])
    sp.add_argument("--texture-size", type=int, choices=(128, 256, 512, 1024), default=None)
    sp.add_argument("--live-taxonomy", action="store_true")
    sp.set_defaults(fn=_cmd_street_pack)
