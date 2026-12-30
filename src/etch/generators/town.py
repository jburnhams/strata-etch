"""Coherent procedural townscape generator emitting `TownLayout`, 6-layer `TownDocument`, and preview GLB."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal, cast

from strata_python.model3d import gltf, kit
from strata_python.model3d.builder import MaterialSpec, MeshBuilder, SceneBuilder, Vec3
from strata_python.model3d.params import SeededRNG
from strata_python.model3d.town import (
    AssetRef,
    GroundPatch,
    NetworkLink,
    NetworkNode,
    PlacedBuilding,
    PlacedFixture,
    TownDocument,
    TownEnvironment,
    TownGrid,
    TownNetwork,
    TownPlace,
    TownPlot,
    ZoneKind,
)

from etch.generators.building import generate_building
from etch.generators.building_params import BuildingType, StyleRegion, sample_building_params
from etch.generators.taxonomy import TaxonomyWorldSource
from etch.generators.town_params import (
    BuildingPlacement,
    GroundZone,
    PropPlacement,
    TownLayout,
    TownLayoutKind,
    TownParams,
    sample_town_params,
)

# (id, label, building_type, x, z, yaw_deg, zone, unlock_level, bell_note, jobs, game)
_TURN_THE_DAY_SLOTS: tuple[
    tuple[str, str, BuildingType, float, float, float, ZoneKind, int, str | None, tuple[str, ...], str | None], ...
] = (
    ("clock_tower", "Clock Tower", "clock_tower", 0.0, 0.0, 0.0, "civic", 1, "C4", (), "turn-the-day"),
    ("bakery", "Bakery", "bakery", -13.0, -14.0, 0.0, "commercial", 1, "D5", ("The bakery opens", "Breakfast"), None),
    ("school", "School", "school", 0.0, -16.0, 0.0, "civic", 2, "E5", ("School starts", "School ends"), None),
    ("post_office", "Post Office", "post_office", 14.0, -14.0, 0.0, "civic", 3, "F5", ("The post goes out",), None),
    ("library", "Library", "library", -17.0, 0.0, 90.0, "civic", 4, "G5", ("The library opens",), None),
    ("theatre", "Theatre", "theatre", 18.0, 0.0, -90.0, "civic", 4, "A5", ("The show starts",), None),
    ("potion_shop", "Potion Shop", "potion_shop", -11.5, 13.0, 180.0, "commercial", 5, "B5", (), "potion-shop"),
    (
        "market_stall",
        "Market Stall",
        "market_stall",
        -5.8,
        -6.8,
        0.0,
        "commercial",
        5,
        "C6",
        ("The market opens",),
        None,
    ),
    ("station", "Station", "station", 22.5, 13.5, 180.0, "civic", 6, "D6", ("The train goes",), None),
    ("bandstand", "Bandstand", "bandstand", -27.5, -0.5, 0.0, "park", 6, "E6", ("The band practises",), "seesaw-park"),
    ("home_1", "Cottage", "cottage", -26.0, -14.0, 0.0, "residential", 1, "F4", ("Tea",), None),
    ("home_2", "Townhouse", "townhouse", 28.0, -14.0, 0.0, "residential", 2, "G4", ("Bedtime",), None),
    ("home_3", "House", "house", -24.5, 13.0, 180.0, "residential", 3, "A4", ("Bath time",), None),
    ("home_4", "Inn", "inn", 9.8, 13.0, 180.0, "commercial", 4, "B4", ("Lunch",), None),
)


@dataclass(frozen=True)
class GeneratedTown:
    layout: TownLayout
    document: TownDocument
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
    ty: float = 0.0,
) -> None:
    """Merge a building/prop GLB's geometry into `scene` under `node_name` translated by `(tx, ty, tz)` and rotated around Y."""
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
        for face in surf.faces:
            tri: list[Vec3] = []
            for vi in face:
                px, py, pz = float(pts[vi, 0]), float(pts[vi, 1]), float(pts[vi, 2])
                tri.append((px * c + pz * s + tx, py + ty, -px * s + pz * c + tz))
            mb.add_triangle(tri[0], tri[1], tri[2])


def _define_town_materials(scene: SceneBuilder) -> None:
    specs = (
        MaterialSpec("grass", "#6b8e4e", roughness=0.95),
        MaterialSpec("cobble", "#928d86", roughness=0.88),
        MaterialSpec("road", "#4c4e52", roughness=0.92),
        MaterialSpec("park", "#5c8446", roughness=0.94),
        MaterialSpec("pitch", "#4f883f", roughness=0.93),
        MaterialSpec("water", "#4c80a8", roughness=0.14, alpha=1.0),
        MaterialSpec("bridge", "#c7bfb0", roughness=0.85),
        MaterialSpec("bridge_trim", "#ded6c6", roughness=0.82),
        MaterialSpec("kerb_stone", "#b4afa4", roughness=0.82),
        MaterialSpec("stripe_white", "#f0ede4", roughness=0.6),
        MaterialSpec("beacon_amber", "#ffbe32", emissive="#ffaa22", emissive_strength=1.9),
        MaterialSpec("lamp_iron", "#2c2e33", metallic=0.85, roughness=0.45),
        MaterialSpec("lamp_glow", "#ffd27d", emissive="#ffbb52", emissive_strength=2.2),
        MaterialSpec("brass", "#c9a94f", metallic=0.92, roughness=0.3),
        MaterialSpec("postbox_red", "#ba2222", roughness=0.28),
        MaterialSpec("shelter_green", "#2d4c3b", metallic=0.6, roughness=0.45),
        MaterialSpec("enamel_white", "#f2eee4", roughness=0.25),
        MaterialSpec("slate_roof", "#48505a", roughness=0.72),
        MaterialSpec("glass_clear", "#cfe7f0", roughness=0.06, alpha=0.44),
        MaterialSpec("trunk", "#5c3d24", roughness=0.9),
        MaterialSpec("foliage", "#46703c", roughness=0.92),
        MaterialSpec("flower_pink", "#dc5874", roughness=0.8),
        MaterialSpec("soil", "#523b2a", roughness=0.96),
        MaterialSpec("bench_wood", "#7a4e2e", roughness=0.78),
        MaterialSpec("picket_white", "#ede7da", roughness=0.76),
        MaterialSpec("chalkboard", "#24272b", roughness=0.82),
        MaterialSpec("gravel", "#8d877d", roughness=0.95),
        MaterialSpec("rail_steel", "#8c9298", metallic=0.9, roughness=0.38),
        MaterialSpec("rope", "#b59d70", roughness=0.92),
        MaterialSpec("net_white", "#e2dfd7", roughness=0.9),
    )
    for spec in specs:
        scene.define_material(spec)


def _populate_turn_the_day_furniture(
    scene: SceneBuilder, props: list[PropPlacement], fixtures: list[PlacedFixture]
) -> None:
    root = scene.add_node("street_furniture")

    def rec(
        pid: str,
        label: str,
        ptype: str,
        x: float,
        z: float,
        yaw: float = 0.0,
        link_id: str | None = None,
        *,
        y: float = 0.0,
        size_m: Vec3 = (1.0, 1.0, 1.0),
        params: dict[str, Any] | None = None,
    ) -> None:
        props.append(PropPlacement(id=pid, label=label, prop_type=ptype, x=x, z=z, yaw_deg=yaw, y=y))
        asset = AssetRef(generator_kind="street_prop", generator_type=ptype, params=params or {})
        fixtures.append(
            PlacedFixture(
                id=pid,
                label=label,
                fixture_type=ptype,
                link_id=link_id,
                x=x,
                y=y,
                z=z,
                yaw_deg=yaw,
                size_m=size_m,
                asset=asset,
            )
        )

    # Raised kerbstones along high street (north edge + outer south edges + dropped ramps at crossing).
    for name, s, e, dropped in (
        ("kerb_n_west", (-36.0, 0.03, -12.38), (-1.5, 0.03, -12.38), False),
        ("kerb_n_drop", (-1.5, 0.03, -12.38), (1.5, 0.03, -12.38), True),
        ("kerb_n_east", (1.5, 0.03, -12.38), (36.0, 0.03, -12.38), False),
        ("kerb_s_west", (-36.0, 0.03, -7.62), (-12.2, 0.03, -7.62), False),
        ("kerb_s_east", (12.2, 0.03, -7.62), (36.0, 0.03, -7.62), False),
    ):
        kit.add_kerb_run(
            scene,
            parent=root,
            name=name,
            start=s,
            end=e,
            kerb_mat="kerb_stone",
            dropped=dropped,
            detail=3,
            physics=False,
        )
        run_len = math.hypot(e[0] - s[0], e[2] - s[2])
        rec(
            name,
            name.replace("_", " ").title(),
            "kerb_dropped" if dropped else "kerb_straight",
            (s[0] + e[0]) * 0.5,
            s[2],
            link_id="high_street",
            y=s[1],
            size_m=(round(run_len, 3), 0.14, 0.18),
            params={"start": list(s), "end": list(e), "dropped": dropped},
        )

    # Zebra crossing with paired Belisha beacons across high street.
    kit.add_zebra_crossing(
        scene,
        parent=root,
        name="zebra_high_street",
        center=(0.0, 0.03, -10.0),
        road_width=4.6,
        crossing_width=2.8,
        facing="pz",
        asphalt_mat="road",
        stripe_mat="stripe_white",
        post_dark_mat="lamp_iron",
        post_light_mat="stripe_white",
        globe_mat="beacon_amber",
        detail=3,
        physics=False,
    )
    rec(
        "zebra_high_street",
        "Zebra Crossing",
        "zebra_crossing",
        0.0,
        -10.0,
        link_id="high_street",
        y=0.03,
        size_m=(2.8, 2.5, 4.6),
        params={"road_width": 4.6, "crossing_width": 2.8, "facing": "pz"},
    )

    # Iconic town square & shopfront furniture.
    kit.add_postbox(
        scene,
        parent=root,
        name="postbox_main",
        base_center=(10.6, 0.03, -12.0),
        body_mat="postbox_red",
        base_mat="lamp_iron",
        trim_mat="lamp_iron",
        detail=3,
        physics=False,
    )
    rec("postbox_main", "Postbox", "postbox", 10.6, -12.0, link_id="high_street", y=0.03)

    kit.add_phone_box(
        scene,
        parent=root,
        name="phone_box_sq",
        base_center=(8.2, 0.02, -5.8),
        body_mat="postbox_red",
        glass_mat="glass_clear",
        trim_mat="lamp_iron",
        interior_mat="brass",
        detail=3,
        physics=False,
    )
    rec("phone_box_sq", "Phone Box", "phone_box", 8.2, -5.8, y=0.02)

    kit.add_noticeboard(
        scene,
        parent=root,
        name="noticeboard_sq",
        base_center=(-7.2, 0.02, 1.5),
        facing="px",
        frame_mat="bench_wood",
        roof_mat="slate_roof",
        board_mat="soil",
        glass_mat="glass_clear",
        flyer_mats=("enamel_white", "beacon_amber", "stripe_white"),
        detail=3,
        physics=False,
    )
    rec("noticeboard_sq", "Noticeboard", "noticeboard", -7.2, 1.5, yaw=90.0, y=0.02, params={"facing": "px"})

    kit.add_fingerpost(
        scene,
        parent=root,
        name="fingerpost_sq",
        base_center=(-9.5, 0.02, -4.5),
        post_mat="lamp_iron",
        arm_mat="enamel_white",
        trim_mat="lamp_iron",
        detail=3,
        physics=False,
    )
    rec("fingerpost_sq", "Fingerpost", "fingerpost", -9.5, -4.5, y=0.02)

    kit.add_fountain(
        scene,
        parent=root,
        name="fountain_sq",
        base_center=(5.8, 0.02, 2.8),
        radius=1.7,
        stone_mat="bridge",
        trim_mat="bridge_trim",
        water_mat="water",
        detail=3,
        physics=False,
    )
    rec("fountain_sq", "Fountain", "fountain", 5.8, 2.8, y=0.02, size_m=(3.4, 2.2, 3.4), params={"radius": 1.7})

    kit.add_a_frame_sign(
        scene,
        parent=root,
        name="a_frame_bakery",
        base_center=(-10.2, 0.03, -11.9),
        frame_mat="bench_wood",
        board_mat="chalkboard",
        trim_mat="brass",
        detail=3,
        physics=False,
    )
    rec("a_frame_bakery", "Bakery A-Frame", "a_frame_sign", -10.2, -11.9, link_id="high_street", y=0.03)

    kit.add_handcart(
        scene,
        parent=root,
        name="handcart_market",
        base_center=(-8.8, 0.02, -6.5),
        wood_mat="bench_wood",
        iron_mat="lamp_iron",
        detail=3,
        physics=False,
    )
    rec("handcart_market", "Market Handcart", "handcart", -8.8, -6.5, y=0.02)

    for i, (bx, bz) in enumerate(((-3.2, 9.2), (3.2, 9.2), (-11.0, -7.8), (11.0, -7.8))):
        kit.add_bollard(
            scene,
            parent=root,
            name=f"bollard_{i + 1}",
            base_center=(bx, 0.02, bz),
            mat="lamp_iron",
            trim_mat="brass",
            detail=3,
            physics=False,
        )
        rec(f"bollard_{i + 1}", "Bollard", "bollard", bx, bz)

    for i, (lx, lz) in enumerate(((-10.2, 3.0), (10.2, 3.0))):
        kit.add_litter_bin(
            scene,
            parent=root,
            name=f"litter_bin_{i + 1}",
            base_center=(lx, 0.02, lz),
            body_mat="shelter_green",
            trim_mat="brass",
            detail=3,
            physics=False,
        )
        rec(f"litter_bin_{i + 1}", "Litter Bin", "litter_bin", lx, lz)

    for i, (px, pz) in enumerate(((-3.2, -5.2), (3.2, -5.2), (-7.5, 6.2), (7.5, 6.2))):
        kit.add_planter_box(
            scene,
            parent=root,
            name=f"planter_{i + 1}",
            base_center=(px, 0.02, pz),
            box_mat="bench_wood",
            trim_mat="bridge_trim",
            soil_mat="soil",
            foliage_mat="foliage",
            flower_mat="flower_pink",
            detail=3,
            physics=False,
        )
        rec(f"planter_{i + 1}", "Planter Box", "planter_box", px, pz)

    kit.add_road_drain(
        scene,
        parent=root,
        name="drain_1",
        center=(-5.0, 0.03, -11.9),
        metal_mat="lamp_iron",
        frame_mat="kerb_stone",
        detail=3,
        physics=False,
    )
    kit.add_manhole_cover(
        scene,
        parent=root,
        name="manhole_1",
        center=(4.5, 0.03, -10.0),
        metal_mat="lamp_iron",
        rim_mat="kerb_stone",
        detail=3,
        physics=False,
    )
    rec("drain_1", "Road Drain", "road_drain", -5.0, -11.9, link_id="high_street")
    rec("manhole_1", "Manhole Cover", "manhole_cover", 4.5, -10.0, link_id="high_street")

    # Park furniture, duck pond, football goals, fences, hedges & village pump.
    kit.add_duck_pond(
        scene,
        parent=root,
        name="duck_pond_park",
        center=(-36.0, 0.01, -2.5),
        radius_x=2.6,
        radius_z=2.0,
        water_mat="water",
        edge_mat="kerb_stone",
        plant_mat="foliage",
        detail=3,
        physics=False,
    )
    rec(
        "duck_pond_park",
        "Duck Pond",
        "duck_pond",
        -36.0,
        -2.5,
        y=0.01,
        size_m=(5.2, 0.4, 4.0),
        params={"radius_x": 2.6, "radius_z": 2.0},
    )

    kit.add_football_goal(
        scene,
        parent=root,
        name="goal_west",
        base_center=(-38.0, 0.01, 5.5),
        facing="px",
        post_mat="enamel_white",
        net_mat="net_white",
        detail=3,
        physics=False,
    )
    kit.add_football_goal(
        scene,
        parent=root,
        name="goal_east",
        base_center=(-29.0, 0.01, 5.5),
        facing="nx",
        post_mat="enamel_white",
        net_mat="net_white",
        detail=3,
        physics=False,
    )
    rec("goal_west", "Football Goal (West)", "football_goal", -38.0, 5.5, yaw=90.0, y=0.01, params={"facing": "px"})
    rec("goal_east", "Football Goal (East)", "football_goal", -29.0, 5.5, yaw=-90.0, y=0.01, params={"facing": "nx"})

    kit.add_picnic_table(
        scene,
        parent=root,
        name="picnic_park",
        base_center=(-26.0, 0.01, -5.8),
        wood_mat="bench_wood",
        trim_mat="trunk",
        detail=3,
        physics=False,
    )
    kit.add_village_pump(
        scene,
        parent=root,
        name="village_pump_park",
        base_center=(-22.4, 0.01, 4.2),
        facing="px",
        iron_mat="lamp_iron",
        stone_mat="bridge",
        detail=3,
        physics=False,
    )
    kit.add_fence_section(
        scene,
        parent=root,
        name="park_hedge_north",
        start=(-39.0, 0.01, -7.2),
        end=(-22.5, 0.01, -7.2),
        height=1.1,
        style="hedge",
        mat="foliage",
        detail=3,
        physics=False,
    )
    kit.add_fence_section(
        scene,
        parent=root,
        name="park_fence_east",
        start=(-22.2, 0.01, -7.2),
        end=(-22.2, 0.01, -1.8),
        height=1.05,
        style="picket",
        mat="picket_white",
        post_mat="enamel_white",
        detail=3,
        physics=False,
    )
    rec("picnic_park", "Picnic Table", "picnic_table", -26.0, -5.8, y=0.01)
    rec("village_pump_park", "Village Pump", "village_pump", -22.4, 4.2, yaw=90.0, y=0.01, params={"facing": "px"})
    rec(
        "park_hedge_north",
        "Park Hedge",
        "hedgerow",
        -30.75,
        -7.2,
        y=0.01,
        size_m=(16.5, 1.1, 0.68),
        params={"start": [-39.0, 0.01, -7.2], "end": [-22.5, 0.01, -7.2], "height": 1.1, "style": "hedge"},
    )
    rec(
        "park_fence_east",
        "Park Picket Fence",
        "picket_fence",
        -22.2,
        -4.5,
        yaw=90.0,
        y=0.01,
        size_m=(5.4, 1.05, 0.12),
        params={"start": [-22.2, 0.01, -7.2], "end": [-22.2, 0.01, -1.8], "height": 1.05, "style": "picket"},
    )

    # Railway track running east-west past the Station behind the south row.
    kit.add_railway_track(
        scene,
        parent=root,
        name="railway_station",
        start=(7.0, 0.0, 19.6),
        end=(40.0, 0.0, 19.6),
        ballast_mat="gravel",
        sleeper_mat="trunk",
        rail_mat="rail_steel",
        detail=3,
        physics=False,
    )
    rec(
        "railway_station",
        "Railway Track",
        "railway_track",
        23.5,
        19.6,
        yaw=90.0,
        link_id="rail_main",
        size_m=(33.0, 0.36, 2.99),
        params={"start": [7.0, 0.0, 19.6], "end": [40.0, 0.0, 19.6]},
    )

    # Arched stone bridge crossing the river & timber river jetty with swinging landing bell.
    kit.add_stone_bridge(
        scene,
        parent=root,
        name="bridge_river",
        center=(0.0, -0.35, 26.0),
        span=8.4,
        width=5.8,
        arch_rise=1.1,
        stone_mat="bridge",
        trim_mat="bridge_trim",
        road_mat="road",
        detail=3,
        physics=False,
    )
    kit.add_river_jetty(
        scene,
        parent=root,
        name="ferry_jetty",
        base_center=(-10.5, -0.05, 22.0),
        length=4.2,
        width=2.4,
        facing="pz",
        wood_mat="bench_wood",
        post_mat="trunk",
        rope_mat="rope",
        bell_mat="brass",
        detail=3,
        physics=False,
    )
    rec(
        "bridge_river",
        "Stone Bridge",
        "stone_bridge",
        0.0,
        26.0,
        link_id="bridge_river",
        y=-0.35,
        size_m=(5.8, 1.8, 8.4),
        params={"span": 8.4, "width": 5.8, "arch_rise": 1.1},
    )
    rec(
        "ferry_jetty",
        "Ferry Landing Jetty",
        "river_jetty",
        -10.5,
        22.0,
        link_id="river_main",
        y=-0.05,
        size_m=(2.4, 1.8, 4.2),
        params={"length": 4.2, "width": 2.4, "facing": "pz"},
    )


def _build_turn_the_day_network() -> TownNetwork:
    nodes = [
        NetworkNode(id="sq_center", x=0.0, z=4.5, kind="junction"),
        NetworkNode(id="sq_nw", x=-10.0, z=-5.5, kind="junction"),
        NetworkNode(id="sq_ne", x=10.0, z=-5.5, kind="junction"),
        NetworkNode(id="cross_n", x=0.0, z=-12.5, kind="crossing"),
        NetworkNode(id="cross_s", x=0.0, z=-7.5, kind="crossing"),
        NetworkNode(id="hs_w", x=-26.0, z=-10.0, kind="junction"),
        NetworkNode(id="hs_e", x=28.0, z=-10.0, kind="junction"),
        NetworkNode(id="park_gate", x=-21.0, z=0.0, kind="junction"),
        NetworkNode(id="park_band", x=-27.5, z=2.5, kind="stop"),
        NetworkNode(id="park_pond", x=-34.0, z=-2.0, kind="stop"),
        NetworkNode(id="park_pitch", x=-33.5, z=5.5, kind="stop"),
        NetworkNode(id="owl_perch", x=-39.0, z=12.0, kind="stop"),
        NetworkNode(id="station_door", x=22.5, z=9.8, kind="door"),
        NetworkNode(id="rail_w", x=7.0, z=19.6, kind="portal"),
        NetworkNode(id="rail_e", x=40.0, z=19.6, kind="portal"),
        NetworkNode(id="south_n", x=0.0, z=9.8, kind="junction"),
        NetworkNode(id="bridge_n", x=0.0, z=21.5, kind="crossing"),
        NetworkNode(id="bridge_s", x=0.0, z=30.5, kind="portal"),
        NetworkNode(id="landing", x=-10.5, z=22.0, kind="landing"),
        NetworkNode(id="river_w", x=-42.0, z=26.0, kind="portal"),
        NetworkNode(id="river_e", x=42.0, z=26.0, kind="portal"),
        NetworkNode(id="door_bakery", x=-13.0, z=-10.0, kind="door"),
        NetworkNode(id="door_school", x=0.0, z=-12.0, kind="door"),
        NetworkNode(id="door_post", x=14.0, z=-10.0, kind="door"),
        NetworkNode(id="door_library", x=-13.0, z=0.0, kind="door"),
        NetworkNode(id="door_theatre", x=14.0, z=0.0, kind="door"),
        NetworkNode(id="door_potion", x=-11.5, z=9.2, kind="door"),
        NetworkNode(id="door_inn", x=9.8, z=9.2, kind="door"),
    ]
    links = [
        NetworkLink(id="high_street", start="hs_w", end="door_bakery", kind="road", width_m=4.6, kerb=True),
        NetworkLink(id="hs_mid_w", start="door_bakery", end="cross_n", kind="road", width_m=4.6, kerb=True),
        NetworkLink(id="hs_mid_e", start="cross_n", end="door_post", kind="road", width_m=4.6, kerb=True),
        NetworkLink(id="hs_far_e", start="door_post", end="hs_e", kind="road", width_m=4.6, kerb=True),
        NetworkLink(id="cross_walk", start="cross_n", end="cross_s", kind="footpath", width_m=2.8),
        NetworkLink(id="school_walk", start="cross_n", end="door_school", kind="footpath", width_m=2.4),
        NetworkLink(id="sq_path_w", start="cross_s", end="sq_nw", kind="footpath", width_m=2.4),
        NetworkLink(id="sq_path_e", start="cross_s", end="sq_ne", kind="footpath", width_m=2.4),
        NetworkLink(id="sq_west", start="sq_nw", end="door_library", kind="footpath", width_m=2.4),
        NetworkLink(id="sq_east", start="sq_ne", end="door_theatre", kind="footpath", width_m=2.4),
        NetworkLink(id="sq_sw", start="door_library", end="door_potion", kind="footpath", width_m=2.4),
        NetworkLink(id="sq_se", start="door_theatre", end="door_inn", kind="footpath", width_m=2.4),
        NetworkLink(id="sq_c_w", start="door_potion", end="sq_center", kind="footpath", width_m=2.4),
        NetworkLink(id="sq_c_e", start="door_inn", end="sq_center", kind="footpath", width_m=2.4),
        NetworkLink(id="sq_south", start="sq_center", end="south_n", kind="footpath", width_m=2.4),
        NetworkLink(id="station_walk", start="door_inn", end="station_door", kind="footpath", width_m=2.4),
        NetworkLink(id="south_road", start="south_n", end="bridge_n", kind="road", width_m=5.4, kerb=True),
        NetworkLink(id="bridge_river", start="bridge_n", end="bridge_s", kind="bridge", width_m=5.8),
        NetworkLink(id="jetty_path", start="door_potion", end="landing", kind="footpath", width_m=2.2),
        NetworkLink(id="park_entry", start="door_library", end="park_gate", kind="footpath", width_m=2.2),
        NetworkLink(id="park_to_band", start="park_gate", end="park_band", kind="footpath", width_m=2.0),
        NetworkLink(id="band_to_pond", start="park_band", end="park_pond", kind="footpath", width_m=1.8),
        NetworkLink(id="band_to_pitch", start="park_band", end="park_pitch", kind="footpath", width_m=1.8),
        NetworkLink(id="pitch_to_owl", start="park_pitch", end="owl_perch", kind="footpath", width_m=1.5),
        NetworkLink(id="rail_main", start="rail_w", end="rail_e", kind="rail", width_m=1.435),
        NetworkLink(id="river_main", start="river_w", end="river_e", kind="water", width_m=7.5),
    ]
    return TownNetwork(nodes=nodes, links=links)


def _turn_the_day_places(placements: list[BuildingPlacement], plot_by_bldg: dict[str, str]) -> dict[str, TownPlace]:
    approach = {
        "clock_tower": "sq_center",
        "bakery": "door_bakery",
        "school": "door_school",
        "post_office": "door_post",
        "library": "door_library",
        "theatre": "door_theatre",
        "potion_shop": "door_potion",
        "market_stall": "sq_nw",
        "station": "station_door",
        "bandstand": "park_band",
        "home_1": "hs_w",
        "home_2": "hs_e",
        "home_3": "door_potion",
        "home_4": "door_inn",
    }
    meta = {s[0]: s for s in _TURN_THE_DAY_SLOTS}
    places: dict[str, TownPlace] = {}
    for p in placements:
        slot = meta.get(p.id)
        places[p.id] = TownPlace(
            id=p.id,
            label=p.label,
            target_id=p.id,
            plot_id=plot_by_bldg.get(p.id),
            approach_node_id=approach.get(p.id),
            stand_spots=(p.stand_spot,),
            camera_spot=p.camera_spot,
            camera_look_at=(p.x, p.height_m * 0.4, p.z),
            bell_note=slot[8] if slot else None,
            jobs=slot[9] if slot else (),
            game=slot[10] if slot else None,
        )
    places["square"] = TownPlace(
        id="square",
        label="Town Square",
        approach_node_id="sq_center",
        stand_spots=((0.0, 0.02, 5.5),),
        camera_spot=(0.0, 12.0, 22.0),
        camera_look_at=(0.0, 2.0, 0.0),
        jobs=("The milk comes", "The street lamps come on"),
        game="turn-the-day",
    )
    places["duck_pond"] = TownPlace(
        id="duck_pond",
        label="Duck Pond",
        target_id="duck_pond_park",
        approach_node_id="park_pond",
        stand_spots=((-33.0, 0.01, -2.5),),
        camera_spot=(-31.0, 6.0, 7.0),
        camera_look_at=(-36.0, 0.3, -2.5),
        jobs=("The ducks are fed",),
        game="seesaw-park",
    )
    places["football_pitch"] = TownPlace(
        id="football_pitch",
        label="Football Pitch",
        target_id="goal_east",
        approach_node_id="park_pitch",
        stand_spots=((-33.5, 0.01, 5.5),),
        camera_spot=(-33.5, 7.5, 16.0),
        camera_look_at=(-33.5, 0.8, 5.5),
        jobs=("Football",),
        game="turn-the-day",
    )
    places["owl_tree"] = TownPlace(
        id="owl_tree",
        label="Owl Tree",
        approach_node_id="owl_perch",
        stand_spots=((-39.0, 0.0, 12.0),),
        camera_spot=(-33.0, 6.5, 20.0),
        camera_look_at=(-39.0, 3.8, 12.0),
        jobs=("The owl goes to bed", "The owl gets up"),
        game="turn-the-day",
    )
    places["landing"] = TownPlace(
        id="landing",
        label="Ferry Landing",
        target_id="ferry_jetty",
        approach_node_id="landing",
        stand_spots=((-10.5, 0.3, 23.0),),
        camera_spot=(-5.0, 6.5, 31.0),
        camera_look_at=(-10.5, 0.8, 24.0),
        jobs=("The ferry sails",),
        game="ferry",
    )
    return places


def _render_town_from_document(document: TownDocument, *, world: TaxonomyWorldSource | None = None) -> GeneratedTown:
    """Assemble a preview GLB and matching `TownLayout` directly from any `TownDocument` JSON."""
    src = world or TaxonomyWorldSource()
    scene = SceneBuilder()
    _define_town_materials(scene)
    rng = SeededRNG(document.seed)
    placements: list[BuildingPlacement] = []
    zones: list[GroundZone] = []
    props: list[PropPlacement] = []

    for patch in document.grid.patches:
        kind = (
            patch.surface
            if patch.surface in ("grass", "cobble", "road", "water", "bridge", "park", "pitch")
            else "grass"
        )
        zones.append(
            GroundZone(
                name=patch.name,
                kind=kind,
                x=patch.x,
                z=patch.z,
                width_m=patch.width_m,
                depth_m=patch.depth_m,
                y=patch.y,
            )
        )

    bridge_props = [pr for pr in document.fixtures if pr.fixture_type == "stone_bridge"]
    ground_node = scene.add_node("ground_zones")
    for z in zones:
        if z.kind == "bridge" and any(
            abs(bp.x - z.x) <= max(z.width_m, z.depth_m) and abs(bp.z - z.z) <= max(z.width_m, z.depth_m)
            for bp in bridge_props
        ):
            continue
        scene.mesh(ground_node, z.kind).add_box((z.x, z.y - 0.1, z.z), (z.width_m, 0.2, z.depth_m))

    for b in document.buildings:
        bp = sample_building_params(
            cast("BuildingType", b.building_type),
            seed=b.asset.seed,
            style_region=cast("StyleRegion", document.style_region),
            overrides=b.asset.params or None,
            world=src,
        )
        built = generate_building(bp, world=src)
        b_node = scene.add_node(f"building_{b.id}")
        _append_glb_transformed(scene, b_node, built.glb, b.x, b.z, b.yaw_deg, b.id, ty=b.y)
        placements.append(
            BuildingPlacement(
                id=b.id,
                label=b.label,
                building_type=bp.building_type,
                x=b.x,
                z=b.z,
                yaw_deg=b.yaw_deg,
                width_m=built.width_m,
                depth_m=built.depth_m,
                height_m=built.height_m,
                door_world=b.door_world,
                stand_spot=b.stand_spot,
                camera_spot=b.camera_spot,
                params=bp,
            )
        )

    prop_node = scene.add_node("street_furniture")
    from etch.generators.street import generate_street_prop
    from etch.generators.street_params import StreetPropType, sample_street_prop_params

    for fixture in document.fixtures:
        props.append(
            PropPlacement(
                id=fixture.id,
                label=fixture.label,
                prop_type=fixture.fixture_type,
                x=fixture.x,
                z=fixture.z,
                yaw_deg=fixture.yaw_deg,
                y=fixture.y,
            )
        )
        ap: dict[str, Any] = fixture.asset.params if fixture.asset else {}
        if fixture.fixture_type == "street_lamp":
            kit.add_street_lamp(
                scene,
                parent=prop_node,
                name=fixture.id,
                base_center=(fixture.x, fixture.y, fixture.z),
                height=float(ap.get("height", fixture.size_m[1] if fixture.size_m[1] > 1.2 else 3.3)),
                post_mat="lamp_iron",
                glow_mat="lamp_glow",
                physics=False,
            )
        elif fixture.fixture_type == "tree":
            kit.add_tree(
                scene,
                parent=prop_node,
                name=fixture.id,
                base_center=(fixture.x, fixture.y, fixture.z),
                height=fixture.size_m[1],
                trunk_mat="trunk",
                foliage_mat="foliage",
                style=str(ap.get("style", "round")),
                rng=rng,
                physics=False,
            )
        elif "start" in ap and "end" in ap:
            s_raw, e_raw = ap["start"], ap["end"]
            start_pt: Vec3 = (float(s_raw[0]), float(s_raw[1]), float(s_raw[2]))
            end_pt: Vec3 = (float(e_raw[0]), float(e_raw[1]), float(e_raw[2]))
            if fixture.fixture_type in ("kerb_straight", "kerb_dropped", "kerb_corner"):
                kit.add_kerb_run(
                    scene,
                    parent=prop_node,
                    name=fixture.id,
                    start=start_pt,
                    end=end_pt,
                    kerb_mat="kerb_stone",
                    dropped=bool(ap.get("dropped", fixture.fixture_type == "kerb_dropped")),
                    detail=3,
                    physics=False,
                )
            elif fixture.fixture_type == "railway_track":
                kit.add_railway_track(
                    scene,
                    parent=prop_node,
                    name=fixture.id,
                    start=start_pt,
                    end=end_pt,
                    ballast_mat="gravel",
                    sleeper_mat="trunk",
                    rail_mat="rail_steel",
                    detail=3,
                    physics=False,
                )
            else:
                default_style = {"hedgerow": "hedge", "iron_railing": "iron_railing", "stone_wall": "stone_wall"}.get(
                    fixture.fixture_type, "picket"
                )
                f_style = str(ap.get("style", default_style))
                kit.add_fence_section(
                    scene,
                    parent=prop_node,
                    name=fixture.id,
                    start=start_pt,
                    end=end_pt,
                    height=float(ap.get("height", fixture.size_m[1] if fixture.size_m[1] > 0.3 else 1.05)),
                    style=f_style,
                    mat="foliage" if f_style == "hedge" else "picket_white",
                    post_mat="enamel_white",
                    detail=3,
                    physics=False,
                )
        elif fixture.fixture_type == "stone_bridge" and "span" in ap:
            kit.add_stone_bridge(
                scene,
                parent=prop_node,
                name=fixture.id,
                center=(fixture.x, fixture.y, fixture.z),
                span=float(ap["span"]),
                width=float(ap.get("width", 5.8)),
                arch_rise=float(ap.get("arch_rise", 1.1)),
                stone_mat="bridge",
                trim_mat="bridge_trim",
                road_mat="road",
                detail=3,
                physics=False,
            )
        elif fixture.fixture_type == "river_jetty" and "length" in ap:
            kit.add_river_jetty(
                scene,
                parent=prop_node,
                name=fixture.id,
                base_center=(fixture.x, fixture.y, fixture.z),
                length=float(ap["length"]),
                width=float(ap.get("width", 2.4)),
                facing=cast("Literal['px', 'nx', 'pz', 'nz']", ap.get("facing", "pz")),
                wood_mat="bench_wood",
                post_mat="trunk",
                rope_mat="rope",
                bell_mat="brass",
                detail=3,
                physics=False,
            )
        elif fixture.fixture_type == "zebra_crossing" and "road_width" in ap:
            kit.add_zebra_crossing(
                scene,
                parent=prop_node,
                name=fixture.id,
                center=(fixture.x, fixture.y, fixture.z),
                road_width=float(ap["road_width"]),
                crossing_width=float(ap.get("crossing_width", 2.8)),
                facing=cast("Literal['px', 'nx', 'pz', 'nz']", ap.get("facing", "pz")),
                asphalt_mat="road",
                stripe_mat="stripe_white",
                post_dark_mat="lamp_iron",
                post_light_mat="stripe_white",
                globe_mat="beacon_amber",
                detail=3,
                physics=False,
            )
        elif fixture.fixture_type == "fountain" and "radius" in ap:
            kit.add_fountain(
                scene,
                parent=prop_node,
                name=fixture.id,
                base_center=(fixture.x, fixture.y, fixture.z),
                radius=float(ap["radius"]),
                stone_mat="bridge",
                trim_mat="bridge_trim",
                water_mat="water",
                detail=3,
                physics=False,
            )
        elif fixture.fixture_type == "duck_pond" and "radius_x" in ap:
            kit.add_duck_pond(
                scene,
                parent=prop_node,
                name=fixture.id,
                center=(fixture.x, fixture.y, fixture.z),
                radius_x=float(ap["radius_x"]),
                radius_z=float(ap.get("radius_z", 2.0)),
                water_mat="water",
                edge_mat="kerb_stone",
                plant_mat="foliage",
                detail=3,
                physics=False,
            )
        else:
            overrides = {
                k: v for k, v in ap.items() if k in {"length_m", "width_m", "height_m", "style_variant", "count", "lit"}
            }
            sp = sample_street_prop_params(
                cast("StreetPropType", fixture.fixture_type),
                seed=fixture.asset.seed if fixture.asset else 0,
                style_region=cast("StyleRegion", document.style_region),
                overrides=overrides or None,
            )
            built_p = generate_street_prop(sp, world=src)
            _append_glb_transformed(
                scene, prop_node, built_p.glb, fixture.x, fixture.z, fixture.yaw_deg, fixture.id, ty=fixture.y
            )

    raw_layout = document.sim.get("layout", "square")
    layout_kind: TownLayoutKind = (
        raw_layout if raw_layout in ("square", "high_street", "crossroads", "riverside") else "square"
    )
    layout = TownLayout(
        seed=document.seed,
        layout=layout_kind,
        style_region=cast("StyleRegion", document.style_region),
        size_m=document.grid.size_m(),
        zones=zones,
        placements=placements,
        props=props,
    )
    return GeneratedTown(
        layout=layout, document=document, glb=scene.to_glb(physics_static=False), triangles=scene.triangle_count()
    )


def generate_town(
    params: TownParams | None = None,
    *,
    world: TaxonomyWorldSource | None = None,
    document: TownDocument | None = None,
) -> GeneratedTown:
    """Generate a coherent procedural townscape layout, 6-layer `TownDocument`, and assembled preview GLB."""
    if document is not None:
        return _render_town_from_document(document, world=world)
    p = params or sample_town_params(seed=0, preset="turn_the_day")
    src = world or TaxonomyWorldSource()
    rng = SeededRNG(p.seed)
    placements: list[BuildingPlacement] = []
    building_docs: list[PlacedBuilding] = []
    plots: list[TownPlot] = []
    plot_by_bldg: dict[str, str] = {}
    zones: list[GroundZone] = []
    props: list[PropPlacement] = []
    fixtures: list[PlacedFixture] = []

    is_turn_the_day_square = p.preset == "turn_the_day" and p.layout == "square"
    raw_slots: list[tuple[str, str, BuildingType, float, float, float, ZoneKind, int]] = []
    if is_turn_the_day_square:
        if p.building_count > len(_TURN_THE_DAY_SLOTS):
            raise ValueError(
                f"Preset 'turn_the_day' with layout 'square' supports at most {len(_TURN_THE_DAY_SLOTS)} buildings, "
                f"got {p.building_count}."
            )
        size_x, size_z = 88.0, 72.0
        zones = [
            GroundZone(name="north_bank", kind="grass", x=0.0, z=-6.875, width_m=size_x, depth_m=58.25, y=-0.08),
            GroundZone(name="south_bank", kind="grass", x=0.0, z=32.875, width_m=size_x, depth_m=6.25, y=-0.08),
            GroundZone(name="square", kind="cobble", x=0.0, z=0.0, width_m=24.0, depth_m=20.0, y=0.02),
            GroundZone(name="high_street", kind="road", x=0.0, z=-10.0, width_m=74.0, depth_m=4.6, y=0.03),
            GroundZone(name="south_road", kind="road", x=0.0, z=15.9, width_m=5.4, depth_m=12.4, y=0.03),
            GroundZone(name="park", kind="park", x=-31.5, z=0.0, width_m=19.0, depth_m=18.0, y=0.01),
            GroundZone(name="football_pitch", kind="pitch", x=-33.5, z=5.5, width_m=10.5, depth_m=6.5, y=0.015),
            GroundZone(name="river", kind="water", x=0.0, z=26.0, width_m=size_x, depth_m=7.5, y=-0.05),
            GroundZone(name="bridge", kind="bridge", x=0.0, z=26.0, width_m=5.8, depth_m=8.4, y=0.22),
        ]
        raw_slots = [(s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7]) for s in _TURN_THE_DAY_SLOTS[: p.building_count]]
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
        raw_slots = []
        n = p.building_count
        if p.layout == "crossroads":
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
                raw_slots.append(
                    (f"bldg_{i + 1}", bt.replace("_", " ").title(), bt, round(x, 2), round(z, 2), yaw, "commercial", 1)
                )
        else:
            cols = (n + 1) // 2
            for i in range(n):
                side = -1.0 if i % 2 == 0 else 1.0
                col = i // 2
                x = (col - (cols - 1) * 0.5) * 11.2
                z = side * (9.5 if p.layout != "square" else 11.5)
                yaw = 0.0 if side < 0 else 180.0
                bt = "clock_tower" if i == 0 and p.layout == "square" else rng.choice(pool)
                raw_slots.append(
                    (f"bldg_{i + 1}", bt.replace("_", " ").title(), bt, round(x, 2), round(z, 2), yaw, "commercial", 1)
                )
        size_x, size_z = 64.0, 48.0

    scene = SceneBuilder()
    _define_town_materials(scene)

    for idx, (pid, label, btype, x, z, yaw_deg, zone_kind, unlock_lvl) in enumerate(raw_slots):
        b_seed = p.seed * 1009 + idx * 97 + 13
        bp = sample_building_params(
            btype,
            seed=b_seed,
            complexity=p.complexity,
            style_region=p.style_region if rng.chance(p.coherence) else None,
            world=src,
        )
        built = generate_building(bp, world=src)
        rad = math.radians(yaw_deg)
        c, s = math.cos(rad), math.sin(rad)

        def to_world(
            pt: Vec3, _c: float = c, _s: float = s, _x: float = x, _z: float = z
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
        plot_id = f"lot_{pid}"
        plot_by_bldg[pid] = plot_id
        plots.append(
            TownPlot(
                id=plot_id,
                x=x,
                z=z,
                width_m=round(built.width_m + 1.5, 2),
                depth_m=round(built.depth_m + 1.5, 2),
                yaw_deg=yaw_deg,
                zone=zone_kind,
                unlock_level=unlock_lvl,
            )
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
        building_docs.append(
            PlacedBuilding(
                id=pid,
                label=label,
                building_type=btype,
                plot_id=plot_id,
                x=x,
                z=z,
                yaw_deg=yaw_deg,
                size_m=(built.width_m, built.height_m, built.depth_m),
                asset=AssetRef(
                    etch_name=btype.replace("_", " "),
                    generator_kind="building",
                    generator_type=btype,
                    seed=b_seed,
                    params=bp.model_dump(mode="json"),
                ),
                door_world=door_w,
                stand_spot=stand_w,
                camera_spot=cam_w,
                smoke_spots=tuple(to_world(sm) for sm in built.anchors.smoke),
                clock_spot=to_world(built.anchors.clock) if built.anchors.clock else None,
                unlock_level=unlock_lvl,
            )
        )
        b_node = scene.add_node(f"building_{pid}")
        _append_glb_transformed(scene, b_node, built.glb, x, z, yaw_deg, pid)

    has_river = p.include_river or p.layout == "riverside"
    z_river = 26.0
    if not is_turn_the_day_square:
        max_abs_x = max(
            abs(pl.x) + (pl.depth_m if abs(pl.yaw_deg) == 90.0 else pl.width_m) * 0.5 + 8.0 for pl in placements
        )
        max_abs_z = max(
            abs(pl.z) + (pl.width_m if abs(pl.yaw_deg) == 90.0 else pl.depth_m) * 0.5 + 8.0 for pl in placements
        )
        size_x = round(max(64.0, 2.0 * max_abs_x), 1)
        size_z = round(max(48.0, 2.0 * max_abs_z), 1)
        if has_river:
            z_south_bldg = max(
                pl.z + (pl.width_m if abs(pl.yaw_deg) == 90.0 else pl.depth_m) * 0.5 for pl in placements
            )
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
        if p.layout == "crossroads":
            zones.append(
                GroundZone(name="cross_road", kind="road", x=0.0, z=0.0, width_m=5.0, depth_m=size_z - 4.0, y=0.031)
            )
        if p.layout == "square":
            zones.append(GroundZone(name="square", kind="cobble", x=0.0, z=0.0, width_m=18.0, depth_m=16.0, y=0.02))

    ground_node = scene.add_node("ground_zones")
    for zone in zones:
        # When street furniture is enabled, the flat bridge slab is replaced by the arched stone bridge.
        if zone.kind == "bridge" and p.include_street_furniture:
            continue
        mb: MeshBuilder = scene.mesh(ground_node, zone.kind)
        mb.add_box((zone.x, zone.y - 0.1, zone.z), (zone.width_m, 0.2, zone.depth_m))

    if p.include_street_furniture:
        if is_turn_the_day_square:
            _populate_turn_the_day_furniture(scene, props, fixtures)
        else:
            fn = scene.add_node("street_furniture")
            kn_start: Vec3 = (-size_x * 0.4, 0.03, -2.6)
            kn_end: Vec3 = (size_x * 0.4, 0.03, -2.6)
            ks_start: Vec3 = (-size_x * 0.4, 0.03, 2.6)
            ks_end: Vec3 = (size_x * 0.4, 0.03, 2.6)
            kit.add_kerb_run(
                scene,
                parent=fn,
                name="kerb_north",
                start=kn_start,
                end=kn_end,
                kerb_mat="kerb_stone",
                detail=3,
                physics=False,
            )
            kit.add_kerb_run(
                scene,
                parent=fn,
                name="kerb_south",
                start=ks_start,
                end=ks_end,
                kerb_mat="kerb_stone",
                detail=3,
                physics=False,
            )
            kerb_len = round(size_x * 0.8, 3)
            props.extend(
                [
                    PropPlacement(
                        id="kerb_north", label="Kerb North", prop_type="kerb_straight", x=0.0, z=-2.6, y=0.03
                    ),
                    PropPlacement(id="kerb_south", label="Kerb South", prop_type="kerb_straight", x=0.0, z=2.6, y=0.03),
                ]
            )
            fixtures.extend(
                [
                    PlacedFixture(
                        id="kerb_north",
                        label="Kerb North",
                        fixture_type="kerb_straight",
                        x=0.0,
                        y=0.03,
                        z=-2.6,
                        size_m=(kerb_len, 0.14, 0.18),
                        asset=AssetRef(
                            generator_kind="street_prop",
                            generator_type="kerb_straight",
                            params={"start": list(kn_start), "end": list(kn_end), "dropped": False},
                        ),
                    ),
                    PlacedFixture(
                        id="kerb_south",
                        label="Kerb South",
                        fixture_type="kerb_straight",
                        x=0.0,
                        y=0.03,
                        z=2.6,
                        size_m=(kerb_len, 0.14, 0.18),
                        asset=AssetRef(
                            generator_kind="street_prop",
                            generator_type="kerb_straight",
                            params={"start": list(ks_start), "end": list(ks_end), "dropped": False},
                        ),
                    ),
                ]
            )
            kit.add_zebra_crossing(
                scene,
                parent=fn,
                name="zebra_main",
                center=(0.0, 0.03, 0.0),
                road_width=5.0,
                crossing_width=2.8,
                facing="pz",
                asphalt_mat="road",
                stripe_mat="stripe_white",
                post_dark_mat="lamp_iron",
                post_light_mat="stripe_white",
                globe_mat="beacon_amber",
                detail=3,
                physics=False,
            )
            kit.add_litter_bin(
                scene,
                parent=fn,
                name="bin_main",
                base_center=(3.6, 0.03, 3.2),
                body_mat="shelter_green",
                trim_mat="brass",
                detail=3,
                physics=False,
            )
            kit.add_planter_box(
                scene,
                parent=fn,
                name="planter_main",
                base_center=(-3.8, 0.03, 3.4),
                box_mat="bench_wood",
                trim_mat="bridge_trim",
                soil_mat="soil",
                foliage_mat="foliage",
                flower_mat="flower_pink",
                detail=3,
                physics=False,
            )
            props.extend(
                [
                    PropPlacement(
                        id="zebra_main", label="Zebra Crossing", prop_type="zebra_crossing", x=0.0, z=0.0, y=0.03
                    ),
                    PropPlacement(id="bin_main", label="Litter Bin", prop_type="litter_bin", x=3.6, z=3.2, y=0.03),
                    PropPlacement(
                        id="planter_main", label="Planter Box", prop_type="planter_box", x=-3.8, z=3.4, y=0.03
                    ),
                ]
            )
            fixtures.extend(
                [
                    PlacedFixture(
                        id="zebra_main",
                        label="Zebra Crossing",
                        fixture_type="zebra_crossing",
                        x=0.0,
                        y=0.03,
                        z=0.0,
                        size_m=(2.8, 2.5, 5.0),
                        asset=AssetRef(
                            generator_kind="street_prop",
                            generator_type="zebra_crossing",
                            params={"road_width": 5.0, "crossing_width": 2.8, "facing": "pz"},
                        ),
                    ),
                    PlacedFixture(id="bin_main", label="Litter Bin", fixture_type="litter_bin", x=3.6, y=0.03, z=3.2),
                    PlacedFixture(
                        id="planter_main", label="Planter Box", fixture_type="planter_box", x=-3.8, y=0.03, z=3.4
                    ),
                ]
            )
            if has_river:
                kit.add_stone_bridge(
                    scene,
                    parent=fn,
                    name="bridge_river",
                    center=(0.0, -0.35, z_river),
                    span=7.6,
                    width=5.6,
                    arch_rise=1.05,
                    stone_mat="bridge",
                    trim_mat="bridge_trim",
                    road_mat="road",
                    detail=3,
                    physics=False,
                )
                kit.add_river_jetty(
                    scene,
                    parent=fn,
                    name="river_jetty",
                    base_center=(-9.0, -0.05, z_river - 3.6),
                    length=3.8,
                    width=2.2,
                    facing="pz",
                    wood_mat="bench_wood",
                    post_mat="trunk",
                    rope_mat="rope",
                    bell_mat="brass",
                    detail=3,
                    physics=False,
                )
                props.extend(
                    [
                        PropPlacement(
                            id="bridge_river", label="Stone Bridge", prop_type="stone_bridge", x=0.0, z=z_river
                        ),
                        PropPlacement(
                            id="river_jetty", label="River Jetty", prop_type="river_jetty", x=-9.0, z=z_river - 3.6
                        ),
                    ]
                )
                fixtures.extend(
                    [
                        PlacedFixture(
                            id="bridge_river",
                            label="Stone Bridge",
                            fixture_type="stone_bridge",
                            x=0.0,
                            y=-0.35,
                            z=z_river,
                            size_m=(5.6, 1.8, 7.6),
                            asset=AssetRef(
                                generator_kind="street_prop",
                                generator_type="stone_bridge",
                                params={"span": 7.6, "width": 5.6, "arch_rise": 1.05},
                            ),
                        ),
                        PlacedFixture(
                            id="river_jetty",
                            label="River Jetty",
                            fixture_type="river_jetty",
                            x=-9.0,
                            y=-0.05,
                            z=z_river - 3.6,
                            size_m=(2.2, 1.8, 3.8),
                            asset=AssetRef(
                                generator_kind="street_prop",
                                generator_type="river_jetty",
                                params={"length": 3.8, "width": 2.2, "facing": "pz"},
                            ),
                        ),
                    ]
                )

    if p.include_lamps:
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
            props.append(PropPlacement(id=f"lamp_{i + 1}", label="Street Lamp", prop_type="street_lamp", x=lx, z=lz))
            fixtures.append(
                PlacedFixture(id=f"lamp_{i + 1}", label="Street Lamp", fixture_type="street_lamp", x=lx, z=lz)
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
        props.extend(
            [
                PropPlacement(id="bench_square_1", label="Park Bench", prop_type="park_bench", x=-4.5, z=5.2),
                PropPlacement(id="bench_square_2", label="Park Bench", prop_type="park_bench", x=4.5, z=5.2),
            ]
        )
        fixtures.extend(
            [
                PlacedFixture(id="bench_square_1", label="Park Bench", fixture_type="park_bench", x=-4.5, z=5.2),
                PlacedFixture(id="bench_square_2", label="Park Bench", fixture_type="park_bench", x=4.5, z=5.2),
            ]
        )

    if p.include_trees:
        tree_node = scene.add_node("trees")
        tree_specs = (
            (-39.0, 12.0, 6.2, "round"),  # Owl tree perch in Turn the Day
            (-33.5, -13.0, 5.6, "conifer"),
            (35.5, -4.5, 5.8, "conifer"),
            (33.0, 7.5, 5.2, "round"),
            (-18.0, 17.5, 5.0, "round"),
            (36.0, 12.0, 4.9, "round"),
        )
        for i, (tx, tz, th, style) in enumerate(tree_specs):
            tname = f"tree_{i + 1}"
            kit.add_tree(
                scene,
                parent=tree_node,
                name=tname,
                base_center=(tx, 0.0, tz),
                height=th,
                trunk_mat="trunk",
                foliage_mat="foliage",
                style=style,
                rng=rng,
                physics=False,
            )
            props.append(PropPlacement(id=tname, label="Tree", prop_type="tree", x=tx, z=tz))
            fixtures.append(
                PlacedFixture(
                    id=tname,
                    label="Owl Tree" if i == 0 and is_turn_the_day_square else "Tree",
                    fixture_type="tree",
                    x=tx,
                    z=tz,
                    size_m=(2.4, th, 2.4),
                    asset=AssetRef(generator_kind="street_prop", generator_type="tree", params={"style": style}),
                )
            )

    network = _build_turn_the_day_network() if is_turn_the_day_square else TownNetwork()
    places = (
        _turn_the_day_places(placements, plot_by_bldg)
        if is_turn_the_day_square
        else {
            pl.id: TownPlace(
                id=pl.id,
                label=pl.label,
                target_id=pl.id,
                plot_id=plot_by_bldg.get(pl.id),
                stand_spots=(pl.stand_spot,),
                camera_spot=pl.camera_spot,
                camera_look_at=(pl.x, pl.height_m * 0.4, pl.z),
            )
            for pl in placements
        }
    )
    patches = [
        GroundPatch(
            name=z.name,
            surface=z.kind,
            x=z.x,
            z=z.z,
            width_m=z.width_m,
            depth_m=z.depth_m,
            y=z.y,
            zone="park" if z.kind in ("park", "pitch") else "none",
        )
        for z in zones
    ]
    town_doc = TownDocument(
        id=p.preset or f"{p.layout}_{p.seed}",
        name=(p.preset or p.layout).replace("_", " ").title(),
        seed=p.seed,
        style_region=p.style_region,
        grid=TownGrid(
            tile_m=4.0,
            width_tiles=max(1, round(size_x / 4.0)),
            depth_tiles=max(1, round(size_z / 4.0)),
            patches=patches,
        ),
        network=network,
        plots=plots,
        buildings=building_docs,
        fixtures=fixtures,
        places=places,
        environment=TownEnvironment(default_look="lamplit"),
        sim={"layout": p.layout},
    )
    layout = TownLayout(
        seed=p.seed,
        layout=p.layout,
        style_region=p.style_region,
        size_m=(size_x, size_z),
        zones=zones,
        placements=placements,
        props=props,
    )
    glb = scene.to_glb(physics_static=False)
    return GeneratedTown(layout=layout, document=town_doc, glb=glb, triangles=scene.triangle_count())
