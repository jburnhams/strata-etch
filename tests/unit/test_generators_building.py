from __future__ import annotations

import pytest
from strata_python import colours, materials
from strata_python.colours import read_glb
from strata_python.materials import Look
from strata_python.model3d import gltf
from strata_python.model3d.gltf import Glb

from etch.generators.building import generate_building
from etch.generators.building_params import (
    BUILDING_TYPES,
    DamageParams,
    modify_building_params,
    sample_building_params,
)
from etch.generators.curated import CURATED_BUILDINGS


def test_every_building_type_generates_a_valid_physics_glb() -> None:
    for idx, btype in enumerate(BUILDING_TYPES):
        params = sample_building_params(btype, seed=idx + 1, complexity=3)
        built = generate_building(params)
        assert built.triangles > 0
        assert built.width_m > 0.0
        assert built.height_m > 0.0
        assert built.depth_m > 0.0
        assert len(built.physics_parts) >= 1
        assert built.anchors.stand_spot[1] == 0.0

        doc, _ = read_glb(built.glb)
        assert "KHR_physics_rigid_bodies" in doc.get("extensionsUsed", [])
        colours.check_parts(built.parts)
        recoloured = colours.recolour_glb(built.glb, built.parts, {"walls": "#2255aa"})
        rdoc, _ = read_glb(recoloured)
        assert rdoc["materials"]

        slate = Look(name="slate", colour="#334455", metallic=0.0, roughness=0.8)
        if any(p.id == "roof" for p in built.parts):
            with_mat = materials.with_materials(built.glb, built.parts, {"roof": slate})
            mdoc, _ = read_glb(with_mat)
            assert any(m.get("name") == "slate" for m in mdoc["materials"])


def test_complexity_tiers_increase_detail_and_move_clip_exists() -> None:
    tris = []
    parts = []
    for tier in (1, 2, 3, 4, 5):
        params = sample_building_params("bakery", seed=42, complexity=tier)
        built = generate_building(params, include_move_clip=(tier == 5))
        tris.append(built.triangles)
        parts.append(len(built.physics_parts))
        if tier == 5:
            doc, _ = read_glb(built.glb)
            assert any(a.get("name") == "move" for a in doc.get("animations", []))
    assert tris[0] < tris[-1]
    assert parts[0] <= parts[-1]


def test_landmarks_expose_joints_and_anchors() -> None:
    clock = generate_building(sample_building_params("clock_tower", seed=101, complexity=5), include_move_clip=True)
    assert clock.anchors.clock is not None
    assert clock.joint_count >= 10
    cdoc, _ = read_glb(clock.glb)
    assert any(a.get("name") == "move" for a in cdoc.get("animations", []))
    assert any("bell" in p.name for p in clock.physics_parts)

    mill = generate_building(sample_building_params("windmill", seed=2323, complexity=5), include_move_clip=True)
    assert any("windmill_sails" in p.name for p in mill.physics_parts)
    assert mill.joint_count >= 3

    church = generate_building(sample_building_params("church", seed=2121, complexity=5))
    assert church.anchors.clock is not None

    lh = generate_building(sample_building_params("lighthouse", seed=2424, complexity=5))
    assert lh.height_m > 12.0

    castle = generate_building(sample_building_params("castle", seed=2525, complexity=5))
    assert any("turret" in p.name for p in castle.physics_parts)

    bandstand = generate_building(sample_building_params("bandstand", seed=1010, complexity=4))
    assert bandstand.triangles > 100

    stall = generate_building(sample_building_params("market_stall", seed=909, complexity=4))
    assert stall.triangles > 100


def test_dependencies_and_damage_modify_buildings_cleanly() -> None:
    base = sample_building_params("cottage", seed=1313, complexity=5)
    thatch = modify_building_params(base, {"materials": {"roof": "thatch"}, "roof": {"pitch_deg": 20.0}})
    assert thatch.roof.pitch_deg >= 46.0

    flat = modify_building_params(base, {"roof": {"style": "flat", "dormer_count": 3}})
    assert flat.roof.pitch_deg == 0.0
    assert flat.roof.dormer_count == 0
    assert flat.roof.parapet is True

    concrete = modify_building_params(base, {"materials": {"wall": "concrete"}, "detail": {"timber_frame": True}})
    assert concrete.detail.timber_frame is False

    tiny_door = modify_building_params(base, {"entrance": {"height_m": 2.0}, "massing": {"ground_floor_height_m": 2.3}})
    assert tiny_door.massing.ground_floor_height_m >= tiny_door.entrance.height_m + 0.35

    intact = generate_building(base)
    damaged_params = modify_building_params(
        base,
        {"damage": DamageParams(level=0.75, missing_parts=("roof_main", "awning"), seed=9).model_dump(mode="python")},
    )
    damaged = generate_building(damaged_params)
    assert damaged.triangles < intact.triangles
    # Dropped roof must not leave floating dormers attached to an empty roof_main node.
    assert not any("dormer" in p.name for p in damaged.physics_parts)

    # Also verify non-zero damage without explicitly missing roof_main keeps valid GLB.
    mid = generate_building(modify_building_params(base, {"damage": {"level": 0.45, "seed": 3}}))
    assert mid.triangles > 0

    slate_ov = modify_building_params(base, {"materials": {"roof": "slate"}})
    assert slate_ov.materials.roof_colour != base.materials.roof_colour


def test_coderabbit_building_regressions() -> None:
    from etch.generators.building_params import roof_style_for

    # #1: Unsupported pitched roof styles raise instead of silently becoming gable; dome/conical generate distinct shapes.
    with pytest.raises(ValueError, match="Unsupported pitched roof style"):
        roof_style_for("dome")
    with pytest.raises(ValueError, match="Unsupported pitched roof style"):
        roof_style_for("conical")
    house = sample_building_params("house", seed=7, complexity=4)
    house_dome = generate_building(modify_building_params(house, {"roof": {"style": "dome"}}))
    house_conical = generate_building(modify_building_params(house, {"roof": {"style": "conical"}}))
    house_gable = generate_building(modify_building_params(house, {"roof": {"style": "gable"}}))
    assert house_dome.triangles != house_gable.triangles
    assert house_conical.triangles != house_gable.triangles

    # #2: Door width respects horizontal offset_ratio; extreme offset on narrow wall raises.
    offset_house = modify_building_params(
        house, {"massing": {"width_m": 7.2}, "entrance": {"width_m": 3.4, "offset_ratio": 0.38}}
    )
    door_center_x = 7.2 * offset_house.entrance.offset_ratio
    assert abs(door_center_x) + offset_house.entrance.width_m * 0.5 <= 7.2 * 0.5 - 0.24
    with pytest.raises(ValueError, match="insufficient clearance"):
        modify_building_params(house, {"massing": {"width_m": 2.4}, "entrance": {"offset_ratio": 0.38}})

    # #3: Explicitly missing flat roof is dropped.
    flat_intact = generate_building(modify_building_params(house, {"roof": {"style": "flat"}}))
    flat_damaged = generate_building(
        modify_building_params(
            house,
            {"roof": {"style": "flat"}, "damage": {"missing_parts": ["roof_main"]}},
        )
    )
    assert not any(p.name == "roof_main" for p in flat_damaged.physics_parts)
    assert flat_damaged.triangles < flat_intact.triangles

    # #4: Landmark explicit part removal drops sails, bell, and church spire.
    mill = sample_building_params("windmill", seed=2323, complexity=4)
    mill_no_sails = generate_building(modify_building_params(mill, {"damage": {"missing_parts": ["windmill_sails"]}}))
    assert not any(p.name == "windmill_sails" for p in mill_no_sails.physics_parts)
    ct = sample_building_params("clock_tower", seed=101, complexity=4)
    ct_no_bell = generate_building(modify_building_params(ct, {"damage": {"missing_parts": ["bell"]}}))
    assert not any(p.name == "bell" for p in ct_no_bell.physics_parts)
    ch = sample_building_params("church", seed=2121, complexity=4)
    ch_no_spire = generate_building(modify_building_params(ch, {"damage": {"missing_parts": ["church_spire"]}}))
    assert not any(p.name == "church_spire" for p in ch_no_spire.physics_parts)

    # #5: t_shape generates centered wing; octagon/cylinder rejected on conventional buildings.
    t_house = generate_building(modify_building_params(house, {"massing": {"footprint": "t_shape"}}))
    assert any(p.name == "wing" for p in t_house.physics_parts)
    for bad_fp in ("octagon", "cylinder"):
        with pytest.raises(ValueError, match="not supported"):
            modify_building_params(house, {"massing": {"footprint": bad_fp}})

    # #6: chimney_count=3 produces 3 chimney stacks and 3 smoke anchors.
    three_chim = generate_building(modify_building_params(house, {"detail": {"chimney_count": 3}}))
    assert len(three_chim.anchors.smoke) == 3
    assert len([p for p in three_chim.physics_parts if p.role == "chimney"]) == 3

    # Follow-up: t_shape and l_shape emit rear wing even at complexity=1.
    for fp in ("t_shape", "l_shape"):
        simple_wing = generate_building(
            sample_building_params("house", seed=7, complexity=1, overrides={"massing": {"footprint": fp}})
        )
        assert any(p.name == "wing" for p in simple_wing.physics_parts)

    # Follow-up: door offset enforces 0.85 m minimum width boundary.
    with pytest.raises(ValueError, match="insufficient clearance"):
        modify_building_params(house, {"massing": {"width_m": 5.5}, "entrance": {"offset_ratio": 0.38}})
    narrow_ok = modify_building_params(house, {"massing": {"width_m": 5.7}, "entrance": {"offset_ratio": 0.38}})
    assert narrow_ok.entrance.width_m >= 0.85

    # Follow-up: landmark kit-created parts (door leaf, clock hands, slit glass) are removable via missing_parts.
    ch_no_door = generate_building(modify_building_params(ch, {"damage": {"missing_parts": ["church_door.leaf"]}}))
    assert not any(p.name == "church_door.leaf" for p in ch_no_door.physics_parts)
    ch_doc, _ = read_glb(ch_no_door.glb)
    ch_joints = ch_doc.get("extensions", {}).get("KHR_physics_rigid_bodies", {}).get("physicsJoints", [])
    assert not any("church_door" in j.get("name", "") for j in ch_joints)

    ct_dmg = generate_building(
        modify_building_params(ct, {"damage": {"missing_parts": ["clock_pz.minute_hand", "slit_pz.glass"]}})
    )
    assert not any(p.name == "clock_pz.minute_hand" for p in ct_dmg.physics_parts)
    assert not any(p.name == "slit_pz.glass" for p in ct_dmg.physics_parts)


def test_overrides_and_seeded_determinism() -> None:
    a = sample_building_params("bakery", seed=77, complexity="ornate")
    b = sample_building_params("bakery", seed=77, complexity=4)
    assert a == b
    assert generate_building(a).glb == generate_building(b).glb

    l_shape = sample_building_params(
        "house",
        seed=5,
        complexity=4,
        overrides={"massing": {"footprint": "l_shape"}, "roof": {"style": "gambrel", "axis": "z"}},
    )
    built = generate_building(l_shape)
    assert any(p.name == "wing" for p in built.physics_parts)

    shed_roof = sample_building_params(
        "shed",
        seed=2,
        complexity=3,
        overrides={"roof": {"style": "shed", "axis": "x"}},
    )
    assert generate_building(shed_roof).triangles > 0

    with pytest.raises(ValueError, match="Complexity"):
        sample_building_params("house", complexity=9)


def test_building_procedural_texture_baking() -> None:
    params = sample_building_params("bakery", seed=202, complexity=3)
    built = generate_building(params, texture_size=64)
    doc, _ = read_glb(built.glb)
    assert any("baseColorTexture" in m.get("pbrMetallicRoughness", {}) for m in doc.get("materials", []))
    assert any("normalTexture" in m for m in doc.get("materials", []))


def test_curated_building_glb_bounds_match_reported_height() -> None:
    for preset in CURATED_BUILDINGS:
        params = sample_building_params(
            preset.building_type,
            seed=preset.seed,
            complexity=preset.complexity,
            style_region=preset.style_region,
            overrides=preset.overrides,
        )
        built = generate_building(params)
        parsed = gltf.Glb(built.glb)
        assert parsed.bounds[1][1] == pytest.approx(built.height_m, abs=0.05)


@pytest.mark.parametrize("change", [{"footprint": "l_shape"}, {"style": "conical"}, {"style": "dome"}])
def test_a_shape_that_reaches_past_its_side_walls_cannot_stand_in_a_row(change: dict[str, str]):
    massing = {"footprint": change.get("footprint", "rectangle"), "party_walls": True}
    with pytest.raises(ValueError, match="party walls needs a rectangular footprint"):
        sample_building_params(
            "house", seed=7, overrides={"massing": massing, "roof": {"style": change.get("style", "gable")}}
        )


@pytest.mark.parametrize("seed", [3, 4])  # half-timbered; two chimneys
@pytest.mark.parametrize(("width", "porch"), [(2.0, False), (6.0, True)])
def test_a_house_in_a_row_keeps_everything_between_its_side_walls(width: float, porch: bool, seed: int):
    params = sample_building_params(
        "house",
        seed=seed,
        complexity=4,
        overrides={
            "massing": {"footprint": "rectangle", "width_m": width, "party_walls": True},
            "roof": {"style": "gable"},
            "entrance": {"porch": True, "steps": 2, "offset_ratio": 0.0},
        },
    )
    assert params.entrance.porch is porch
    assert Glb(generate_building(params).glb).size[0] == pytest.approx(width, abs=0.02)


def test_a_flat_roof_in_a_row_keeps_between_its_side_walls():
    params = sample_building_params(
        "shop",
        seed=1,
        overrides={
            "massing": {"footprint": "rectangle", "width_m": 6.0, "party_walls": True},
            "roof": {"style": "flat", "parapet": True},
        },
    )
    assert (params.roof.style, params.roof.parapet) == ("flat", True)
    low, high = Glb(generate_building(params).glb).bounds
    assert [low[0], high[0]] == pytest.approx([-3.0, 3.0], abs=0.02)
