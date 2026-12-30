"""Amazon Berkeley Objects: which thing a product is, and that its model goes in with every listing beside it."""

import gzip
import io
import json
import tarfile
from pathlib import Path
from typing import Any

import shapes
from fastapi.testclient import TestClient
from strata_python.model3d import gltf

from etch import db
from etch.solid import abo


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
    found = list(abo.products(*dataset(tmp_path)))
    assert [p.thing for p in abo.chosen(found, per_thing=1, limit=1)] == ["chair"]
    assert [p.thing for p in abo.chosen(found, things=["bookcase"])] == ["bookcase"]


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
    assert len(abo.choices(abo.LOOKED_AT)) == 104


def test_no_email_address_is_kept():
    listing = {"bullet_point": [{"value": "ask a@shop.example"}, {"value": "oak"}], "note": "b@c.de", "id": "1"}
    assert abo.scrubbed(listing) == {"bullet_point": [{"value": "oak"}], "id": "1"}
