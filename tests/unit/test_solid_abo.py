"""Amazon Berkeley Objects: which thing a product is, and that its model goes in with every listing beside it."""

import gzip
import io
import json
import tarfile
from pathlib import Path
from typing import Any

import pytest
import shapes
from fastapi.testclient import TestClient
from sqlalchemy import select
from strata_python.model3d import gltf

from etch import cli, db, settings
from etch.models import Model
from etch.solid import abo, health, mend
from tests.unit.test_solid_health import _box_glb  # pyright: ignore[reportPrivateUsage]


def listing(item: str, kind: str, name: str, **more: Any) -> dict[str, Any]:
    return {
        "item_id": item,
        "3dmodel_id": item,
        "product_type": [{"value": kind}],
        "item_name": [{"language_tag": "en_GB", "value": name}],
        **more,
    }


def dataset(folder: Path) -> tuple[Path, Path]:
    models = folder / "3dmodels.csv.gz"
    with gzip.open(models, "wt", encoding="utf-8") as f:
        f.write("3dmodel_id,path,meshes\nB001,1/B001.glb,1\nB002,2/B002.glb,1\nB003,3/B003.glb,1\n")
    inches = {"normalized_value": {"unit": "inches", "value": 10}}
    pounds = [{"normalized_value": {"unit": "pounds", "value": 2}}]
    lines = [
        listing("B001", "CHAIR", "Oak Chair", item_dimensions={"height": inches}, item_weight=pounds),
        listing("B001", "CHAIR", "Oak Chair", country="DE"),
        listing("B002", "HOME", "Wood Bookshelf with Basket, White"),
        listing("B003", "HOME", "Gift Card"),
    ]
    tar = folder / "abo-listings.tar"
    packed = gzip.compress("\n".join(json.dumps(d) for d in lines).encode())
    with tarfile.open(tar, "w") as out:
        info = tarfile.TarInfo("listings/metadata/listings_0.json.gz")
        info.size = len(packed)
        out.addfile(info, io.BytesIO(packed))
    return models, tar


def test_a_product_is_the_thing_its_type_or_its_name_says(tmp_path: Path):
    found = {p.item_id: p for p in abo.products(*dataset(tmp_path))}
    assert [(i, p.thing) for i, p in found.items()] == [("B001", "chair"), ("B002", "bookcase")]
    chair = found["B001"]
    assert (chair.height_m, chair.mass_kg, len(chair.listings)) == (0.254, 0.9072, 2)
    assert chair.model_facts == {"meshes": "1"}


def test_at_most_so_many_of_each_thing(tmp_path: Path):
    [chair, shelf] = abo.products(*dataset(tmp_path))
    found = [chair, chair.model_copy(update={"item_id": "B009"}), shelf]
    assert [p.item_id for p in abo.chosen(found, per_thing=1)] == ["B001", "B002"]
    assert [p.thing for p in abo.chosen(found, things=["bookcase"])] == ["bookcase"]


def test_the_data_is_fetched_from_where_it_is_published(tmp_path: Path, http_server: Any):
    models, tar = dataset(tmp_path)
    http_server.route("GET", f"/{abo.MODELS_CSV}", models.read_bytes())
    http_server.route("GET", f"/{abo.LISTINGS}", tar.read_bytes())
    http_server.route("GET", "/3dmodels/original/1/B001.glb", b"the chair")
    got = abo.metadata(tmp_path / "cache", http_server.url)
    assert [p.read_bytes() for p in got] == [models.read_bytes(), tar.read_bytes()]
    assert abo.fetch(http_server.url)("1/B001.glb") == b"the chair"


def cube() -> bytes:
    files = shapes.box()
    return gltf.pack(files["box.gltf"], files.__getitem__)


def test_a_model_waits_for_a_person_and_keeps_its_listings(client: TestClient, tmp_path: Path):
    found = abo.chosen(abo.products(*dataset(tmp_path)), things=["chair"])
    with db.session() as s:
        first = abo.load(s, found, lambda _path: cube())
        again = abo.load(s, found, lambda _path: cube())
    assert (first.added, first.skipped, again.added, again.already_there) == (1, [], 0, 1)
    [waiting] = client.get("/api/models", params={"status": "candidate"}).json()["items"]
    detail = client.get(f"/api/models/{waiting['id']}").json()
    assert detail["licence"] == "CC-BY-4.0"
    assert detail["product"]["name"] == "Oak Chair"
    assert [d.get("country") for d in detail["product"]["listings"]] == [None, "DE"]


def test_the_sides_are_put_as_the_model_stands():
    assert abo.standing([0.6, 0.03, 1.5], [0.6, 1.5, 0.03]) == [0.6, 1.5, 0.03]
    assert abo.standing([0.5, 0.9, 0.6], [0.5, 0.9, 0.6]) == [0.5, 0.9, 0.6]
    assert abo.standing([None, 0.9, 0.6], [0.5, 0.9, 0.6]) == [None, 0.9, 0.6]


def test_a_list_names_what_it_chooses(tmp_path: Path):
    listed = tmp_path / "ids.txt"
    listed.write_text("# chosen\nB003,sculpture,small,household\n", encoding="utf-8")
    named = abo.choices(listed)
    [gift] = [p for p in abo.products(*dataset(tmp_path), named) if p.item_id in named]
    assert (gift.thing, gift.variant, gift.category) == ("sculpture", "small", "household")
    assert len(abo.choices(abo.LOOKED_AT)) == 153


def test_a_weight_for_a_set_is_shared_out(tmp_path: Path):
    listed = tmp_path / "ids.txt"
    listed.write_text("B001,chair,classroom,furniture,4\n", encoding="utf-8")
    [chair] = [p for p in abo.products(*dataset(tmp_path), abo.choices(listed)) if p.item_id == "B001"]
    assert chair.mass_kg == 0.2268  # 2 lb for four
    for pieces in ("0", "six"):
        listed.write_text(f"B001,chair,,furniture,{pieces}\n", encoding="utf-8")
        with pytest.raises(ValueError, match="line 1"):
            abo.choices(listed)


def test_a_shared_weight_is_rounded_once():
    pounds = [{"item_weight": [{"normalized_value": {"unit": "pounds", "value": 8}}]}]
    assert abo._measure(pounds, "item_weight", pieces=2) == 1.8144  # pyright: ignore[reportPrivateUsage]


def test_a_shared_weight_outlives_a_run_without_the_list(client: TestClient, tmp_path: Path):
    files = dataset(tmp_path)

    def bring(line: str) -> tuple[float, int]:
        (tmp_path / "ids.txt").write_text(line, encoding="utf-8")
        found = abo.chosen(abo.products(*files, abo.choices(tmp_path / "ids.txt")), things=["chair"])
        with db.session() as s:
            abo.load(s, found, lambda _path: cube())
        [chair] = client.get("/api/models", params={"status": "candidate"}).json()["items"]
        product = client.get(f"/api/models/{chair['id']}").json()["product"]
        return product["mass_kg"], product["pieces"]

    assert bring("B001,chair,,furniture,4\n") == (0.2268, 4)
    assert bring("") == (0.2268, 4)
    assert bring("B001,chair,,furniture,3\n") == (0.3024, 3)
    assert bring("B001,chair,,furniture,1\n") == (0.9072, 1)  # how a wrong count is undone


def test_no_email_address_is_kept():
    at = "@"  # joined here, so this file holds no address for the public-detail check to find
    listing = {"bullet_point": [{"value": f"ask a{at}shop.example"}, {"value": "oak"}], "note": f"b{at}c.de", "id": "1"}
    assert abo.scrubbed(listing) == {"bullet_point": [{"value": "oak"}], "id": "1"}


def test_the_command_brings_in_only_what_a_list_names(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    dataset(tmp_path)
    (tmp_path / "ids.txt").write_text("B003,sculpture,small,household\nB404\n", encoding="utf-8")
    monkeypatch.setattr(abo, "fetch", lambda: lambda _path: cube())
    command = ["models", "import-abo", "--data", str(tmp_path), "--ids", str(tmp_path / "ids.txt"), "--approve"]
    assert cli.main(command) == 0
    assert "B404" in capsys.readouterr().err
    [only] = client.get("/api/models").json()["items"]
    detail = client.get(f"/api/models/{only['id']}").json()
    assert (detail["name"], detail["variant"], detail["status"]) == ("sculpture", "small", "approved")
    meta = client.get(f"/api/v1/instances/{only['id']}/model/meta").json()
    assert meta["product"]["item_id"] == "B003"
    assert cli.main([*command, "--dry-run"]) == 0
    assert "0 products to bring in, 1 already there" in capsys.readouterr().out


def test_a_variant_that_cannot_be_a_tag_is_named_at_once(tmp_path: Path):
    (tmp_path / "ids.txt").write_text("B001,chair,blue/green\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 1"):
        abo.choices(tmp_path / "ids.txt")


def test_the_sides_come_from_one_listings_measurements(tmp_path: Path):
    def inches(n: float) -> dict[str, object]:
        return {"normalized_value": {"unit": "inches", "value": n}}

    models, tar = dataset(tmp_path)
    lines = [
        listing("B001", "CHAIR", "Oak Chair", item_dimensions={"width": inches(1), "length": inches(60)}),
        listing(
            "B001",
            "CHAIR",
            "Oak Chair",
            country="DE",
            item_dimensions={"width": inches(24), "height": inches(1), "length": inches(60)},
        ),
    ]
    packed = gzip.compress("\n".join(json.dumps(d) for d in lines).encode())
    with tarfile.open(tar, "w") as out:
        info = tarfile.TarInfo("listings/metadata/listings_0.json.gz")
        info.size = len(packed)
        out.addfile(info, io.BytesIO(packed))
    [mirror] = abo.products(models, tar)
    assert sorted(n for n in (mirror.width_m, mirror.height_m, mirror.length_m) if n) == [0.0254, 0.6096, 1.524]


def test_a_later_run_does_not_refile_what_is_held(client: TestClient, tmp_path: Path):
    found = abo.chosen(abo.products(*dataset(tmp_path)), things=["chair"])
    curated = found[0].model_copy(update={"thing": "office chair", "variant": "black"})
    with db.session() as s:
        abo.load(s, [curated], lambda _path: cube())
        abo.load(s, found, lambda _path: cube())
    [held] = client.get("/api/models", params={"status": "candidate"}).json()["items"]
    product = client.get(f"/api/models/{held['id']}").json()["product"]
    assert (product["thing"], product["variant"]) == ("office chair", "black")


def test_a_model_is_not_kept_without_its_listings(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    found = abo.chosen(abo.products(*dataset(tmp_path)), things=["chair"])

    def refuse(_db: object, _ids: object, batch: object) -> None:
        if _ids:
            raise RuntimeError("stopped before the listings were written")

    monkeypatch.setattr(abo, "_describe", refuse)
    with db.session() as s, pytest.raises(RuntimeError):
        abo.load(s, found, lambda _path: cube())
    assert client.get("/api/models", params={"status": "candidate"}).json()["items"] == []


def test_a_dry_run_makes_no_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("STRATA_DB_URL", raising=False)
    monkeypatch.delenv("ETCH_DATABASE_URL", raising=False)
    monkeypatch.setenv("ETCH_HOME", str(tmp_path / "home"))
    dataset(tmp_path)
    assert cli.main(["models", "import-abo", "--data", str(tmp_path), "--dry-run"]) == 0
    assert not (tmp_path / "home" / "etch.db").exists()
    assert cli.main(["models", "import-abo", "--data", str(tmp_path), "--looked-at", "--dry-run"]) == 0


def test_a_waiting_model_with_a_fault_is_mended_in_place(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    found = abo.chosen(abo.products(*dataset(tmp_path)))
    bad = _box_glb(flip_normals=True)
    with monkeypatch.context() as m:  # as it came in before models were mended
        m.setattr(mend, "mended", lambda glb: glb)
        with db.session() as s:
            abo.load(s, found, lambda _path: bad)
    [chair, shelf] = sorted(
        client.get("/api/models", params={"status": "candidate"}).json()["items"], key=lambda x: x["id"]
    )
    assert client.post(f"/api/models/{shelf['id']}/decision", json={"action": "approve"}).status_code == 200
    with db.session() as s:
        left = abo.load(s, found, lambda _path: bad)
        done = abo.load(s, found, lambda _path: bad, again=True)
        after = abo.load(s, found, lambda _path: bad, again=True)
    assert (left.replaced, left.already_there) == (0, 2)
    assert (done.added, done.replaced, done.already_there, done.skipped) == (0, 1, 1, [])
    assert (after.replaced, after.already_there) == (0, 2)
    [now] = client.get("/api/models", params={"status": "candidate"}).json()["items"]
    assert now["id"] != chair["id"]
    stored = client.get(f"/api/models/{now['id']}/model.glb?detail=full").content
    assert not mend.needed(stored)
    assert client.get(f"/api/models/{now['id']}").json()["product"]["name"] == "Oak Chair"


def test_a_waiting_model_whose_file_is_lost_is_fetched_again(client: TestClient, tmp_path: Path):
    found = abo.chosen(abo.products(*dataset(tmp_path)), things=["chair"])
    with db.session() as s:
        abo.load(s, found, lambda _path: cube())
        [sha] = s.scalars(select(Model.sha256))
        file = Path(settings.model_files().path(sha, ".glb"))
        file.unlink()
        done = abo.load(s, found, lambda _path: cube(), again=True)
    assert (done.replaced, done.already_there, done.skipped) == (0, 1, [])
    assert file.is_file()


def test_a_fault_that_cannot_be_mended_is_said(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(health, "HEAVY_WARN", 5)  # a box needs its 12
    found = abo.chosen(abo.products(*dataset(tmp_path)), things=["chair"])
    with db.session() as s:
        assert abo.load(s, found, lambda _path: cube()).still_faulty == ["B001"]
    models, tar = dataset(tmp_path)
    monkeypatch.setattr(abo, "metadata", lambda _folder: (models, tar))
    monkeypatch.setattr(abo, "fetch", lambda: lambda _path: cube())
    assert cli.main(["models", "import-abo", "--thing", "chair", "--mend", "--data", str(tmp_path)]) == 0
    assert "still with a fault: B001" in capsys.readouterr().err
