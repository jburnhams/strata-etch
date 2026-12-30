"""Textures: made smaller and WebP as a model comes in, smaller again at each level, and sent in the format asked for."""

import hashlib
import io
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from strata_python.model3d import gltf

from etch import cli, db, settings
from etch.models import Model
from etch.solid import importer, library, shrink
from tests.unit.test_normalize_api import _image_sizes, _indexed_textured_sphere_glb, _submit_and_approve, _textured_glb


def _formats(glb: bytes) -> set[str]:
    """What the pictures are, by their own bytes."""
    doc, binary = gltf.split_glb(glb)
    found: set[str] = set()
    for image in doc["images"]:
        view = doc["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        with Image.open(io.BytesIO(binary[start : start + view["byteLength"]])) as im:
            found.add(im.format or "")
    return found


def _stored(model_id: int) -> bytes:
    with db.session() as s:
        return Path(library.glb_path(s.get_one(Model, model_id).sha256)).read_bytes()


def test_a_model_that_comes_in_is_kept_small_and_as_webp(client: TestClient) -> None:
    assert client.put("/api/settings", json={"texture_size": "256"}).status_code == 200
    sent = _textured_glb()  # 512 and 64 pixels, PNG
    kept = _stored(_submit_and_approve(client, sent)["id"])
    assert _image_sizes(kept) == [(256, 256), (64, 64)]
    assert _formats(kept) == {"WEBP"}
    assert len(kept) < len(sent) / 4
    assert shrink.kept(kept) == kept  # nothing is lost a second time


def test_sending_a_model_again_finds_the_one_kept(client: TestClient) -> None:
    first = _submit_and_approve(client, _textured_glb())["id"]
    assert _submit_and_approve(client, _textured_glb())["id"] == first


def test_a_model_sent_again_after_the_settings_change_keeps_its_file(client: TestClient) -> None:
    first = _submit_and_approve(client, _textured_glb())["id"]
    before = _stored(first)
    assert client.put("/api/settings", json={"texture_size": "128"}).status_code == 200
    with db.session() as s:
        sent = _textured_glb()
        args = {"name": "poster", "variant": "", "category": "object", "source": "unit test", "key": "test-poster"}
        assert importer.submit(s, **args, glb=sent) == first
        m = s.get_one(Model, first)
        assert (m.status, m.came_as) == ("approved", hashlib.sha256(sent).hexdigest())
        Path(library.glb_path(m.sha256)).unlink()  # a lost file is made again, by the settings of now
        assert importer.submit(s, **args, glb=sent) == first
        assert (m.status, m.size_bytes) == ("approved", len(_stored(first)))
    assert _stored(first) != before
    assert _image_sizes(_stored(first)) == [(128, 128), (64, 64)]


def test_a_model_from_before_keeps_its_file_and_number(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    glb = _textured_glb()
    with monkeypatch.context() as m:
        m.setattr(shrink, "kept", lambda data, across: data)  # as the importer was
        old = _submit_and_approve(client, glb)["id"]
    with db.session() as s:
        again = importer.submit(
            s, name="poster", variant="", category="object", source="unit test", key="test-poster", glb=glb
        )
        assert again == old
        assert s.get_one(Model, old).sha256 == hashlib.sha256(glb).hexdigest()
        assert s.get_one(Model, old).status == "approved"


@pytest.mark.parametrize("skinned", [False, True])
def test_a_viewer_is_sent_smaller_ones_and_the_server_keeps_the_rest(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, skinned: bool
) -> None:
    monkeypatch.setitem(shrink.SIDES, "medium", 32)
    monkeypatch.setitem(shrink.SIDES, "low", 16)
    made = _submit_and_approve(client, _indexed_textured_sphere_glb(with_skin=skinned), name="globe")
    url = f"/api/v1/instances/{made['id']}/model.glb"
    full = client.get(url, params={"detail": "full"}).content
    assert full == _stored(made["id"])
    usual = client.get(url).content  # a skinned one has no lighter mesh, and gets smaller pictures all the same
    assert max(_image_sizes(usual)[0]) == 32 < max(_image_sizes(full)[0])
    assert gltf.Glb(usual).triangles == gltf.Glb(full).triangles  # so simple a mesh is left whole at medium
    assert client.get(url).content == usual
    if not skinned:
        low = client.get(url, params={"detail": "low"}).content
        assert max(_image_sizes(low)[0]) == 16
        assert gltf.Glb(low).triangles < gltf.Glb(full).triangles


def test_every_route_sends_the_format_asked_for(client: TestClient) -> None:
    made = _submit_and_approve(client, _textured_glb())
    for route in (
        f"/api/models/{made['id']}",
        "/api/v1/models/poster",
        f"/api/v1/concepts/{made['concept_id']}",
        f"/api/v1/instances/{made['id']}",
    ):
        for asked, format in (("png", "PNG"), ("jpeg", "JPEG"), ("webp", "WEBP")):
            got = client.get(f"{route}/model.glb", params={"textures": asked})
            assert got.status_code == 200, got.text
            assert _formats(got.content) == {format}, (route, asked)
            assert ("EXT_texture_webp" in gltf.split_glb(got.content)[0].get("extensionsRequired", [])) is (
                asked == "webp"
            )
        assert client.get(f"{route}/model.glb", params={"textures": "bmp"}).status_code == 422
    small = client.get("/api/v1/models/poster/model.glb", params={"textures": "png", "max_texture": 64})
    assert _formats(small.content) == {"PNG"}
    assert np.max(_image_sizes(small.content)) == 64


def test_the_command_line_writes_the_format_asked_for(client: TestClient, tmp_path: Path) -> None:
    _submit_and_approve(client, _textured_glb())
    out = tmp_path / "poster.glb"
    assert cli.main(["models", "get", "poster", "--textures", "png", "-o", str(out)]) == 0
    assert _formats(out.read_bytes()) == {"PNG"}
    with pytest.raises(SystemExit, match="--textures require"):
        cli.main(["models", "get", "poster", "--textures", "png"])


def test_a_model_without_pictures_is_left_alone(client: TestClient) -> None:
    plain = _indexed_textured_sphere_glb(with_skin=True)
    doc, binary = gltf.split_glb(plain)
    for key in ("images", "textures"):
        del doc[key]
    doc["materials"][0]["pbrMetallicRoughness"] = {"baseColorFactor": [1, 0, 0, 1]}
    plain = gltf.join_glb(doc, binary)
    assert shrink.kept(plain) == shrink.in_format(plain, "png") == plain
    made = _submit_and_approve(client, plain, name="ball")
    assert client.get(f"/api/models/{made['id']}/model.glb").content == plain


def test_the_size_is_a_number_of_pixels(client: TestClient) -> None:
    assert settings.texture_size() == 2048
    for name, bad in (("texture_size", ("", "large", "63", "8193")), ("texture_mb", ("", "0", "nan", "1001"))):
        for value in bad:
            assert client.put("/api/settings", json={name: value}).status_code == 400, value


def test_how_large_is_by_the_things_own_size(client: TestClient) -> None:
    assert [shrink.side_for(m) for m in (0.1, 0.25, 0.99, 1.0, 3.0, None)] == [512, 1024, 1024, 2048, 2048, 2048]
    assert client.put("/api/settings", json={"texture_size": "600"}).status_code == 200
    assert [shrink.side_for(m) for m in (0.1, 0.5, 3.0, None)] == [512, 600, 600, 600]


def test_the_importer_goes_by_real_metres(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shrink, "BY_SIZE", ((2.0, 128),))
    kept = _stored(
        _submit_and_approve(client, _textured_glb())["id"]
    )  # a metre across, and an authored one is in metres
    assert _image_sizes(kept) == [(128, 128), (64, 64)]


def test_a_model_over_the_megabytes_has_its_largest_pictures_halved(client: TestClient) -> None:
    whole = shrink.kept(_textured_glb())
    limit = shrink.pictures_bytes(whole) / 2e6
    assert client.put("/api/settings", json={"texture_mb": str(limit)}).status_code == 200
    out = shrink.kept(_textured_glb())
    assert _image_sizes(out) == [(256, 256), (64, 64)]  # the small one is not touched
    assert shrink.pictures_bytes(out) <= limit * 1e6
    assert client.put("/api/settings", json={"texture_mb": "0.0000001"}).status_code == 200
    assert _image_sizes(shrink.kept(_textured_glb())) == [(64, 64), (64, 64)]  # and it stops
    assert client.put("/api/settings", json={"texture_size": "300"}).status_code == 200
    assert _image_sizes(shrink.kept(_textured_glb())) == [(64, 64), (64, 64)]  # there, from any size
