"""Scanned surfaces (CC0 photographs of real material) for the materials no program here draws recognisably.

`seeds/scans.json` names each one's page, licence and files with their SHA-256. Nothing is committed: a scan is fetched
the first time it is baked and kept in the cache, and a file that is not the one that was looked at is refused. One scan
is one tile a metre across, as the procedural maps are (`repeat` fits a smaller sheet several times into it), so a thing
larger than a metre shows it again. `crop` keeps a corner of the sheet, to draw a fine weave larger, and `tint`
moves its average to a colour, keeping the light and dark."""

import hashlib
import io
import json
import os
import zipfile
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from strata_python.files import write_bytes_atomic
from strata_python.http import Http
from strata_python.model3d.textures import PBRMaps

from etch import settings

MANIFEST = Path(__file__).with_name("seeds") / "scans.json"
USER_AGENT = "etch-materials/1.0 (https://github.com/jburnhams/strata-etch)"
MAPS = ("colour", "normal", "roughness")


@cache
def manifest() -> dict[str, dict[str, Any]]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def credit(name: str) -> str:
    entry = manifest()[name]
    return f"{entry['source']} ({entry['licence']})"


def variant(recipe: str | None) -> str:
    """What this look is called besides its material ("red brick" is a brick), empty for the material's own."""
    if not recipe or not recipe.startswith("scanned:"):
        return ""
    return str(manifest().get(recipe.removeprefix("scanned:"), {}).get("variant", ""))


def client() -> Http:
    return Http(USER_AGENT, https_only=True)


def _fetch(url: str, sha256: str) -> bytes:
    path = os.path.join(settings.cache_dir(), "scans", sha256)
    if os.path.isfile(path):
        return Path(path).read_bytes()
    reply = client().get(url)
    if not reply.ok:
        raise ValueError(f"The scan at {url} could not be fetched: {reply.error or reply.status}.")
    if hashlib.sha256(reply.body).hexdigest() != sha256:
        raise ValueError(f"The file at {url} is not the one that was checked; it has changed.")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_bytes_atomic(path, reply.body)
    return reply.body


def _files(entry: dict[str, Any]) -> list[bytes]:
    if "zip" not in entry:
        return [_fetch(*entry[m]) for m in MAPS]
    with zipfile.ZipFile(io.BytesIO(_fetch(*entry["zip"]))) as packed:
        return [packed.read(entry[m]) for m in MAPS]


def maps(name: str, size: int) -> PBRMaps:
    """The scan called `name` as maps `size` pixels square."""
    entry = manifest()[name]
    repeat = int(entry.get("repeat", 1))
    crop = float(entry.get("crop", 1))

    def square(data: bytes, mode: str) -> np.ndarray[Any, np.dtype[np.uint8]]:
        with Image.open(io.BytesIO(data)) as im:
            corner = im.convert(mode).crop((0, 0, round(im.width * crop), round(im.height * crop)))
            tile = np.asarray(corner.resize((size // repeat, size // repeat), Image.Resampling.LANCZOS))
        return np.tile(tile, (repeat, repeat, 1) if tile.ndim == 3 else (repeat, repeat))

    colour, normal, roughness = _files(entry)
    albedo = square(colour, "RGB")
    if tint := entry.get("tint"):
        target = np.array([int(tint[i : i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)
        albedo = np.clip(albedo * (target / np.maximum(albedo.mean(axis=(0, 1)), 1)), 0, 255).astype(np.uint8)
    return PBRMaps(
        size=size,
        albedo=albedo,
        normal=square(normal, "RGB"),
        roughness=square(roughness, "L"),
        metallic=np.zeros((size, size), dtype=np.uint8),
        ao=np.full((size, size), 255, dtype=np.uint8),
    )
