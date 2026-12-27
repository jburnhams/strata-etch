"""Coherent procedural townscape generator returning both JSON `TownLayout` and an assembled preview GLB."""

from __future__ import annotations

import math
from dataclasses import dataclass

from strata_python.model3d import gltf, kit
from strata_python.model3d.builder import MaterialSpec, MeshBuilder, SceneBuilder, Vec3
from strata_python.model3d.params import SeededRNG

from etch.generators.building import generate_building
from etch.generators.building_params import BuildingType, sample_building_params
from etch.generators.taxonomy import TaxonomyWorldSource
from etch.generators.town_params import BuildingPlacement, GroundZone, TownLayout, TownParams

_TURN_THE_DAY_SLOTS: tuple[tuple[str, str, BuildingType, float, float, float], ...] = (
    ("clock_tower", "Clock Tower", "clock_tower", 0.0, 0.0, 0.0),
    ("bakery", "Bakery", "bakery", -13.0, -14.0, 0.0),
    ("school", "School", "school", 0.0, -16.0, 0.0),
    ("post_office", "Post Office", "post_office", 14.0, -14.0, 0.0),
    ("library", "Library", "library", -17.0, 0.0, 90.0),
    ("theatre", "Theatre", "theatre", 18.0, 0.0, -90.0),
    ("potion_shop", "Potion Shop", "potion_shop", -11.5, 13.0, 180.0),
    ("market_stall", "Market Stall", "market_stall", -5.8, -6.8, 0.0),
    ("station", "Station", "station", 22.5, 13.5, 180.0),
    ("bandstand", "Bandstand", "bandstand", -28.0, 0.0, 0.0),
    ("home_1", "Cottage", "cottage", -26.0, -14.0, 0.0),
    ("home_2", "Townhouse", "townhouse", 28.0, -14.0, 0.0),
    ("home_3", "House", "house", -24.5, 13.0, 180.0),
    ("home_4", "Inn", "inn", 9.8, 13.0, 180.0),
)


@dataclass(frozen=True)
class GeneratedTown:
    layout: TownLayout
    glb: bytes
    triangles: int


def _lin_to_srgb(v: float) -> int:
    cl = max(0.0, min(1.0, v))
    sv = 12.92 * cl if cl <= 0.0031308 else 1.055 * (cl ** (1.0 / 2.4)) - 0.055
    return round(sv * 255)


def _append_glb_transformed(
    scene: SceneBuilder,
    node_name: str,
    glb_bytes: bytes,
    tx: float,
    tz: float,
    yaw_deg: float,
    mat_prefix: str,
) -> None:
    """Merge a building GLB's geometry into `scene` under `node_name` rotated by `yaw_deg` around Y."""
    parsed = gltf.Glb(glb_bytes)
    rad = math.radians(yaw_deg)
    c, s = math.cos(rad), math.sin(rad)
    for idx, surf in enumerate(parsed.surfaces):
        mat_name = f"{mat_prefix}_{surf.material.get('name', f'mat{idx}')}"
        if not scene.has_material(mat_name):
            r, g, b, a = surf.base
            hex_c = f"#{_lin_to_srgb(r):02x}{_lin_to_srgb(g):02x}{_lin_to_srgb(b):02x}"
            pbr = surf.material.get("pbrMetallicRoughness", {})
            em = surf.material.get("emissiveFactor")
            em_hex = None
            if em and any(v > 0.01 for v in em):
                em_hex = f"#{_lin_to_srgb(em[0]):02x}{_lin_to_srgb(em[1]):02x}{_lin_to_srgb(em[2]):02x}"
            scene.define_material(
                MaterialSpec(
                    mat_name,
                    hex_c,
                    metallic=float(pbr.get("metallicFactor", 0.0)),
                    roughness=float(pbr.get("roughnessFactor", 0.8)),
                    alpha=float(a),
                    emissive=em_hex,
                    emissive_strength=1.8 if em_hex else 1.0,
                    double_sided=surf.double_sided,
                )
            )
        mb = scene.mesh(node_name, mat_name)
        pts = surf.points
        faces = surf.faces
        for face in faces:
            tri: list[Vec3] = []
            for vi in face:
                px, py, pz = float(pts[vi, 0]), float(pts[vi, 1]), float(pts[vi, 2])
                tri.append((px * c + pz * s + tx, py, -px * s + pz * c + tz))
            mb.add_triangle(tri[0], tri[1], tri[2])


def generate_town(params: TownParams, *, world: TaxonomyWorldSource | None = None) -> GeneratedTown:
    """Generate a coherent procedural townscape layout + assembled preview GLB."""
    src = world or TaxonomyWorldSource()
    rng = SeededRNG(params.seed)
    placements: list[BuildingPlacement] = []
    zones: list[GroundZone] = []

    is_turn_the_day_square = params.preset == "turn_the_day" and params.layout == "square"
    if is_turn_the_day_square:
        if params.building_count > len(_TURN_THE_DAY_SLOTS):
            raise ValueError(
                f"Preset 'turn_the_day' with layout 'square' supports at most {len(_TURN_THE_DAY_SLOTS)} buildings, "
                f"got {params.building_count}."
            )
        size_x, size_z = 74.0, 58.0
        zones = [
            GroundZone(name="north_bank", kind="grass", x=0.0, z=-4.5, width_m=size_x, depth_m=49.5, y=-0.08),
            GroundZone(name="south_bank", kind="grass", x=0.0, z=31.0, width_m=size_x, depth_m=6.5, y=-0.08),
            GroundZone(name="square", kind="cobble", x=0.0, z=0.0, width_m=24.0, depth_m=20.0, y=0.02),
            GroundZone(name="high_street", kind="road", x=0.0, z=-10.0, width_m=66.0, depth_m=4.6, y=0.03),
            GroundZone(name="south_road", kind="road", x=0.0, z=15.2, width_m=5.4, depth_m=10.6, y=0.03),
            GroundZone(name="park", kind="park", x=-28.0, z=0.0, width_m=15.0, depth_m=16.0, y=0.01),
            GroundZone(name="river", kind="water", x=0.0, z=24.0, width_m=size_x, depth_m=7.5, y=-0.05),
            GroundZone(name="bridge", kind="bridge", x=0.0, z=24.0, width_m=6.0, depth_m=8.4, y=0.22),
        ]
        slots = _TURN_THE_DAY_SLOTS[: params.building_count]
    else:
        pool: tuple[BuildingType, ...] = (
            "bakery",
            "cottage",
            "house",
            "shop",
            "cafe",
            "inn",
            "school",
            "post_office",
            "library",
            "townhouse",
            "barn",
            "boathouse",
            "clock_tower",
        )
        generated_slots: list[tuple[str, str, BuildingType, float, float, float]] = []
        n = params.building_count
        if params.layout == "crossroads":
            for i in range(n):
                arm = i % 4
                step = i // 4
                bt = rng.choice(pool)
                if arm == 0:
                    x, z, yaw = 16.5 + step * 11.5, -9.5, 0.0
                elif arm == 1:
                    x, z, yaw = -(16.5 + step * 11.5), 9.5, 180.0
                elif arm == 2:
                    x, z, yaw = -9.5, -(20.5 + step * 11.5), 90.0
                else:
                    x, z, yaw = 9.5, 20.5 + step * 11.5, -90.0
                generated_slots.append(
                    (f"bldg_{i + 1}", bt.replace("_", " ").title(), bt, round(x, 2), round(z, 2), yaw)
                )
        else:
            cols = (n + 1) // 2
            for i in range(n):
                side = -1.0 if i % 2 == 0 else 1.0
                col = i // 2
                x = (col - (cols - 1) * 0.5) * 11.2
                z = side * (9.5 if params.layout != "square" else 11.5)
                yaw = 0.0 if side < 0 else 180.0
                bt = "clock_tower" if i == 0 and params.layout == "square" else rng.choice(pool)
                generated_slots.append(
                    (f"bldg_{i + 1}", bt.replace("_", " ").title(), bt, round(x, 2), round(z, 2), yaw)
                )
        slots = tuple(generated_slots)
        size_x, size_z = 64.0, 48.0

    scene = SceneBuilder()
    scene.define_material(MaterialSpec("grass", "#6b8e4e", roughness=0.95))
    scene.define_material(MaterialSpec("cobble", "#928d86", roughness=0.88))
    scene.define_material(MaterialSpec("road", "#6f6e6c", roughness=0.92))
    scene.define_material(MaterialSpec("park", "#5c8446", roughness=0.94))
    scene.define_material(MaterialSpec("water", "#4c80a8", roughness=0.14, alpha=1.0))
    scene.define_material(MaterialSpec("bridge", "#a89d8c", roughness=0.85))
    scene.define_material(MaterialSpec("lamp_iron", "#2c2e33", metallic=0.85, roughness=0.45))
    scene.define_material(MaterialSpec("lamp_glow", "#ffd27d", emissive="#ffbb52", emissive_strength=2.2))
    scene.define_material(MaterialSpec("trunk", "#5c3d24", roughness=0.9))
    scene.define_material(MaterialSpec("foliage", "#46703c", roughness=0.92))
    scene.define_material(MaterialSpec("bench_wood", "#7a4e2e", roughness=0.78))

    for idx, (pid, label, btype, x, z, yaw_deg) in enumerate(slots):
        b_seed = params.seed * 1009 + idx * 97 + 13
        bp = sample_building_params(
            btype,
            seed=b_seed,
            complexity=params.complexity,
            style_region=params.style_region if rng.chance(params.coherence) else None,
            world=src,
        )
        built = generate_building(bp, world=src)
        rad = math.radians(yaw_deg)
        c, s = math.cos(rad), math.sin(rad)

        def to_world(
            pt: Vec3,
            _c: float = c,
            _s: float = s,
            _x: float = x,
            _z: float = z,
        ) -> tuple[float, float, float]:
            return (
                round(pt[0] * _c + pt[2] * _s + _x, 3),
                round(pt[1], 3),
                round(-pt[0] * _s + pt[2] * _c + _z, 3),
            )

        door_w = to_world(built.anchors.door)
        stand_w = to_world(built.anchors.stand_spot)
        cam_w = to_world(
            (built.anchors.door[0], built.height_m * 0.65, built.anchors.door[2] + max(10.0, built.height_m * 1.1))
        )
        placements.append(
            BuildingPlacement(
                id=pid,
                label=label,
                building_type=btype,
                x=x,
                z=z,
                yaw_deg=yaw_deg,
                width_m=built.width_m,
                depth_m=built.depth_m,
                height_m=built.height_m,
                door_world=door_w,
                stand_spot=stand_w,
                camera_spot=cam_w,
                params=bp,
            )
        )
        b_node = scene.add_node(f"building_{pid}")
        _append_glb_transformed(scene, b_node, built.glb, x, z, yaw_deg, pid)

    if not is_turn_the_day_square:
        max_abs_x = max(abs(p.x) + (p.depth_m if abs(p.yaw_deg) == 90.0 else p.width_m) * 0.5 + 8.0 for p in placements)
        max_abs_z = max(abs(p.z) + (p.width_m if abs(p.yaw_deg) == 90.0 else p.depth_m) * 0.5 + 8.0 for p in placements)
        size_x = round(max(64.0, 2.0 * max_abs_x), 1)
        size_z = round(max(48.0, 2.0 * max_abs_z), 1)
        has_river = params.include_river or params.layout == "riverside"
        if has_river:
            z_south_bldg = max(p.z + (p.width_m if abs(p.yaw_deg) == 90.0 else p.depth_m) * 0.5 for p in placements)
            z_river = round(max(18.5, z_south_bldg + 6.0), 1)
            north_min = -size_z * 0.5
            north_max = z_river - 3.5
            south_min = z_river + 3.5
            south_max = max(z_river + 8.5, size_z * 0.5)
            size_z = round(max(size_z, 2.0 * max(abs(north_min), abs(south_max))), 1)
            zones = [
                GroundZone(
                    name="north_bank",
                    kind="grass",
                    x=0.0,
                    z=round((north_min + north_max) * 0.5, 2),
                    width_m=size_x,
                    depth_m=round(north_max - north_min, 2),
                    y=-0.08,
                ),
                GroundZone(
                    name="south_bank",
                    kind="grass",
                    x=0.0,
                    z=round((south_min + south_max) * 0.5, 2),
                    width_m=size_x,
                    depth_m=round(south_max - south_min, 2),
                    y=-0.08,
                ),
                GroundZone(name="main_road", kind="road", x=0.0, z=0.0, width_m=size_x - 4.0, depth_m=5.0, y=0.03),
                GroundZone(name="river", kind="water", x=0.0, z=z_river, width_m=size_x, depth_m=7.0, y=-0.05),
                GroundZone(name="bridge", kind="bridge", x=0.0, z=z_river, width_m=5.5, depth_m=7.6, y=0.22),
            ]
        else:
            zones = [
                GroundZone(name="ground", kind="grass", x=0.0, z=0.0, width_m=size_x, depth_m=size_z, y=-0.08),
                GroundZone(name="main_road", kind="road", x=0.0, z=0.0, width_m=size_x - 4.0, depth_m=5.0, y=0.03),
            ]
        if params.layout == "crossroads":
            zones.append(
                GroundZone(name="cross_road", kind="road", x=0.0, z=0.0, width_m=5.0, depth_m=size_z - 4.0, y=0.031)
            )
        if params.layout == "square":
            zones.append(GroundZone(name="square", kind="cobble", x=0.0, z=0.0, width_m=18.0, depth_m=16.0, y=0.02))

    ground_node = scene.add_node("ground_zones")
    for zone in zones:
        mb: MeshBuilder = scene.mesh(ground_node, zone.kind)
        mb.add_box((zone.x, zone.y - 0.1, zone.z), (zone.width_m, 0.2, zone.depth_m))

    if params.include_lamps:
        lamp_node = scene.add_node("street_lamps")
        for i, (lx, lz) in enumerate(((-9.5, -7.2), (9.5, -7.2), (-9.5, 7.2), (9.5, 7.2), (0.0, 8.8))):
            kit.add_street_lamp(
                scene,
                parent=lamp_node,
                name=f"lamp_{i + 1}",
                base_center=(lx, 0.02, lz),
                height=3.3,
                post_mat="lamp_iron",
                glow_mat="lamp_glow",
                physics=False,
            )
        kit.add_bench(
            scene,
            parent=lamp_node,
            name="bench_square_1",
            base_center=(-4.5, 0.02, 5.2),
            length=1.8,
            wood_mat="bench_wood",
            metal_mat="lamp_iron",
            physics=False,
        )
        kit.add_bench(
            scene,
            parent=lamp_node,
            name="bench_square_2",
            base_center=(4.5, 0.02, 5.2),
            length=1.8,
            wood_mat="bench_wood",
            metal_mat="lamp_iron",
            physics=False,
        )

    if params.include_trees:
        tree_node = scene.add_node("trees")
        for i, (tx, tz, th, style) in enumerate(
            (
                (-22.5, -3.5, 5.2, "round"),
                (-33.0, -4.0, 6.0, "conifer"),
                (-32.5, 6.0, 4.8, "round"),
                (24.0, 7.5, 5.5, "round"),
                (31.0, -4.5, 5.8, "conifer"),
                (-18.0, 18.0, 5.0, "round"),
            )
        ):
            kit.add_tree(
                scene,
                parent=tree_node,
                name=f"tree_{i + 1}",
                base_center=(tx, 0.0, tz),
                height=th,
                trunk_mat="trunk",
                foliage_mat="foliage",
                style=style,
                rng=rng,
                physics=False,
            )

    layout = TownLayout(
        seed=params.seed,
        layout=params.layout,
        style_region=params.style_region,
        size_m=(size_x, size_z),
        zones=zones,
        placements=placements,
    )
    glb = scene.to_glb(physics_static=False)
    return GeneratedTown(layout=layout, glb=glb, triangles=scene.triangle_count())
