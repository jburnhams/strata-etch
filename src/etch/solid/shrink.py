"""The pictures inside a model's file: how large they are kept, and how large and in what format they are sent.

A bought or scanned model comes with 4096-pixel PNGs, which are nearly all of its 40 MB, and a lighter mesh carries them
along unchanged. So a model that comes in is kept with its pictures as WebP, no larger than the thing's real size calls for
(`BY_SIZE`) or the `texture_size` setting allows, and all together within `texture_mb`; each level of detail has them smaller
still (`SIDES`); and a reader without WebP asks for JPEG or PNG (`textures=`).
A model already in the library keeps the bytes it has, as games ask for it by number and are promised the same file."""

from typing import Literal

from strata_python.model3d import detail, gltf
from strata_python.model3d.normalize import TextureFormat, compress_textures

from etch import settings

Format = Literal["webp", "jpeg", "png"]
VERSION = 1  # raise it when what `sent` makes changes: it is in the cached files' names
KEPT_QUALITY = 90  # what is kept is encoded once more on its way out, so it loses as little as is worth the space
# How long a side the pictures of a thing are kept at, by its own longest side in metres: a cup is never seen as large as a
# sofa. Anything longer, or whose real size is not known, has what `texture_size` allows.
BY_SIZE = ((0.25, 512), (1.0, 1024))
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


def side_for(across: float | None) -> int:
    """The longest side a picture is kept at on a thing `across` metres at its longest; None when nobody knows."""
    most = settings.texture_size()
    if across is None:
        return most
    return min(most, next((side for up_to, side in BY_SIZE if across < up_to), most))


def pictures_bytes(glb: bytes) -> int:
    doc, _ = gltf.split_glb(glb)
    return sum(doc["bufferViews"][image["bufferView"]]["byteLength"] for image in doc.get("images", []))


def kept(glb: bytes, across: float | None = None) -> bytes:
    """A model's file as the library keeps it. A file without pictures is kept byte for byte. One still over `texture_mb`
    has its largest pictures halved until it is not: a model of forty parts may have forty sets, each small enough alone."""
    side = side_for(across)
    out = _pictures(glb, side, quality=KEPT_QUALITY)
    while pictures_bytes(out) > settings.texture_mb() * 1e6 and side > settings.SMALLEST_TEXTURE:
        side = max(settings.SMALLEST_TEXTURE, side // 2)
        out = _pictures(glb, side, quality=KEPT_QUALITY)  # from the one that came, so nothing is encoded twice
    return out


def sent(glb: bytes, level: detail.Level = "medium") -> bytes:
    """A lighter copy's file, with pictures to match."""
    return _pictures(glb, SIDES[level])


def in_format(glb: bytes, to: Format) -> bytes:
    """The file with every picture in one format, at the size it has. For `jpeg`, what a JPEG would spoil is PNG: anything
    see-through, and the maps that hold directions and roughness rather than colours."""
    return _pictures(glb, settings.LARGEST_TEXTURE, to)
