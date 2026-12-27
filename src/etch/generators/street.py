"""Multi-part, physics-enabled procedural street furniture, signs, kerbstones, park, rail & river prop generator."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from strata_python.colours import Part
from strata_python.model3d import kit
from strata_python.model3d.builder import MaterialSpec, PartMeta, SceneBuilder
from strata_python.model3d.textures import PBRMaps, apply_pbr_textures, generate_pbr

from etch.generators.street_params import StreetPropParams
from etch.generators.taxonomy import TaxonomyWorldSource, procedural_generator_for


@dataclass(frozen=True)
class GeneratedStreetProp:
    glb: bytes
    params: StreetPropParams
    parts: list[Part]
    physics_parts: list[PartMeta]
    width_m: float
    height_m: float
    depth_m: float
    triangles: int
    joint_count: int
    nodes: list[str]
    materials: list[str]


def bake_scene_procedural_textures(
    glb: bytes,
    mat_specs: Mapping[str, tuple[str, str, float | None, float | None, int]],
    size: int,
    *,
    uv_scale: float = 0.75,
) -> bytes:
    """Bake pure-Python procedural PBR textures directly onto opaque named materials in `glb`.

    `mat_specs` maps GLB material name -> `(taxonomy_material_name, hex_colour, roughness, metallic, seed)`."""
    if size < 16 or size > 2048:
        raise ValueError(f"Texture size must be 16..2048 pixels, not {size}.")
    maps: dict[str, PBRMaps] = {}
    for mat_name, (tax_name, colour, rough, metal, seed) in mat_specs.items():
        gen_name = procedural_generator_for(tax_name)
        if gen_name is None:
            continue
        maps[mat_name] = generate_pbr(
            gen_name,
            size,
            colour=colour,
            roughness=rough,
            metallic=metal,
            seed=seed,
        )
    if not maps:
        return glb
    return apply_pbr_textures(glb, maps, uv_scale=uv_scale)


def _spec(
    scene: SceneBuilder,
    slot: str,
    world: TaxonomyWorldSource,
    mat_name: str,
    colour: str,
    *,
    roughness: float | None = None,
    metallic: float | None = None,
    alpha: float = 1.0,
    emissive: str | None = None,
    emissive_strength: float = 1.0,
    bake_map: dict[str, tuple[str, str, float | None, float | None, int]] | None = None,
    seed: int = 0,
    bakeable: bool = True,
) -> None:
    mv = world.material(mat_name)
    r = mv.roughness if roughness is None else roughness
    m = mv.metallic if metallic is None else metallic
    scene.define_material(
        MaterialSpec(
            slot,
            colour,
            metallic=m,
            roughness=r,
            alpha=alpha,
            emissive=emissive,
            emissive_strength=emissive_strength,
        )
    )
    if bake_map is not None and bakeable and alpha >= 0.99 and emissive is None:
        bake_map[slot] = (mat_name, colour, r, m, seed)


def generate_street_prop(
    params: StreetPropParams,
    *,
    world: TaxonomyWorldSource | None = None,
    include_move_clip: bool = False,
    texture_size: int | None = None,
) -> GeneratedStreetProp:
    """Build one streetscape, signage, kerbstone, park, rail, or river prop as a physics-enabled GLB."""
    src = world or TaxonomyWorldSource()
    scene = SceneBuilder()
    bake_map: dict[str, tuple[str, str, float | None, float | None, int]] = {}
    s = params.seed
    detail = params.complexity
    ptype = params.prop_type

    _spec(scene, "primary", src, params.primary_material, params.primary_colour, bake_map=bake_map, seed=s + 1)
    _spec(scene, "secondary", src, params.secondary_material, params.secondary_colour, bake_map=bake_map, seed=s + 2)
    _spec(scene, "accent", src, params.accent_material, params.accent_colour, bake_map=bake_map, seed=s + 3)
    _spec(scene, "glass", src, "glass", "#cfe7f0", roughness=0.06, metallic=0.08, alpha=0.44, bakeable=False)
    _spec(scene, "water", src, "glass", "#4a8ab5", roughness=0.10, metallic=0.05, alpha=0.88, bakeable=False)
    _spec(scene, "soil", src, "soil", "#4f3a29", bake_map=bake_map, seed=s + 5)
    _spec(scene, "foliage", src, "foliage", "#427038", bake_map=bake_map, seed=s + 7)
    _spec(scene, "flower", src, "enamel", "#dc5874", bake_map=bake_map, seed=s + 9)
    _spec(scene, "rope", src, "wool", "#b59d70", bake_map=bake_map, seed=s + 11)
    if params.lit:
        _spec(scene, "glow", src, "glass", "#ffd98c", emissive="#ffbe55", emissive_strength=2.2, bakeable=False)
    else:
        _spec(scene, "glow", src, "glass", "#d9d4c4", roughness=0.2, bakeable=False)
    _spec(scene, "flyer_a", src, "cardboard", "#f2ebd8", bake_map=bake_map, seed=s + 13)
    _spec(scene, "flyer_b", src, "cardboard", "#e8c488", bake_map=bake_map, seed=s + 15)
    _spec(scene, "flyer_c", src, "cardboard", "#b8d0e0", bake_map=bake_map, seed=s + 17)

    root = scene.add_node(f"{ptype}_root")
    missing = set(params.missing_parts)

    if ptype == "kerb_straight":
        kit.add_kerb_run(
            scene,
            parent=root,
            name="kerb",
            start=(-params.length_m * 0.5, 0.0, 0.0),
            end=(params.length_m * 0.5, 0.0, 0.0),
            height=params.height_m,
            width=params.width_m,
            kerb_mat="primary",
            gutter_mat="secondary",
            detail=detail,
        )
    elif ptype == "kerb_dropped":
        kit.add_kerb_run(
            scene,
            parent=root,
            name="kerb",
            start=(-params.length_m * 0.5, 0.0, 0.0),
            end=(params.length_m * 0.5, 0.0, 0.0),
            height=params.height_m,
            width=params.width_m,
            kerb_mat="primary",
            gutter_mat="secondary",
            dropped=True,
            detail=detail,
        )
    elif ptype == "kerb_corner":
        radius = max(0.8, params.length_m * 0.72)
        kit.add_kerb_run(
            scene,
            parent=root,
            name="kerb",
            start=(0.0, 0.0, 0.0),
            end=(radius, 0.0, radius),
            height=params.height_m,
            width=params.width_m,
            kerb_mat="primary",
            gutter_mat="secondary",
            corner_radius=radius,
            detail=detail,
        )
    elif ptype == "pavement_section":
        kit.add_pavement_slab(
            scene,
            parent=root,
            name="pavement",
            center=(0.0, 0.0, 0.0),
            width=params.length_m,
            depth=params.width_m,
            height=params.height_m,
            slab_mat="primary",
            grout_mat="secondary",
            detail=detail,
        )
    elif ptype == "zebra_crossing":
        kit.add_zebra_crossing(
            scene,
            parent=root,
            name="crossing",
            center=(0.0, 0.0, 0.0),
            road_width=params.width_m,
            crossing_width=params.length_m,
            asphalt_mat="primary",
            stripe_mat="secondary",
            post_dark_mat="soil",
            post_light_mat="secondary",
            globe_mat="glow",
            detail=detail,
        )
    elif ptype == "road_drain":
        kit.add_road_drain(
            scene,
            parent=root,
            name="drain",
            center=(0.0, 0.0, 0.0),
            width=params.length_m,
            depth=params.width_m,
            metal_mat="primary",
            frame_mat="secondary",
            detail=detail,
        )
    elif ptype == "manhole_cover":
        kit.add_manhole_cover(
            scene,
            parent=root,
            name="manhole",
            center=(0.0, 0.0, 0.0),
            radius=params.length_m * 0.5,
            metal_mat="primary",
            rim_mat="secondary",
            detail=detail,
        )
    elif ptype == "stone_bridge":
        kit.add_stone_bridge(
            scene,
            parent=root,
            name="bridge",
            center=(0.0, 0.0, 0.0),
            span=params.length_m,
            width=params.width_m,
            arch_rise=params.height_m,
            stone_mat="primary",
            trim_mat="secondary",
            road_mat="accent",
            detail=detail,
        )
    elif ptype == "river_jetty":
        kit.add_river_jetty(
            scene,
            parent=root,
            name="jetty",
            base_center=(0.0, 0.0, -params.length_m * 0.5),
            length=params.length_m,
            width=params.width_m,
            wood_mat="primary",
            post_mat="secondary",
            rope_mat="rope",
            bell_mat="accent",
            detail=detail,
        )
    elif ptype == "fingerpost":
        kit.add_fingerpost(
            scene,
            parent=root,
            name="fingerpost",
            base_center=(0.0, 0.0, 0.0),
            post_mat="primary",
            arm_mat="secondary",
            trim_mat="accent",
            height=params.height_m,
            detail=detail,
        )
    elif ptype in ("street_sign", "road_sign", "village_sign"):
        kit.add_street_sign(
            scene,
            parent=root,
            name="sign",
            base_center=(0.0, 0.0, 0.0),
            style=params.style_variant,
            post_mat="primary",
            plate_mat="secondary",
            border_mat="accent",
            symbol_mat="primary",
            height=params.height_m,
            detail=detail,
        )
    elif ptype == "noticeboard":
        kit.add_noticeboard(
            scene,
            parent=root,
            name="noticeboard",
            base_center=(0.0, 0.0, 0.0),
            frame_mat="primary",
            roof_mat="secondary",
            board_mat="accent",
            glass_mat="glass",
            flyer_mats=("flyer_a", "flyer_b", "flyer_c", "flyer_a"),
            detail=detail,
        )
    elif ptype == "a_frame_sign":
        kit.add_a_frame_sign(
            scene,
            parent=root,
            name="a_frame",
            base_center=(0.0, 0.0, 0.0),
            frame_mat="primary",
            board_mat="secondary",
            trim_mat="accent",
            detail=detail,
        )
    elif ptype == "bus_shelter":
        kit.add_bus_shelter(
            scene,
            parent=root,
            name="shelter",
            base_center=(0.0, 0.0, 0.0),
            frame_mat="primary",
            roof_mat="secondary",
            glass_mat="glass",
            bench_mat="flyer_b",
            sign_mat="accent",
            detail=detail,
        )
    elif ptype == "postbox":
        kit.add_postbox(
            scene,
            parent=root,
            name="postbox",
            base_center=(0.0, 0.0, 0.0),
            body_mat="primary",
            base_mat="secondary",
            trim_mat="accent",
            detail=detail,
        )
    elif ptype == "phone_box":
        kit.add_phone_box(
            scene,
            parent=root,
            name="phone_box",
            base_center=(0.0, 0.0, 0.0),
            body_mat="primary",
            glass_mat="glass",
            trim_mat="secondary",
            interior_mat="accent",
            detail=detail,
        )
    elif ptype == "street_lamp":
        kit.add_street_lamp(
            scene,
            parent=root,
            name="lamp",
            base_center=(0.0, 0.0, 0.0),
            height=params.height_m,
            post_mat="primary",
            glow_mat="glow",
        )
    elif ptype == "bollard":
        kit.add_bollard(
            scene,
            parent=root,
            name="bollard",
            base_center=(0.0, 0.0, 0.0),
            height=params.height_m,
            style=params.style_variant if params.style_variant != "default" else "cast_iron",
            mat="primary",
            trim_mat="accent",
            detail=detail,
        )
    elif ptype == "bollard_row":
        n = max(2, params.count)
        spacing = params.length_m / (n - 1)
        prev_tip = None
        for i in range(n):
            bx = -params.length_m * 0.5 + i * spacing
            kit.add_bollard(
                scene,
                parent=root,
                name=f"bollard_{i + 1}",
                base_center=(bx, 0.0, 0.0),
                height=params.height_m,
                style=params.style_variant if params.style_variant != "default" else "cast_iron",
                mat="primary",
                trim_mat="accent",
                detail=detail,
            )
            tip = (bx, params.height_m * 0.72, 0.0)
            if params.chained and prev_tip is not None:
                kit.add_chain_span(scene, root, "primary", prev_tip, tip, sag=0.14)
            prev_tip = tip
    elif ptype == "litter_bin":
        kit.add_litter_bin(
            scene,
            parent=root,
            name="bin",
            base_center=(0.0, 0.0, 0.0),
            style=params.style_variant if params.style_variant != "default" else "cast_iron",
            body_mat="primary",
            trim_mat="accent",
            detail=detail,
        )
    elif ptype == "park_bench":
        kit.add_bench(
            scene,
            parent=root,
            name="bench",
            base_center=(0.0, 0.0, 0.0),
            length=params.length_m,
            wood_mat="primary",
            metal_mat="secondary",
        )
    elif ptype == "picnic_table":
        kit.add_picnic_table(
            scene,
            parent=root,
            name="picnic_table",
            base_center=(0.0, 0.0, 0.0),
            length=params.length_m,
            wood_mat="primary",
            trim_mat="secondary",
            detail=detail,
        )
    elif ptype == "planter_box":
        kit.add_planter_box(
            scene,
            parent=root,
            name="planter",
            base_center=(0.0, 0.0, 0.0),
            width=params.length_m,
            depth=params.width_m,
            height=params.height_m,
            box_mat="primary",
            trim_mat="secondary",
            soil_mat="soil",
            foliage_mat="foliage",
            flower_mat="flower",
            detail=detail,
        )
    elif ptype == "fountain":
        kit.add_fountain(
            scene,
            parent=root,
            name="fountain",
            base_center=(0.0, 0.0, 0.0),
            radius=params.length_m * 0.5,
            stone_mat="primary",
            trim_mat="secondary",
            water_mat="water",
            detail=detail,
        )
    elif ptype == "bike_rack":
        kit.add_bike_rack(
            scene,
            parent=root,
            name="bike_rack",
            base_center=(0.0, 0.0, 0.0),
            hoops=params.count,
            metal_mat="primary",
            plinth_mat="secondary",
            detail=detail,
        )
    elif ptype == "picket_fence":
        kit.add_fence_section(
            scene,
            parent=root,
            name="fence",
            start=(-params.length_m * 0.5, 0.0, 0.0),
            end=(params.length_m * 0.5, 0.0, 0.0),
            height=params.height_m,
            style="picket",
            mat="primary",
            post_mat="secondary",
            detail=detail,
        )
    elif ptype == "iron_railing":
        kit.add_fence_section(
            scene,
            parent=root,
            name="railing",
            start=(-params.length_m * 0.5, 0.0, 0.0),
            end=(params.length_m * 0.5, 0.0, 0.0),
            height=params.height_m,
            style="iron_railing",
            mat="primary",
            post_mat="secondary",
            detail=detail,
        )
    elif ptype == "stone_wall":
        kit.add_fence_section(
            scene,
            parent=root,
            name="wall",
            start=(-params.length_m * 0.5, 0.0, 0.0),
            end=(params.length_m * 0.5, 0.0, 0.0),
            height=params.height_m,
            style="stone_wall",
            mat="primary",
            post_mat="secondary",
            detail=detail,
        )
    elif ptype == "garden_gate":
        kit.add_garden_gate(
            scene,
            parent=root,
            name="gate",
            base_center=(0.0, 0.0, 0.0),
            width=params.width_m,
            height=params.height_m,
            style="picket",
            mat="primary",
            hardware_mat="secondary",
            detail=detail,
        )
    elif ptype == "hedgerow":
        kit.add_fence_section(
            scene,
            parent=root,
            name="hedge",
            start=(-params.length_m * 0.5, 0.0, 0.0),
            end=(params.length_m * 0.5, 0.0, 0.0),
            height=params.height_m,
            style="hedge",
            mat="primary",
            post_mat="secondary",
            detail=detail,
        )
    elif ptype == "village_pump":
        kit.add_village_pump(
            scene,
            parent=root,
            name="pump",
            base_center=(0.0, 0.0, 0.0),
            iron_mat="primary",
            stone_mat="secondary",
            detail=detail,
        )
    elif ptype == "handcart":
        kit.add_handcart(
            scene,
            parent=root,
            name="handcart",
            base_center=(0.0, 0.0, 0.0),
            wood_mat="primary",
            iron_mat="secondary",
            detail=detail,
        )
    elif ptype == "football_goal":
        kit.add_football_goal(
            scene,
            parent=root,
            name="goal",
            base_center=(0.0, 0.0, 0.0),
            width=params.width_m,
            height=params.height_m,
            depth=params.length_m,
            post_mat="primary",
            net_mat="secondary",
            detail=detail,
        )
    elif ptype == "railway_track":
        kit.add_railway_track(
            scene,
            parent=root,
            name="track",
            start=(0.0, 0.0, -params.length_m * 0.5),
            end=(0.0, 0.0, params.length_m * 0.5),
            gauge=params.width_m,
            ballast_mat="primary",
            sleeper_mat="secondary",
            rail_mat="accent",
            detail=detail,
        )
    elif ptype == "duck_pond":
        kit.add_duck_pond(
            scene,
            parent=root,
            name="pond",
            center=(0.0, 0.0, 0.0),
            radius_x=params.length_m * 0.5,
            radius_z=params.width_m * 0.5,
            water_mat="water",
            edge_mat="primary",
            plant_mat="secondary",
            detail=detail,
        )

    # Allow explicit removal of any named child part (doors, glass, sign arms, bell, wheels, etc.).
    for gone in sorted(missing):
        scene.remove_part(gone)

    # Apply requested dimension overrides to kit helpers that do not accept size arguments directly.
    raw_lo, raw_hi = scene.bounds()
    cur_w = max(1e-4, raw_hi[0] - raw_lo[0])
    cur_h = max(1e-4, raw_hi[1] - raw_lo[1])
    cur_d = max(1e-4, raw_hi[2] - raw_lo[2])
    sx = sy = sz = 1.0
    if ptype in ("postbox", "noticeboard", "a_frame_sign", "phone_box", "litter_bin", "village_pump"):
        s = params.height_m / cur_h
        sx = sy = sz = s
    elif ptype == "handcart":
        s = params.length_m / max(cur_w, cur_d)
        sx = sy = sz = s
    elif ptype == "bus_shelter":
        sx = params.length_m / cur_w
        sy = params.height_m / cur_h
        sz = params.width_m / cur_d
    if abs(sx - 1.0) > 1e-3 or abs(sy - 1.0) > 1e-3 or abs(sz - 1.0) > 1e-3:
        scene.transform_part_subtree(root, np.diag([sx, sy, sz, 1.0]))
        vol = sx * sy * sz
        for meta in scene.part_manifest():
            if meta.mass_kg > 0.0:
                scene.set_part_mass(meta.name, round(meta.mass_kg * vol, 3))

    scene.ground_and_center()
    low, high = scene.bounds()
    used_mats = set(scene.material_names)
    recolour_spec: list[tuple[str, str, tuple[str, ...], bool]] = []
    claimed_hex: set[str] = set()
    for part_id, mat_slot, hex_raw in (
        ("body", "primary", params.primary_colour),
        ("secondary", "secondary", params.secondary_colour),
        ("accent", "accent", params.accent_colour),
    ):
        if mat_slot not in used_mats:
            continue
        hex_c = hex_raw.strip().lower()
        if hex_c in claimed_hex:
            continue
        claimed_hex.add(hex_c)
        recolour_spec.append((part_id, mat_slot, (mat_slot,), not recolour_spec))
    recolour = scene.recolour_parts(recolour_spec)

    manifest = scene.part_manifest()
    glb = scene.to_glb(
        per_part_physics=True,
        include_move_clip=include_move_clip,
        scene_extras={
            "prop_type": ptype,
            "style_region": params.style_region,
            "complexity": params.complexity,
            "part_count": len(manifest),
            "joint_count": len(scene.joints),
        },
    )
    if texture_size is not None:
        glb = bake_scene_procedural_textures(glb, bake_map, texture_size)

    return GeneratedStreetProp(
        glb=glb,
        params=params,
        parts=recolour,
        physics_parts=manifest,
        width_m=round(high[0] - low[0], 3),
        height_m=round(high[1] - low[1], 3),
        depth_m=round(high[2] - low[2], 3),
        triangles=scene.triangle_count(),
        joint_count=len(scene.joints),
        nodes=scene.node_names,
        materials=scene.material_names,
    )
