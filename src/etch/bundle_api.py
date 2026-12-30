"""Bulk read-only binary asset bundle endpoint (`POST /api/v1/bundle`).

Accepts up to 256 `/api/v1/` binary asset paths, resolves every database lookup in a single short transaction, rolls
back the session immediately to return the connection to Postgres, and then materializes file bytes with zero DB
connections held before packing the response with `strata_python.bundle`."""

from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast, get_args

from fastapi import FastAPI, Response
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from strata_python.bundle import (
    BUNDLE_MEDIA_TYPE,
    BundleEntry,
    BundleRequest,
    pack_bundle,
    validate_bundle_path,
)
from strata_python.db.web import DbSession
from strata_python.model3d import still as thumbs
from strata_python.model3d.detail import Level
from strata_python.model3d.normalize import compress_textures, normalize_glb

from etch import cache as cached
from etch import colours, library, materials, named, sounds
from etch.generators import canopy
from etch.models import Model
from etch.solid import library as solid_library
from etch.solid import looks, shrink

FOREVER = "public, max-age=31536000, immutable"
BY_NAME = "public, max-age=300"
GLB = "model/gltf-binary"
PNG = "image/png"
WAV = "audio/wav"
SVG = "image/svg+xml"

_MODEL_RE = re.compile(r"^/api/v1/models/([^/]+)/(model\.glb|still\.png)$")
_INSTANCE_RE = re.compile(r"^/api/v1/instances/(\d+)/(model\.glb|still\.png)$")
_CONCEPT_RE = re.compile(r"^/api/v1/concepts/(\d+)/(model\.glb|still\.png)$")
_SOUND_RE = re.compile(r"^/api/v1/sounds/(best|\d+)\.wav$")
_PICTURE_NAME_RE = re.compile(r"^/api/v1/pictures/(.+)$")
_PICTURE_QUERY_RE = re.compile(r"^/api/v1/picture$")
_CANOPY_RE = re.compile(r"^/api/v1/canopy\.png$")

_LEVELS: frozenset[str] = frozenset(get_args(Level))
_TEXTURE_FORMATS: frozenset[str] = frozenset(get_args(shrink.Format))
_BACKGROUNDS: frozenset[str] = frozenset(get_args(library.Background))
_STILL_LOOKS: frozenset[str] = frozenset(get_args(thumbs.Look))


def _binary(media_type: str) -> dict[int | str, dict[str, Any]]:
    return {200: {"content": {media_type: {"schema": {"type": "string", "format": "binary"}}}}}


@dataclass(frozen=True)
class _ReadyEntry:
    entry: BundleEntry


@dataclass(frozen=True)
class _GlbPlan:
    path: str
    sha256: str
    detail: Level | None
    cache: str
    paint_plan: materials.PaintPlan | None
    normalize: bool
    max_texture: int | None
    textures: shrink.Format | None


@dataclass(frozen=True)
class _StillPlan:
    path: str
    sha256: str
    look: thumbs.Look
    size: int | None
    detail: Level
    cache: str


@dataclass(frozen=True)
class _LookFramePlan:
    path: str
    ask: looks.Ask
    cache: str


@dataclass(frozen=True)
class _SoundPlan:
    path: str
    wav_path: str
    headers: dict[str, str]


@dataclass(frozen=True)
class _PicturePlan:
    path: str
    svg_text: str
    fmt: Literal["svg", "png"]
    size: int
    background: library.Background
    headers: dict[str, str]


@dataclass(frozen=True)
class _DrawnPicturePlan:
    path: str
    name: str
    look: str
    fmt: Literal["svg", "png"]
    size: int
    background: library.Background


@dataclass(frozen=True)
class _CanopyPlan:
    path: str
    shas: list[str]
    cfg: canopy.Settings
    normals: bool


_MaterializePlan = _GlbPlan | _StillPlan | _LookFramePlan | _SoundPlan | _PicturePlan | _DrawnPicturePlan | _CanopyPlan
_ItemPlan = _ReadyEntry | _MaterializePlan


def _error_entry(path: str, status: int, detail: str) -> BundleEntry:
    return BundleEntry(
        path=path,
        status=status,
        content_type="application/json",
        body=json.dumps({"detail": detail}).encode("utf-8"),
        headers={"Cache-Control": "no-store"},
    )


def _key_detail(exc: KeyError) -> str:
    return str(exc.args[0]) if exc.args else "Not found."


def _parse_int(
    flat: dict[str, str],
    key: str,
    *,
    default: int | None = None,
    ge: int | None = None,
    le: int | None = None,
) -> int | None:
    raw = flat.get(key)
    if raw is None or raw == "":
        return default
    try:
        val = int(raw)
    except ValueError as exc:
        raise ValueError(f"Query parameter {key!r} must be an integer.") from exc
    if ge is not None and val < ge:
        raise ValueError(f"Query parameter {key!r} must be >= {ge}.")
    if le is not None and val > le:
        raise ValueError(f"Query parameter {key!r} must be <= {le}.")
    return val


def _parse_float(flat: dict[str, str], key: str, *, default: float | None = None) -> float | None:
    raw = flat.get(key)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Query parameter {key!r} must be a number.") from exc


def _require_int(flat: dict[str, str], key: str, default: int, *, ge: int | None = None, le: int | None = None) -> int:
    val = _parse_int(flat, key, default=default, ge=ge, le=le)
    return default if val is None else val


def _require_float(flat: dict[str, str], key: str, default: float) -> float:
    val = _parse_float(flat, key, default=default)
    return default if val is None else val


def _parse_bool(flat: dict[str, str], key: str, *, default: bool = False) -> bool:
    raw = flat.get(key)
    if raw is None or raw == "":
        return default
    low = raw.lower()
    if low in ("true", "1", "yes"):
        return True
    if low in ("false", "0", "no"):
        return False
    raise ValueError(f"Query parameter {key!r} must be a boolean.")


def _parse_level(raw: str | None, *, default: Level | None = None) -> Level | None:
    if raw is None or raw == "":
        return default
    if raw not in _LEVELS:
        raise ValueError(f"Invalid detail level {raw!r}; expected one of full, medium, low.")
    return cast("Level", raw)


def _parse_texture_format(raw: str | None) -> shrink.Format | None:
    if raw is None or raw == "":
        return None
    if raw not in _TEXTURE_FORMATS:
        raise ValueError(f"Invalid textures format {raw!r}; expected one of webp, jpeg, png.")
    return cast("shrink.Format", raw)


def _parse_background(raw: str | None) -> library.Background:
    val = raw or "white"
    if val not in _BACKGROUNDS:
        raise ValueError(f"Invalid background {val!r}; expected white or transparent.")
    return cast("library.Background", val)


def _parse_picture_format(raw: str | None) -> Literal["svg", "png"]:
    val = raw or "svg"
    if val != "svg" and val != "png":
        raise ValueError(f"Invalid format {val!r}; expected svg or png.")
    return val


def _match_path(raw_path: str) -> tuple[str, str, re.Match[str], dict[str, str], dict[str, list[str]]]:
    validated = validate_bundle_path(raw_path)
    parts = urllib.parse.urlsplit(validated)
    pathname = parts.path
    pairs = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    flat: dict[str, str] = {}
    multi: dict[str, list[str]] = {}
    for k, v in pairs:
        flat[k] = v
        multi.setdefault(k, []).append(v)

    if m := _MODEL_RE.match(pathname):
        return validated, "model", m, flat, multi
    if m := _INSTANCE_RE.match(pathname):
        return validated, "instance", m, flat, multi
    if m := _CONCEPT_RE.match(pathname):
        return validated, "concept", m, flat, multi
    if m := _SOUND_RE.match(pathname):
        return validated, "sound", m, flat, multi
    if m := _PICTURE_NAME_RE.match(pathname):
        if pathname.endswith("/meta"):
            raise ValueError(f"Bundle path is not allowed: {validated}")
        return validated, "picture_name", m, flat, multi
    if m := _PICTURE_QUERY_RE.match(pathname):
        return validated, "picture_query", m, flat, multi
    if m := _CANOPY_RE.match(pathname):
        return validated, "canopy", m, flat, multi
    raise ValueError(f"Bundle path is not allowed: {validated}")


def _plan_glb(
    s: Session,
    path: str,
    model_id: int,
    cache: str,
    flat: dict[str, str],
    *,
    allow_colour_fallback: bool,
) -> _GlbPlan:
    asked = colours.request(flat)
    wanted = materials.asked(flat)
    if allow_colour_fallback and asked.asked():
        model_id = colours.model_that_can(s, model_id, asked).id
    m = s.get_one(Model, model_id)
    detail = _parse_level(flat.get("detail"), default=None)
    texture = _parse_int(flat, "texture")
    normalize = _parse_bool(flat, "normalize", default=False)
    max_texture = _parse_int(flat, "max_texture", ge=64, le=2048)
    textures = _parse_texture_format(flat.get("textures"))
    paint_plan = (
        materials.plan_paint(s, m, asked, wanted, texture) if (asked.asked() or wanted or texture is not None) else None
    )
    return _GlbPlan(
        path=path,
        sha256=m.sha256,
        detail=detail,
        cache=cache,
        paint_plan=paint_plan,
        normalize=normalize,
        max_texture=max_texture,
        textures=textures,
    )


def _plan_still(
    s: Session,
    path: str,
    sha256: str,
    cache: str,
    flat: dict[str, str],
    *,
    allow_webgpu_look: bool,
) -> _StillPlan | _LookFramePlan | _ReadyEntry:
    look = flat.get("look") or "standard"
    size = _parse_int(flat, "size")
    detail = cast("Level", _parse_level(flat.get("detail"), default="full"))
    if look not in _STILL_LOOKS:
        if not allow_webgpu_look:
            raise ValueError(f"Unsupported look {look!r} for this asset route.")
        yaw = _parse_float(flat, "yaw")
        pitch = _parse_float(flat, "pitch")
        action = flat.get("action", "")
        at = _require_float(flat, "at", 0.0)
        ground = _parse_bool(flat, "ground", default=False)
        ask = looks.ask(sha256, look, size, yaw, pitch, action, at, level=detail, ground=ground)
        job = looks.ready_or_queued(cast("Engine", s.get_bind()), ask)
        if job is not None:
            return _ReadyEntry(
                BundleEntry(
                    path=path,
                    status=202,
                    content_type="application/json",
                    body=job.model_dump_json().encode("utf-8"),
                    headers={"Cache-Control": "no-store", "Retry-After": "10"},
                )
            )
        return _LookFramePlan(path=path, ask=ask, cache=cache)
    if (
        _parse_float(flat, "yaw") is not None
        or _parse_float(flat, "pitch") is not None
        or flat.get("action")
        or _parse_float(flat, "at", default=0.0)
        or _parse_bool(flat, "ground", default=False)
    ):
        raise ValueError(f"The {look} picture takes no yaw, pitch, action, at or ground.")
    return _StillPlan(path=path, sha256=sha256, look=cast("thumbs.Look", look), size=size, detail=detail, cache=cache)


def _plan_item(
    s: Session,
    validated: str,
    kind: str,
    match: re.Match[str],
    flat: dict[str, str],
    multi: dict[str, list[str]],
) -> _ItemPlan:
    if kind == "model":
        name = urllib.parse.unquote(match.group(1))
        file_kind = match.group(2)
        variant = flat.get("variant", "")
        row = solid_library.find_row(s, name, variant)
        if file_kind == "model.glb":
            return _plan_glb(s, validated, row.id, BY_NAME, flat, allow_colour_fallback=True)
        return _plan_still(s, validated, row.sha256, BY_NAME, flat, allow_webgpu_look=True)

    if kind == "instance":
        model_id = int(match.group(1))
        file_kind = match.group(2)
        row = solid_library.instance_row(s, model_id)
        if file_kind == "model.glb":
            return _plan_glb(s, validated, row.id, FOREVER, flat, allow_colour_fallback=False)
        return _plan_still(s, validated, row.sha256, FOREVER, flat, allow_webgpu_look=False)

    if kind == "concept":
        concept_id = int(match.group(1))
        file_kind = match.group(2)
        variant = flat.get("variant", "")
        row = solid_library.of_concept_row(s, concept_id, variant)
        if file_kind == "model.glb":
            return _plan_glb(s, validated, row.id, BY_NAME, flat, allow_colour_fallback=True)
        return _plan_still(s, validated, row.sha256, BY_NAME, flat, allow_webgpu_look=False)

    if kind == "sound":
        target = match.group(1)
        if target == "best":
            name = flat.get("name", "")
            if not name:
                raise ValueError("Query parameter 'name' is required for best.wav.")
            chosen = sounds.best(
                s,
                name,
                action=flat.get("action", ""),
                asset_id=_parse_int(flat, "asset_id"),
                clip=flat.get("clip", ""),
                tags=multi.get("tag", []),
            )
            wav_path = sounds.path(s, chosen.id)
            return _SoundPlan(
                path=validated,
                wav_path=wav_path,
                headers={"Cache-Control": BY_NAME, "X-Etch-Sha256": chosen.sha256, "X-Etch-Sound-Id": str(chosen.id)},
            )
        sound_id = int(target)
        wav_path = sounds.path(s, sound_id)
        sha256 = sounds.sha_of(s, sound_id)
        return _SoundPlan(
            path=validated,
            wav_path=wav_path,
            headers={"Cache-Control": FOREVER, "X-Etch-Sha256": sha256, "X-Etch-Sound-Id": str(sound_id)},
        )

    if kind in ("picture_name", "picture_query"):
        name = urllib.parse.unquote(match.group(1)) if kind == "picture_name" else flat.get("name", "")
        if not name:
            raise ValueError("Query parameter 'name' is required.")
        look = flat.get("look") or None
        fmt = _parse_picture_format(flat.get("format"))
        size = _require_int(flat, "size", 256)
        tags = multi.get("tag", [])
        background = _parse_background(flat.get("background"))
        asked = colours.request(flat)
        try:
            p = library.resolve_picture(s, name, look, tags)[0]
        except KeyError:
            if tags or not named.is_named(name) or not library.has_look(s, look):
                raise
            return _DrawnPicturePlan(
                path=validated, name=name, look=look or "", fmt=fmt, size=size, background=background
            )
        svg_text, key = colours.paint(p, asked) if asked.asked() else (p.svg, "")
        headers = {"Cache-Control": BY_NAME, "X-Etch-Sha256": p.sha256}
        if key:
            headers["X-Etch-Colours"] = key
        bg_tag = ":transparent" if background == "transparent" else ""
        headers["ETag"] = f'"{p.sha256}{key}{bg_tag}"'
        return _PicturePlan(
            path=validated, svg_text=svg_text, fmt=fmt, size=size, background=background, headers=headers
        )

    # canopy
    leaves = multi.get("leaf", [])
    if not 1 <= len(leaves) <= 8:
        raise ValueError("Specify between 1 and 8 'leaf' query parameters.")
    shas = [solid_library.find_row(s, name, variant).sha256 for name, _, variant in (x.partition(":") for x in leaves)]
    size = _require_int(flat, "size", 512)
    across = _require_float(flat, "across", 3.0)
    layers = _require_int(flat, "layers", 7)
    light = _require_float(flat, "light", 1.0)
    seed = _require_int(flat, "seed", 1)
    cfg = canopy.Settings(size=size, across=across, layers=layers, light=light, seed=seed)
    cfg.check()
    normals = _parse_bool(flat, "normals", default=False)
    return _CanopyPlan(path=validated, shas=shas, cfg=cfg, normals=normals)


def _materialize(plan: _MaterializePlan) -> BundleEntry:
    if isinstance(plan, _GlbPlan):
        glb_file = solid_library.web_glb_path(plan.sha256, plan.detail)
        body = Path(glb_file).read_bytes()
        headers = {"Cache-Control": plan.cache}
        if plan.paint_plan is not None or plan.normalize or plan.max_texture is not None or plan.textures:
            headers["Cache-Control"] = BY_NAME
        if plan.paint_plan is not None:
            body, headers["X-Etch-Colours"] = materials.apply_paint(body, plan.paint_plan)
        if plan.normalize:
            body = normalize_glb(body, max_texture_size=plan.max_texture or 512).glb
        elif plan.max_texture is not None:
            body = compress_textures(body, max_texture_size=plan.max_texture).glb
        if plan.textures:
            body = shrink.in_format(body, plan.textures)
        return BundleEntry(path=plan.path, status=200, content_type=GLB, body=body, headers=headers)

    if isinstance(plan, _StillPlan):
        png_file = cached.used(solid_library.still_path(plan.sha256, plan.look, plan.size, plan.detail))
        return BundleEntry(
            path=plan.path,
            status=200,
            content_type=PNG,
            body=Path(png_file).read_bytes(),
            headers={"Cache-Control": plan.cache},
        )

    if isinstance(plan, _LookFramePlan):
        png_file = looks.frame_path(plan.ask)
        return BundleEntry(
            path=plan.path,
            status=200,
            content_type=PNG,
            body=Path(png_file).read_bytes(),
            headers={"Cache-Control": plan.cache},
        )

    if isinstance(plan, _SoundPlan):
        return BundleEntry(
            path=plan.path,
            status=200,
            content_type=WAV,
            body=Path(plan.wav_path).read_bytes(),
            headers=plan.headers,
        )

    if isinstance(plan, _PicturePlan):
        if plan.fmt == "png":
            data = library.render(plan.svg_text, plan.size, background=plan.background)
            media = PNG
        else:
            data = library.apply_background(plan.svg_text, plan.background).encode("utf-8")
            media = SVG
        return BundleEntry(path=plan.path, status=200, content_type=media, body=data, headers=plan.headers)

    if isinstance(plan, _DrawnPicturePlan):
        asset = named.draw(plan.name, plan.look)
        if plan.fmt == "png":
            data = library.render(asset.svg, plan.size, background=plan.background)
            media = PNG
        else:
            data = library.apply_background(asset.svg, plan.background).encode("utf-8")
            media = SVG
        bg_tag = ":transparent" if plan.background == "transparent" else ""
        headers = {"Cache-Control": BY_NAME, "X-Etch-Sha256": asset.sha256, "ETag": f'"{asset.sha256}{bg_tag}"'}
        return BundleEntry(path=plan.path, status=200, content_type=media, body=data, headers=headers)

    png_file = solid_library.canopy_path(plan.shas, plan.cfg, plan.normals)
    return BundleEntry(
        path=plan.path,
        status=200,
        content_type=PNG,
        body=Path(png_file).read_bytes(),
        headers={"Cache-Control": BY_NAME},
    )


def add_bundle(app: FastAPI) -> None:
    @app.post("/api/v1/bundle", response_class=Response, responses=_binary(BUNDLE_MEDIA_TYPE))
    def post_bundle(body: BundleRequest, s: DbSession) -> Response:
        # Validate every path against the allowlist before touching the DB so bad batches fail fast with 400.
        parsed_items = [_match_path(raw) for raw in dict.fromkeys(body.paths)]

        # Phase 1: resolve all DB metadata and paint plans in a single short transaction.
        plans: list[_ItemPlan] = []
        for validated, kind, match, flat, multi in parsed_items:
            try:
                plans.append(_plan_item(s, validated, kind, match, flat, multi))
            except KeyError as exc:
                plans.append(_ReadyEntry(_error_entry(validated, 404, _key_detail(exc))))
            except ValueError as exc:
                plans.append(_ReadyEntry(_error_entry(validated, 400, str(exc))))

        # Release the pooled DB connection before any disk I/O, mesh work, painting, or rendering.
        s.rollback()

        # Phase 2: materialize every planned item with zero DB connections held.
        entries: list[BundleEntry] = []
        for plan in plans:
            if isinstance(plan, _ReadyEntry):
                entries.append(plan.entry)
                continue
            try:
                entries.append(_materialize(plan))
            except KeyError as exc:
                entries.append(_error_entry(plan.path, 404, _key_detail(exc)))
            except ValueError as exc:
                entries.append(_error_entry(plan.path, 400, str(exc)))

        return Response(
            content=pack_bundle(entries),
            media_type=BUNDLE_MEDIA_TYPE,
            headers={"Cache-Control": "private, no-store"},
        )
