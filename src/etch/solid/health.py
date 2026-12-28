"""Faults in a model that a person would only find by looking: what the review page and `etch models check` report.

Wasted and too-coarse triangles are strata-python's to judge (`model3d.waste`); this adds what makes a model look
broken: faces wound the wrong way, and movement that only swings the whole thing about."""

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


class Finding(ApiModel):
    check: str
    severity: Severity
    message: str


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
    return inside_out(doc, binary) + whole_only(doc)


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
