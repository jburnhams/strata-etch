"""Unit tests for `?normalize=`, `?max_texture=`, `?texture=` coexistence, and `etch models get` flags."""

from __future__ import annotations

import base64
import io
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from strata_python.model3d import gltf

from etch import cli, db, materials, textures
from etch.solid import library
from tests.unit.test_colours import BODY, _flat_cars
from tests.unit.test_materials import _known


def _png_bytes(arr: np.ndarray[Any, Any]) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _textured_glb() -> bytes:
    """Single-triangle GLB with one uniform tiling texture (Pass 1) and one noisy 512x512 texture (Pass 2)."""
    rng = np.random.default_rng(7)
    noisy = rng.integers(0, 256, size=(512, 512, 3), dtype=np.uint8)
    uniform = np.full((64, 64, 3), [140, 120, 100], dtype=np.uint8)
    noisy_png = _png_bytes(noisy)
    uniform_png = _png_bytes(uniform)

    pos = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32).tobytes()
    uv = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]], dtype=np.float32).tobytes()

    chunks: list[bytes] = []
    views: list[dict[str, int]] = []

    def add_chunk(raw: bytes) -> int:
        offset = sum(len(c) for c in chunks)
        pad = (-len(raw)) % 4
        chunks.append(raw + b"\x00" * pad)
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw)})
        return len(views) - 1

    bv_pos = add_chunk(pos)
    bv_uv = add_chunk(uv)
    bv_noisy = add_chunk(noisy_png)
    bv_uniform = add_chunk(uniform_png)
    blob = b"".join(chunks)

    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "root", "mesh": 0}],
        "meshes": [
            {
                "name": "panel",
                "primitives": [
                    {"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "material": 0},
                    {"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "material": 1},
                ],
            }
        ],
        "materials": [
            {
                "name": "bespoke_poster",
                "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}},
            },
            {
                "name": "stone_tile_wall",
                "pbrMetallicRoughness": {"baseColorTexture": {"index": 1}},
            },
        ],
        "textures": [{"source": 0}, {"source": 1}],
        "images": [
            {"bufferView": bv_noisy, "mimeType": "image/png"},
            {"bufferView": bv_uniform, "mimeType": "image/png"},
        ],
        "accessors": [
            {
                "bufferView": bv_pos,
                "componentType": 5126,
                "count": 3,
                "type": "VEC3",
                "min": [0.0, 0.0, 0.0],
                "max": [1.0, 1.0, 0.0],
            },
            {"bufferView": bv_uv, "componentType": 5126, "count": 3, "type": "VEC2"},
        ],
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    return gltf.join_glb(doc, blob)


def _image_sizes(glb: bytes) -> list[tuple[int, int]]:
    doc, blob = gltf.split_glb(glb)
    out: list[tuple[int, int]] = []
    for img in doc.get("images", []):
        view = doc["bufferViews"][img["bufferView"]]
        start = view.get("byteOffset", 0)
        raw = blob[start : start + view["byteLength"]]
        with Image.open(io.BytesIO(raw)) as loaded:
            out.append(loaded.size)
    return out


def _submit_and_approve(client: TestClient, glb: bytes, name: str = "poster") -> dict[str, Any]:
    posted = client.post(
        "/api/v1/models",
        json={
            "name": name,
            "variant": "",
            "category": "object",
            "source": "unit test",
            "key": f"test-{name}",
            "glb": base64.b64encode(glb).decode("ascii"),
        },
    )
    assert posted.status_code == 200, posted.text
    model_id = posted.json()["id"]
    decided = client.post(f"/api/models/{model_id}/decision", json={"action": "approve"})
    assert decided.status_code == 200, decided.text
    return decided.json()


def test_model_glb_normalize_and_max_texture_across_routes(client: TestClient) -> None:
    meta = _submit_and_approve(client, _textured_glb(), name="poster")
    model_id = meta["id"]
    concept_id = meta["concept_id"]

    # Un-transformed fast path returns the original 512x512 and 64x64 images unchanged.
    raw = client.get(f"/api/models/{model_id}/model.glb")
    assert raw.status_code == 200
    assert _image_sizes(raw.content) == [(512, 512), (64, 64)]

    routes = (
        f"/api/models/{model_id}/model.glb",
        "/api/v1/models/poster/model.glb",
        f"/api/v1/concepts/{concept_id}/model.glb",
        f"/api/v1/instances/{model_id}/model.glb",
    )
    for route in routes:
        capped = client.get(route, params={"max_texture": 256})
        assert capped.status_code == 200, route
        assert capped.content[:4] == b"glTF"
        capped_doc, _ = gltf.split_glb(capped.content)
        assert {img["mimeType"] for img in capped_doc["images"]} == {"image/webp"}
        assert "EXT_texture_webp" in capped_doc["extensionsRequired"]
        sizes = _image_sizes(capped.content)
        assert max(max(w, h) for w, h in sizes) <= 256

        norm = client.get(route, params={"normalize": "true"})
        assert norm.status_code == 200, route
        assert norm.headers["cache-control"] == "public, max-age=300"
        norm_doc, _ = gltf.split_glb(norm.content)
        assert len(norm_doc["images"]) == 1  # stone_tile_wall generalized away
        assert norm_doc["images"][0]["mimeType"] == "image/webp"
        assert "EXT_texture_webp" in norm_doc["extensionsRequired"]

        norm_cap = client.get(route, params={"normalize": "true", "max_texture": 128})
        assert norm_cap.status_code == 200, route
        norm_cap_doc, _ = gltf.split_glb(norm_cap.content)
        assert norm_cap_doc["images"][0]["mimeType"] == "image/webp"
        assert "EXT_texture_webp" in norm_cap_doc["extensionsRequired"]
        cap_sizes = _image_sizes(norm_cap.content)
        assert len(cap_sizes) == 1
        assert max(cap_sizes[0]) <= 128

    # Bounds validation returns 422 outside 64..2048.
    for route in routes:
        assert client.get(route, params={"max_texture": 32}).status_code == 422
        assert client.get(route, params={"max_texture": 4096}).status_code == 422


def test_texture_bake_coexists_with_max_texture(
    client: TestClient, taxonomy: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Stand-in baker injects `_textured_glb()` (512x512 noisy + 64x64 uniform PNG) so max_texture=128 runs after paint_model.
    baked_glb = tmp_path / "baked.glb"
    baked_glb.write_bytes(_textured_glb())
    script = tmp_path / "stand_in.py"
    script.write_text(
        f'import shutil, sys\nassert sys.argv[3] == "256", f"expected 256, got {{sys.argv[3]!r}}"\nshutil.copy({str(baked_glb)!r}, sys.argv[2])\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(textures, "WORKER", script)
    monkeypatch.setenv("ETCH_INFINIGEN_PYTHON", sys.executable)

    file = _known(taxonomy, tmp_path)
    looks = json.loads(file.read_text(encoding="utf-8"))
    looks[0]["recipe"] = "base_materials.leather:leather_animal_preset"
    file.write_text(json.dumps(looks), encoding="utf-8")
    with db.session() as s:
        for look_id in materials.load(s, file):
            materials.set_status(s, look_id, "approved")
        s.commit()
    _flat_cars(client)
    assert client.put("/api/models/3/parts", json=BODY).status_code == 200

    # `?texture=256` remains the procedural bake size; `?max_texture=128` runs independently after painting.
    res = client.get("/api/models/3/model.glb", params={"material": "oak", "texture": 256, "max_texture": 128})
    assert res.status_code == 200
    assert res.headers["X-Etch-Colours"] == "material.body=oak;texture=256"
    assert res.headers["cache-control"] == "public, max-age=300"
    sizes = _image_sizes(res.content)
    assert len(sizes) >= 1
    assert max(max(w, h) for w, h in sizes) <= 128


def test_cli_models_get_normalize_and_max_texture(client: TestClient, tmp_path: Path) -> None:
    _submit_and_approve(client, _textured_glb(), name="poster")

    with pytest.raises(SystemExit, match="require -o/--out"):
        cli.main(["models", "get", "poster", "--normalize"])
    with pytest.raises(SystemExit, match="require -o/--out"):
        cli.main(["models", "get", "poster", "--max-texture", "128"])
    with pytest.raises(SystemExit, match="between 64 and 2048"):
        cli.main(["models", "get", "poster", "--max-texture", "32", "-o", str(tmp_path / "bad.glb")])

    norm_out = tmp_path / "poster-norm.glb"
    assert cli.main(["models", "get", "poster", "--normalize", "--max-texture", "128", "-o", str(norm_out)]) == 0
    norm_sizes = _image_sizes(norm_out.read_bytes())
    assert len(norm_sizes) == 1
    assert max(norm_sizes[0]) <= 128

    cap_out = tmp_path / "poster-cap.glb"
    assert cli.main(["models", "get", "poster", "--max-texture", "256", "-o", str(cap_out)]) == 0
    cap_sizes = _image_sizes(cap_out.read_bytes())
    assert len(cap_sizes) == 2
    assert max(max(w, h) for w, h in cap_sizes) <= 256

    # Reject overwriting the stored source GLB directly or via symlink.
    with db.session() as s:
        src_path = Path(library.glb_path(library.find(s, "poster", "").sha256))
    src_bytes = src_path.read_bytes()
    with pytest.raises(SystemExit, match="must not overwrite"):
        cli.main(["models", "get", "poster", "--normalize", "-o", str(src_path)])
    link_path = tmp_path / "poster-link.glb"
    link_path.symlink_to(src_path)
    with pytest.raises(SystemExit, match="must not overwrite"):
        cli.main(["models", "get", "poster", "--max-texture", "128", "-o", str(link_path)])
    assert src_path.read_bytes() == src_bytes


def _indexed_textured_sphere_glb(*, with_skin: bool = False) -> bytes:
    """Indexed textured sphere GLB (512x512 noisy PNG) for testing LODs and WebP normalization."""
    import math

    rng = np.random.default_rng(19)
    tex_png = _png_bytes(rng.integers(0, 256, size=(512, 512, 3), dtype=np.uint8))
    seg, rings = 48, 32
    pts: list[list[float]] = []
    uvs: list[list[float]] = []
    faces: list[int] = []
    for j in range(rings + 1):
        phi = math.pi * j / rings
        for i in range(seg + 1):
            th = 2.0 * math.pi * i / seg
            pts.append(
                [
                    0.5 * math.sin(phi) * math.cos(th),
                    0.5 * math.cos(phi),
                    0.5 * math.sin(phi) * math.sin(th),
                ]
            )
            uvs.append([i / seg, j / rings])
    stride = seg + 1
    for j in range(rings):
        for i in range(seg):
            a = j * stride + i
            b = a + 1
            c = a + stride
            d = c + 1
            if j > 0:
                faces.extend([a, b, c])
            if j < rings - 1:
                faces.extend([b, d, c])
    pos = np.asarray(pts, dtype=np.float32)
    uv = np.asarray(uvs, dtype=np.float32)
    idx = np.asarray(faces, dtype=np.uint32)

    chunks: list[bytes] = []
    views: list[dict[str, int]] = []

    def add_chunk(raw: bytes) -> int:
        offset = sum(len(c) for c in chunks)
        chunks.append(raw + b"\x00" * ((-len(raw)) % 4))
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw)})
        return len(views) - 1

    bv_pos = add_chunk(pos.tobytes())
    bv_uv = add_chunk(uv.tobytes())
    bv_idx = add_chunk(idx.tobytes())
    bv_tex = add_chunk(tex_png)
    attrs: dict[str, int] = {"POSITION": 0, "TEXCOORD_0": 1}
    accessors: list[dict[str, Any]] = [
        {
            "bufferView": bv_pos,
            "componentType": 5126,
            "count": len(pos),
            "type": "VEC3",
            "min": pos.min(axis=0).tolist(),
            "max": pos.max(axis=0).tolist(),
        },
        {"bufferView": bv_uv, "componentType": 5126, "count": len(uv), "type": "VEC2"},
        {"bufferView": bv_idx, "componentType": 5125, "count": len(idx), "type": "SCALAR"},
    ]
    nodes: list[dict[str, Any]] = [{"name": "sphere", "mesh": 0}]
    scene_nodes = [0]
    skins: list[dict[str, Any]] = []
    if with_skin:
        bv_j = add_chunk(np.zeros((len(pos), 4), dtype=np.uint8).tobytes())
        bv_w = add_chunk(np.tile(np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32), (len(pos), 1)).tobytes())
        bv_ibm = add_chunk(np.eye(4, dtype=np.float32).reshape(1, 16).tobytes())
        attrs["JOINTS_0"] = len(accessors)
        accessors.append({"bufferView": bv_j, "componentType": 5121, "count": len(pos), "type": "VEC4"})
        attrs["WEIGHTS_0"] = len(accessors)
        accessors.append({"bufferView": bv_w, "componentType": 5126, "count": len(pos), "type": "VEC4"})
        ibm_acc = len(accessors)
        accessors.append({"bufferView": bv_ibm, "componentType": 5126, "count": 1, "type": "MAT4"})
        nodes.append({"name": "root"})
        nodes[0]["skin"] = 0
        scene_nodes = [0, 1]
        skins = [{"joints": [1], "inverseBindMatrices": ibm_acc}]

    blob = b"".join(chunks)
    doc: dict[str, Any] = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": scene_nodes}],
        "nodes": nodes,
        "meshes": [{"name": "sphere", "primitives": [{"attributes": attrs, "indices": 2, "material": 0}]}],
        "materials": [{"name": "globe", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"source": 0}],
        "images": [{"bufferView": bv_tex, "mimeType": "image/png"}],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    if skins:
        doc["skins"] = skins
    return gltf.join_glb(doc, blob)


def test_textured_model_exposes_levels_while_skinned_does_not(client: TestClient) -> None:
    full_glb = _indexed_textured_sphere_glb()
    meta = _submit_and_approve(client, full_glb, name="globe")
    model_id = meta["id"]

    info = client.get(f"/api/models/{model_id}")
    assert info.status_code == 200
    level_names = [entry["level"] for entry in info.json()["levels"]]
    assert level_names == ["full", "medium", "low", "tiny", "speck"]

    low = client.get(f"/api/models/{model_id}/model.glb", params={"detail": "low"})
    assert low.status_code == 200
    assert gltf.Glb(low.content).triangles < gltf.Glb(full_glb).triangles
    assert len(low.content) <= len(full_glb)
    assert "TEXCOORD_0" in gltf.split_glb(low.content)[0]["meshes"][0]["primitives"][0]["attributes"]

    norm = client.get(f"/api/models/{model_id}/model.glb", params={"normalize": "true", "max_texture": 128})
    assert norm.status_code == 200
    norm_doc, _ = gltf.split_glb(norm.content)
    assert norm_doc["images"][0]["mimeType"] == "image/webp"
    assert "EXT_texture_webp" in norm_doc["extensionsRequired"]
    assert max(_image_sizes(norm.content)[0]) <= 128

    skinned_meta = _submit_and_approve(client, _indexed_textured_sphere_glb(with_skin=True), name="rigged")
    skinned_info = client.get(f"/api/models/{skinned_meta['id']}")
    assert skinned_info.status_code == 200
    assert skinned_info.json()["levels"] == []
