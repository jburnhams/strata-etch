from __future__ import annotations

from strata_python.clients.taxonomy import ColourEntry, Concept, Material, PartFact, WorldFacts
from strata_python.clients.taxonomy_memory import MemoryTaxonomy

from etch.generators.taxonomy import TaxonomyWorldSource


def test_offline_defaults_load_all_42_materials_and_building_profiles() -> None:
    src = TaxonomyWorldSource()
    mats = src.materials()
    assert len(mats) == 42
    for expected in (
        "slate",
        "limestone",
        "sandstone",
        "concrete",
        "cobblestone",
        "terracotta",
        "plaster",
        "thatch",
        "zinc",
        "cedar",
        "timber",
        "asphalt",
        "gravel",
        "flagstone",
        "cast iron",
        "bronze",
        "enamel",
        "bark",
        "soil",
    ):
        assert expected in mats
        assert mats[expected].recipe is not None
    assert src.material("oak material").name == "oak"
    assert src.material("unobtainium").colour == "#9e9b95"
    assert src.colour_hex("red").startswith("#")
    assert src.colour_hex("unknown", "#112233") == "#112233"
    assert src.part_size("door") >= 2.0
    profile = src.building_profile("clock_tower")
    assert profile.height_m >= 15.0
    assert "limestone" in profile.typical_materials


def test_live_taxonomy_overlay_and_offline_fallback() -> None:
    door = Concept(10, "door", world=WorldFacts(size_m=2.3, typical_materials=("oak material",)))
    bakery = Concept(
        11,
        "bakery",
        world=WorldFacts(
            size_m=9.6,
            typical_materials=("sandstone", "brick"),
            usual_colours=("yellow", "red"),
            parts=(PartFact(concept_id=10, name="door", role="entrance", count=1, joint="hinge"),),
        ),
    )
    mem = MemoryTaxonomy(door, bakery)
    mem.colour_entries = (ColourEntry("yellow", "#e0c050", ("gold",)),)
    mem.material_entries = [
        Material(101, "sandstone material", "stone", density_kg_m3=2350.0),
        Material(102, "hempcrete", "composite", density_kg_m3=320.0),
    ]
    src = TaxonomyWorldSource(mem)
    assert src.material("sandstone").density_kg_m3 == 2350.0
    assert src.material("hempcrete").density_kg_m3 == 320.0
    assert src.colour_hex("yellow") == "#e0c050"
    assert src.part_size("door") == 2.3
    profile = src.building_profile("bakery")
    assert profile.height_m == 9.6
    assert profile.typical_materials == ("sandstone", "brick")
    assert profile.part_joints["door"] == "hinge"
    assert profile.part_materials["door"] == ("oak",)

    # Unavailable taxonomy cleanly falls back to offline seed defaults.
    down = MemoryTaxonomy()
    down.down = True
    fallback = TaxonomyWorldSource(down)
    assert fallback.building_profile("bakery").height_m == 8.5
    assert len(fallback.materials()) == 42
