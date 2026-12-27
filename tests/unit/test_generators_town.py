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


def test_turn_the_day_town_document_and_street_furniture() -> None:
    from strata_python.model3d.town import TownDocument

    with_furn = generate_town(sample_town_params(seed=0, preset="turn_the_day", complexity=3))
    bare_p = sample_town_params(seed=0, preset="turn_the_day", complexity=3).model_copy(
        update={"include_street_furniture": False}
    )
    without_furn = generate_town(bare_p)
    assert with_furn.triangles > without_furn.triangles
    assert len(with_furn.layout.props) > 25

    doc = with_furn.document
    assert doc.place("duck_pond").jobs == ("The ducks are fed",)
    assert doc.place("football_pitch").jobs == ("Football",)
    assert doc.place("owl_tree").jobs == ("The owl goes to bed", "The owl gets up")
    assert doc.place("landing").jobs == ("The ferry sails",)
    assert doc.network.find_path("sq_center", "park_pond")
    assert doc.network.find_path("sq_center", "landing")
    assert doc.network.find_path("sq_center", "station_door")
    # JSON round-trip and rendering back from a hand-authored TownDocument.
    reloaded = TownDocument.from_json(doc.to_json())
    assert reloaded == doc
    mini_doc = reloaded.model_copy(
        update={
            "buildings": reloaded.buildings[:2],
            "props": [p for p in reloaded.props if p.prop_type in ("street_lamp", "postbox")][:2]
            + [
                p.model_copy(update={"id": "owl_tree_prop", "prop_type": "tree", "size_m": (3.0, 5.0, 3.0)})
                for p in reloaded.props[:1]
            ],
            "places": {},
        }
    )
    rebuilt = generate_town(document=mini_doc)
    assert rebuilt.triangles > 500
    assert len(rebuilt.layout.placements) == 2

    # Procedural riverside town emits bridge + jetty street furniture.
    riv = generate_town(sample_town_params(seed=9, preset="harbour_row", building_count=4, complexity=2))
    assert any(p.prop_type == "stone_bridge" for p in riv.layout.props)
    assert any(p.prop_type == "river_jetty" for p in riv.layout.props)


def test_coderabbit_town_regressions() -> None:
    import pytest
    from pydantic import ValidationError

    # #7: Explicit building_count=0 is rejected instead of falling back to preset default.
    with pytest.raises(ValidationError):
        sample_town_params(seed=0, preset="turn_the_day", building_count=0)
    with pytest.raises(ValidationError):
        sample_town_params(seed=0, preset="harbour_row", building_count=0)
    with pytest.raises(ValidationError):
        sample_town_params(seed=0, preset="village_green", building_count=0)

    # #8: Explicit layout override on default turn_the_day preset produces that layout (not fixed square slots).
    hs_override = generate_town(
        sample_town_params(seed=3, preset="turn_the_day", layout="high_street", building_count=6, complexity=2)
    )
    assert hs_override.layout.layout == "high_street"
    assert not any(z.name == "square" for z in hs_override.layout.zones)

    # #9: turn_the_day + square rejects counts > 14.
    with pytest.raises(ValidationError, match="at most 14"):
        sample_town_params(seed=0, preset="turn_the_day", layout="square", building_count=20)

    # #10: Large high_street town expands ground and TownLayout.size_m to enclose all buildings.
    big = generate_town(
        sample_town_params(seed=5, preset="village_green", layout="high_street", building_count=20, complexity=2)
    )
    assert len(big.layout.placements) == 20
    half_x, half_z = big.layout.size_m[0] * 0.5, big.layout.size_m[1] * 0.5
    for p in big.layout.placements:
        assert abs(p.x) + p.width_m * 0.5 <= half_x
        assert abs(p.z) + p.depth_m * 0.5 <= half_z

    # #11: Crossroads layout creates distinct placements and a crossing road zone.
    hs = generate_town(sample_town_params(seed=17, preset=None, layout="high_street", building_count=8, complexity=2))
    xr = generate_town(sample_town_params(seed=17, preset=None, layout="crossroads", building_count=8, complexity=2))
    assert any(z.name == "cross_road" for z in xr.layout.zones)
    assert not any(z.name == "cross_road" for z in hs.layout.zones)
    assert [(p.x, p.z, p.yaw_deg) for p in xr.layout.placements] != [
        (p.x, p.z, p.yaw_deg) for p in hs.layout.placements
    ]
