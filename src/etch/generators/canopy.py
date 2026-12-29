"""A tileable picture of dense foliage, made by dropping very many copies of real leaf models on top of each other and
looking straight down on the heap: colour, and a normal map to light it by.

For the solid body under a hedge (or a bush, a tree crown, a forest floor): made from the same models that stand on it,
so the two blend. Pure numpy and seeded, so the same models and settings always give the same picture."""

from __future__ import annotations

import io
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from PIL import Image
from strata_python.model3d import gltf

VERSION = 1  # raise when the picture changes, so that what is kept is made again
_SUPER = 2  # drawn this many times larger and averaged down, to smooth leaf edges
_DENSITY = 1.2  # samples a pixel of surface: enough, once averaged down, that no leaf has holes
_DEEPEST = 0.22  # how much light the bottom of the heap keeps: the gaps between leaves

Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Settings:
    size: int = 512  # pixels a side
    across: float = 3.0  # how many leaf models wide the tile is
    layers: int = 7  # how deep the heap is
    light: float = 1.0  # multiplies the colour, for a renderer that brightens the models themselves
    seed: int = 1

    def check(self) -> None:
        if not 64 <= self.size <= 1024:
            raise ValueError(f"size is 64 to 1024 pixels; not {self.size}.")
        if not 1.5 <= self.across <= 8:
            raise ValueError(f"across is 1.5 to 8 leaf models; not {self.across}.")
        if not 1 <= self.layers <= 10:
            raise ValueError(f"layers is 1 to 10; not {self.layers}.")
        if not 0.25 <= self.light <= 4:
            raise ValueError(f"light is 0.25 to 4; not {self.light}.")
        if self.seed < 0:
            raise ValueError(f"seed is 0 or more; not {self.seed}.")


@dataclass(frozen=True)
class _Cloud:
    """One model as points on its surface, centred, one unit across."""

    at: Floats  # (n, 3), y toward whoever looks
    normal: Floats
    colour: Floats  # linear RGB


def _cloud(data: bytes, pixels: float, rng: np.random.Generator) -> _Cloud:
    """Points spread evenly over the model's faces, dense enough for it to be `pixels` wide."""
    corners: list[Floats] = []
    shades: list[Floats] = []
    for s in gltf.Glb(data).surfaces:
        if s.texture is not None:
            raise ValueError(
                "A leaf model with a picture on it cannot be heaped up yet: only coloured corners are read."
            )
        own = np.ones((len(s.points), 3)) if s.colours is None else s.colours[:, :3]
        corners.append(s.points[s.faces])
        shades.append((own * np.array(s.base[:3]))[s.faces])
    tri, shade = np.concatenate(corners), np.concatenate(shades)
    low, high = tri.min(axis=(0, 1)), tri.max(axis=(0, 1))
    wide = float(max(high[0] - low[0], high[2] - low[2], 1e-9))
    tri = (tri - (low + high) / 2) / wide
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    twice = np.linalg.norm(cross, axis=1)
    total = float(twice.sum()) / 2
    if total <= 0:
        raise ValueError("A leaf model has no surface to see.")
    count = int(min(600_000, max(2_000, total * pixels * pixels * _DENSITY)))
    face = rng.choice(len(tri), size=count, p=twice / twice.sum())
    u, v = rng.random(count), rng.random(count)
    over = u + v > 1
    u[over], v[over] = 1 - u[over], 1 - v[over]
    weigh = np.stack((1 - u - v, u, v), axis=1)[:, :, None]
    return _Cloud(
        at=(tri[face] * weigh).sum(axis=1),
        normal=cross[face] / np.maximum(twice[face], 1e-12)[:, None],
        colour=(shade[face] * weigh).sum(axis=1),
    )


def _turn(yaw: float, tilt: float, toward: float) -> Floats:
    """A spin about the line of sight, then a lean of `tilt` in the direction `toward`."""
    c, s = np.cos(yaw), np.sin(yaw)
    spin = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    x, z = np.cos(toward), np.sin(toward)
    lean = np.array([[0, -x, 0], [x, 0, z], [0, -z, 0]])  # Rodrigues about the level axis at right angles to `toward`
    return (np.eye(3) + np.sin(tilt) * lean + (1 - np.cos(tilt)) * (lean @ lean)) @ spin


def _srgb(linear: Floats) -> Floats:
    linear = np.clip(linear, 0, 1)
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(linear, 1 / 2.4) - 0.055)


def _smaller(values: Floats, side: int) -> Floats:
    """(side*_SUPER)^2 rows of three, averaged down to a `side` square."""
    return values.reshape(side, _SUPER, side, _SUPER, 3).mean(axis=(1, 3))


def _png(rgb: Floats) -> bytes:
    out = io.BytesIO()
    Image.fromarray(np.round(np.clip(rgb, 0, 1) * 255).astype(np.uint8), "RGB").save(out, "PNG", optimize=True)
    return out.getvalue()


def render(models: Sequence[bytes], settings: Settings | None = None) -> tuple[bytes, bytes]:
    """The heap of `models` (GLB files), as PNGs of its colour and its normals (tangent space, +y up the picture)."""
    cfg = settings or Settings()
    cfg.check()
    if not models:
        raise ValueError("Say which leaf models to heap up.")
    rng = np.random.default_rng(cfg.seed)
    side = cfg.size * _SUPER
    wide = side / cfg.across  # one model, in pixels
    clouds = [_cloud(data, wide, rng) for data in models]
    depth = np.full(side * side, -np.inf)
    colour = np.zeros((side * side, 3))
    colour[:] = np.mean([c.colour.mean(axis=0) for c in clouds], axis=0) * _DEEPEST * 0.6
    normal = np.tile([0.0, 0.0, 1.0], (side * side, 1))
    per_side = int(np.ceil(cfg.across * 1.6))  # neighbours overlap, so a layer leaves few gaps
    step = side / per_side
    for layer in range(cfg.layers):
        up = 1.0 if cfg.layers == 1 else layer / (cfg.layers - 1)
        for cell in rng.permutation(per_side * per_side).tolist():
            i, j = divmod(int(cell), per_side)
            cloud = clouds[int(rng.integers(len(clouds)))]
            turn = _turn(rng.uniform(0, math.tau), rng.uniform(0, 0.6), rng.uniform(0, math.tau))
            size = wide * rng.uniform(0.75, 1.25)
            at = np.einsum("ij,kj->ik", cloud.at, turn) * size  # einsum: `@` wakes every core for no gain
            x = np.floor(at[:, 0] + (i + rng.random()) * step).astype(np.int64) % side  # off one edge, on the other
            y = np.floor(at[:, 2] + (j + rng.random()) * step).astype(np.int64) % side
            high = at[:, 1] + (layer + rng.random()) * wide * 0.22
            where = y * side + x
            wins = np.flatnonzero(high > depth[where])
            wins = wins[np.argsort(high[wins], kind="stable")]  # the last written to a pixel is kept: the highest
            where = where[wins]
            depth[where] = high[wins]
            colour[where] = cloud.colour[wins] * (_DEEPEST + (1 - _DEEPEST) * up**1.4)
            n = np.einsum("ij,kj->ik", cloud.normal[wins], turn)
            n[n[:, 1] < 0] *= -1  # leaves are seen from whichever face is up
            normal[where] = np.stack((n[:, 0], -n[:, 2], n[:, 1]), axis=1)
    normals = _smaller(normal, cfg.size)
    normals /= np.maximum(np.linalg.norm(normals, axis=2, keepdims=True), 1e-9)
    return _png(_smaller(_srgb(colour * cfg.light), cfg.size)), _png(normals * 0.5 + 0.5)
