"""Multi-part, physics-enabled procedural 3D building generator (`strata-etch`).

Built on `strata_python.model3d.builder` and `strata_python.model3d.kit` using `strata-taxonomy` world facts
(dimensions, material densities, plausible materials, usual colours, joint hints). Every building is assembled from
discrete named rigid-body parts joined via `KHR_physics_rigid_bodies` constraints so doors swing, shutters flap,
signs sway, clock hands and windmill sails spin, window panes break, and roofs/chimneys/awnings can be damaged or
modified individually."""

from __future__ import annotations

import math
from dataclasses import dataclass

from strata_python.colours import Part
from strata_python.model3d import kit
from strata_python.model3d.builder import (
    Facing,
    MaterialSpec,
    Opening,
    PartMeta,
    PhysicsJoint,
    RoofGeometry,
    RoofStyle,
    SceneBuilder,
    Vec2,
    Vec3,
    wall_box,
    wall_frame,
    wall_point,
)
from strata_python.model3d.params import SeededRNG

from etch.generators.building_params import BuildingParams, porch_width, roof_style_for
from etch.generators.taxonomy import TaxonomyWorldSource

FIXED_BREAK = 5000.0
WALL_BREAK = 6500.0
ROOF_BREAK = 4200.0


@dataclass(frozen=True)
class BuildingAnchors:
    """World-space semantic anchors (shifted with `ground_and_center`) for games and town placement."""

    door: Vec3
    stand_spot: Vec3
    smoke: tuple[Vec3, ...]
    sign: Vec3 | None
    clock: Vec3 | None


@dataclass(frozen=True)
class GeneratedBuilding:
    glb: bytes
    params: BuildingParams
    parts: list[Part]
    physics_parts: list[PartMeta]
    anchors: BuildingAnchors
    width_m: float
    height_m: float
    depth_m: float
    triangles: int
    joint_count: int
    nodes: list[str]
    materials: list[str]


def _define_materials(scene: SceneBuilder, p: BuildingParams, world: TaxonomyWorldSource) -> None:
    mp = p.materials

    def spec(name: str, mat_name: str, colour: str, *, rough_delta: float = 0.0) -> None:
        mv = world.material(mat_name)
        scene.define_material(
            MaterialSpec(
                name,
                colour,
                metallic=mv.metallic,
                roughness=max(0.05, min(1.0, mv.roughness + rough_delta)),
            )
        )

    spec("wall", mp.wall, mp.wall_colour)
    spec("upper_wall", mp.upper_wall, mp.upper_wall_colour)
    spec("roof", mp.roof, mp.roof_colour)
    spec("foundation", mp.foundation, mp.foundation_colour)
    spec("trim", mp.trim, mp.trim_colour)
    spec("door", mp.door, mp.door_colour)
    spec("frame", mp.frame, mp.frame_colour)
    spec("shutter", mp.shutter, mp.shutter_colour)
    spec("awning_a", mp.awning, mp.awning_a_colour)
    spec("awning_b", mp.awning, mp.awning_b_colour)
    spec("metal", mp.metal, mp.accent_colour)
    scene.define_material(MaterialSpec("glass", "#bdd8e6", metallic=0.1, roughness=0.08, alpha=0.42))
    scene.define_material(
        MaterialSpec("glass_lit", "#ffd485", roughness=0.12, emissive="#ffbb52", emissive_strength=2.2)
    )
    spec("pot", "terracotta", "#b8583c")
    scene.define_material(MaterialSpec("foliage", "#48743c", roughness=0.9))
    scene.define_material(MaterialSpec("flower", "#dc5c74", roughness=0.84))
    scene.define_material(MaterialSpec("dial", "#f6f2e8", roughness=0.48))
    scene.define_material(MaterialSpec("clock_hand", "#1f2024", metallic=0.35, roughness=0.45))
    scene.define_material(MaterialSpec("sign_board", "#4a382b", roughness=0.72))
    scene.define_material(
        MaterialSpec("potion_a", "#5ec97e", roughness=0.25, emissive="#48b86a", emissive_strength=1.4)
    )
    scene.define_material(
        MaterialSpec("potion_b", "#c062d8", roughness=0.25, emissive="#a84ec2", emissive_strength=1.4)
    )
    scene.define_material(MaterialSpec("sail_cloth", "#f2ebd8", roughness=0.92, double_sided=True))
    scene.define_material(MaterialSpec("lighthouse_stripe", "#a9342c", roughness=0.78))


def _damage_flags(p: BuildingParams) -> tuple[set[str], SeededRNG]:
    return set(p.damage.missing_parts), SeededRNG(p.damage.seed + p.seed * 31 + 17)


def _should_drop(name: str, role: str, p: BuildingParams, missing: set[str], rng: SeededRNG) -> bool:
    if name in missing or role in missing:
        return True
    lvl = p.damage.level
    if lvl <= 0.0:
        return False
    thresholds = {
        "window_glass": 0.9,
        "shutter": 0.55,
        "chimney_pot": 0.65,
        "flower_box": 0.6,
        "awning": 0.45,
        "signboard": 0.4,
        "dormer": 0.25,
        "roof_slope": 0.22,
    }
    return rng.chance(lvl * thresholds.get(role, 0.0))


def _drop_any(names: tuple[str, ...], role: str, p: BuildingParams, missing: set[str], rng: SeededRNG) -> bool:
    if any(n in missing for n in names):
        return True
    return _should_drop(names[0], role, p, missing, rng)


def _bay_positions(
    width: float,
    bays: int,
    win_w: float,
    *,
    exclude_u: tuple[float, float] | None = None,
    extra_margin: float = 0.0,
) -> list[float]:
    if bays <= 0:
        return []
    margin = max(0.72, win_w * 0.5 + 0.42 + extra_margin)
    usable = width - 2.0 * margin
    if usable < 0.0:
        return []
    raw = [width * 0.5] if bays == 1 else [margin + usable * (i / (bays - 1)) for i in range(bays)]
    if exclude_u is None:
        return raw
    lo, hi = exclude_u
    return [u for u in raw if (u + win_w * 0.5 + 0.14 < lo) or (u - win_w * 0.5 - 0.14 > hi)]


def _add_rect_floor_walls(
    scene: SceneBuilder,
    p: BuildingParams,
    world: TaxonomyWorldSource,
    parent: str,
    prefix: str,
    width: float,
    depth: float,
    y0: float,
    floor_h: float,
    mat_name: str,
    *,
    is_ground: bool,
    missing: set[str],
    dmg_rng: SeededRNG,
    lit_rng: SeededRNG,
    door_u: float | None = None,
    has_shopfront: bool = False,
) -> tuple[list[str], Vec3 | None]:
    """Build four discrete wall-panel rigid bodies for one storey with recessed openings and attachments."""
    thick = p.massing.wall_thickness_m
    hw, hd = width * 0.5, depth * 0.5
    density = world.material(p.materials.wall if is_ground else p.materials.upper_wall).density_kg_m3
    detail = p.complexity
    wall_parts: list[str] = []
    door_anchor: Vec3 | None = None
    joined = p.massing.party_walls
    side_bays = 0 if joined else p.facade.side_bays
    sides: tuple[tuple[str, Facing, Vec3, float, int], ...] = (
        ("front", "pz", (-hw, y0, hd), width, p.facade.front_bays),
        ("back", "nz", (hw, y0, -hd), width, p.facade.front_bays),
        ("right", "px", (hw, y0, hd), depth, side_bays),
        ("left", "nx", (-hw, y0, -hd), depth, side_bays),
    )
    for label, facing, origin, span, bays in sides:
        part_name = f"{prefix}_wall_{label}"
        u_dir, v_dir, n_dir = wall_frame(origin, facing)
        scene.add_part(
            part_name,
            parent=parent,
            mass=100.0,
            origin=wall_point(origin, u_dir, v_dir, n_dir, span * 0.5, floor_h * 0.5, 0.0),
            role="wall",
            breakable=True,
            break_force=WALL_BREAK,
        )
        scene.add_joint(
            PhysicsJoint(
                f"{part_name}.joint",
                "fixed",
                parent,
                part_name,
                origin=wall_point(origin, u_dir, v_dir, n_dir, span * 0.5, 0.0, 0.0),
                break_force=WALL_BREAK,
            )
        )
        wall_parts.append(part_name)

        openings: list[Opening] = []
        win_specs: list[tuple[str, float, float, float, float, float]] = []
        exclude_u: tuple[float, float] | None = None
        win_w = p.facade.window_width_m
        win_h = min(p.facade.window_height_m, floor_h - 0.85)
        win_sill = 0.85 if is_ground else 0.78
        if win_sill + win_h > floor_h - 0.25:
            win_sill = max(0.35, floor_h - 0.25 - win_h)

        if label == "front" and is_ground and door_u is not None:
            dw, dh = p.entrance.width_m, min(p.entrance.height_m, floor_h - 0.28)
            exclude_u = (door_u - dw * 0.5, door_u + dw * 0.5)
            openings.append(
                Opening(door_u - dw * 0.5, 0.0, door_u + dw * 0.5, dh, arch_height=p.entrance.arch_height_m)
            )
            door_base = wall_point(origin, u_dir, v_dir, n_dir, door_u, 0.0, 0.0)
            door_anchor = door_base
            d_name = f"{prefix}_door"
            if not _drop_any(
                (d_name, f"{d_name}.leaf", f"{d_name}.leaf_L", f"{d_name}.leaf_R"), "door", p, missing, dmg_rng
            ):
                kit.add_panelled_door(
                    scene,
                    parent=part_name,
                    name=d_name,
                    bottom_center=door_base,
                    width=dw,
                    height=dh,
                    depth=thick,
                    facing=facing,
                    frame_mat="frame",
                    door_mat="door",
                    hardware_mat="metal",
                    style=p.entrance.style,
                    arch_height=p.entrance.arch_height_m,
                    fanlight=p.entrance.fanlight,
                    glass_mat="glass_lit" if lit_rng.chance(0.5) else "glass",
                    detail=detail,
                )

        if label == "front" and is_ground and has_shopfront and door_u is not None:
            # Tall display glazing beside the entrance on shopfront ground floors.
            left_span = (door_u - p.entrance.width_m * 0.5) - 0.55
            right_span = (span - (door_u + p.entrance.width_m * 0.5)) - 0.55
            for s_idx, (u0, u1) in enumerate(
                ((0.42, 0.42 + max(0.0, left_span - 0.1)), (span - 0.42 - max(0.0, right_span - 0.1), span - 0.42))
            ):
                if u1 - u0 >= 0.85:
                    y_lo, y_hi = 0.62, min(floor_h - 0.68, 2.55)
                    openings.append(Opening(u0, y_lo, u1, y_hi))
                    win_specs.append(
                        (f"{prefix}_shop_win_{s_idx}", (u0 + u1) * 0.5, (y_lo + y_hi) * 0.5, u1 - u0, y_hi - y_lo, 0.0)
                    )
        else:
            arch_h = win_w * 0.34 if p.facade.window_style in ("arched", "lancet") else 0.0
            shutter_pad = (
                win_w * 0.38 if (p.facade.shutters and not has_shopfront and label in ("front", "back")) else 0.0
            )
            for w_idx, u in enumerate(_bay_positions(span, bays, win_w, exclude_u=exclude_u, extra_margin=shutter_pad)):
                openings.append(
                    Opening(u - win_w * 0.5, win_sill, u + win_w * 0.5, win_sill + win_h, arch_height=arch_h)
                )
                win_specs.append((f"{prefix}_{label}_win_{w_idx}", u, win_sill + win_h * 0.5, win_w, win_h, arch_h))

        scene.mesh(part_name, mat_name).add_wall_with_openings(origin, span, floor_h, thick, openings, facing=facing)
        scene.estimate_part_mass(part_name, density, minimum=80.0)

        for w_name, uc, vc, ww, wh, ah in win_specs:
            w_center = wall_point(origin, u_dir, v_dir, n_dir, uc, vc, 0.0)
            is_lit = lit_rng.chance(p.facade.lit_ratio)
            is_shop_win = "shop_win" in w_name
            broken = _drop_any((w_name, f"{w_name}.glass"), "window_glass", p, missing, dmg_rng)
            shutters_on = (
                p.facade.shutters
                and not is_shop_win
                and label in ("front", "back")
                and not _should_drop(f"{w_name}.shutter", "shutter", p, missing, dmg_rng)
            )
            box_on = (
                p.facade.flower_boxes
                and not is_shop_win
                and label == "front"
                and not _should_drop(f"{w_name}.flower_box", "flower_box", p, missing, dmg_rng)
            )
            kit.add_framed_window(
                scene,
                parent=part_name,
                name=w_name,
                center=w_center,
                width=ww,
                height=wh,
                depth=thick,
                facing=facing,
                frame_mat="frame",
                glass_mat="glass_lit" if is_lit else "glass",
                sill_mat="trim",
                lintel_mat="trim",
                mullions_x=p.facade.mullions_x if not is_shop_win else 2,
                mullions_y=p.facade.mullions_y if not is_shop_win else 1,
                arch_height=ah,
                lintel=p.facade.lintel_style,
                shutters=shutters_on,
                shutter_mat="shutter",
                flower_box=box_on,
                foliage_mat="foliage",
                flower_mat="flower",
                detail=detail,
                damaged=broken,
            )

        # Half-timbering, quoins, belt courses, pilasters, shop fascia.
        at_neighbour = joined and label in ("left", "right")
        if detail >= 4 and p.detail.timber_frame and not (is_ground and has_shopfront) and not at_neighbour:
            kit.add_timber_frame(
                scene,
                part_name,
                "frame",
                origin,
                span,
                floor_h,
                facing=facing,
                beam_w=0.12,
                depth=0.045,
                studs=max(1, bays),
                diagonals=not is_ground,
            )
        if detail >= 3 and p.detail.quoins and label in ("front", "back"):
            qm = scene.mesh(part_name, "trim")
            courses = max(3, int(floor_h / 0.36))
            ch = floor_h / courses
            for k in range(courses):
                qw = 0.32 if k % 2 == 0 else 0.22
                past = 0.0 if joined else 0.02
                wall_box(qm, origin, facing, -past, qw, k * ch + 0.01, (k + 1) * ch - 0.01, -0.04, 0.045)
                wall_box(qm, origin, facing, span - qw, span + past, k * ch + 0.01, (k + 1) * ch - 0.01, -0.04, 0.045)
        if detail >= 3 and p.detail.belt_courses and not is_ground and not at_neighbour:
            past = 0.0 if joined else 0.05
            wall_box(
                scene.mesh(part_name, "trim"),
                origin,
                facing,
                -past,
                span + past,
                -0.08,
                0.08,
                -0.02,
                0.075,
                bevel=0.012 if detail >= 5 else 0.0,
            )
        if detail >= 4 and p.detail.pilasters and label == "front" and span >= 6.0:
            pil_count = max(2, bays + 1)
            for k in range(pil_count):
                pu = 0.25 + (span - 0.5) * (k / (pil_count - 1))
                if exclude_u and exclude_u[0] - 0.2 <= pu <= exclude_u[1] + 0.2:
                    continue
                wall_box(
                    scene.mesh(part_name, "trim"),
                    origin,
                    facing,
                    pu - 0.14,
                    pu + 0.14,
                    0.0,
                    floor_h,
                    -0.01,
                    0.11,
                    bevel=0.01,
                )
        if label == "front" and is_ground and p.facade.shop_fascia and detail >= 2:
            wall_box(
                scene.mesh(part_name, "sign_board"),
                origin,
                facing,
                0.18,
                span - 0.18,
                floor_h - 0.62,
                floor_h - 0.14,
                0.0,
                0.14,
                bevel=0.01,
            )
            wall_box(
                scene.mesh(part_name, "trim"),
                origin,
                facing,
                0.14,
                span - 0.14,
                floor_h - 0.16,
                floor_h - 0.06,
                0.0,
                0.18,
                bevel=0.01,
            )
    return wall_parts, door_anchor


def _add_gable_walls_and_roof(
    scene: SceneBuilder,
    p: BuildingParams,
    parent: str,
    width: float,
    depth: float,
    y_eave: float,
    missing: set[str],
    dmg_rng: SeededRNG,
) -> tuple[RoofGeometry, list[str]]:
    """Build gable walls, modular roof slopes, ridge cap, gutters, and optional flat parapet."""
    r = p.roof
    hw, hd = width * 0.5, depth * 0.5
    thick = p.massing.wall_thickness_m
    span_half = hd if r.axis == "x" else hw
    ridge_h = 0.0 if r.style == "flat" else max(0.75, span_half * math.tan(math.radians(max(12.0, r.pitch_deg))))
    detail = p.complexity
    joined = p.massing.party_walls
    past = 0.0 if joined else r.overhang_m  # how far the roof reaches over each side wall
    roof_parts: list[str] = []

    fallback_style: RoofStyle = (
        r.style if r.style in ("gable", "hip", "gambrel", "mansard", "shed", "pyramid") else "gable"
    )
    # Check roof removal before constructing flat, conical, dome, or pitched geometry.
    if _should_drop("roof_main", "roof_slope", p, missing, dmg_rng):
        return RoofGeometry(
            y_eave, y_eave + ridge_h, hw, hd, math.atan2(ridge_h, max(span_half, 0.1)), fallback_style, r.axis
        ), []

    roof_node = "roof_main"
    scene.add_part(
        roof_node,
        parent=parent,
        mass=850.0,
        origin=(0.0, y_eave + ridge_h * 0.4, 0.0),
        role="roof",
        breakable=True,
        break_force=ROOF_BREAK,
    )
    scene.add_joint(
        PhysicsJoint("roof_main.joint", "fixed", parent, roof_node, origin=(0.0, y_eave, 0.0), break_force=ROOF_BREAK)
    )
    roof_parts.append(roof_node)

    if r.style == "flat":
        scene.mesh(roof_node, "roof").add_box(
            (0.0, y_eave + 0.12, 0.0), (width + (0.0 if joined else 0.18), 0.24, depth + 0.18)
        )
        if r.parapet:
            ph = r.parapet_height_m
            tm = scene.mesh(roof_node, "trim")
            tm.add_box((0.0, y_eave + 0.24 + ph * 0.5, hd - 0.12), (width + (0.0 if joined else 0.2), ph, 0.24))
            tm.add_box((0.0, y_eave + 0.24 + ph * 0.5, -hd + 0.12), (width + (0.0 if joined else 0.2), ph, 0.24))
            tm.add_box((hw - 0.12, y_eave + 0.24 + ph * 0.5, 0.0), (0.24, ph, depth + 0.2))
            tm.add_box((-hw + 0.12, y_eave + 0.24 + ph * 0.5, 0.0), (0.24, ph, depth + 0.2))
        return RoofGeometry(y_eave, y_eave + 0.24, hw, hd, 0.0, "gable", r.axis), roof_parts

    if r.style == "conical":
        rad = math.hypot(hw, hd) + r.overhang_m
        cone_h = max(1.4, span_half * math.tan(math.radians(max(24.0, r.pitch_deg))))
        rm = scene.mesh(roof_node, "roof")
        rm.add_cylinder((0.0, y_eave + 0.09, 0.0), rad, rad, 0.18, segments=16)
        rm.add_cone((0.0, y_eave + 0.18 + cone_h * 0.5, 0.0), rad, cone_h, segments=16)
        return RoofGeometry(
            y_eave, y_eave + 0.18 + cone_h, hw, hd, math.atan2(cone_h, max(rad, 0.1)), "pyramid", r.axis
        ), roof_parts

    if r.style == "dome":
        rad = max(hw, hd) + r.overhang_m * 0.5
        dome_h = max(1.2, rad * 0.85)
        rm = scene.mesh(roof_node, "roof")
        rm.add_box((0.0, y_eave + 0.09, 0.0), (width + 0.2, 0.18, depth + 0.2))
        rm.add_dome((0.0, y_eave + 0.18, 0.0), rad, dome_h, segments=16, rings=8)
        return RoofGeometry(y_eave, y_eave + 0.18 + dome_h, hw, hd, 0.6, "pyramid", r.axis), roof_parts

    roof_style = roof_style_for(r.style)

    rg = scene.mesh(roof_node, "roof").add_roof(
        width,
        depth,
        y_eave,
        ridge_h,
        style=roof_style,
        axis=r.axis,
        overhang_x=past,
        overhang_z=r.overhang_m,
        thickness=r.thickness_m,
    )

    # Flush gable end walls matching exact roof profile.
    if roof_style in ("gable", "gambrel"):
        gm = scene.mesh(parent, "upper_wall")
        if r.axis == "x":
            if roof_style == "gable":
                tri_zy: list[Vec2] = [(-hd, y_eave), (hd, y_eave), (0.0, y_eave + ridge_h)]
            else:
                kz, ky = hd * 0.48, y_eave + ridge_h * 0.66
                tri_zy = [(-hd, y_eave), (hd, y_eave), (kz, ky), (0.0, y_eave + ridge_h), (-kz, ky)]
            gm.add_extruded_zy(tri_zy, hw - thick, hw)
            gm.add_extruded_zy(tri_zy, -hw, -hw + thick)
        else:
            if roof_style == "gable":
                tri_xy: list[Vec2] = [(-hw, y_eave), (hw, y_eave), (0.0, y_eave + ridge_h)]
            else:
                kx, ky = hw * 0.48, y_eave + ridge_h * 0.66
                tri_xy = [(-hw, y_eave), (hw, y_eave), (kx, ky), (0.0, y_eave + ridge_h), (-kx, ky)]
            gm.add_extruded_xy(tri_xy, hd - thick, hd)
            gm.add_extruded_xy(tri_xy, -hd, -hd + thick)
    elif roof_style == "shed":
        gm = scene.mesh(parent, "upper_wall")
        y_back = max(y_eave + 0.05, rg.height_at(0.0, -hd) - 0.05)
        y_front = max(y_eave, rg.height_at(0.0, hd) - 0.05)
        shed_zy: list[Vec2] = (
            [(-hd, y_eave), (hd, y_eave), (hd, y_front), (-hd, y_back)]
            if y_front > y_eave + 0.02
            else [(-hd, y_eave), (hd, y_eave), (-hd, y_back)]
        )
        gm.add_extruded_zy(shed_zy, hw - thick, hw)
        gm.add_extruded_zy(shed_zy, -hw, -hw + thick)
        back_h = y_back - y_eave
        gm.add_box((0.0, y_eave + back_h * 0.5, -hd + thick * 0.5), (width, back_h, thick))

    if detail >= 3 and rg.ridge_half_len > 0.1:
        rc = scene.mesh(roof_node, "trim")
        ridge_len = rg.ridge_half_len * 2.0
        rc.add_cylinder((0.0, rg.ridge_y + 0.04, 0.0), 0.09, 0.09, ridge_len, axis=rg.axis, segments=8)
        if detail >= 4 and r.ridge_cresting and rg.ridge_half_len >= 0.6:
            span_lo = -rg.ridge_half_len + 0.25
            span_hi = rg.ridge_half_len - 0.25
            steps = max(2, int((span_hi - span_lo) / 0.8) + 1)
            for k in range(steps):
                pos_r = span_lo + (span_hi - span_lo) * (k / max(1, steps - 1))
                c_pos: Vec3 = (pos_r, rg.ridge_y + 0.22, 0.0) if rg.axis == "x" else (0.0, rg.ridge_y + 0.22, pos_r)
                scene.mesh(roof_node, "metal").add_cone(c_pos, 0.05, 0.26, segments=6)

    if detail >= 4 and p.detail.gutters and roof_style != "pyramid":
        g_node = "gutters"
        scene.add_part(
            g_node,
            parent=roof_node,
            mass=18.0,
            origin=(0.0, y_eave, hd + r.overhang_m),
            role="gutter",
            breakable=True,
            break_force=260.0,
        )
        scene.add_joint(
            PhysicsJoint(
                "gutters.joint", "fixed", roof_node, g_node, origin=(0.0, y_eave, hd + r.overhang_m), break_force=260.0
            )
        )
        gm = scene.mesh(g_node, "metal")
        gm.add_cylinder((0.0, y_eave - 0.03, hd + r.overhang_m), 0.055, 0.055, width + past * 2.0, axis="x", segments=8)
        gm.add_cylinder(
            (0.0, y_eave - 0.03, -hd - r.overhang_m), 0.055, 0.055, width + past * 2.0, axis="x", segments=8
        )
        gm.add_tube(
            [
                (hw - 0.06, y_eave - 0.05, hd + r.overhang_m),
                (hw - 0.06, y_eave - 0.35, hd + 0.06),
                (hw - 0.06, 0.08, hd + 0.06),
            ],
            0.04,
            segments=6,
        )

    if detail >= 4 and p.detail.cornice:
        cm = scene.mesh(parent, "trim")
        cm.add_beveled_box((0.0, y_eave - 0.06, 0.0), (width + (0.0 if joined else 0.36), 0.16, depth + 0.36), 0.025)

    return rg, roof_parts


def _add_landmark_clock_tower(
    scene: SceneBuilder, p: BuildingParams, root: str, missing: set[str], dmg_rng: SeededRNG
) -> tuple[Vec3, Vec3 | None]:
    w, d = p.massing.width_m, p.massing.depth_m
    hw, hd = w * 0.5, d * 0.5
    fh = p.massing.foundation_height_m
    shaft_h = max(10.5, p.massing.floors * 2.8)
    detail = p.complexity

    scene.mesh(root, "foundation").add_beveled_box((0.0, fh * 0.5, 0.0), (w + 0.8, fh, d + 0.8), 0.05)
    if _should_drop("tower_shaft", "wall", p, missing, dmg_rng):
        return (0.0, fh, hd), None
    shaft = scene.add_part("tower_shaft", parent=root, mass=18000.0, origin=(0.0, fh + shaft_h * 0.5, 0.0), role="wall")
    scene.add_joint(PhysicsJoint("tower_shaft.joint", "fixed", root, shaft, origin=(0.0, fh, 0.0)))
    scene.mesh(shaft, "wall").add_box((0.0, fh + shaft_h * 0.5, 0.0), (w, shaft_h, d))

    # Quoins and belt courses along shaft.
    if detail >= 2:
        for belt_y in (fh + 3.4, fh + shaft_h - 3.6, fh + shaft_h):
            scene.mesh(shaft, "trim").add_beveled_box((0.0, belt_y, 0.0), (w + 0.42, 0.24, d + 0.42), 0.03)
    if detail >= 3:
        qm = scene.mesh(shaft, "trim")
        for sx in (-hw, hw):
            for sz in (-hd, hd):
                for k in range(int(shaft_h / 0.55)):
                    qw = 0.44 if k % 2 == 0 else 0.30
                    qm.add_box((sx, fh + 0.27 + k * 0.55, sz), (qw, 0.46, qw))

    # Entrance door and lower lancets mounted proud of the solid shaft with stone portal surround.
    scene.mesh(shaft, "trim").add_beveled_box((0.0, fh + 1.375, hd + 0.06), (1.65, 2.75, 0.12), 0.025)
    door_base = (0.0, fh, hd + 0.19)
    if not _drop_any(
        ("tower_door", "tower_door.leaf", "tower_door.leaf_L", "tower_door.leaf_R"), "door", p, missing, dmg_rng
    ):
        kit.add_panelled_door(
            scene,
            parent=shaft,
            name="tower_door",
            bottom_center=door_base,
            width=1.25,
            height=2.45,
            depth=0.14,
            facing="pz",
            frame_mat="trim",
            door_mat="door",
            hardware_mat="metal",
            style="arched",
            arch_height=0.45,
            detail=detail,
        )
    if p.entrance.steps > 0 and fh > 0.05:
        scene.mesh(root, "trim").add_stairs((0.0, 0.0, hd + 0.16), 2.1, fh, 0.75, p.entrance.steps, facing="pz")
    slit_faces: tuple[tuple[Facing, Vec3], ...] = (
        ("pz", (0.0, fh + 5.6, hd + 0.09)),
        ("nz", (0.0, fh + 5.6, -hd - 0.09)),
        ("px", (hw + 0.09, fh + 5.6, 0.0)),
        ("nx", (-hw - 0.09, fh + 5.6, 0.0)),
    )
    for facing, pos in slit_faces:
        s_name = f"slit_{facing}"
        if s_name in missing:
            continue
        kit.add_framed_window(
            scene,
            parent=shaft,
            name=s_name,
            center=pos,
            width=0.82,
            height=1.85,
            depth=0.14,
            facing=facing,
            frame_mat="trim",
            glass_mat="glass_lit",
            mullions_x=1,
            mullions_y=2,
            arch_height=0.3,
            detail=min(detail, 3),
            damaged=_drop_any((s_name, f"{s_name}.glass"), "window_glass", p, missing, dmg_rng),
        )

    # 4-sided clock stage with spinning hour and minute hands.
    clock_y = fh + shaft_h - 1.75
    clock_r = min(w, d) * 0.35
    clock_anchor = (0.0, clock_y, hd + 0.06)
    clock_faces: tuple[tuple[Facing, Vec3], ...] = (
        ("pz", (0.0, clock_y, hd + 0.05)),
        ("nz", (0.0, clock_y, -hd - 0.05)),
        ("px", (hw + 0.05, clock_y, 0.0)),
        ("nx", (-hw - 0.05, clock_y, 0.0)),
    )
    for facing, pos in clock_faces:
        c_name = f"clock_{facing}"
        if _drop_any((c_name, f"{c_name}.hour_hand", f"{c_name}.minute_hand"), "clock", p, missing, dmg_rng):
            continue
        kit.add_clock_face(
            scene,
            parent=shaft,
            name=c_name,
            center=pos,
            radius=clock_r,
            facing=facing,
            rim_mat="metal",
            face_mat="dial",
            hand_mat="clock_hand",
            hour=p.detail.clock_hour,
            minute=p.detail.clock_minute,
        )

    # Open pillared belfry + hinged bell + spire.
    belfry_y = fh + shaft_h
    belfry_h = 2.4
    if _should_drop("belfry", "belfry", p, missing, dmg_rng):
        return door_base, clock_anchor
    belfry = scene.add_part(
        "belfry",
        parent=shaft,
        mass=1800.0,
        origin=(0.0, belfry_y, 0.0),
        role="belfry",
        breakable=True,
        break_force=ROOF_BREAK,
    )
    scene.add_joint(
        PhysicsJoint("belfry.joint", "fixed", shaft, belfry, origin=(0.0, belfry_y, 0.0), break_force=ROOF_BREAK)
    )
    for sx in (-hw + 0.35, hw - 0.35):
        for sz in (-hd + 0.35, hd - 0.35):
            kit.add_column(
                scene,
                node=belfry,
                base_center=(sx, belfry_y, sz),
                radius=0.22,
                height=belfry_h,
                mat="trim",
                detail=detail,
            )
    if not _should_drop("bell", "bell", p, missing, dmg_rng):
        bell = scene.add_part(
            "bell", parent=belfry, mass=320.0, origin=(0.0, belfry_y + belfry_h - 0.45, 0.0), role="bell"
        )
        scene.add_joint(
            PhysicsJoint(
                "bell.swing",
                "hinge",
                belfry,
                bell,
                origin=(0.0, belfry_y + belfry_h - 0.45, 0.0),
                axis=(1.0, 0.0, 0.0),
                lower=-0.7,
                upper=0.7,
            )
        )
        scene.mesh(bell, "metal").add_lathe(
            [(0.0, 0.0), (0.55, 0.0), (0.45, 0.25), (0.34, 0.65), (0.28, 0.92), (0.0, 0.98)],
            center=(0.0, belfry_y + belfry_h - 1.5, 0.0),
            segments=14,
        )

    if not _should_drop("spire", "spire", p, missing, dmg_rng):
        spire = scene.add_part(
            "spire",
            parent=belfry,
            mass=1200.0,
            origin=(0.0, belfry_y + belfry_h, 0.0),
            role="spire",
            breakable=True,
            break_force=2800.0,
        )
        scene.add_joint(
            PhysicsJoint(
                "spire.joint", "fixed", belfry, spire, origin=(0.0, belfry_y + belfry_h, 0.0), break_force=2800.0
            )
        )
        spire_h = 4.4
        scene.mesh(spire, "roof").add_roof(
            w, d, belfry_y + belfry_h, spire_h, style="pyramid", overhang_x=0.45, overhang_z=0.45
        )
        scene.mesh(spire, "metal").add_cylinder(
            (0.0, belfry_y + belfry_h + spire_h + 0.55, 0.0), 0.05, 0.02, 1.1, segments=8
        )
        scene.mesh(spire, "metal").add_sphere(
            (0.0, belfry_y + belfry_h + spire_h + 0.25, 0.0), 0.18, segments=10, rings=8
        )
    return door_base, clock_anchor


def _add_landmark_windmill(
    scene: SceneBuilder, p: BuildingParams, root: str, missing: set[str], dmg_rng: SeededRNG
) -> Vec3:
    r_bot = p.massing.width_m * 0.54
    r_top = r_bot * 0.58
    tower_h = max(8.5, p.massing.floors * 2.6)
    fh = p.massing.foundation_height_m
    scene.mesh(root, "foundation").add_cylinder(
        (0.0, fh * 0.5, 0.0), r_bot + 0.45, r_bot + 0.25, fh, segments=8, smooth=False
    )
    if _should_drop("tower_body", "wall", p, missing, dmg_rng):
        return (0.0, fh, r_bot)
    body = scene.add_part("tower_body", parent=root, mass=12000.0, origin=(0.0, fh + tower_h * 0.5, 0.0), role="wall")
    scene.add_joint(PhysicsJoint("tower_body.joint", "fixed", root, body, origin=(0.0, fh, 0.0)))
    scene.mesh(body, "wall").add_cylinder(
        (0.0, fh + tower_h * 0.5, 0.0), r_bot, r_top, tower_h, segments=8, smooth=False
    )

    # Protruding masonry entrance vestibule so the door leaf and glass sit cleanly outside the tapered octagon.
    vest_z = r_bot * 0.85
    scene.mesh(body, "wall").add_box((0.0, fh + 1.20, vest_z), (1.45, 2.40, 0.65))
    scene.mesh(body, "trim").add_beveled_box((0.0, fh + 2.44, vest_z), (1.58, 0.14, 0.78), 0.025)
    door_base = (0.0, fh, vest_z + 0.325 + 0.08)
    if not _drop_any(
        ("mill_door", "mill_door.leaf", "mill_door.leaf_L", "mill_door.leaf_R"), "door", p, missing, dmg_rng
    ):
        kit.add_panelled_door(
            scene,
            parent=body,
            name="mill_door",
            bottom_center=door_base,
            width=1.1,
            height=2.15,
            depth=0.14,
            facing="pz",
            frame_mat="trim",
            door_mat="door",
            hardware_mat="metal",
            style="arched",
            arch_height=0.32,
            detail=p.complexity,
        )
    for wy in (fh + 3.4, fh + 6.2):
        frac = (wy - fh) / tower_h
        rz = r_bot + (r_top - r_bot) * frac
        mw_name = f"mill_win_{int(wy)}"
        if mw_name in missing:
            continue
        scene.mesh(body, "trim").add_box((0.0, wy, rz * 0.96 + 0.02), (0.98, 1.26, 0.14))
        kit.add_framed_window(
            scene,
            parent=body,
            name=mw_name,
            center=(0.0, wy, rz * 0.96 + 0.155),
            width=0.82,
            height=1.1,
            depth=0.14,
            facing="pz",
            frame_mat="frame",
            glass_mat="glass_lit",
            detail=min(p.complexity, 3),
            damaged=_drop_any((mw_name, f"{mw_name}.glass"), "window_glass", p, missing, dmg_rng),
        )

    cap_y = fh + tower_h
    if _should_drop("windmill_cap", "roof", p, missing, dmg_rng):
        return door_base
    cap = scene.add_part("windmill_cap", parent=body, mass=1400.0, origin=(0.0, cap_y, 0.0), role="roof")
    scene.add_joint(
        PhysicsJoint("windmill_cap.spin", "spin", body, cap, origin=(0.0, cap_y, 0.0), axis=(0.0, 1.0, 0.0))
    )
    scene.mesh(cap, "roof").add_dome((0.0, cap_y - 0.1, 0.0), r_top + 0.35, r_top * 1.15, segments=12, rings=6)

    if _should_drop("windmill_sails", "windmill_sails", p, missing, dmg_rng):
        return door_base
    hub = (0.0, cap_y + r_top * 0.45, r_top + 0.38)
    sails = scene.add_part(
        "windmill_sails", parent=cap, mass=420.0, origin=hub, role="windmill_sails", breakable=True, break_force=1800.0
    )
    scene.add_joint(PhysicsJoint("windmill_sails.spin", "spin", cap, sails, origin=hub, axis=(0.0, 0.0, 1.0)))
    sm = scene.mesh(sails, "frame")
    cm = scene.mesh(sails, "sail_cloth")
    sm.add_cylinder(hub, 0.24, 0.24, 0.55, axis="z", segments=10)
    sail_len = max(4.2, tower_h * 0.54)
    for k in range(4):
        ang = k * math.pi * 0.5 + 0.35
        dx, dy = math.cos(ang), math.sin(ang)
        px, py = -dy, dx
        tip = (hub[0] + dx * sail_len, hub[1] + dy * sail_len, hub[2] + 0.16)
        sm.add_capsule((hub[0], hub[1], hub[2] + 0.16), tip, 0.08, 0.055, segments=6, rings=1)
        # Lattice bars and canvas panel offset to one side of each spar.
        for j in range(2, 7):
            t = j / 6.5
            bx, by = hub[0] + dx * sail_len * t, hub[1] + dy * sail_len * t
            sm.add_capsule(
                (bx, by, hub[2] + 0.16),
                (bx + px * 0.95, by + py * 0.95, hub[2] + 0.16),
                0.025,
                0.025,
                segments=4,
                rings=1,
            )
        p0 = (hub[0] + dx * sail_len * 0.28, hub[1] + dy * sail_len * 0.28, hub[2] + 0.18)
        p1 = (hub[0] + dx * sail_len * 0.96, hub[1] + dy * sail_len * 0.96, hub[2] + 0.18)
        p2 = (p1[0] + px * 0.88, p1[1] + py * 0.88, hub[2] + 0.18)
        p3 = (p0[0] + px * 0.88, p0[1] + py * 0.88, hub[2] + 0.18)
        cm.add_quad(p0, p1, p2, p3)
    return door_base


def _add_landmark_lighthouse(
    scene: SceneBuilder, p: BuildingParams, root: str, missing: set[str], dmg_rng: SeededRNG
) -> Vec3:
    r_bot = p.massing.width_m * 0.52
    r_top = r_bot * 0.62
    total_h = max(13.0, p.massing.floors * 3.0)
    fh = p.massing.foundation_height_m
    scene.mesh(root, "foundation").add_cylinder((0.0, fh * 0.5, 0.0), r_bot + 0.6, r_bot + 0.4, fh, segments=16)
    if _should_drop("lighthouse_shaft", "wall", p, missing, dmg_rng):
        return (0.0, fh, r_bot)
    shaft = scene.add_part(
        "lighthouse_shaft", parent=root, mass=24000.0, origin=(0.0, fh + total_h * 0.5, 0.0), role="wall"
    )
    scene.add_joint(PhysicsJoint("lighthouse_shaft.joint", "fixed", root, shaft, origin=(0.0, fh, 0.0)))
    bands = 5
    bh = total_h / bands
    for i in range(bands):
        rb = r_bot + (r_top - r_bot) * (i / bands)
        rt = r_bot + (r_top - r_bot) * ((i + 1) / bands)
        mat = "wall" if i % 2 == 0 else "lighthouse_stripe"
        scene.mesh(shaft, mat).add_cylinder((0.0, fh + bh * (i + 0.5), 0.0), rb, rt, bh + 0.02, segments=18)

    # Protruding masonry entrance vestibule so the door leaf sits cleanly outside the tapered cylinder.
    vest_z = r_bot * 0.88
    scene.mesh(shaft, "wall").add_box((0.0, fh + 1.17, vest_z), (1.36, 2.34, 0.60))
    scene.mesh(shaft, "trim").add_beveled_box((0.0, fh + 2.38, vest_z), (1.48, 0.14, 0.72), 0.025)
    door_base = (0.0, fh, vest_z + 0.30 + 0.08)
    if not _drop_any(("lh_door", "lh_door.leaf", "lh_door.leaf_L", "lh_door.leaf_R"), "door", p, missing, dmg_rng):
        kit.add_panelled_door(
            scene,
            parent=shaft,
            name="lh_door",
            bottom_center=door_base,
            width=1.02,
            height=2.1,
            depth=0.14,
            facing="pz",
            frame_mat="trim",
            door_mat="door",
            hardware_mat="metal",
            detail=p.complexity,
        )

    top_y = fh + total_h
    if _should_drop("gallery", "balcony", p, missing, dmg_rng):
        return door_base
    gallery = scene.add_part("gallery", parent=shaft, mass=1800.0, origin=(0.0, top_y, 0.0), role="balcony")
    scene.add_joint(PhysicsJoint("gallery.joint", "fixed", shaft, gallery, origin=(0.0, top_y, 0.0)))
    scene.mesh(gallery, "trim").add_cylinder((0.0, top_y + 0.16, 0.0), r_top + 0.55, r_top + 0.55, 0.34, segments=18)
    for k in range(12):
        a0 = 2.0 * math.pi * k / 12.0
        a1 = 2.0 * math.pi * (k + 1) / 12.0
        rg = r_top + 0.45
        p0 = (math.sin(a0) * rg, top_y + 0.33, math.cos(a0) * rg)
        p1 = (math.sin(a1) * rg, top_y + 0.33, math.cos(a1) * rg)
        scene.mesh(gallery, "metal").add_capsule(p0, (p0[0], p0[1] + 0.85, p0[2]), 0.03, segments=6, rings=1)
        scene.mesh(gallery, "metal").add_capsule(
            (p0[0], p0[1] + 0.85, p0[2]), (p1[0], p1[1] + 0.85, p1[2]), 0.035, segments=6, rings=1
        )

    room_h = 2.1
    scene.mesh(gallery, "glass_lit").add_cylinder(
        (0.0, top_y + 0.34 + room_h * 0.5, 0.0), r_top * 0.72, r_top * 0.72, room_h, segments=14
    )
    for k in range(6):
        ang = 2.0 * math.pi * k / 6.0
        scene.mesh(gallery, "metal").add_cylinder(
            (math.sin(ang) * r_top * 0.74, top_y + 0.34 + room_h * 0.5, math.cos(ang) * r_top * 0.74),
            0.04,
            0.04,
            room_h,
            segments=6,
        )
    dome_y = top_y + 0.34 + room_h
    scene.mesh(gallery, "roof").add_dome((0.0, dome_y, 0.0), r_top * 0.92, r_top * 0.95, segments=14, rings=7)
    scene.mesh(gallery, "metal").add_cylinder((0.0, dome_y + r_top * 0.95 + 0.45, 0.0), 0.04, 0.02, 0.9, segments=6)
    return door_base


def _add_landmark_castle(
    scene: SceneBuilder, p: BuildingParams, root: str, missing: set[str], dmg_rng: SeededRNG
) -> Vec3:
    w, d = p.massing.width_m, p.massing.depth_m
    hw, hd = w * 0.5, d * 0.5
    fh = p.massing.foundation_height_m
    keep_h = 8.8
    scene.mesh(root, "foundation").add_beveled_box((0.0, fh * 0.5, 0.0), (w + 1.2, fh, d + 1.2), 0.08)
    if _should_drop("keep", "wall", p, missing, dmg_rng):
        return (0.0, fh, hd)
    keep = scene.add_part("keep", parent=root, mass=42000.0, origin=(0.0, fh + keep_h * 0.5, 0.0), role="wall")
    scene.add_joint(PhysicsJoint("keep.joint", "fixed", root, keep, origin=(0.0, fh, 0.0)))
    scene.mesh(keep, "wall").add_box((0.0, fh + keep_h * 0.5, 0.0), (w, keep_h, d))

    # Crenellations around keep top.
    for x in (-hw + 0.6 + i * 1.15 for i in range(max(2, int(w / 1.15)))):
        if x < hw - 0.3:
            scene.mesh(keep, "trim").add_box((x, fh + keep_h + 0.42, hd - 0.2), (0.62, 0.84, 0.44))
            scene.mesh(keep, "trim").add_box((x, fh + keep_h + 0.42, -hd + 0.2), (0.62, 0.84, 0.44))
    for z in (-hd + 0.6 + i * 1.15 for i in range(max(2, int(d / 1.15)))):
        if z < hd - 0.3:
            scene.mesh(keep, "trim").add_box((hw - 0.2, fh + keep_h + 0.42, z), (0.44, 0.84, 0.62))
            scene.mesh(keep, "trim").add_box((-hw + 0.2, fh + keep_h + 0.42, z), (0.44, 0.84, 0.62))

    # Four cylindrical corner turrets with conical caps.
    tr = 1.45
    th = keep_h + 2.8
    for idx, (sx, sz) in enumerate(((-hw, hd), (hw, hd), (hw, -hd), (-hw, -hd))):
        t_node = f"turret_{idx + 1}"
        if _should_drop(t_node, "turret", p, missing, dmg_rng):
            continue
        scene.add_part(t_node, parent=keep, mass=9500.0, origin=(sx, fh + th * 0.5, sz), role="turret")
        scene.add_joint(PhysicsJoint(f"{t_node}.joint", "fixed", keep, t_node, origin=(sx, fh + keep_h * 0.5, sz)))
        scene.mesh(t_node, "wall").add_cylinder((sx, fh + th * 0.5, sz), tr, tr * 0.94, th, segments=14)
        scene.mesh(t_node, "trim").add_cylinder((sx, fh + th + 0.2, sz), tr * 1.1, tr * 1.1, 0.45, segments=14)
        if p.complexity >= 3:
            scene.mesh(t_node, "roof").add_cone((sx, fh + th + 0.42 + 1.9, sz), tr * 1.18, 3.8, segments=14)

    scene.mesh(keep, "trim").add_beveled_box((0.0, fh + 1.825, hd + 0.06), (2.8, 3.65, 0.12), 0.025)
    door_base = (0.0, fh, hd + 0.19)
    if not _drop_any(
        ("gate_door", "gate_door.leaf", "gate_door.leaf_L", "gate_door.leaf_R"), "door", p, missing, dmg_rng
    ):
        kit.add_panelled_door(
            scene,
            parent=keep,
            name="gate_door",
            bottom_center=door_base,
            width=2.3,
            height=3.2,
            depth=0.14,
            facing="pz",
            frame_mat="trim",
            door_mat="door",
            hardware_mat="metal",
            style="arched",
            arch_height=0.85,
            detail=p.complexity,
        )
    for ox in (-w * 0.24, 0.0, w * 0.24):
        kw_name = f"keep_win_{ox:+.1f}"
        if ox != 0.0 and kw_name not in missing:
            kit.add_framed_window(
                scene,
                parent=keep,
                name=kw_name,
                center=(ox, fh + keep_h * 0.68, hd + 0.10),
                width=0.72,
                height=1.5,
                depth=0.14,
                facing="pz",
                frame_mat="trim",
                glass_mat="glass_lit",
                arch_height=0.28,
                detail=min(p.complexity, 3),
                damaged=_drop_any((kw_name, f"{kw_name}.glass"), "window_glass", p, missing, dmg_rng),
            )
    return door_base


def _add_landmark_bandstand(
    scene: SceneBuilder, p: BuildingParams, root: str, missing: set[str], dmg_rng: SeededRNG
) -> Vec3:
    r = p.massing.width_m * 0.5
    ph = 0.85
    ch = 3.2
    scene.mesh(root, "foundation").add_cylinder((0.0, ph * 0.5, 0.0), r + 0.25, r + 0.15, ph, segments=8, smooth=False)
    scene.mesh(root, "trim").add_stairs((0.0, 0.0, r + 0.1), 1.9, ph, 1.0, 4, facing="pz")
    pts = [
        (math.sin(2.0 * math.pi * i / 8.0) * (r - 0.22), ph, math.cos(2.0 * math.pi * i / 8.0) * (r - 0.22))
        for i in range(8)
    ]
    for i, pt in enumerate(pts):
        kit.add_column(
            scene,
            node=root,
            base_center=pt,
            radius=0.12,
            height=ch,
            mat="metal",
            capital_mat="trim",
            detail=p.complexity,
        )
        if i != 0 and i != 7:
            kit.add_balustrade(
                scene,
                node=root,
                p0=pt,
                p1=pts[(i + 1) % 8],
                height=0.88,
                rail_mat="metal",
                post_mat="trim",
                detail=p.complexity,
            )
    if not _should_drop("bandstand_roof", "roof", p, missing, dmg_rng):
        roof = scene.add_part(
            "bandstand_roof",
            parent=root,
            mass=680.0,
            origin=(0.0, ph + ch, 0.0),
            role="roof",
            breakable=True,
            break_force=ROOF_BREAK,
        )
        scene.add_joint(
            PhysicsJoint(
                "bandstand_roof.joint", "fixed", root, roof, origin=(0.0, ph + ch, 0.0), break_force=ROOF_BREAK
            )
        )
        scene.mesh(roof, "roof").add_cone((0.0, ph + ch + 1.15, 0.0), r + 0.45, 2.3, segments=8, smooth=False)
        scene.mesh(roof, "metal").add_cylinder((0.0, ph + ch + 2.55, 0.0), 0.06, 0.02, 0.85, segments=6)
    return (0.0, ph, r)


def _add_landmark_market_stall(
    scene: SceneBuilder, p: BuildingParams, root: str, missing: set[str], dmg_rng: SeededRNG
) -> Vec3:
    w, d = p.massing.width_m, p.massing.depth_m
    hw, hd = w * 0.5, d * 0.5
    h = 2.65
    for sx in (-hw + 0.14, hw - 0.14):
        for sz in (-hd + 0.14, hd - 0.14):
            post_h = h if sz < 0 else h - 0.42
            scene.mesh(root, "frame").add_box((sx, post_h * 0.5, sz), (0.14, post_h, 0.14))
    if not _should_drop("stall_counter", "counter", p, missing, dmg_rng):
        kit.add_counter(
            scene,
            parent=root,
            name="stall_counter",
            base_center=(0.0, 0.0, hd * 0.25),
            width=w - 0.2,
            depth=d * 0.52,
            height=0.95,
            front_mats=("door",),
            top_mat="trim",
        )
        if not _should_drop("stall_crate_1", "prop", p, missing, dmg_rng):
            kit.add_crate(
                scene,
                parent=root,
                name="stall_crate_1",
                base_center=(-hw * 0.52, 0.96, hd * 0.25),
                size=(0.55, 0.36, 0.48),
                wood_mat="frame",
                trim_mat="door",
            )
        if not _should_drop("stall_crate_2", "prop", p, missing, dmg_rng):
            kit.add_crate(
                scene,
                parent=root,
                name="stall_crate_2",
                base_center=(hw * 0.48, 0.96, hd * 0.25),
                size=(0.55, 0.36, 0.48),
                wood_mat="frame",
                trim_mat="door",
            )
    if not _should_drop("stall_canopy", "awning", p, missing, dmg_rng):
        kit.add_awning(
            scene,
            parent=root,
            name="stall_canopy",
            origin=(0.0, h + 0.05, -hd),
            width=w + 0.38,
            depth=d + 0.65,
            drop=0.58,
            facing="pz",
            mat_a="awning_a",
            mat_b="awning_b",
            stripes=p.facade.awning_stripes,
            detail=p.complexity,
        )
    return (0.0, 0.0, hd)


def _add_landmark_church(
    scene: SceneBuilder,
    p: BuildingParams,
    world: TaxonomyWorldSource,
    root: str,
    missing: set[str],
    dmg_rng: SeededRNG,
    lit_rng: SeededRNG,
) -> tuple[Vec3, Vec3 | None]:
    w, d = p.massing.width_m, p.massing.depth_m
    hw, hd = w * 0.5, d * 0.5
    fh = p.massing.foundation_height_m
    nave_h = 6.2
    scene.mesh(root, "foundation").add_beveled_box((0.0, fh * 0.5, 0.0), (w + 0.7, fh, d + 0.7), 0.06)
    _add_rect_floor_walls(
        scene,
        p,
        world,
        root,
        "nave",
        w,
        d,
        fh,
        nave_h,
        "wall",
        is_ground=True,
        missing=missing,
        dmg_rng=dmg_rng,
        lit_rng=lit_rng,
        door_u=None,
        has_shopfront=False,
    )
    # Buttresses along nave sides.
    if p.complexity >= 3:
        for sz in (-hd + 1.8 + k * 3.0 for k in range(max(2, int((d - 2.0) / 3.0)))):
            for side in (-1.0, 1.0):
                scene.mesh(root, "trim").add_beveled_box(
                    (side * (hw + 0.32), fh + nave_h * 0.42, sz), (0.64, nave_h * 0.84, 0.65), 0.04
                )
    # Steep nave roof.
    _add_gable_walls_and_roof(
        scene,
        p.model_copy(update={"roof": p.roof.model_copy(update={"style": "gable", "axis": "z", "pitch_deg": 48.0})}),
        root,
        w,
        d,
        fh + nave_h,
        missing,
        dmg_rng,
    )
    # Square tower rising above front bay + slender copper/slate spire.
    tw = min(4.2, w * 0.46)
    tower_h = 11.5
    if _should_drop("church_tower", "tower", p, missing, dmg_rng):
        return (0.0, fh, hd), None
    tower = scene.add_part(
        "church_tower", parent=root, mass=22000.0, origin=(0.0, fh + tower_h * 0.5, hd - tw * 0.48), role="tower"
    )
    scene.add_joint(PhysicsJoint("church_tower.joint", "fixed", root, tower, origin=(0.0, fh, hd - tw * 0.48)))
    scene.mesh(tower, "wall").add_box((0.0, fh + tower_h * 0.5, hd - tw * 0.48), (tw, tower_h, tw))
    scene.mesh(tower, "trim").add_beveled_box((0.0, fh + tower_h, hd - tw * 0.48), (tw + 0.45, 0.35, tw + 0.45), 0.04)
    # Stone portal + arched church door mounted proud on the front face of the tower.
    scene.mesh(tower, "trim").add_beveled_box((0.0, fh + 1.475, hd + tw * 0.02 + 0.06), (1.85, 2.95, 0.12), 0.025)
    door_anchor: Vec3 = (0.0, fh, hd + tw * 0.02 + 0.19)
    if not _drop_any(
        ("church_door", "church_door.leaf", "church_door.leaf_L", "church_door.leaf_R"), "door", p, missing, dmg_rng
    ):
        kit.add_panelled_door(
            scene,
            parent=tower,
            name="church_door",
            bottom_center=door_anchor,
            width=1.42,
            height=2.65,
            depth=0.14,
            facing="pz",
            frame_mat="trim",
            door_mat="door",
            hardware_mat="metal",
            style="arched",
            arch_height=0.52,
            detail=p.complexity,
        )
    clock_c = (0.0, fh + tower_h - 1.5, hd + tw * 0.02 + 0.03)
    if not _drop_any(
        ("church_clock", "church_clock.hour_hand", "church_clock.minute_hand"), "clock", p, missing, dmg_rng
    ):
        kit.add_clock_face(
            scene,
            parent=tower,
            name="church_clock",
            center=clock_c,
            radius=0.95,
            facing="pz",
            rim_mat="metal",
            face_mat="dial",
            hand_mat="clock_hand",
            hour=p.detail.clock_hour,
            minute=p.detail.clock_minute,
        )
    if not _should_drop("church_spire", "spire", p, missing, dmg_rng):
        spire = scene.add_part(
            "church_spire",
            parent=tower,
            mass=1800.0,
            origin=(0.0, fh + tower_h, hd - tw * 0.48),
            role="spire",
            breakable=True,
            break_force=3200.0,
        )
        scene.add_joint(
            PhysicsJoint(
                "church_spire.joint",
                "fixed",
                tower,
                spire,
                origin=(0.0, fh + tower_h, hd - tw * 0.48),
                break_force=3200.0,
            )
        )
        scene.mesh(spire, "roof").add_cone(
            (0.0, fh + tower_h + 4.4, hd - tw * 0.48), tw * 0.56, 8.8, segments=8, smooth=False
        )
        scene.mesh(spire, "metal").add_cylinder((0.0, fh + tower_h + 9.2, hd - tw * 0.48), 0.06, 0.02, 1.4, segments=6)
    return door_anchor or (0.0, fh, hd), clock_c


def generate_building(
    params: BuildingParams,
    *,
    world: TaxonomyWorldSource | None = None,
    include_move_clip: bool = False,
    texture_size: int | None = None,
    centre_on_walls: bool = False,
) -> GeneratedBuilding:
    """Generate a complete multi-part, physics-enabled procedural 3D building GLB + manifest.

    It stands with the middle of all it has at 0, steps and barrels included; with `centre_on_walls`, the middle of its
    walls, for a building that must sit exactly over rooms."""
    src = world or TaxonomyWorldSource()
    scene = SceneBuilder()
    _define_materials(scene, params, src)

    missing, dmg_rng = _damage_flags(params)
    lit_rng = SeededRNG(params.seed * 101 + 7)
    btype = params.building_type
    detail = params.complexity
    w, d = params.massing.width_m, params.massing.depth_m
    hw, hd = w * 0.5, d * 0.5
    fh = params.massing.foundation_height_m

    root = scene.add_part("foundation", mass=0.0, role="foundation")
    smoke_anchors: list[Vec3] = []
    sign_anchor: Vec3 | None = None
    clock_anchor: Vec3 | None = None

    if btype == "clock_tower":
        door_anchor, clock_anchor = _add_landmark_clock_tower(scene, params, root, missing, dmg_rng)
    elif btype == "windmill":
        door_anchor = _add_landmark_windmill(scene, params, root, missing, dmg_rng)
    elif btype == "lighthouse":
        door_anchor = _add_landmark_lighthouse(scene, params, root, missing, dmg_rng)
    elif btype == "castle":
        door_anchor = _add_landmark_castle(scene, params, root, missing, dmg_rng)
    elif btype == "bandstand":
        door_anchor = _add_landmark_bandstand(scene, params, root, missing, dmg_rng)
    elif btype == "market_stall":
        door_anchor = _add_landmark_market_stall(scene, params, root, missing, dmg_rng)
    elif btype == "church":
        door_anchor, clock_anchor = _add_landmark_church(scene, params, src, root, missing, dmg_rng, lit_rng)
    else:
        if params.massing.footprint in ("octagon", "cylinder"):
            raise ValueError(f"Footprint {params.massing.footprint!r} is not supported for building type {btype!r}.")
        if fh > 0.02:
            scene.mesh(root, "foundation").add_beveled_box(
                (0.0, fh * 0.5, 0.0),
                (w + (0.0 if params.massing.party_walls else 0.36), fh, d + 0.36),
                0.04 if detail >= 3 else 0.0,
            )
        door_u = w * (0.5 + params.entrance.offset_ratio)
        y_cur = fh
        door_anchor = (door_u - hw, fh, hd)
        for floor_idx in range(params.massing.floors):
            is_gf = floor_idx == 0
            floor_h = params.massing.ground_floor_height_m if is_gf else params.massing.upper_floor_height_m
            mat_name = "wall" if is_gf else "upper_wall"
            _, got_door = _add_rect_floor_walls(
                scene,
                params,
                src,
                root,
                "ground" if is_gf else f"floor{floor_idx}",
                w,
                d,
                y_cur,
                floor_h,
                mat_name,
                is_ground=is_gf,
                missing=missing,
                dmg_rng=dmg_rng,
                lit_rng=lit_rng,
                door_u=door_u if is_gf else None,
                has_shopfront=is_gf and params.facade.shopfront,
            )
            if got_door is not None:
                door_anchor = got_door
            y_cur += floor_h

        # Optional L-shape or T-shape rear wing on larger houses/cottages/schools/inns.
        if params.massing.footprint in ("l_shape", "t_shape") and not _should_drop(
            "wing", "wing", params, missing, dmg_rng
        ):
            ww = round(w * params.massing.wing_ratio, 2)
            wd = round(d * 0.52, 2)
            wx = 0.0 if params.massing.footprint == "t_shape" else hw - ww * 0.5
            wz = -hd - wd * 0.45
            wing = scene.add_part(
                "wing",
                parent=root,
                mass=4200.0,
                origin=(wx, fh + params.massing.ground_floor_height_m * 0.5, wz),
                role="wing",
            )
            scene.add_joint(PhysicsJoint("wing.joint", "fixed", root, wing, origin=(wx, fh, -hd)))
            scene.mesh(wing, "foundation").add_box((wx, fh * 0.5, wz), (ww + 0.25, fh, wd + 0.25))
            scene.mesh(wing, "wall").add_box(
                (wx, fh + params.massing.ground_floor_height_m * 0.5, wz),
                (ww, params.massing.ground_floor_height_m, wd),
            )
            scene.mesh(wing, "roof").add_roof(
                ww,
                wd,
                fh + params.massing.ground_floor_height_m,
                1.35,
                style="gable",
                axis="z",
                overhang_x=0.25,
                overhang_z=0.25,
            )

        # Roof, dormers, chimneys.
        rg, roof_parts = _add_gable_walls_and_roof(scene, params, root, w, d, y_cur, missing, dmg_rng)
        if (
            detail >= 4
            and params.roof.dormer_count > 0
            and roof_parts
            and rg.axis == "x"
            and rg.style in ("gable", "gambrel", "mansard")
        ):
            d_w, d_h = 1.12, 1.05
            z_front = hd * 0.84
            base_y = max(y_cur + 0.14, rg.height_at(0.0, z_front) - 0.16)
            if rg.ridge_y >= base_y + d_h + d_w * 0.44 + 0.12:
                d_depth = min(
                    z_front - 0.06,
                    max(1.15, (base_y + d_h + d_w * 0.44 - rg.eave_y) / max(math.tan(rg.slope_rad), 0.35)),
                )
                n_d = params.roof.dormer_count
                for i in range(n_d):
                    if _should_drop(f"dormer_{i + 1}", "dormer", params, missing, dmg_rng):
                        continue
                    dx = 0.0 if n_d == 1 else (-w * 0.26 + w * 0.52 * (i / (n_d - 1)))
                    kit.add_roof_dormer(
                        scene,
                        parent="roof_main",
                        name=f"dormer_{i + 1}",
                        base_center=(dx, base_y, z_front),
                        width=d_w,
                        height=d_h,
                        depth=d_depth,
                        facing="pz",
                        wall_mat="upper_wall",
                        roof_mat="roof",
                        frame_mat="frame",
                        glass_mat="glass_lit" if lit_rng.chance(0.5) else "glass",
                        detail=detail,
                    )

        if detail >= 2 and params.detail.chimney_count > 0:
            n_chim = params.detail.chimney_count
            xs = (
                [hw * 0.52]
                if n_chim == 1
                else [-hw * 0.58 + (2.0 * hw * 0.58) * (i / (n_chim - 1)) for i in range(n_chim)]
            )
            if params.massing.party_walls:
                reach = hw - 0.47  # half the stack's cap
                xs = [min(max(x, -reach), reach) for x in xs]
            for idx, cx in enumerate(xs):
                if roof_parts:
                    cz = -hd * 0.22
                    c_base_y = y_cur - 0.35
                    c_h = max(1.4, rg.ridge_y - c_base_y + 0.72)
                else:
                    cz = -hd + 0.55
                    c_base_y = fh
                    c_h = (y_cur - fh) + 1.1
                pot_loss = 1 if _should_drop(f"chimney_{idx + 1}.pot", "chimney_pot", params, missing, dmg_rng) else 0
                _, smoke = kit.add_chimney_stack(
                    scene,
                    parent=root,
                    name=f"chimney_{idx + 1}",
                    base_center=(cx, c_base_y, cz),
                    width=0.78,
                    depth=0.66,
                    height=c_h,
                    stack_mat="wall" if params.materials.wall != "plaster" else "foundation",
                    cap_mat="trim",
                    pot_mat="pot",
                    pots=params.detail.chimney_pots,
                    detail=detail,
                    missing_pots=pot_loss,
                )
                smoke_anchors.append(smoke)

        # Entrance steps, porch, balcony, shop awning, hanging sign, theatre marquee, station canopy.
        if params.entrance.steps > 0 and fh > 0.05:
            step_w = max(1.5, params.entrance.width_m + 0.5)
            if params.massing.party_walls:
                step_w = min(step_w, w - 2.0 * abs(door_anchor[0]))
            scene.mesh(root, "trim").add_stairs(
                (door_anchor[0], 0.0, hd + 0.02),
                step_w,
                fh,
                0.28 * params.entrance.steps,
                params.entrance.steps,
                facing="pz",
            )

        if detail >= 3 and params.entrance.porch:
            pd = params.entrance.porch_depth_m
            pw = params.entrance.width_m + 0.85
            px = door_anchor[0]
            porch_node = "porch"
            scene.add_part(
                porch_node,
                parent=root,
                mass=220.0,
                origin=(px, fh + 2.4, hd + pd * 0.5),
                role="porch",
                breakable=True,
                break_force=1600.0,
            )
            scene.add_joint(
                PhysicsJoint("porch.joint", "fixed", root, porch_node, origin=(px, fh + 2.4, hd), break_force=1600.0)
            )
            scene.mesh(porch_node, "trim").add_box((px, fh * 0.5, hd + pd * 0.5), (pw, fh, pd))
            for ox in (-pw * 0.42, pw * 0.42):
                kit.add_column(
                    scene,
                    node=porch_node,
                    base_center=(px + ox, fh, hd + pd - 0.14),
                    radius=0.09,
                    height=2.38,
                    mat="frame",
                    capital_mat="trim",
                    detail=detail,
                )
            scene.mesh(porch_node, "roof").add_box(
                (px, fh + 2.44, hd + pd * 0.5), (porch_width(params.entrance.width_m), 0.16, pd + 0.25)
            )

        if detail >= 4 and params.detail.balcony and params.massing.floors >= 2:
            by = fh + params.massing.ground_floor_height_m
            bw = min(3.2, w * 0.52)
            bd = 0.95
            bal = scene.add_part(
                "balcony",
                parent=root,
                mass=260.0,
                origin=(0.0, by, hd + bd * 0.5),
                role="balcony",
                breakable=True,
                break_force=1900.0,
            )
            scene.add_joint(PhysicsJoint("balcony.joint", "fixed", root, bal, origin=(0.0, by, hd), break_force=1900.0))
            scene.mesh(bal, "trim").add_beveled_box((0.0, by, hd + bd * 0.5), (bw, 0.18, bd), 0.025)
            kit.add_balustrade(
                scene,
                node=bal,
                p0=(-bw * 0.46, by + 0.09, hd + bd - 0.08),
                p1=(bw * 0.46, by + 0.09, hd + bd - 0.08),
                height=0.88,
                rail_mat="metal",
                post_mat="metal",
                detail=detail,
            )
            kit.add_balustrade(
                scene,
                node=bal,
                p0=(-bw * 0.46, by + 0.09, hd + 0.05),
                p1=(-bw * 0.46, by + 0.09, hd + bd - 0.08),
                height=0.88,
                rail_mat="metal",
                post_mat="metal",
                detail=detail,
            )
            kit.add_balustrade(
                scene,
                node=bal,
                p0=(bw * 0.46, by + 0.09, hd + 0.05),
                p1=(bw * 0.46, by + 0.09, hd + bd - 0.08),
                height=0.88,
                rail_mat="metal",
                post_mat="metal",
                detail=detail,
            )

        if (
            detail >= 3
            and (params.facade.awning or btype in ("theatre", "station"))
            and not _should_drop("awning", "awning", params, missing, dmg_rng)
        ):
            aw_w = w - 0.5 if btype == "station" else min(w - 0.55, w * 0.86)
            aw_d = 1.65 if btype == "station" else 1.05
            aw_y = fh + params.massing.ground_floor_height_m - 0.55
            kit.add_awning(
                scene,
                parent=root,
                name="awning",
                origin=(0.0, aw_y, hd + 0.02),
                width=aw_w,
                depth=aw_d,
                drop=0.35 if btype == "theatre" else 0.48,
                facing="pz",
                mat_a="awning_a",
                mat_b="awning_b" if btype != "theatre" else "metal",
                stripes=params.facade.awning_stripes,
                bracket_mat="metal",
                detail=detail,
            )

        if (
            detail >= 3
            and params.facade.hanging_sign
            and not _should_drop("sign", "signboard", params, missing, dmg_rng)
        ):
            sx = min(hw - 0.45, door_anchor[0] + params.entrance.width_m * 0.8 + 0.45)
            sy = fh + 2.95
            sign_anchor = (sx, sy, hd)
            kit.add_hanging_sign(
                scene,
                parent=root,
                name="sign",
                mount_point=(sx, sy, hd + 0.02),
                width=0.68,
                height=0.46,
                facing="pz",
                bracket_mat="metal",
                board_mat="sign_board",
                trim_mat="metal",
            )

        if detail >= 3 and params.detail.wall_lanterns:
            for side_idx, lx in enumerate(
                (door_anchor[0] - params.entrance.width_m * 0.72, door_anchor[0] + params.entrance.width_m * 0.72)
            ):
                if abs(lx) < hw - 0.15:
                    kit.add_lantern(
                        scene,
                        parent=root,
                        name=f"lantern_{side_idx + 1}",
                        position=(lx, fh + 2.25, hd + 0.02),
                        metal_mat="metal",
                        glow_mat="glass_lit",
                        chain_len=0.06,
                        wall_mounted=True,
                        facing="pz",
                    )

        if btype in ("school", "station", "town_hall"):
            c_y = y_cur + 0.85 if btype == "school" else fh + params.massing.ground_floor_height_m + 1.1
            clock_anchor = (0.0, c_y, hd + 0.08)
            kit.add_clock_face(
                scene,
                parent=root,
                name="facade_clock",
                center=clock_anchor,
                radius=0.58,
                facing="pz",
                rim_mat="metal",
                face_mat="dial",
                hand_mat="clock_hand",
                hour=params.detail.clock_hour,
                minute=params.detail.clock_minute,
            )

        if btype in ("town_hall", "school") and detail >= 3 and roof_parts:
            cup = scene.add_part(
                "cupola",
                parent="roof_main",
                mass=480.0,
                origin=(0.0, rg.ridge_y, 0.0),
                role="cupola",
                breakable=True,
                break_force=1800.0,
            )
            scene.add_joint(
                PhysicsJoint(
                    "cupola.joint", "fixed", "roof_main", cup, origin=(0.0, rg.ridge_y, 0.0), break_force=1800.0
                )
            )
            scene.mesh(cup, "trim").add_cylinder(
                (0.0, rg.ridge_y + 0.55, 0.0), 0.78, 0.78, 1.1, segments=8, smooth=False
            )
            scene.mesh(cup, "roof").add_dome((0.0, rg.ridge_y + 1.05, 0.0), 0.84, 0.9, segments=12, rings=6)
            scene.mesh(cup, "metal").add_cylinder((0.0, rg.ridge_y + 2.25, 0.0), 0.04, 0.02, 0.65, segments=6)

        # Shopfront/storytelling props (reusing shared Potion Shop kit helpers!).
        if detail >= 4 and params.detail.props:
            if btype == "potion_shop":
                kit.add_potion_bottle(
                    scene,
                    parent=root,
                    name="window_potion_1",
                    base_center=(-hw * 0.56, fh + 0.72, hd - 0.08),
                    radius=0.14,
                    glass_mat="glass",
                    liquid_mat="potion_a",
                    cork_mat="door",
                )
                kit.add_potion_bottle(
                    scene,
                    parent=root,
                    name="window_potion_2",
                    base_center=(hw * 0.56, fh + 0.72, hd - 0.08),
                    radius=0.13,
                    glass_mat="glass",
                    liquid_mat="potion_b",
                    cork_mat="door",
                )
                kit.add_barrel(
                    scene,
                    parent=root,
                    name="front_barrel",
                    base_center=(-hw + 0.55, 0.0, hd + 0.55),
                    radius=0.30,
                    height=0.76,
                    wood_mat="door",
                    hoop_mat="metal",
                )
            elif btype in ("bakery", "inn", "cafe", "boathouse"):
                kit.add_barrel(
                    scene,
                    parent=root,
                    name="front_barrel",
                    base_center=(-hw + 0.55, 0.0, hd + 0.55),
                    radius=0.28,
                    height=0.72,
                    wood_mat="door",
                    hoop_mat="metal",
                )
            elif btype in ("shop", "corner_shop", "warehouse", "barn"):
                kit.add_crate(
                    scene,
                    parent=root,
                    name="front_crate",
                    base_center=(hw - 0.55, 0.0, hd + 0.55),
                    size=(0.55, 0.48, 0.55),
                    wood_mat="frame",
                    trim_mat="door",
                )

    # Everything above is laid out from the middle of the walls, so that is where 0 is already.
    dx, dy, dz = scene.ground_and_center(center_x=not centre_on_walls, center_z=not centre_on_walls)

    def shift(v: Vec3) -> Vec3:
        return (round(v[0] + dx, 4), round(v[1] + dy, 4), round(v[2] + dz, 4))

    low, high = scene.bounds()
    recolour = scene.recolour_parts(
        [
            ("walls", "wall", ("wall", "upper_wall"), True),
            ("roof", "roof", ("roof",), False),
            ("trim", "trim", ("trim", "foundation"), False),
            ("door", "door", ("door",), False),
            ("awning", "awning_a", ("awning_a",), False),
            ("shutter", "shutter", ("shutter",), False),
        ]
    )
    door_s = shift(door_anchor)
    stand = (door_s[0], 0.0, round(door_s[2] + 1.35, 4))
    anchors = BuildingAnchors(
        door=door_s,
        stand_spot=stand,
        smoke=tuple(shift(s) for s in smoke_anchors),
        sign=shift(sign_anchor) if sign_anchor else None,
        clock=shift(clock_anchor) if clock_anchor else None,
    )
    manifest = scene.part_manifest()
    glb = scene.to_glb(
        per_part_physics=True,
        include_move_clip=include_move_clip,
        scene_extras={
            "building_type": btype,
            "style_region": params.style_region,
            "complexity": params.complexity,
            "damage_level": params.damage.level,
            "part_count": len(manifest),
            "joint_count": len(scene.joints),
        },
    )
    if texture_size is not None:
        from etch.generators.street import bake_scene_procedural_textures

        mp = params.materials
        s = params.seed
        bake_map: dict[str, tuple[str, str, float | None, float | None, int]] = {
            "wall": (mp.wall, mp.wall_colour, src.material(mp.wall).roughness, src.material(mp.wall).metallic, s + 1),
            "upper_wall": (
                mp.upper_wall,
                mp.upper_wall_colour,
                src.material(mp.upper_wall).roughness,
                src.material(mp.upper_wall).metallic,
                s + 2,
            ),
            "roof": (mp.roof, mp.roof_colour, src.material(mp.roof).roughness, src.material(mp.roof).metallic, s + 3),
            "foundation": (
                mp.foundation,
                mp.foundation_colour,
                src.material(mp.foundation).roughness,
                src.material(mp.foundation).metallic,
                s + 4,
            ),
            "trim": (mp.trim, mp.trim_colour, src.material(mp.trim).roughness, src.material(mp.trim).metallic, s + 5),
            "door": (mp.door, mp.door_colour, src.material(mp.door).roughness, src.material(mp.door).metallic, s + 6),
            "frame": (
                mp.frame,
                mp.frame_colour,
                src.material(mp.frame).roughness,
                src.material(mp.frame).metallic,
                s + 7,
            ),
            "shutter": (
                mp.shutter,
                mp.shutter_colour,
                src.material(mp.shutter).roughness,
                src.material(mp.shutter).metallic,
                s + 8,
            ),
            "awning_a": (mp.awning, mp.awning_a_colour, 0.92, 0.0, s + 9),
            "awning_b": (mp.awning, mp.awning_b_colour, 0.92, 0.0, s + 10),
            "metal": (
                mp.metal,
                mp.accent_colour,
                src.material(mp.metal).roughness,
                src.material(mp.metal).metallic,
                s + 11,
            ),
            "pot": ("terracotta", "#b8583c", 0.82, 0.0, s + 12),
            "foliage": ("foliage", "#48743c", 0.9, 0.0, s + 13),
            "sail_cloth": ("cotton", "#f2ebd8", 0.92, 0.0, s + 14),
        }
        glb = bake_scene_procedural_textures(glb, bake_map, texture_size)
    return GeneratedBuilding(
        glb=glb,
        params=params,
        parts=recolour,
        physics_parts=manifest,
        anchors=anchors,
        width_m=round(high[0] - low[0], 3),
        height_m=round(high[1] - low[1], 3),
        depth_m=round(high[2] - low[2], 3),
        triangles=scene.triangle_count(),
        joint_count=len(scene.joints),
        nodes=scene.node_names,
        materials=scene.material_names,
    )
