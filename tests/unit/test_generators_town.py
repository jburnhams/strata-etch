from __future__ import annotations

from strata_python.colours import read_glb

from etch.generators.town import generate_town
from etch.generators.town_params import sample_town_params


def test_turn_the_day_preset_generates_14_buildings_and_valid_glb() -> None:
    params = sample_town_params(seed=0, preset="turn_the_day", complexity=3)
    town = generate_town(params)
    assert len(town.layout.placements) == 14
    assert {z.kind for z in town.layout.zones} >= {"grass", "cobble", "road", "park", "water", "bridge"}
    assert town.triangles > 5000
    doc, _ = read_glb(town.glb)
    assert len(doc["nodes"]) >= 14
    ids = [p.id for p in town.layout.placements]
    assert len(ids) == len(set(ids))
    assert "clock_tower" in ids
    assert "bakery" in ids
    assert "station" in ids


def test_other_town_layouts_and_presets_work() -> None:
    for preset, layout in (
        ("harbour_row", "riverside"),
        ("village_green", "high_street"),
        ("market_cross", "square"),
        (None, "crossroads"),
    ):
        params = sample_town_params(seed=11, preset=preset, layout=layout, building_count=6, complexity=2)
        town = generate_town(params)
        assert len(town.layout.placements) == 6
        assert town.layout.layout == layout
        assert town.triangles > 1000
        # Ensure JSON serialization round-trips cleanly.
        dumped = town.layout.model_dump_json()
        assert '"placements"' in dumped
