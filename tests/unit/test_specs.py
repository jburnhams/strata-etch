import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sample import Sample
from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import cli, db, importer, specs
from etch.models import Concept, Picture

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
        select(Concept, Picture.status).join(Picture, Picture.concept_id == Concept.id).order_by(Picture.id)
    ).all()
    assert [(c.name, status) for c, status in rows] == [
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
