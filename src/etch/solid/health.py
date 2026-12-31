"""Faults in a model that a person would only find by looking: what the review page, `etch models check`, and
`etch auto-approve` report.

Shared GLB geometry, winding, bloat, pinched-sheet, stray-debris, placement, draw-call, texture, physics, derived-LOD,
multi-angle render, WebGPU `looks/light`, and waste checks live in `strata_python.model3d.health` and are re-exported
here. This module adds Etch-specific checks that depend on `strata-taxonomy` / `sizes.txt` (real-world scale) and
`strata-models` (semantic VLM verification)."""

import contextlib
import functools
import hashlib
import io
import json
import os
import tempfile
from pathlib import Path
from typing import Any, cast

from PIL import Image
from strata_python.clients import models as sm
from strata_python.clients.taxonomy import Concept as TaxonomyConcept
from strata_python.files import write_bytes_atomic
from strata_python.model3d import gltf, still
from strata_python.model3d.health import (
    COPLANAR_MIN as COPLANAR_MIN,
)
from strata_python.model3d.health import (
    COPLANAR_SHARE as COPLANAR_SHARE,
)
from strata_python.model3d.health import (
    DEGENERATE_FAIL_SHARE as DEGENERATE_FAIL_SHARE,
)
from strata_python.model3d.health import (
    DENSITY_MAX_KG_M3 as DENSITY_MAX_KG_M3,
)
from strata_python.model3d.health import (
    DENSITY_MIN_KG_M3 as DENSITY_MIN_KG_M3,
)
from strata_python.model3d.health import (
    GROUND_TOL_ABS_GENERIC as GROUND_TOL_ABS_GENERIC,
)
from strata_python.model3d.health import (
    GROUND_TOL_ABS_REAL as GROUND_TOL_ABS_REAL,
)
from strata_python.model3d.health import (
    GROUND_TOL_GENERIC as GROUND_TOL_GENERIC,
)
from strata_python.model3d.health import (
    GROUND_TOL_REAL as GROUND_TOL_REAL,
)
from strata_python.model3d.health import (
    HEAVY_FAIL as HEAVY_FAIL,
)
from strata_python.model3d.health import (
    HEAVY_WARN as HEAVY_WARN,
)
from strata_python.model3d.health import (
    INSIDE_OUT as INSIDE_OUT,
)
from strata_python.model3d.health import (
    JOINT_OUTSIDE_FACTOR as JOINT_OUTSIDE_FACTOR,
)
from strata_python.model3d.health import (
    JOINT_OUTSIDE_MIN_M as JOINT_OUTSIDE_MIN_M,
)
from strata_python.model3d.health import (
    LOW_RES_MAX_SIDE as LOW_RES_MAX_SIDE,
)
from strata_python.model3d.health import (
    LOW_RES_SPAN_M as LOW_RES_SPAN_M,
)
from strata_python.model3d.health import (
    MEDIUM_AREA_KEPT as MEDIUM_AREA_KEPT,
)
from strata_python.model3d.health import (
    MEDIUM_SIDE_KEPT as MEDIUM_SIDE_KEPT,
)
from strata_python.model3d.health import (
    MEDIUM_SIDE_MIN_SHARE as MEDIUM_SIDE_MIN_SHARE,
)
from strata_python.model3d.health import (
    MICRO_AREA_SHARE as MICRO_AREA_SHARE,
)
from strata_python.model3d.health import (
    MICRO_TRIS as MICRO_TRIS,
)
from strata_python.model3d.health import (
    MIN_EXTENT as MIN_EXTENT,
)
from strata_python.model3d.health import (
    PIVOT_TOL as PIVOT_TOL,
)
from strata_python.model3d.health import (
    PRIMS_FAIL as PRIMS_FAIL,
)
from strata_python.model3d.health import (
    PRIMS_WARN as PRIMS_WARN,
)
from strata_python.model3d.health import (
    RENDER_BLANK_MAX_COV as RENDER_BLANK_MAX_COV,
)
from strata_python.model3d.health import (
    RENDER_BLANK_MIN_COV as RENDER_BLANK_MIN_COV,
)
from strata_python.model3d.health import (
    RENDER_DARK_MEAN as RENDER_DARK_MEAN,
)
from strata_python.model3d.health import (
    RENDER_DARK_STD as RENDER_DARK_STD,
)
from strata_python.model3d.health import (
    RENDER_FLAT_STD as RENDER_FLAT_STD,
)
from strata_python.model3d.health import (
    RENDER_LOD_ALPHA_DIFF as RENDER_LOD_ALPHA_DIFF,
)
from strata_python.model3d.health import (
    RENDER_LOD_RGBA_DIFF as RENDER_LOD_RGBA_DIFF,
)
from strata_python.model3d.health import (
    RENDER_SIZE as RENDER_SIZE,
)
from strata_python.model3d.health import (
    RENDER_VIEWS as RENDER_VIEWS,
)
from strata_python.model3d.health import (
    SPARE as SPARE,
)
from strata_python.model3d.health import (
    STRAY as STRAY,
)
from strata_python.model3d.health import (
    STRAY_AREA_SHARE as STRAY_AREA_SHARE,
)
from strata_python.model3d.health import (
    STRAY_DIAG_RATIO as STRAY_DIAG_RATIO,
)
from strata_python.model3d.health import (
    TEX_BYTES_FAIL as TEX_BYTES_FAIL,
)
from strata_python.model3d.health import (
    TEX_BYTES_WARN as TEX_BYTES_WARN,
)
from strata_python.model3d.health import (
    TEX_MAX_SIDE as TEX_MAX_SIDE,
)
from strata_python.model3d.health import (
    Finding as Finding,
)
from strata_python.model3d.health import (
    Severity as Severity,
)
from strata_python.model3d.health import (
    _surface_stats as _surface_stats,  # pyright: ignore[reportPrivateUsage]
)
from strata_python.model3d.health import (
    bloat as bloat,
)
from strata_python.model3d.health import (
    check as check,
)
from strata_python.model3d.health import (
    check_level as check_level,
)
from strata_python.model3d.health import (
    check_looks as check_looks,
)
from strata_python.model3d.health import (
    check_render as check_render,
)
from strata_python.model3d.health import (
    coplanar_sheets as coplanar_sheets,
)
from strata_python.model3d.health import (
    draw_calls as draw_calls,
)
from strata_python.model3d.health import (
    geometry as geometry,
)
from strata_python.model3d.health import (
    inside_out as inside_out,
)
from strata_python.model3d.health import (
    physics as physics,
)
from strata_python.model3d.health import (
    placement as placement,
)
from strata_python.model3d.health import (
    stray_debris as stray_debris,
)
from strata_python.model3d.health import (
    textures as textures,
)
from strata_python.model3d.health import (
    wasted as wasted,
)
from strata_python.model3d.health import (
    whole_only as whole_only,
)

from etch import settings
from etch.solid import real

SCALE_MAX_RATIO = 4.0
SCALE_MIN_RATIO = 0.25

SEMANTIC_VERSION = 1
SEMANTIC_ROLE = "judge-vision"
SEMANTIC_RENDER_PX = 256
SEMANTIC_PITCH = still.PITCH
SEMANTIC_FLAT_PITCH = -45.0
SEMANTIC_FLAT_RATIO = 0.25
SEMANTIC_YAWS: tuple[float, float] = (still.YAW, (still.YAW + 180.0) % 360.0)
_SEMANTIC_KEYS = ("matches_name", "intact", "resting_naturally")
_SEMANTIC_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "matches_name": {"type": "boolean"},
        "intact": {"type": "boolean"},
        "resting_naturally": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": [*_SEMANTIC_KEYS, "reason"],
    "additionalProperties": False,
}


@functools.cache
def _base_sizes() -> dict[tuple[str, str], real.Size]:
    return real.sizes()


def expected_size(concept: TaxonomyConcept, variant: str = "") -> real.Size | None:
    """Expected real-world size for `concept` (preferring Taxonomy world facts over bundled `sizes.txt`)."""
    from_tax = real.sizes_from_concepts([concept])
    if (hit := from_tax.get((concept.name, variant))) is not None:
        return hit
    if variant and (hit := from_tax.get((concept.name, ""))) is not None:
        return hit
    base = _base_sizes()
    if (hit := real.size_of(base, concept.name, variant)) is not None:
        return hit
    if variant:
        return real.size_of(base, concept.name, "")
    return None


def check_scale(
    size_m: tuple[float, float, float], expected: real.Size | None, *, real_size: bool = True
) -> list[Finding]:
    """Warn when a `real_size` model deviates strongly (>4x or <0.25x) from its expected Taxonomy/`sizes.txt` size."""
    if not real_size or expected is None or expected.metres <= 0:
        return []
    actual = size_m[1] if expected.measure == "h" else max(size_m)
    ratio = actual / expected.metres
    if ratio > SCALE_MAX_RATIO or ratio < SCALE_MIN_RATIO:
        return [
            Finding(
                check="unexpected size",
                severity="warn",
                message=f"Measured {actual:.3g} m ({expected.measure}), expected about {expected.metres:g} m ({ratio:.2g}x).",
            )
        ]
    return []


def _label(name: str, variant: str) -> str:
    return f"{name} ({variant})" if variant else name


def _semantic_cache_path(sha256: str, label: str) -> str:
    digest = hashlib.sha256(label.encode("utf-8")).hexdigest()[:16]
    return os.path.join(settings.cache_dir(), f"{sha256}-semantic-v{SEMANTIC_VERSION}-{digest}.json")


def _verdict_findings(verdict: dict[str, Any], label: str) -> list[Finding]:
    reason = str(verdict.get("reason") or "").strip()
    suffix = f" ({reason})" if reason else ""
    out: list[Finding] = []
    if not verdict.get("matches_name", True):
        out.append(Finding(check="wrong object", severity="fail", message=f"Does not look like {label!r}{suffix}."))
    if not verdict.get("intact", True):
        out.append(Finding(check="damaged mesh", severity="fail", message=f"Looks incomplete or damaged{suffix}."))
    if not verdict.get("resting_naturally", True):
        out.append(Finding(check="wrong orientation", severity="warn", message=f"Looks awkwardly oriented{suffix}."))
    return out


def cached_semantic(sha256: str, name: str, variant: str = "") -> list[Finding] | None:
    """Return cached semantic VLM findings if present, or `None` when not yet checked."""
    label = _label(name, variant)
    path = _semantic_cache_path(sha256, label)
    if not os.path.isfile(path):
        return None
    with contextlib.suppress(OSError, ValueError, TypeError):
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            data_dict = cast("dict[str, Any]", raw)
            if all(isinstance(data_dict.get(k), bool) for k in _SEMANTIC_KEYS):
                return _verdict_findings(data_dict, label)
    return None


def check_semantic(
    data: bytes,
    name: str,
    *,
    variant: str = "",
    sha256: str = "",
    use_cache: bool = True,
    write_cache: bool = True,
) -> list[Finding]:
    """Render front/back views and ask `strata-models` `judge-vision` whether the object matches, is intact, and rests
    naturally."""
    label = _label(name, variant)
    sha = sha256 or hashlib.sha256(data).hexdigest()
    if use_cache and (hit := cached_semantic(sha, name, variant)) is not None:
        return hit
    model = gltf.Glb(data)
    w, h, d = model.size
    pitch = SEMANTIC_FLAT_PITCH if h < SEMANTIC_FLAT_RATIO * max(w, d) else SEMANTIC_PITCH
    front_bytes = still.draw(model, SEMANTIC_RENDER_PX, view=still.camera(SEMANTIC_YAWS[0], pitch))
    back_bytes = still.draw(model, SEMANTIC_RENDER_PX, view=still.camera(SEMANTIC_YAWS[1], pitch))
    with Image.open(io.BytesIO(front_bytes)) as f_im, Image.open(io.BytesIO(back_bytes)) as b_im:
        sheet = Image.new("RGBA", (SEMANTIC_RENDER_PX * 2, SEMANTIC_RENDER_PX), (235, 235, 235, 255))
        sheet.alpha_composite(f_im.convert("RGBA"), (0, 0))
        sheet.alpha_composite(b_im.convert("RGBA"), (SEMANTIC_RENDER_PX, 0))
        with tempfile.TemporaryDirectory(prefix="etch-semantic-") as tmp:
            png_path = Path(tmp) / "views.png"
            sheet.convert("RGB").save(png_path, "PNG")
            raw = sm.ask(
                f"These are front (left) and back (right) studio renders of a single 3D asset labeled '{label}', "
                "isolated on a plain grey background with no floor, wall, or table shown. "
                "Ignore the absence of any supporting surface or wall mounting. Judge: "
                "(1) matches_name: does it plausibly depict that object? "
                "(2) intact: is the mesh complete without major missing faces, giant holes, or severe corruption? "
                "(3) resting_naturally: is the object's up-axis right-side-up (false ONLY if clearly upside-down or "
                "tipped onto the wrong side; true if right-side-up, even when isolated on a plain background)? "
                "Reply concisely in JSON.",
                app="etch",
                role=SEMANTIC_ROLE,
                priority="low",
                image=str(png_path),
                schema=_SEMANTIC_SCHEMA,
                max_tokens=200,
                temperature=0.0,
            )
    ans = sm.Answer.from_json(raw)
    ans_json: Any = ans.json
    parsed = cast("dict[str, Any]", ans_json) if isinstance(ans_json, dict) else None
    if parsed is None or not all(isinstance(parsed.get(k), bool) for k in _SEMANTIC_KEYS):
        raise ValueError(f"Semantic VLM check returned malformed verdict for {label!r}.")
    verdict: dict[str, Any] = {
        "matches_name": bool(parsed["matches_name"]),
        "intact": bool(parsed["intact"]),
        "resting_naturally": bool(parsed["resting_naturally"]),
        "reason": str(parsed.get("reason") or ""),
    }
    if write_cache:
        os.makedirs(settings.cache_dir(), exist_ok=True)
        write_bytes_atomic(_semantic_cache_path(sha, label), json.dumps(verdict).encode("utf-8"))
    return _verdict_findings(verdict, label)
