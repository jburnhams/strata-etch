import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sample import Sample
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import assets, cli, db, importer, library, requests, specs, taxonomy
from etch.models import Concept, ConceptAlias, Look, Picture

MAP_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="#eee"/></svg>'
)


def test_region_geometry_validation_enforces_unit_coords_and_shape_fields():
    poly = specs.PictureRegion(id="wales", label="Wales", shape="polygon", points=[(0.1, 0.2), (0.4, 0.2), (0.3, 0.7)])
    rect = specs.PictureRegion(id="box", label="Box", shape="rect", x0=0.0, y0=0.1, x1=0.5, y1=0.9)
    circle = specs.PictureRegion(id="sun", label="Sun", shape="circle", x=0.5, y=0.5, r=0.2)
    assert (poly.shape, rect.shape, circle.shape) == ("polygon", "rect", "circle")

    for bad in (
        {"id": "p", "label": "P", "shape": "polygon", "points": [(0.1, 0.2), (0.3, 0.4)]},
        {"id": "p", "label": "P", "shape": "polygon", "points": [(0.1, 0.2), (1.2, 0.4), (0.3, 0.5)]},
        {"id": "p", "label": "P", "shape": "polygon", "points": [(0.1, 0.2), (0.3, 0.4), (0.5, 0.6)], "x0": 0.1},
        {"id": "r", "label": "R", "shape": "rect", "x0": 0.0, "y0": 0.1, "x1": 0.5},
        {"id": "r", "label": "R", "shape": "rect", "x0": 0.0, "y0": 0.1, "x1": 0.5, "y1": 0.9, "r": 0.1},
        {"id": "r", "label": "R", "shape": "rect", "x0": 0.8, "y0": 0.1, "x1": 0.2, "y1": 0.9},
        {"id": "r", "label": "R", "shape": "rect", "x0": 0.1, "y0": 0.9, "x1": 0.5, "y1": 0.2},
        {"id": "r", "label": "R", "shape": "rect", "x0": 0.5, "y0": 0.1, "x1": 0.5, "y1": 0.9},
        {"id": "c", "label": "C", "shape": "circle", "x": 0.5, "y": 0.5, "r": 0.0},
        {"id": "c", "label": "C", "shape": "circle", "x": 0.5, "y": 0.5, "r": 0.2, "x0": 0.1},
        {"id": "c", "label": "C", "shape": "circle", "x": 0.5, "y": 0.5},
    ):
        with pytest.raises(ValidationError):
            specs.PictureRegion.model_validate(bad)


def test_infer_kind_uses_prefix_or_validates_explicit():
    assert specs.infer_kind("cow") == "illustration"
    assert specs.infer_kind("map:uk-countries") == "map"
    assert specs.infer_kind("diagram:plant-parts") == "diagram"
    assert specs.infer_kind("custom", "map") == "map"
    with pytest.raises(ValueError, match="Concept kind must be one of"):
        specs.infer_kind("cow", "photo")


def test_save_spec_put_picture_and_resolve_by_name_heading_plural_alias(db_session: Session):
    db_session.add(Look(name="early", title="Early look", licence="MIT", attribution="Etch"))
    db_session.commit()

    spec_v1 = specs.PictureSpec(kind="map", labels=["Wales"], alt="Map of the UK")
    rec1 = specs.save_spec(db_session, "map:uk-countries", spec_v1, author_model="m1", prompt_version="v1")
    rec2 = specs.save_spec(db_session, "map:uk-countries", specs.PictureSpec(kind="map", alt="Updated UK map"))
    assert (rec1.version, rec2.version) == (1, 2)

    regions = [
        specs.PictureRegion(id="wales", label="Wales", shape="polygon", points=[(0.1, 0.2), (0.4, 0.2), (0.3, 0.7)])
    ]
    pic = specs.put_picture(
        db_session,
        "map:uk-countries",
        "early",
        MAP_SVG,
        status="approved",
        regions=regions,
        spec_version=2,
    )
    assert pic.spec_id == rec2.id

    db_session.add(ConceptAlias(concept_id=pic.concept_id, text="britain map", source="taxonomy"))
    db_session.commit()

    for query in ("map:uk-countries", "BRITAIN MAP"):
        meta = library.meta_by_name(db_session, query, "early")
        assert (meta.name, meta.kind, meta.spec_version, meta.alt) == ("map:uk-countries", "map", 2, "Updated UK map")
        assert meta.regions is not None
        assert meta.regions[0].id == "wales"

    m1 = library.manifest(db_session, "early")
    m2 = library.manifest(db_session, "early")
    assert m1.manifest_hash == m2.manifest_hash
    assert len(m1.items) == 1
    assert (m1.items[0].name, m1.items[0].kind) == ("map:uk-countries", "map")
    expected_rhash = specs.regions_hash(
        [
            {
                "id": "wales",
                "label": "Wales",
                "shape": "polygon",
                "points": [[0.1, 0.2], [0.4, 0.2], [0.3, 0.7]],
                "x0": None,
                "y0": None,
                "x1": None,
                "y1": None,
                "x": None,
                "y": None,
                "r": None,
            }
        ]
    )
    assert m1.items[0].regions_hash == expected_rhash
    assert specs.regions_hash([]) == ""

    # Adding a second approved picture for the same concept keeps one item in manifest matching meta_by_name.
    pic2 = specs.put_picture(
        db_session,
        "map:uk-countries",
        "early",
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="20"/></svg>',
        status="approved",
        source_ref="generated:alt",
    )
    assert pic2.id > pic.id
    m_dedup = library.manifest(db_session, "early")
    assert len(m_dedup.items) == 1
    assert m_dedup.items[0].svg_sha256 == library.meta_by_name(db_session, "map:uk-countries", "early").svg_sha256

    # Changing the approved picture's regions or adding another approved concept changes manifest_hash.
    pic.regions = [{"id": "scotland", "label": "Scotland", "shape": "rect", "x0": 0.2, "y0": 0.0, "x1": 0.7, "y1": 0.4}]
    db_session.commit()
    m_changed = library.manifest(db_session, "early")
    assert m_changed.manifest_hash != m1.manifest_hash
    specs.put_picture(db_session, "cow", "early", MAP_SVG, status="approved")
    m_more = library.manifest(db_session, "early")
    assert m_more.manifest_hash != m_changed.manifest_hash

    detail = library.detail(db_session, pic.id)
    assert (detail.kind, detail.spec_version) == ("map", 2)
    assert detail.regions is not None
    assert detail.regions[0].label == "Scotland"

    # Default PictureSpec() leaves `map:`/`diagram:` prefixes in control of concept kind.
    specs.save_spec(db_session, "map:europe", specs.PictureSpec())
    europe = db_session.scalar(select(Concept).where(Concept.name == "map:europe"))
    assert europe is not None
    assert europe.kind == "map"

    with pytest.raises(ValueError, match="Say which concept"):
        specs.save_spec(db_session, "  ", spec_v1)
    with pytest.raises(ValueError, match="Say what the picture should show"):
        specs.put_picture(db_session, " ", "early", MAP_SVG)
    with pytest.raises(ValueError, match="status must be one of"):
        specs.put_picture(db_session, "x", "early", MAP_SVG, status="bad")
    with pytest.raises(KeyError, match="no look called"):
        specs.put_picture(db_session, "x", "missing", MAP_SVG)
    with pytest.raises(KeyError, match="no spec version 99"):
        specs.put_picture(db_session, "map:uk-countries", "early", MAP_SVG, spec_version=99)
    with pytest.raises(KeyError, match="no picture"):
        library.meta_by_name(db_session, " ")
    with pytest.raises(KeyError, match="no picture"):
        library.meta_by_name(db_session, "unknown")
    with pytest.raises(KeyError, match="no look called"):
        library.manifest(db_session, "missing")
    # Missing spec_version on a brand-new concept leaves no orphan Concept row in the session.
    with pytest.raises(KeyError, match="no spec version 1"):
        specs.put_picture(db_session, "diagram:orphan", "early", MAP_SVG, spec_version=1)
    db_session.commit()
    assert db_session.scalar(select(Concept).where(Concept.name == "diagram:orphan")) is None
    with pytest.raises(KeyError, match="no look called"):
        library.meta_by_name(db_session, "map:uk-countries", "missing")
    with pytest.raises(KeyError, match="no look called"):
        library.manifest(db_session)
    assert specs.regions_hash(None) == ""
    assert specs.parse_regions(None) is None


def test_resolve_concept_precedence_heading_name_plural_alias(db_session: Session):
    c_alias = Concept(name="c_alias")
    c_plural = Concept(name="c_plural", plural="target")
    c_name = Concept(name="target")
    c_heading = Concept(name="c_heading", heading="target")
    db_session.add_all([c_alias, c_plural, c_name, c_heading])
    db_session.flush()
    db_session.add(ConceptAlias(concept_id=c_alias.id, text="target", source="taxonomy"))
    db_session.add(ConceptAlias(concept_id=c_alias.id, text="only-alias", source="taxonomy"))
    db_session.commit()

    got = assets.resolve_concept(db_session, "TARGET")
    assert got is not None
    assert got.id == c_heading.id
    c_heading.heading = "other"
    db_session.commit()
    got = assets.resolve_concept(db_session, "target")
    assert got is not None
    assert got.id == c_name.id
    c_name.name = "renamed"
    db_session.commit()
    got = assets.resolve_concept(db_session, "target")
    assert got is not None
    assert got.id == c_plural.id
    c_plural.plural = "targets"
    db_session.commit()
    got = assets.resolve_concept(db_session, "target")
    assert got is not None
    assert got.id == c_alias.id
    got = assets.resolve_concept(db_session, "only-alias")
    assert got is not None
    assert got.id == c_alias.id


def test_taxonomy_load_ingests_aliases_and_kind_and_requests_resolve_them(
    db_session: Session, sample: Sample, tmp_path: Path
):
    importer.import_flashtap(db_session, sample.catalogue, {"noto": sample.noto, "lucide": sample.lucide})
    csv_file = tmp_path / "concepts.csv"
    csv_file.write_text(
        "name,heading,plural,subject_group,aliases,kind\n"
        "cat,cat (animal),cats,animal,kitty|feline|cat|kitty,illustration\n"
        "dog,dog,dogs,animal,hound|,diagram\n",
        encoding="utf-8",
    )
    r = taxonomy.load(db_session, csv_file, "v2")
    assert r.updated == 2
    aliases = sorted(a.text for a in db_session.scalars(select(ConceptAlias)))
    assert aliases == ["feline", "hound", "kitty"]
    assert taxonomy.load(db_session, csv_file, "v2").unchanged == 2

    # Replacing taxonomy aliases removes stale ones
    csv_file.write_text(
        "name,heading,plural,subject_group,aliases,kind\ncat,cat (animal),cats,animal,moggy|,illustration\n",
        encoding="utf-8",
    )
    assert taxonomy.load(db_session, csv_file, "v3").updated == 1
    assert sorted(a.text for a in db_session.scalars(select(ConceptAlias))) == ["hound", "moggy"]

    # Blank aliases cell keeps existing taxonomy aliases intact (matching plural/kind).
    csv_file.write_text(
        "name,heading,plural,subject_group,aliases,kind\ncat,cat (animal),cats,animal,,illustration\n",
        encoding="utf-8",
    )
    assert taxonomy.load(db_session, csv_file, "v3").unchanged == 1
    assert sorted(a.text for a in db_session.scalars(select(ConceptAlias))) == ["hound", "moggy"]

    req = requests.create(db_session, "moggy")
    assert (req.state, req.picture_id) == ("answered", 1)
    spec_req = requests.create(
        db_session, "diagram:water-cycle", spec=specs.PictureSpec(kind="diagram", labels=["rain"])
    )
    assert (spec_req.state, spec_req.spec is not None and spec_req.spec.labels) == ("open", ["rain"])


def test_icons_for_review_wait_and_leave_approved_pictures_alone(db_session: Session, sample: Sample, tmp_path: Path):
    seed = Path(__file__).parents[2] / "src" / "etch" / "seeds" / "body-and-people.json"
    entries = json.loads(seed.read_text(encoding="utf-8"))
    refs = [(e["name"], e["ref"]) for e in entries]
    assert len(refs) == len(set(refs)) == 43

    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><circle r="{}"/></svg>'
    (tmp_path / "eye.svg").write_text(svg.format(2), encoding="utf-8")
    icons = tmp_path / "icons.json"
    icons.write_text(
        json.dumps([{"name": "eye", "svg": "eye.svg"}, {"name": "ear", "ref": "noto:cat"}]), encoding="utf-8"
    )
    own = importer.add_look(db_session, "own", "Own").name
    importer.import_icons(db_session, icons, {"noto": sample.noto}, look=own)
    (tmp_path / "eye.svg").write_text(svg.format(3), encoding="utf-8")
    icons.write_text(
        json.dumps([{"name": "eye", "svg": "eye.svg"}, {"name": "nose", "ref": "noto:dog"}]), encoding="utf-8"
    )
    importer.import_icons(db_session, icons, {"noto": sample.noto}, look=own, for_review=True)
    rows = db_session.execute(
        select(Concept.name, Picture.status).join(Picture, Picture.concept_id == Concept.id).order_by(Picture.id)
    ).all()
    assert [tuple(r) for r in rows] == [
        ("eye", "approved"),
        ("ear", "approved"),
        ("eye", "candidate"),
        ("nose", "candidate"),
    ]


def test_import_icons_and_missing_word_concepts_seed(db_session: Session, sample: Sample, tmp_path: Path):
    seed_path = Path(__file__).parents[2] / "src" / "etch" / "seeds" / "missing-word-concepts.json"
    entries = json.loads(seed_path.read_text(encoding="utf-8"))
    assert len(entries) == 17

    icon_list = tmp_path / "icons.json"
    icon_list.write_text(
        json.dumps(
            [
                {
                    "name": "red circle",
                    "plural": "red circles",
                    "category": "shapes",
                    "ref": "noto:cat",
                    "tags": ["red"],
                },
                {"name": "missing one", "ref": "noto:does-not-exist"},
            ]
        ),
        encoding="utf-8",
    )
    res = importer.import_icons(db_session, icon_list, {"noto": sample.noto})
    assert (res.concepts, res.pictures, res.skipped) == (1, 1, ["noto:does-not-exist"])
    again = importer.import_icons(db_session, icon_list, {"noto": sample.noto})
    assert (again.concepts, again.pictures, again.already_there) == (0, 0, 1)
    with pytest.raises(ValueError, match="Cannot read"):
        importer.import_icons(db_session, tmp_path / "nope.json", {"noto": sample.noto})
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="not a JSON list"):
        importer.import_icons(db_session, bad, {"noto": sample.noto})
    bad_entry = tmp_path / "bad-entry.json"
    bad_entry.write_text(json.dumps(["not-an-object"]), encoding="utf-8")
    with pytest.raises(ValueError, match="Entry 1 must be a JSON object"):
        importer.import_icons(db_session, bad_entry, {"noto": sample.noto})
    bad_tags = tmp_path / "bad-tags.json"
    bad_tags.write_text(json.dumps([{"name": "x", "ref": "noto:cat", "tags": "red"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="must be a list of strings"):
        importer.import_icons(db_session, bad_tags, {"noto": sample.noto})
    bad_field = tmp_path / "bad-field.json"
    bad_field.write_text(json.dumps([{"name": 123, "ref": "noto:cat"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="must be a string"):
        importer.import_icons(db_session, bad_field, {"noto": sample.noto})
    with pytest.raises(ValueError, match="Unknown picture set"):
        importer.import_icons(db_session, icon_list, {"bogus": sample.noto})


def test_v1_routes_and_cli_commands(
    client: TestClient, sample: Sample, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    assert (
        cli.main(
            ["import", "flashtap", str(sample.catalogue), "--noto", str(sample.noto), "--lucide", str(sample.lucide)]
        )
        == 0
    )
    capsys.readouterr()

    with db.session() as s:
        spec_rec = specs.save_spec(s, "map:uk-countries", specs.PictureSpec(kind="map", alt="UK map"))
        specs.put_picture(
            s,
            "map:uk-countries",
            "noto",
            MAP_SVG,
            status="approved",
            spec_version=spec_rec.version,
            regions=[specs.PictureRegion(id="wales", label="Wales", shape="rect", x0=0.1, y0=0.2, x1=0.4, y1=0.7)],
            origin="imported",
        )

    meta = client.get("/api/v1/pictures/map:uk-countries/meta")
    assert meta.status_code == 200
    assert (meta.json()["kind"], meta.json()["spec_version"], meta.json()["alt"]) == ("map", 1, "UK map")
    svg_r = client.get("/api/v1/pictures/map:uk-countries", params={"format": "svg"})
    assert (svg_r.status_code, svg_r.headers["content-type"]) == (200, "image/svg+xml")
    assert "x-etch-sha256" in svg_r.headers
    assert "etag" in svg_r.headers
    png_r = client.get("/api/v1/pictures/map:uk-countries", params={"format": "png", "size": 32})
    assert (png_r.status_code, png_r.headers["content-type"], png_r.content[:4]) == (200, "image/png", b"\x89PNG")
    assert client.get("/api/v1/pictures/no-such-name").status_code == 404
    assert client.get("/api/v1/pictures/map:uk-countries", params={"look": "missing"}).status_code == 404
    assert client.get("/api/v1/pictures/map:uk-countries", params={"format": "png", "size": 4}).status_code == 400

    # Manifest with default look (no explicit `look` parameter).
    default_man = client.get("/api/v1/manifest")
    assert default_man.status_code == 200
    assert default_man.json()["look"] == "noto"

    man = client.get("/api/v1/manifest", params={"look": "noto"})
    assert man.status_code == 200
    assert any(item["name"] == "map:uk-countries" for item in man.json()["items"])
    assert client.get("/api/v1/manifest", params={"look": "unknown"}).status_code == 404

    req_r = client.post(
        "/api/v1/requests",
        json={"name": "diagram:parts", "note": "science", "spec": {"kind": "diagram", "labels": ["leaf"]}},
    )
    assert req_r.status_code == 200
    assert (req_r.json()["state"], req_r.json()["spec"]["labels"]) == ("open", ["leaf"])

    # CLI: manifest, import icons, request --spec
    assert cli.main(["manifest", "--look", "noto", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["look"] == "noto"
    with pytest.raises(SystemExit, match="no look called"):
        cli.main(["manifest", "--look", "missing"])
    icons = tmp_path / "icons.json"
    icons.write_text(json.dumps([{"name": "mini cat", "ref": "noto:cat"}]), encoding="utf-8")
    assert cli.main(["import", "icons", str(icons), "--noto", str(sample.noto)]) == 0
    assert "1 pictures added" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="at least one icon set"):
        cli.main(["import", "icons", str(icons)])
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps({"kind": "diagram", "labels": ["stem"]}), encoding="utf-8")
    assert cli.main(["request", "diagram:stem", "--spec", str(spec_file), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["spec"]["labels"] == ["stem"]
    with pytest.raises(SystemExit, match="Cannot read spec"):
        cli.main(["request", "diagram:bad", "--spec", str(tmp_path / "missing.json")])
