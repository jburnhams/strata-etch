import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sample import Sample
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.svg.render import render_svg_to_png

from etch import cli, db, importer, library, maps, specs
from etch.models import Concept, ConceptAlias, Look, Picture

SEEDS_DIR = Path(__file__).parents[2] / "src" / "etch" / "seeds"
MAPS_SEED = SEEDS_DIR / "maps.json"
MISSING_SEED = SEEDS_DIR / "missing-word-concepts.json"


def _write_fake_noto(tmp_path: Path, names: list[str]) -> Path:
    icons = {n: {"body": '<circle cx="64" cy="64" r="40" fill="#888"/>'} for n in names}
    path = tmp_path / "noto-icons.json"
    path.write_text(json.dumps({"width": 128, "height": 128, "icons": icons}), encoding="utf-8")
    return path


def test_bundled_map_seeds_have_valid_svgs_specs_and_aliases():
    bundle = maps.MapSeedFile.model_validate_json(MAPS_SEED.read_text(encoding="utf-8"))
    by_name = {m.name: m for m in bundle.maps}
    assert set(by_name) == {"map:uk", "map:world"}

    uk = by_name["map:uk"]
    assert uk.aliases == ["map:uk-countries"]
    assert [r.id for r in uk.regions] == ["scotland", "england", "wales", "northern_ireland"]
    assert uk.spec.kind == "map"
    assert uk.spec.labels == []
    assert set(uk.spec.forbidden) == {"Scotland", "England", "Wales", "Northern Ireland"}

    world = by_name["map:world"]
    assert world.aliases == ["map:world-continents"]
    assert [r.id for r in world.regions] == [
        "north_america",
        "south_america",
        "europe",
        "africa",
        "asia",
        "oceania",
        "antarctica",
    ]
    assert world.spec.kind == "map"
    assert world.spec.labels == []
    assert len(world.spec.forbidden) == 7

    for seed in bundle.maps:
        assert seed.svg_file is not None
        svg_text = (SEEDS_DIR / seed.svg_file).read_text(encoding="utf-8")
        assert "<svg" in svg_text
        # Maps must never embed text labels that give the answer away.
        assert "<text" not in svg_text
        png = render_svg_to_png(svg_text, width=64)
        assert png[:4] == b"\x89PNG"


def _own(s: Session) -> str:
    if s.scalar(select(Look).where(Look.name == "own")) is None:
        importer.add_look(s, "own", "Etch's own")
    return "own"


def test_import_maps_is_idempotent_and_serves_v1_routes_and_manifest(client: TestClient):
    with db.session() as s:
        first = maps.import_maps(s, look=_own(s))
        assert (first.concepts, first.specs, first.pictures, first.aliases, first.already_there) == (2, 2, 2, 2, 0)
        second = maps.import_maps(s, look=_own(s))
        assert (second.concepts, second.specs, second.pictures, second.aliases, second.already_there) == (0, 0, 0, 0, 2)

    for query, expected_name, count in (
        ("map:uk", "map:uk", 4),
        ("map:uk-countries", "map:uk", 4),
        ("map:world", "map:world", 7),
        ("map:world-continents", "map:world", 7),
    ):
        meta = client.get(f"/api/v1/pictures/{query}/meta")
        assert meta.status_code == 200
        body = meta.json()
        assert (body["name"], body["heading"], body["kind"], body["spec_version"]) == (
            expected_name,
            expected_name,
            "map",
            1,
        )
        assert len(body["regions"]) == count

        svg = client.get(f"/api/v1/pictures/{query}", params={"format": "svg"})
        assert (svg.status_code, svg.headers["content-type"]) == (200, "image/svg+xml")
        assert svg.headers["x-etch-sha256"] == body["svg_sha256"]

        png = client.get(f"/api/v1/pictures/{query}", params={"format": "png", "size": 64})
        assert (png.status_code, png.headers["content-type"], png.content[:4]) == (200, "image/png", b"\x89PNG")

    man = client.get("/api/v1/manifest", params={"look": "own"})
    assert man.status_code == 200
    payload = man.json()
    assert payload["look"] == "own"
    by_name = {item["name"]: item for item in payload["items"]}
    assert set(by_name) == {"map:uk", "map:world"}
    for name in ("map:uk", "map:world"):
        assert by_name[name]["kind"] == "map"
        assert len(by_name[name]["regions_hash"]) == 16
        assert len(by_name[name]["svg_sha256"]) == 64


def test_import_maps_fills_existing_blank_concept_and_handles_updates(db_session: Session, tmp_path: Path):
    db_session.add(Concept(name="map:uk"))
    db_session.commit()
    r = maps.import_maps(db_session, look=_own(db_session))
    assert (r.concepts, r.specs, r.pictures, r.aliases) == (1, 2, 2, 2)
    uk = db_session.scalar(select(Concept).where(Concept.name == "map:uk"))
    assert uk is not None
    assert (uk.kind, uk.heading, uk.subject_group, uk.category) == ("map", "map:uk", "place", "maps")
    assert "united kingdom" in uk.tags

    # A second seed version with inline SVG and a changed alt creates spec v2 and a new approved picture.
    updated_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="#eef"/></svg>'
    updated_seed = tmp_path / "updated.json"
    updated_seed.write_text(
        json.dumps(
            {
                "maps": [
                    {
                        "name": "map:uk",
                        "aspect": 0.8,
                        "aliases": ["map:uk-countries", "map:uk", "uk map"],
                        "spec": {"kind": "map", "alt": "Revised UK map", "canvas": {"aspect": 0.8}},
                        "regions": [
                            {
                                "id": "scotland",
                                "label": "Scotland",
                                "shape": "polygon",
                                "points": [[0.2, 0.1], [0.8, 0.1], [0.5, 0.5]],
                            }
                        ],
                        "svg": updated_svg,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    r2 = maps.import_maps(db_session, updated_seed, look=_own(db_session))
    assert (r2.concepts, r2.specs, r2.pictures, r2.aliases, r2.already_there) == (0, 1, 1, 1, 0)
    # The updated seeded map becomes the served one in both meta and manifest.
    served_meta = library.meta_by_name(db_session, "map:uk", "own")
    assert (served_meta.spec_version, served_meta.svg_sha256) == (2, library.digest(updated_svg))
    man = library.manifest(db_session, "own")
    assert {i.name: i.svg_sha256 for i in man.items}["map:uk"] == library.digest(updated_svg)
    # Re-importing the same changed seed is idempotent.
    r3 = maps.import_maps(db_session, updated_seed, look=_own(db_session))
    assert (r3.specs, r3.pictures, r3.aliases, r3.already_there) == (0, 0, 0, 1)


def test_export_maps_round_trips_inline_and_svg_dir(db_session: Session, tmp_path: Path):
    maps.import_maps(db_session, look=_own(db_session))
    orig_manifest = library.manifest(db_session, "own")

    # Inline export (no output_path, no svg_dir).
    inline_bundle = maps.export_maps(db_session, look="own")
    assert len(inline_bundle.maps) == 2
    assert all(m.svg is not None and m.svg_file is None for m in inline_bundle.maps)

    # Export with svg_dir inside output_path.parent re-imports cleanly into another look.
    out_dir = tmp_path / "exported"
    out_json = out_dir / "maps.json"
    svg_dir = out_dir / "assets"
    file_bundle = maps.write_maps_export(db_session, out_json, look="own", svg_dir=svg_dir)
    assert [m.svg_file for m in file_bundle.maps] == ["assets/map-uk.svg", "assets/map-world.svg"]
    assert (svg_dir / "map-uk.svg").is_file()
    assert (svg_dir / "map-world.svg").is_file()

    # Export refuses svg_dir outside output_path.parent or without output_path.
    other_svg = tmp_path / "outside-svgs"
    with pytest.raises(ValueError, match="must be inside"):
        maps.export_maps(db_session, look="own", svg_dir=other_svg, output_path=out_json)
    with pytest.raises(ValueError, match="Use -o/--output"):
        maps.export_maps(db_session, look="own", svg_dir=other_svg)

    # Round-trip both inline and file-backed exports into other looks yield matching hashes.
    db_session.add(Look(name="copy", title="Copy look", licence="MIT", attribution="Etch"))
    db_session.add(Look(name="copy-files", title="Copy files look", licence="MIT", attribution="Etch"))
    db_session.commit()
    inline_file = tmp_path / "inline.json"
    inline_file.write_text(json.dumps(inline_bundle.model_dump(mode="json")), encoding="utf-8")
    maps.import_maps(db_session, inline_file, look="copy")
    maps.import_maps(db_session, out_json, look="copy-files")
    for look_name in ("copy", "copy-files"):
        copy_manifest = library.manifest(db_session, look_name)
        assert [(i.name, i.svg_sha256, i.regions_hash) for i in copy_manifest.items] == [
            (i.name, i.svg_sha256, i.regions_hash) for i in orig_manifest.items
        ]

    # Duplicate approved map picture, a region-less map, and a map without spec record are handled cleanly.
    specs.put_picture(
        db_session,
        "map:uk",
        "own",
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>',
        status="approved",
        source_ref="seed:extra-uk",
    )
    specs.put_picture(
        db_session,
        "map:no-regions",
        "own",
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>',
        status="approved",
    )
    specs.put_picture(
        db_session,
        "map:simple",
        "own",
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>',
        status="approved",
        regions=[specs.PictureRegion(id="a", label="A", shape="rect", x0=0.0, y0=0.0, x1=1.0, y1=1.0)],
    )
    exported = maps.export_maps(db_session, look="own")
    assert [m.name for m in exported.maps] == ["map:simple", "map:uk", "map:world"]
    assert exported.maps[0].aspect == 1.0


def test_map_validation_and_error_paths(db_session: Session, tmp_path: Path):
    good_region = {"id": "a", "label": "A", "shape": "rect", "x0": 0.0, "y0": 0.0, "x1": 0.5, "y1": 0.5}
    for bad in (
        {"name": "map:x", "aspect": 1.0, "spec": {"kind": "map"}, "regions": [good_region]},
        {
            "name": "map:x",
            "aspect": 1.0,
            "spec": {"kind": "map"},
            "regions": [good_region],
            "svg": "<svg/>",
            "svg_file": "a.svg",
        },
        {
            "name": "map:x",
            "aspect": 1.0,
            "spec": {"kind": "diagram"},
            "regions": [good_region],
            "svg": "<svg/>",
        },
        {
            "name": "map:x",
            "aspect": 1.0,
            "spec": {"kind": "map"},
            "regions": [good_region, {**good_region, "label": "B"}],
            "svg": "<svg/>",
        },
        {
            "name": "map:x",
            "aspect": 1.0,
            "spec": {"kind": "map"},
            "regions": [good_region, {**good_region, "id": "b"}],
            "svg": "<svg/>",
        },
        {
            "name": "map:x",
            "aspect": 0.8,
            "spec": {"kind": "map", "canvas": {"aspect": 1.5}},
            "regions": [good_region],
            "svg": "<svg/>",
        },
    ):
        with pytest.raises(ValidationError):
            maps.MapSeed.model_validate(bad)

    with pytest.raises(ValueError, match="Cannot read map seed"):
        maps.import_maps(db_session, tmp_path / "missing.json")
    with pytest.raises(KeyError, match="no look called"):
        maps.import_maps(db_session, look="unknown-look")
    with pytest.raises(KeyError, match="no look called"):
        maps.export_maps(db_session, look="unknown-look")

    # Empty look with no maps refuses export.
    db_session.add(Look(name="empty", title="Empty", licence="MIT", attribution="Etch"))
    db_session.commit()
    with pytest.raises(ValueError, match="no approved region-backed maps"):
        maps.export_maps(db_session, look="empty")

    # Atomicity: if the second map's SVG is missing, the first map is not committed either.
    atomic_seed = tmp_path / "atomic.json"
    atomic_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>'
    atomic_seed.write_text(
        json.dumps(
            {
                "maps": [
                    {
                        "name": "map:first",
                        "aspect": 1.0,
                        "spec": {"kind": "map"},
                        "regions": [good_region],
                        "svg": atomic_svg,
                    },
                    {
                        "name": "map:second",
                        "aspect": 1.0,
                        "spec": {"kind": "map"},
                        "regions": [good_region],
                        "svg_file": "missing.svg",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="cannot read svg"):
        maps.import_maps(db_session, atomic_seed, look=_own(db_session))
    assert db_session.scalar(select(Concept).where(Concept.name == "map:first")) is None

    # Bad inline svg, escaping svg_file, unreadable svg_file, and non-svg file.
    for payload, pattern in (
        (
            {"name": "map:x", "aspect": 1.0, "spec": {"kind": "map"}, "regions": [good_region], "svg": "not-svg"},
            "does not start with <svg",
        ),
        (
            {
                "name": "map:x",
                "aspect": 1.0,
                "spec": {"kind": "map"},
                "regions": [good_region],
                "svg_file": "../escape.svg",
            },
            "escapes",
        ),
        (
            {
                "name": "map:x",
                "aspect": 1.0,
                "spec": {"kind": "map"},
                "regions": [good_region],
                "svg_file": "missing.svg",
            },
            "cannot read svg",
        ),
    ):
        f = tmp_path / "bad.json"
        f.write_text(json.dumps({"maps": [payload]}), encoding="utf-8")
        with pytest.raises(ValueError, match=pattern):
            maps.import_maps(db_session, f, look=_own(db_session))

    bad_svg = tmp_path / "bad.svg"
    bad_svg.write_text("<div/>", encoding="utf-8")
    f2 = tmp_path / "bad2.json"
    f2.write_text(
        json.dumps(
            {
                "maps": [
                    {
                        "name": "map:x",
                        "aspect": 1.0,
                        "spec": {"kind": "map"},
                        "regions": [good_region],
                        "svg_file": "bad.svg",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="does not start with <svg"):
        maps.import_maps(db_session, f2, look=_own(db_session))


def test_missing_word_concepts_geometric_svgs_and_icon_import(db_session: Session, tmp_path: Path):
    entries = json.loads(MISSING_SEED.read_text(encoding="utf-8"))
    assert len(entries) == 17
    with_svg = [e for e in entries if "svg" in e]
    without_svg = [e for e in entries if "svg" not in e]
    assert len(with_svg) == 11
    assert {e["name"] for e in without_svg} == {"keycap 10", "tooth", "thumbs up", "woman", "man", "boy"}
    for e in entries:
        assert e["heading"] == e["name"]
        assert e["subject_group"] == "unsorted"
        assert e["aliases"] == []
    for e in with_svg:
        svg_text = (SEEDS_DIR / e["svg"]).read_text(encoding="utf-8")
        png = render_svg_to_png(svg_text, width=32)
        assert png[:4] == b"\x89PNG"

    with pytest.raises(ValueError, match="only imported pictures"):  # no look named: the default is noto
        importer.import_icons(db_session, MISSING_SEED)
    assert db_session.scalar(select(Picture.id)) is None
    db_session.rollback()

    # Without --noto, all 11 geometric shapes import cleanly and the 6 icon refs are listed in skipped.
    res = importer.import_icons(db_session, MISSING_SEED, look=_own(db_session))
    assert (res.concepts, res.pictures, res.already_there, len(res.skipped)) == (11, 11, 0, 6)
    red_circle = db_session.scalar(select(Concept).where(Concept.name == "red circle"))
    assert red_circle is not None
    assert (red_circle.heading, red_circle.subject_group) == ("red circle", "unsorted")
    pic = db_session.scalar(select(Picture).where(Picture.concept_id == red_circle.id))
    assert pic is not None
    assert (pic.origin, pic.status) == ("seeded", "approved")
    assert pic.source_ref.startswith("seed:red-circle:")

    # With a noto set covering the remaining 6, all 17 concepts are present and running again adds nothing.
    noto_path = _write_fake_noto(tmp_path, [e["ref"].partition(":")[2] for e in without_svg])
    res2 = importer.import_icons(db_session, MISSING_SEED, {"noto": noto_path}, look=_own(db_session))
    assert (res2.concepts, res2.pictures, res2.already_there, res2.skipped) == (6, 6, 11, [])

    # Aliases and blank heading/subject_group enrichment on existing concepts work idempotently.
    manifest = tmp_path / "extra.json"
    manifest.write_text(
        json.dumps(
            [
                {
                    "name": "red circle",
                    "heading": "red circle",
                    "subject_group": "unsorted",
                    "aliases": ["crimson circle", "red circle", "crimson circle"],
                    "svg": "shape.svg",
                }
            ]
        ),
        encoding="utf-8",
    )
    new_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>'
    (tmp_path / "shape.svg").write_text(new_svg, encoding="utf-8")
    red_circle.heading = ""
    red_circle.subject_group = ""
    db_session.commit()
    updated = importer.import_icons(db_session, manifest, look=_own(db_session))
    assert (updated.pictures, updated.already_there) == (1, 0)
    assert (red_circle.heading, red_circle.subject_group) == ("red circle", "unsorted")
    assert [
        a.text for a in db_session.scalars(select(ConceptAlias).where(ConceptAlias.concept_id == red_circle.id))
    ] == ["crimson circle"]
    # The edited seed SVG replaces the previous seeded approval in both manifest and resolver.
    new_sha = library.digest(new_svg)
    man = library.manifest(db_session, "own")
    assert {i.name: i.svg_sha256 for i in man.items}["red circle"] == new_sha
    assert library.meta_by_name(db_session, "red circle", "own").svg_sha256 == new_sha
    again = importer.import_icons(db_session, manifest, look=_own(db_session))
    assert (again.pictures, again.already_there) == (0, 1)
    assert len(list(db_session.scalars(select(ConceptAlias).where(ConceptAlias.concept_id == red_circle.id)))) == 1


def test_cli_import_export_maps_and_local_svg_icons(
    db_env: str, sample: Sample, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    del sample
    with pytest.raises(SystemExit, match="only imported pictures"):  # the default look is noto
        cli.main(["import", "maps"])
    assert cli.main(["look", "add", "own", "--title", "Own"]) == 0
    capsys.readouterr()
    assert cli.main(["import", "maps", "--look", "own", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["pictures"] == 2
    assert cli.main(["import", "maps", "--look", "own"]) == 0
    assert "0 maps added" in capsys.readouterr().out

    # Export to stdout and to a file with standalone SVGs.
    assert cli.main(["export", "maps", "--look", "own"]) == 0
    assert len(json.loads(capsys.readouterr().out)["maps"]) == 2
    out_file = tmp_path / "maps.json"
    assert cli.main(["export", "maps", "--look", "own", "-o", str(out_file), "--svg-dir", str(tmp_path / "svgs")]) == 0
    assert f"exported 2 map(s) to {out_file}" in capsys.readouterr().out

    with pytest.raises(SystemExit, match="no look called"):
        cli.main(["import", "maps", "--look", "missing"])
    with pytest.raises(SystemExit, match="no look called"):
        cli.main(["export", "maps", "--look", "missing"])

    # Local-SVG manifest works without --noto/--lucide flags.
    assert cli.main(["import", "icons", str(MISSING_SEED), "--look", "own", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["pictures"], len(out["skipped"])) == (11, 6)
    with pytest.raises(SystemExit, match="no look called"):
        cli.main(["import", "icons", str(MISSING_SEED), "--look", "missing"])
    # Unreadable icon manifest still triggers the icon-set prompt cleanly.
    with pytest.raises(SystemExit, match="at least one icon set"):
        cli.main(["import", "icons", str(tmp_path / "nope.json")])
