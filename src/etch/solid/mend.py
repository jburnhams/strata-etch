"""Faults put right in a real product's model as it comes in: too many triangles, and small parts that show their insides.

A shop's model is made for a photograph, not a game: a plant pot's trellis has half a million triangles, and a screw is
wound the wrong way because nobody saw it. `health.check` finds these; this mends what can be mended without changing
what the thing looks like. A model with neither fault keeps its bytes."""

# pyright: reportPrivateUsage=false

from typing import Any

import numpy as np
from numpy.typing import NDArray
from strata_python.model3d import detail, gltf, simplify

from etch.solid import health

Numbers = NDArray[Any]
Ints = NDArray[np.int64]
# How far the surface may move, as a share of the mesh's radius: the smallest that brings the count down is used.
# At the largest, a model a metre across moves by about half a millimetre.
MOVES = (0.0002, 0.0005, 0.001)


def needed(glb: bytes) -> bool:
    """Whether the file has a fault that `mended` puts right."""
    return gltf.Glb(glb).triangles > health.HEAVY_WARN or bool(health.inside_out(*gltf.split_glb(glb)))


def _trimmed(glb: bytes) -> bytes:
    if gltf.Glb(glb).triangles <= health.HEAVY_WARN:
        return glb
    out = glb
    for error in MOVES:
        out = simplify.simplify_glb(glb, error=error).glb
        if gltf.Glb(out).triangles <= health.HEAVY_WARN:
            break
    return out


def _pieces(corners: Ints) -> Ints:
    """Which connected piece each face is of. `corners` are numbers of places, so a seam does not divide a piece."""
    label: Ints = np.arange(int(corners.max()) + 1, dtype=np.int64)
    while True:
        lowest = np.repeat(label[corners].min(axis=1), 3)
        after = label.copy()
        np.minimum.at(after, corners.reshape(-1), lowest)
        after = after[after]  # follow each label to its own label, so a long chain takes few rounds
        if np.array_equal(after, label):
            return label[corners[:, 0]]
        label = after


def _backward(points: Numbers, corners: Ints, faces: Ints, wrong: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """The faces of closed pieces wound inside out: every face disagrees with its normals and the volume is negative."""
    out = np.zeros(len(faces), dtype=bool)
    piece = _pieces(corners)
    for name in np.unique(piece[wrong]):
        of = piece == name
        if not wrong[of].all():
            continue
        c = corners[of]
        edges = np.sort(np.concatenate([c[:, [0, 1]], c[:, [1, 2]], c[:, [2, 0]]]), axis=1)
        if (np.unique(edges, axis=0, return_counts=True)[1] != 2).any():
            continue
        p = points[faces[of]]
        p = p - p.mean(axis=(0, 1))
        out[of] = np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() < 0
    return out


def _turned(glb: bytes) -> bytes:
    """Every face lit from the side it is drawn on. A closed piece wound backward is wound the other way. Elsewhere the
    winding agrees with the faces around it and it is the normals that are wrong, so those faces are given flat ones."""
    doc, binary = gltf.split_glb(glb)
    # Only a still model's numbers are renumbered below; no shop's model has moves.
    if any(doc.get(k) for k in ("animations", "skins")) or not health.inside_out(doc, binary):
        return glb
    out = bytearray(binary)

    def put(like: int, rows: Numbers, kind: int | None = None) -> int:
        """A new accessor for `rows`, otherwise as the accessor `like` is."""
        new = {k: v for k, v in doc["accessors"][like].items() if k not in ("byteOffset", "sparse", "bufferView")}
        new |= {
            "componentType": kind or new["componentType"],
            "count": len(rows),
            "bufferView": len(doc["bufferViews"]),
        }
        raw = rows.astype(gltf.COMPONENTS[new["componentType"]]).tobytes()
        out.extend(b"\0" * (-len(out) % 4))
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(out), "byteLength": len(raw)})
        out.extend(raw)
        doc["accessors"].append(new)
        return len(doc["accessors"]) - 1

    for p in (p for mesh in doc["meshes"] for p in mesh["primitives"]):
        attributes: dict[str, int] = p["attributes"]
        if p.get("mode", 4) != 4 or "indices" not in p or "NORMAL" not in attributes or "targets" in p:
            continue
        columns: dict[str, Numbers] = {k: detail._read(doc, binary, i) for k, i in attributes.items()}
        faces: Ints = detail._read(doc, binary, p["indices"]).reshape(-1, 3).astype(np.int64)
        points = columns["POSITION"].astype(np.float64)
        a, b, c = (points[faces[:, i]] for i in range(3))
        across = np.cross(b - a, c - a)
        wrong = np.einsum("ij,ij->i", across, columns["NORMAL"].astype(np.float64)[faces].sum(axis=1)) < 0
        if not wrong.any():
            continue
        corners = np.unique(np.round(points, 5), axis=0, return_inverse=True)[1].reshape(-1)[faces].astype(np.int64)
        backward = _backward(points, corners, faces, wrong)
        faces[backward] = faces[backward][:, ::-1]
        flat = np.flatnonzero(wrong & ~backward)
        if len(flat):
            normal = across[flat] / np.linalg.norm(across[flat], axis=1, keepdims=True)
            taken = faces[flat].reshape(-1)
            for name, column in columns.items():
                more = np.repeat(normal, 3, axis=0) if name == "NORMAL" else column[taken]
                attributes[name] = put(attributes[name], np.concatenate([column, more]))
            faces[flat] = len(points) + np.arange(len(taken)).reshape(-1, 3)
        p["indices"] = put(p["indices"], faces.reshape(-1, 1), 5125)  # 32 bits: the new corners may be past 65,535
    return _without_leftovers(doc, bytes(out))


def _without_leftovers(doc: dict[str, Any], binary: bytes) -> bytes:
    """The file with only the numbers its meshes and pictures use."""
    primitives = [p for mesh in doc["meshes"] for p in mesh["primitives"]]
    held = [(p["attributes"], k) for p in primitives for k in p["attributes"]]
    held += [(p, "indices") for p in primitives if "indices" in p]
    held += [(t, k) for p in primitives for t in p.get("targets", []) for k in t]
    used = sorted({at[k] for at, k in held})
    for at, k in held:
        at[k] = used.index(at[k])
    doc["accessors"] = [doc["accessors"][i] for i in used]
    pointing = [a for a in doc["accessors"] if "bufferView" in a]
    pointing += [a["sparse"][k] for a in doc["accessors"] if "sparse" in a for k in ("indices", "values")]
    pointing += doc.get("images", [])
    out = bytearray()
    views: list[tuple[int, dict[str, Any]]] = []
    for i in sorted({at["bufferView"] for at in pointing}):
        view = doc["bufferViews"][i]
        start = view.get("byteOffset", 0)
        out.extend(b"\0" * (-len(out) % 4))
        views.append((i, view | {"byteOffset": len(out)}))
        out.extend(binary[start : start + view["byteLength"]])
    place = {i: n for n, (i, _) in enumerate(views)}
    for at in pointing:
        at["bufferView"] = place[at["bufferView"]]
    doc["bufferViews"] = [v for _, v in views]
    doc["buffers"] = [{"byteLength": len(out) + -len(out) % 4}]
    return gltf.join_glb(doc, bytes(out))


def mended(glb: bytes) -> bytes:
    """`glb`, a file with everything in it, with the faults put right that can be."""
    return _turned(_trimmed(glb))
