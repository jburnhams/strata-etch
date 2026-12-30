"""Faults in a model that a person would only find by looking: what the review page, `etch models check`, and
`etch auto-approve` report.

Wasted and too-coarse triangles are strata-python's to judge (`model3d.waste`); this adds what makes a model look
broken or sluggish: faces wound the wrong way, movement that only swings the whole thing about, extreme triangle bloat,
pinched zero-thickness sheets, broken derived LODs, and oversized WebGPU light previews."""

# numpy types several functions as partly unknown; every array here is annotated instead.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportPrivateUsage=false

from typing import Any, Literal

import numpy as np
from strata_python.contracts import ApiModel
from strata_python.model3d import detail, gltf, waste

Severity = Literal["fail", "warn"]

INSIDE_OUT = 0.01  # of a model's one-sided faces: below this, stray slivers
SPARE = 0.25  # of its triangles that could go with nothing to see
STRAY = 0.02  # of its triangles with no area, or drawn twice
HEAVY_WARN = 100_000
HEAVY_FAIL = 200_000
MICRO_TRIS = 10_000
MICRO_AREA_SHARE = 0.01
COPLANAR_MIN = 50
COPLANAR_SHARE = 0.05
MEDIUM_AREA_KEPT = 0.85
MEDIUM_SIDE_MIN_SHARE = 0.05
MEDIUM_SIDE_KEPT = 0.75

_DIRECTIONS = (
    (0, "+X", "-X"),
    (1, "+Y", "-Y"),
    (2, "+Z", "-Z"),
)


class Finding(ApiModel):
    check: str
    severity: Severity
    message: str


def _surface_stats(doc: dict[str, Any], binary: bytes) -> tuple[int, float, dict[str, float], list[tuple[int, float]]]:
    """Return `(total_tris, total_area, cardinal_area_by_dir, per_surface_tris_area)` in world space."""
    try:
        model = gltf.Glb.from_parts(doc, binary)
    except gltf.ModelError:
        return 0, 0.0, {}, []
    total_tris = 0
    total_area = 0.0
    dirs: dict[str, float] = {name: 0.0 for _, pos_name, neg_name in _DIRECTIONS for name in (pos_name, neg_name)}
    per_surface: list[tuple[int, float]] = []
    for s in model.surfaces:
        if len(s.faces) == 0:
            continue
        corners = s.points[s.faces].astype(np.float64)
        cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        norms = np.linalg.norm(cross, axis=1)
        areas = norms * 0.5
        s_tris = len(s.faces)
        s_area = float(areas.sum())
        total_tris += s_tris
        total_area += s_area
        per_surface.append((s_tris, s_area))
        nz = norms > 0.0
        if nz.any():
            unit = cross[nz] / norms[nz, None]
            nz_areas = areas[nz]
            for axis, pos_name, neg_name in _DIRECTIONS:
                dirs[pos_name] += float(nz_areas[unit[:, axis] > 0.7].sum())
                dirs[neg_name] += float(nz_areas[unit[:, axis] < -0.7].sum())
    return total_tris, total_area, dirs, per_surface


def inside_out(doc: dict[str, Any], binary: bytes) -> list[Finding]:
    """A face is drawn from the side its corners run anticlockwise, and lit by its normals: where the two disagree, a
    viewer drops the near side and shows the inside of the far one. Two-sided materials are drawn either way."""
    wrong = total = 0
    for mesh in doc.get("meshes", []):
        for p in mesh["primitives"]:
            material = doc.get("materials", [{}])[p["material"]] if "material" in p else {}
            # Only a list of triangles (mode 4, the default) reads three corners at a time.
            if (
                p.get("mode", 4) != 4
                or material.get("doubleSided")
                or "indices" not in p
                or "NORMAL" not in p["attributes"]
            ):
                continue
            points = detail._read(doc, binary, p["attributes"]["POSITION"]).astype(np.float64)
            normals = detail._read(doc, binary, p["attributes"]["NORMAL"]).astype(np.float64)
            faces = detail._read(doc, binary, p["indices"]).reshape(-1, 3).astype(np.int64)
            a, b, c = (points[faces[:, i]] for i in range(3))
            facing = np.einsum("ij,ij->i", np.cross(b - a, c - a), normals[faces].sum(axis=1))
            wrong += int((facing < 0).sum())
            total += len(faces)
    if not total or wrong / total <= INSIDE_OUT:
        return []
    return [
        Finding(
            check="inside out",
            severity="fail",
            message=f"{wrong:,} of {total:,} one-sided faces point inwards, so parts show their insides.",
        )
    ]


def bloat(doc: dict[str, Any], binary: bytes) -> list[Finding]:
    """Extreme triangle counts, or a single part spending >= 10k triangles on under 1% of the model's surface."""
    total_tris, total_area, _, per_surface = _surface_stats(doc, binary)
    if total_tris == 0:
        return []
    out: list[Finding] = []
    if total_tris > HEAVY_FAIL:
        out.append(
            Finding(
                check="too many triangles",
                severity="fail",
                message=f"Model has {total_tris:,} triangles (limit {HEAVY_FAIL:,}).",
            )
        )
    elif total_tris > HEAVY_WARN:
        out.append(
            Finding(
                check="many triangles",
                severity="warn",
                message=f"Model has {total_tris:,} triangles (heavy above {HEAVY_WARN:,}).",
            )
        )
    if total_area > 0.0:
        worst: tuple[int, float] | None = None
        for tris, area in per_surface:
            share = area / total_area
            if tris >= MICRO_TRIS and share < MICRO_AREA_SHARE and (worst is None or tris > worst[0]):
                worst = (tris, share)
        if worst is not None:
            out.append(
                Finding(
                    check="micro-detail bloat",
                    severity="fail",
                    message=f"One part spends {worst[0]:,} triangles on {worst[1] * 100:.2f}% of the model's surface.",
                )
            )
    return out


def coplanar_sheets(doc: dict[str, Any], binary: bytes) -> list[Finding]:
    """Opposite-wound faces sharing the same three rounded positions, which can pinch or tear when simplified."""
    try:
        model = gltf.Glb.from_parts(doc, binary)
    except gltf.ModelError:
        return []
    opposing = total = 0
    for s in model.surfaces:
        if len(s.faces) == 0:
            continue
        pos = s.points.astype(np.float32)
        faces = s.faces.astype(np.uint32)
        _, inv = np.unique(np.round(pos, 5), axis=0, return_inverse=True)
        wf = inv.reshape(-1)[faces].astype(np.uint32)
        keep = (wf[:, 0] != wf[:, 1]) & (wf[:, 1] != wf[:, 2]) & (wf[:, 2] != wf[:, 0])
        wf = wf[keep]
        total += len(wf)
        if len(wf) == 0:
            continue
        # Cyclic-rotation parity distinguishes CCW vs CW winding on the same three vertices.
        a, b, c = wf[:, 0], wf[:, 1], wf[:, 2]
        is_fwd = ((a < b) & (b < c)) | ((b < c) & (c < a)) | ((c < a) & (a < b))
        sf = np.ascontiguousarray(np.sort(wf, axis=1), dtype=np.uint32)
        _, group = np.unique(sf.view(np.dtype((np.void, 12))), return_inverse=True)
        group = group.reshape(-1)
        n_groups = int(group.max()) + 1
        fwd_cnt = np.bincount(group, weights=is_fwd.astype(np.int64), minlength=n_groups).astype(np.int64)
        rev_cnt = np.bincount(group, weights=(~is_fwd).astype(np.int64), minlength=n_groups).astype(np.int64)
        opposing += int((2 * np.minimum(fwd_cnt, rev_cnt)).sum())
    if total == 0 or opposing < COPLANAR_MIN or opposing / total < COPLANAR_SHARE:
        return []
    return [
        Finding(
            check="pinched sheets",
            severity="warn",
            message=f"{opposing:,} of {total:,} triangles share vertices back-to-back and may tear when simplified.",
        )
    ]


def whole_only(doc: dict[str, Any]) -> list[Finding]:
    """Clips that move everything as one block: each animated node has all of the model under it."""
    nodes: list[dict[str, Any]] = doc.get("nodes", [])

    def meshes(i: int) -> set[int]:
        found = {i} if "mesh" in nodes[i] else set[int]()
        return found.union(*(meshes(c) for c in nodes[i].get("children", [])))

    everything = {i for i, n in enumerate(nodes) if "mesh" in n}
    rigid: list[str] = []
    for clip in doc.get("animations", []):
        moved = [c["target"]["node"] for c in clip["channels"] if "node" in c["target"]]
        if moved and all(meshes(i) == everything for i in moved):
            rigid.append(str(clip.get("name", "clip")))
    if not rigid:
        return []
    return [
        Finding(
            check="moves as one block",
            severity="warn",
            message=f"Only the whole model moves in: {', '.join(rigid)}. No part of it moves against another.",
        )
    ]


def check(data: bytes) -> list[Finding]:
    """The quick checks, for any GLB."""
    doc, binary = gltf.split_glb(data)
    return inside_out(doc, binary) + whole_only(doc) + bloat(doc, binary) + coplanar_sheets(doc, binary)


def check_level(full_data: bytes, lighter_data: bytes, level: str = "medium") -> list[Finding]:
    """Verify a derived LOD stays wound outward and retains surface area globally and on every major side."""
    fdoc, fbin = gltf.split_glb(full_data)
    ldoc, lbin = gltf.split_glb(lighter_data)
    out: list[Finding] = []
    for f in inside_out(ldoc, lbin):
        out.append(Finding(check=f"{level} inside out", severity="fail", message=f.message))
    _, full_area, full_dirs, _ = _surface_stats(fdoc, fbin)
    _, light_area, light_dirs, _ = _surface_stats(ldoc, lbin)
    if full_area > 0.0:
        kept = light_area / full_area
        if kept < MEDIUM_AREA_KEPT:
            out.append(
                Finding(
                    check=f"broken {level} level",
                    severity="fail",
                    message=f"The {level} copy keeps only {kept * 100:.0f}% of the model's surface area.",
                )
            )
        else:
            worst_dir = ""
            worst_ratio = 1.0
            for _, pos_name, neg_name in _DIRECTIONS:
                for side in (pos_name, neg_name):
                    side_full = full_dirs.get(side, 0.0)
                    if side_full < full_area * MEDIUM_SIDE_MIN_SHARE:
                        continue
                    ratio = light_dirs.get(side, 0.0) / side_full
                    if ratio < MEDIUM_SIDE_KEPT and ratio < worst_ratio:
                        worst_dir, worst_ratio = side, ratio
            if worst_dir:
                out.append(
                    Finding(
                        check=f"broken {level} level",
                        severity="fail",
                        message=f"The {level} copy lost {(1.0 - worst_ratio) * 100:.0f}% of its {worst_dir} side.",
                    )
                )
    return out


def check_looks(data: bytes) -> list[Finding]:
    """Verify the derived WebGPU light preview stays smaller than the browser's medium scene."""
    from strata_python.model3d.looks import light as looks_light
    from strata_python.model3d.looks import scene as scenes_3d

    light_scene = scenes_3d.prepare([scenes_3d.Thing(data)])
    try:
        med_scene = scenes_3d.prepare([scenes_3d.Thing(data)], moves=True)
    except ValueError:
        med_scene = light_scene
    med = looks_light.detailed(med_scene, "medium")
    lit = looks_light.detailed(light_scene, "light")
    if lit.facts["corners"] > med.facts["corners"] or len(lit.data) > len(med.data):
        return [
            Finding(
                check="bloated light preview",
                severity="warn",
                message=(
                    f"The light WebGPU preview ({lit.facts['corners'] // 3:,} triangles, {len(lit.data):,} bytes) "
                    f"is heavier than medium ({med.facts['corners'] // 3:,} triangles, {len(med.data):,} bytes)."
                ),
            )
        ]
    return []


def wasted(data: bytes) -> list[Finding]:
    """The slow ones (seconds a model): triangles paid for and not seen."""
    found = waste.total(waste.audit(data))
    n = found.triangles or 1
    out: list[Finding] = []
    for check_name, count, limit, words in (
        ("spare triangles", found.spare, SPARE, "could go without any surface visibly moving"),
        ("flat or doubled", found.empty + found.doubled, STRAY, "have no area or are drawn twice"),
        ("hidden", found.hidden, SPARE, "are never seen from any side"),
    ):
        if count / n > limit:
            out.append(
                Finding(
                    check=check_name, severity="warn", message=f"{count:,} of {found.triangles:,} triangles {words}."
                )
            )
    return out
