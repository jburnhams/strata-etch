"""The pictures inside a model's file: how large they are kept, and how large and in what format they are sent.

A bought or scanned model comes with 4096-pixel PNGs, which are nearly all of its 40 MB, and a lighter mesh carries them
along unchanged. So a model that comes in is kept with its pictures as WebP, sized per picture by its unwrapped
world-space display span (`strata_python.model3d.normalize.compress_textures`) and capped by `texture_size`, all together
within `texture_mb`; each level of detail has them smaller still (`SIDES`); and a reader without WebP asks for JPEG or PNG
(`textures=`).
A model already in the library keeps the bytes it has, as games ask for it by number and are promised the same file."""

import math
from typing import Literal

from strata_python.model3d import detail, gltf
from strata_python.model3d.normalize import TextureFormat, compress_textures, texture_tier_for_size

from etch import settings

Format = Literal["webp", "jpeg", "png"]
VERSION = 1  # raise it when what `sent` makes changes: it is in the cached files' names
KEPT_QUALITY = 90  # what is kept is encoded once more on its way out, so it loses as little as is worth the space
# The longest side at each level. 1024 is what a prepared model is given too (strata-python's `looks.light`).
SIDES: dict[detail.Level, int] = {"medium": 1024, "low": 512, "tiny": 256, "speck": 128}


def has_pictures(glb: bytes) -> bool:
    return bool(gltf.split_glb(glb)[0].get("images"))


def _pictures(glb: bytes, side: int, to: TextureFormat = "webp", quality: int = 82) -> bytes:
    if not has_pictures(glb):
        return glb
    # -1: an even roughness map stays a map. Folding it into a number is `normalize`'s business, asked for by name.
    return compress_textures(
        glb, max_texture_size=side, texture_format=to, webp_quality=quality, orm_variance_threshold=-1, convert=True
    ).glb


def _valid_span(across: float | None) -> float | None:
    return across if across is not None and math.isfinite(across) and across > 0.0 else None


def side_for(across: float | None) -> int:
    """The longest side a picture is kept at for a world-space display span of `across` metres; None uses `texture_size`."""
    return texture_tier_for_size(_valid_span(across), settings.texture_size())


def pictures_bytes(glb: bytes) -> int:
    doc, _ = gltf.split_glb(glb)
    return sum(doc["bufferViews"][image["bufferView"]]["byteLength"] for image in doc.get("images", []))


def kept(glb: bytes, across: float | None = None) -> bytes:
    """A model's file as the library keeps it. A file without pictures is kept byte for byte. When `across` is known,
    each picture is sized by its unwrapped world-space display span; one still over `texture_mb` has its largest
    pictures halved from the source down to `SMALLEST_TEXTURE` so nothing is lossy-encoded twice."""
    if not has_pictures(glb):
        return glb
    return compress_textures(
        glb,
        max_texture_size=settings.texture_size(),
        physical_size_m=_valid_span(across),
        max_texture_bytes=max(1, int(settings.texture_mb() * 1e6)),
        min_texture_size=settings.SMALLEST_TEXTURE,
        texture_format="webp",
        webp_quality=KEPT_QUALITY,
        orm_variance_threshold=-1,
        convert=True,
    ).glb


def sent(glb: bytes, level: detail.Level = "medium") -> bytes:
    """A lighter copy's file, with pictures to match."""
    return _pictures(glb, SIDES[level])


def in_format(glb: bytes, to: Format) -> bytes:
    """The file with every picture in one format, at the size it has. For `jpeg`, what a JPEG would spoil is PNG: anything
    see-through, and the maps that hold directions and roughness rather than colours."""
    return _pictures(glb, settings.LARGEST_TEXTURE, to)
