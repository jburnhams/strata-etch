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
    assert [shrink.side_for(m) for m in (0.1, 0.25, 0.99, 1.0, 3.0, None, 0.0, -1.0, float("nan"))] == [
        512,
        1024,
        1024,
        2048,
        2048,
        2048,
        2048,
        2048,
        2048,
    ]
    assert client.put("/api/settings", json={"texture_size": "600"}).status_code == 200
    assert [shrink.side_for(m) for m in (0.1, 0.5, 3.0, None)] == [512, 600, 600, 600]


def _single_tex_glb(
    verts: np.ndarray,
    uvs: np.ndarray,
    indices: np.ndarray,
    tex_size: int = 1024,
) -> bytes:
    noisy = np.random.default_rng(19).integers(0, 256, size=(tex_size, tex_size, 3), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(noisy, mode="RGB").save(buf, format="PNG")
    png = buf.getvalue()

    chunks: list[bytes] = []
    views: list[dict[str, int]] = []

    def add_chunk(raw: bytes) -> int:
        offset = sum(len(c) for c in chunks)
        chunks.append(raw + b"\x00" * ((-len(raw)) % 4))
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw)})
        return len(views) - 1

    bv_pos = add_chunk(verts.astype(np.float32).tobytes())
    bv_uv = add_chunk(uvs.astype(np.float32).tobytes())
    bv_idx = add_chunk(indices.astype(np.uint16).tobytes())
    bv_img = add_chunk(png)
    blob = b"".join(chunks)

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "root", "mesh": 0}],
        "meshes": [
            {
                "name": "mesh",
                "primitives": [
                    {"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0},
                ],
            }
        ],
        "materials": [{"name": "mat", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"source": 0}],
        "images": [{"bufferView": bv_img, "mimeType": "image/png"}],
        "accessors": [
            {
                "bufferView": bv_pos,
                "componentType": 5126,
                "count": len(verts),
                "type": "VEC3",
                "min": [float(x) for x in verts.min(axis=0)],
                "max": [float(x) for x in verts.max(axis=0)],
            },
            {"bufferView": bv_uv, "componentType": 5126, "count": len(uvs), "type": "VEC2"},
            {"bufferView": bv_idx, "componentType": 5123, "count": len(indices), "type": "SCALAR"},
        ],
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    return gltf.join_glb(doc, blob)


def _quad_glb(side_m: float, uv_scale: float = 1.0) -> bytes:
    verts = np.array([[0.0, 0.0, 0.0], [side_m, 0.0, 0.0], [side_m, side_m, 0.0], [0.0, side_m, 0.0]], dtype=np.float32)
    uvs = np.array([[0.0, 0.0], [uv_scale, 0.0], [uv_scale, uv_scale], [0.0, uv_scale]], dtype=np.float32)
    idx = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint16)
    return _single_tex_glb(verts, uvs, idx)


def _wrapped_box_glb(width: float, height: float, depth: float, uv_area_total: float = 0.8) -> bytes:
    hx, hy, hz = width * 0.5, height * 0.5, depth * 0.5
    quads = [
        [[-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz]],
        [[hx, -hy, -hz], [-hx, -hy, -hz], [-hx, hy, -hz], [hx, hy, -hz]],
        [[-hx, -hy, -hz], [-hx, -hy, hz], [-hx, hy, hz], [-hx, hy, -hz]],
        [[hx, -hy, hz], [hx, -hy, -hz], [hx, hy, -hz], [hx, hy, hz]],
        [[-hx, hy, hz], [hx, hy, hz], [hx, hy, -hz], [-hx, hy, -hz]],
        [[-hx, -hy, -hz], [hx, -hy, -hz], [hx, -hy, hz], [-hx, -hy, hz]],
    ]
    verts_list: list[list[float]] = []
    uv_list: list[list[float]] = []
    idx_list: list[int] = []
    tile_w = 1.0 / 3.0
    tile_h = (uv_area_total / 6.0) / tile_w
    for fi, q in enumerate(quads):
        base = len(verts_list)
        verts_list.extend(q)
        u0, v0 = (fi % 3) * tile_w, (fi // 3) * tile_h
        uv_list.extend([[u0, v0], [u0 + tile_w, v0], [u0 + tile_w, v0 + tile_h], [u0, v0 + tile_h]])
        idx_list.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    return _single_tex_glb(np.array(verts_list), np.array(uv_list), np.array(idx_list))


def test_the_importer_goes_by_real_metres(client: TestClient) -> None:
    small_quad = _stored(_submit_and_approve(client, _quad_glb(0.20), name="badge")["id"])
    assert _image_sizes(small_quad) == [(512, 512)]

    # A 0.24 m 6-sided wrapped book atlas spans ~0.62 m unwrapped, so it keeps 1024px instead of 512px.
    wrapped_book = _stored(_submit_and_approve(client, _wrapped_box_glb(0.24, 0.24, 0.20), name="book")["id"])
    assert _image_sizes(wrapped_book) == [(1024, 1024)]

    # A 1.0 m panel tiled 5x5 spans 0.20 m per repeat, so it caps at 512px instead of 2048px.
    tiled_panel = _stored(_submit_and_approve(client, _quad_glb(1.0, uv_scale=5.0), name="fabric")["id"])
    assert _image_sizes(tiled_panel) == [(512, 512)]

    # A degenerate zero-bounds GLB falls back to `texture_size` instead of raising ValueError.
    zero_bounds = _stored(_submit_and_approve(client, _quad_glb(0.0), name="point")["id"])
    assert _image_sizes(zero_bounds) == [(1024, 1024)]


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
