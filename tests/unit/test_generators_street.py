from __future__ import annotations

import pytest
from strata_python import colours
from strata_python.colours import read_glb
from strata_python.model3d import gltf

from etch.generators.curated_street import CURATED_STREET_PROPS, build_curated_street_pack
from etch.generators.street import bake_scene_procedural_textures, generate_street_prop
from etch.generators.street_params import (
    STREET_PROP_TYPES,
    modify_street_prop_params,
    sample_street_prop_params,
)
from etch.generators.taxonomy import TaxonomyWorldSource, procedural_generator_for


def test_every_street_prop_type_generates_a_valid_physics_glb() -> None:
    world = TaxonomyWorldSource()
    for idx, ptype in enumerate(STREET_PROP_TYPES):
        params = sample_street_prop_params(ptype, seed=idx + 1, complexity=4)
        built = generate_street_prop(params, world=world)
        assert built.triangles > 0
        assert built.width_m > 0.0
        assert built.height_m > 0.0
        assert built.depth_m > 0.0
        assert len(built.physics_parts) >= 1

        doc, _ = read_glb(built.glb)
        assert "KHR_physics_rigid_bodies" in doc.get("extensionsUsed", [])
        colours.check_parts(built.parts)
        parsed = gltf.Glb(built.glb)
        assert parsed.bounds[1][1] == pytest.approx(built.height_m, abs=0.05)


def test_street_prop_textures_joints_and_part_removal() -> None:
    p_post = sample_street_prop_params("postbox", seed=7, complexity=4)
    built = generate_street_prop(p_post, include_move_clip=True, texture_size=64)
    assert built.joint_count >= 2
    doc, _ = read_glb(built.glb)
    assert any(a.get("name") == "move" for a in doc.get("animations", []))
    assert any("baseColorTexture" in m.get("pbrMetallicRoughness", {}) for m in doc.get("materials", []))

    p_missing = modify_street_prop_params(p_post, {"missing_parts": ("postbox.door",)})
    pruned = generate_street_prop(p_missing)
    assert not any(part.name == "postbox.door" for part in pruned.physics_parts)
    assert pruned.joint_count < built.joint_count

    p_dark = sample_street_prop_params("street_lamp", seed=9, overrides={"lit": False})
    assert generate_street_prop(p_dark).triangles > 0

    with pytest.raises(ValueError, match="Texture size"):
        bake_scene_procedural_textures(built.glb, {}, 8)
    # Non-procedural material name returns unchanged GLB.
    assert bake_scene_procedural_textures(built.glb, {"m": ("unobtanium", "#ffffff", 0.5, 0.0, 0)}, 64) == built.glb


def test_street_prop_profiles_and_curated_pack(tmp_path) -> None:
    world = TaxonomyWorldSource()
    assert procedural_generator_for("asphalt") == "asphalt"
    assert procedural_generator_for("no_such_material") is None
    assert world.street_prop_profile("postbox").name == "postbox"
    assert world.street_prop_profile("unknown_prop").size_m > 0.0

    manifest = tmp_path / "streetscape.toml"
    out = tmp_path / "out"
    built = build_curated_street_pack(out, write_pack=True, only=("postbox-town", "duck-pond"), manifest_path=manifest)
    assert [p.file for p, _ in built] == ["postbox-town", "duck-pond"]
    assert (out / "postbox-town.glb").is_file()
    assert (out / "duck-pond.glb").is_file()
    text = manifest.read_text(encoding="utf-8")
    assert 'name = "postbox"' in text
    assert 'variant = "town"' in text
    assert 'name = "bench"' in text
    assert len(CURATED_STREET_PROPS) == 37


def test_dimension_overrides_and_curated_filter(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    tall_pb = generate_street_prop(sample_street_prop_params("postbox", seed=1, overrides={"height_m": 3.0}))
    assert tall_pb.height_m == pytest.approx(3.0, abs=0.05)

    long_hc = generate_street_prop(sample_street_prop_params("handcart", seed=1, overrides={"length_m": 3.2}))
    assert max(long_hc.width_m, long_hc.depth_m) == pytest.approx(3.2, abs=0.05)

    big_bs = generate_street_prop(
        sample_street_prop_params("bus_shelter", seed=1, overrides={"length_m": 5.0, "height_m": 3.6})
    )
    assert big_bs.width_m == pytest.approx(5.0, abs=0.05)
    assert big_bs.height_m == pytest.approx(3.6, abs=0.05)

    import etch.generators.curated_street as cs

    calls: list[str] = []
    real_gen = cs.generate_street_prop

    def spy(params, **kwargs):
        calls.append(params.prop_type)
        return real_gen(params, **kwargs)

    monkeypatch.setattr(cs, "generate_street_prop", spy)
    built = build_curated_street_pack(tmp_path / "filtered", write_pack=False, only=("postbox-town",))
    assert [p.file for p, _ in built] == ["postbox-town"]
    assert calls == ["postbox"]
