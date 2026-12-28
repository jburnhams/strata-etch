"""Scanned surfaces: fetched from a real server on loopback, checked, kept, and made into maps."""

import hashlib
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from strata_python import http_server as hs
from strata_python.http import Http

from etch import materials, scans, textures


def _picture(colour: tuple[int, int, int]) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (8, 8), colour).save(out, "PNG")
    return out.getvalue()


RED, FLAT, ROUGH = _picture((200, 40, 40)), _picture((128, 128, 255)), _picture((90, 90, 90))


@pytest.fixture
def served(http_server: hs.ScriptedServer, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A manifest of two scans on a local server: one as loose files, one zipped and fitted twice across."""
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        for name, data in (("c.png", RED), ("n.png", FLAT), ("r.png", ROUGH)):
            z.writestr(name, data)

    def file(path: str, data: bytes) -> list[str]:
        http_server.route("GET", path, data)
        return [f"{http_server.url}{path}", hashlib.sha256(data).hexdigest()]

    entries: dict[str, Any] = {
        "loose": {
            "source": "https://example.org/loose",
            "licence": "CC0-1.0",
            "colour": file("/c", RED),
            "normal": file("/n", FLAT),
            "roughness": file("/r", ROUGH),
        },
        "zipped": {
            "source": "https://example.org/zipped",
            "licence": "CC0-1.0",
            "repeat": 2,
            "crop": 0.5,
            "tint": "#28c828",
            "zip": file("/z", packed.getvalue()),
            "colour": "c.png",
            "normal": "n.png",
            "roughness": "r.png",
        },
    }
    monkeypatch.setattr(scans, "manifest", lambda: entries)
    monkeypatch.setattr(scans, "client", lambda: Http("etch-tests", min_interval=0, attempts=1))
    return entries


@pytest.mark.parametrize("name", ["loose", "zipped"])
def test_a_scan_is_fetched_once_and_made_into_maps(
    served: dict[str, Any], http_server: hs.ScriptedServer, name: str
) -> None:
    maps = scans.maps(name, 16)
    assert maps.albedo.shape == (16, 16, 3)
    assert maps.albedo[0, 0].tolist() == ([200, 40, 40] if name == "loose" else [40, 200, 40])
    assert (maps.roughness == 90).all()
    assert (maps.metallic == 0).all()
    asked = len(http_server.requests)
    scans.maps(name, 16)
    assert len(http_server.requests) == asked


def test_a_file_that_changed_or_is_gone_is_refused(served: dict[str, Any], http_server: hs.ScriptedServer) -> None:
    http_server.route("GET", "/z-gone", b"", status=404)
    served["loose"]["colour"][1] = "0" * 64
    with pytest.raises(ValueError, match="has changed"):
        scans.maps("loose", 16)
    served["zipped"]["zip"][0] += "-gone"
    with pytest.raises(ValueError, match="could not be fetched"):
        scans.maps("zipped", 16)


def test_a_scan_is_a_recipe(served: dict[str, Any]) -> None:
    assert textures.check_recipe("scanned:loose") == "scanned:loose"
    with pytest.raises(ValueError, match="not a shader preset"):
        textures.check_recipe("scanned:unknown")
    block = materials.Surfaced("#c02828", 0, 0.5, "scanned:loose")
    assert materials.swatch_glb_of(block, 128) != materials.swatch_glb_of(
        materials.Surfaced("#c02828", 0, 0.5, None), 128
    )
    assert materials.can_draw(block)


def test_every_scan_the_seeds_name_is_listed_with_where_it_came_from() -> None:
    rows = json.loads(Path(materials.SEED).read_text(encoding="utf-8"))
    named = {r["recipe"].removeprefix("scanned:") for r in rows if r["recipe"].startswith("scanned:")}
    assert named == set(scans.manifest())
    assert all(scans.credit(n).endswith("(CC0-1.0)") for n in named)


def test_every_listed_scan_is_a_recipe() -> None:
    assert all(textures.is_scanned_recipe(f"scanned:{name}") for name in scans.manifest())
