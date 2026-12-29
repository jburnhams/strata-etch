"""One GLB out of several: each file held once, however many times it is placed, with its materials, skins and moves.

What two files have alike (a picture, a material, a whole mesh) is written once, so a floor of twelve squares is one mesh
drawn twelve times. Nothing is stretched: a thing is moved and turned about Y.

Moves of the same name become one, so playing `idle` moves every animal in a cage. Theirs are not the same length, and one
that stopped to wait for the others would show: a move that ends as it began is repeated until the longest ends, and
hurried or slowed a little to end with it. One that does not (a door opening) is played once and holds.

Left behind: physics, interactivity, material variants and cameras, all of which are about a file on its own. A file that
cannot be drawn without something not known here is refused."""

import hashlib
import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

import numpy as np
from strata_python.model3d import gltf
from strata_python.model3d.gltf import Floats, Glb, Json

VERSION = 1  # in what `kits` keeps a file by: raise it when the same input gives other bytes
LIGHTS = "KHR_lights_punctual"
LEFT = frozenset(  # about how a file behaves, not how it looks
    {"KHR_physics_rigid_bodies", "KHR_implicit_shapes", "KHR_interactivity", "KHR_materials_variants"}
)
REST: dict[str, list[float]] = {"translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}
ALIKE = 0.02  # how near a move's end is to its start, in radians or metres, for it to go round
OFF = 0.2  # how much a move may be hurried or slowed before another round of the longest is tried: rounds cost bytes
ROUNDS = 3


@dataclass(frozen=True)
class Placed:
    """One of the files in its place. `moves` renames its moves, `backwards` turns round those it names (by the file's own
    names). `standing` names a move whose first moment it stands in until something is played: an animal's file has its arms
    held out, to be posed from, and they would go through the bars."""

    source: str
    name: str  # of the node it hangs from
    at: tuple[float, float, float] = (0.0, 0.0, 0.0)
    turn: float = 0.0  # degrees about Y
    moves: Mapping[str, str] = field(default_factory=dict[str, str])
    backwards: Sequence[str] = ()
    standing: str = ""


@dataclass(frozen=True)
class _Track:
    """One channel of a move: what it turns, and its keys as the source has them, or `still`, the one place it keeps to."""

    source: "_Source"
    node: int  # in the new file
    path: str
    sampler: Json
    seconds: float  # the whole move's length, not this channel's
    backwards: bool
    still: Floats | None = None


class _Out:
    """The new file. `put` writes a thing once and gives its number."""

    def __init__(self) -> None:
        self.binary = bytearray()
        self.keys = bytearray()  # of the moves made here, all in one view: there are thousands, most a few bytes long
        self.lists: dict[str, list[Json]] = {}
        self.known: dict[tuple[str, str], int] = {}

    def put(self, kind: str, thing: Json) -> int:
        key = (kind, json.dumps(thing, sort_keys=True))
        if key not in self.known:
            self.known[key] = self.add(kind, thing)
        return self.known[key]

    def add(self, kind: str, thing: Json) -> int:
        held = self.lists.setdefault(kind, [])
        held.append(thing)
        return len(held) - 1

    def view(self, data: bytes, like: Json) -> int:
        more = {k: like[k] for k in ("byteStride", "target") if k in like}
        key = ("view", f"{hashlib.sha256(data).hexdigest()} {json.dumps(more, sort_keys=True)}")
        if key not in self.known:
            self.binary += b"\0" * (-len(self.binary) % 4)
            view = {"buffer": 0, "byteOffset": len(self.binary), "byteLength": len(data), **more}
            self.binary += data
            self.known[key] = self.add("bufferViews", view)
        return self.known[key]

    def numbers(self, rows: Floats, kind: str) -> int:
        block = rows.astype("<f4")
        key = (kind, hashlib.sha256(block.tobytes()).hexdigest())
        if key not in self.known:
            accessor: Json = {
                "bufferView": -1,  # `finish` knows which
                "byteOffset": len(self.keys),
                "componentType": 5126,
                "count": block.size // gltf.WIDTHS[kind],
                "type": kind,
            }
            if kind == "SCALAR":  # times must say where they start and end
                accessor.update(min=[float(block.min())], max=[float(block.max())])
            self.keys += block.tobytes()
            self.known[key] = self.add("accessors", accessor)
        return self.known[key]

    def finish(self) -> None:
        if self.keys:
            view = self.view(bytes(self.keys), {})
            for a in self.lists["accessors"]:
                if a.get("bufferView") == -1:
                    a["bufferView"] = view


class _Source:
    """A file being taken in: only what is drawn is copied, the first time it is needed."""

    def __init__(self, data: bytes, out: _Out) -> None:
        self.glb, self.out = Glb(data), out
        self.doc = self.glb.doc
        self.taken: dict[tuple[str, int], int] = {}

    def _once(self, kind: str, index: int, make: Callable[[Json], int]) -> int:
        if (kind, index) not in self.taken:
            self.taken[kind, index] = make(self.doc[kind][index])
        return self.taken[kind, index]

    def view(self, index: int) -> int:
        return self._once("bufferViews", index, lambda v: self.out.view(self.glb.view(index), v))

    def accessor(self, index: int) -> int:
        def make(a: Json) -> int:
            new = {k: v for k, v in a.items() if k not in ("extensions", "extras", "name")}
            if "bufferView" in a:
                new["bufferView"] = self.view(a["bufferView"])
            if "sparse" in new:
                said: Json = a["sparse"]
                new["sparse"] = {"count": said["count"]} | {
                    k: {**said[k], "bufferView": self.view(int(said[k]["bufferView"]))} for k in ("indices", "values")
                }
            return self.out.put("accessors", new)

        return self._once("accessors", index, make)

    def image(self, index: int) -> int:
        return self._once(
            "images", index, lambda i: self.out.put("images", {**i, "bufferView": self.view(i["bufferView"])})
        )

    def texture(self, index: int) -> int:
        def make(t: Json) -> int:
            new = {**t}
            if "sampler" in new:
                new["sampler"] = self.out.put("samplers", self.doc["samplers"][new["sampler"]])
            if "source" in new:
                new["source"] = self.image(new["source"])
            # A newer kind of picture is named by an extension, beside or instead of the usual one.
            for name, extension in new.get("extensions", {}).items():
                if "source" in extension:
                    new["extensions"] = {**new["extensions"], name: {**extension, "source": self.image(extension["source"])}}  # fmt: skip
            return self.out.put("textures", new)

        return self._once("textures", index, make)

    def material(self, index: int) -> int:
        def slots(x: Any) -> Any:
            if isinstance(x, list):
                return [slots(v) for v in cast("list[Any]", x)]
            if not isinstance(x, dict):
                return x
            return {
                k: {**v, "index": self.texture(v["index"])} if k.endswith("Texture") and "index" in v else slots(v)
                for k, v in cast("Json", x).items()
            }

        return self._once("materials", index, lambda m: self.out.put("materials", slots(m)))

    def mesh(self, index: int) -> int:
        def attributes(held: Json) -> Json:
            return {name: self.accessor(i) for name, i in held.items()}

        def make(m: Json) -> int:
            primitives: list[Json] = []
            for p in m["primitives"]:
                new = {k: v for k, v in p.items() if k in ("mode", "extras")}
                new["attributes"] = attributes(p["attributes"])
                if "indices" in p:
                    new["indices"] = self.accessor(p["indices"])
                if "material" in p:
                    new["material"] = self.material(p["material"])
                if "targets" in p:
                    new["targets"] = [attributes(t) for t in p["targets"]]
                primitives.append(new)
            rest = {k: v for k, v in m.items() if k in ("name", "weights", "extras")}
            return self.out.put("meshes", {**rest, "primitives": primitives})

        return self._once("meshes", index, make)

    def _shown(self) -> tuple[list[int], list[int]]:
        """The scene's roots, and every node under them."""
        nodes: list[Json] = self.doc.get("nodes", [])
        scenes: list[Json] = self.doc.get("scenes", [])
        children = {c for n in nodes for c in n.get("children", [])}
        roots: list[int] = [i for i in range(len(nodes)) if i not in children]
        if scenes:
            chosen: int = self.doc.get("scene", 0)
            roots = scenes[chosen].get("nodes", [])
        found, todo = list[int](), list(reversed(roots))
        while todo:
            found.append(todo.pop())
            todo += reversed(nodes[found[-1]].get("children", []))
        return roots, found

    def place(self) -> tuple[list[int], dict[int, int]]:
        """The file's nodes written once more: the new roots, and each old node's new number."""
        roots, shown = self._shown()
        first = len(self.out.lists.setdefault("nodes", []))
        new = {old: first + i for i, old in enumerate(shown)}
        for old in shown:
            n = self.doc["nodes"][old]
            node = {k: n[k] for k in ("name", "translation", "rotation", "scale", "matrix", "weights", "extras") if k in n}  # fmt: skip
            if n.get("children"):
                node["children"] = [new[c] for c in n["children"]]
            if "mesh" in n:
                node["mesh"] = self.mesh(n["mesh"])
            if "skin" in n:
                node["skin"] = self._skin(n["skin"], new)
            light = n.get("extensions", {}).get(LIGHTS)
            if light:
                lit = self.doc["extensions"][LIGHTS]["lights"][light["light"]]
                node["extensions"] = {LIGHTS: {"light": self.out.put("lights", lit)}}
            self.out.add("nodes", node)
        return [new[r] for r in roots], new

    def _skin(self, index: int, new: Mapping[int, int]) -> int:
        s = self.doc["skins"][index]
        if missing := [j for j in s["joints"] if j not in new]:
            raise gltf.ModelError(f"The model's bone {missing[0]} is not in its scene.")
        skin: Json = {k: v for k, v in s.items() if k == "name"} | {"joints": [new[j] for j in s["joints"]]}
        if s.get("skeleton") in new:
            skin["skeleton"] = new[s["skeleton"]]
        if "inverseBindMatrices" in s:
            skin["inverseBindMatrices"] = self.accessor(s["inverseBindMatrices"])
        return self.out.put("skins", skin)

    def stand(self, new: Mapping[int, int], move: str) -> dict[tuple[int, str], Floats]:
        """Pose the nodes just placed as `move` begins. What each of them was before, for the moves that leave it alone."""
        before: dict[tuple[int, str], Floats] = {}
        animations: list[Json] = self.doc.get("animations", [])
        channels = [(a, c) for a in [a for a in animations if a.get("name") == move][:1] for c in a["channels"]]
        for animation, c in channels:
            old: int | None = c["target"].get("node")
            path: str = c["target"]["path"]
            if old is None or old not in new or path not in REST or "matrix" in self.doc["nodes"][old]:
                continue
            sampler: Json = animation["samplers"][c["sampler"]]
            _, values = _keys(_Track(self, new[old], path, sampler, 0.0, False))
            node = self.out.lists["nodes"][new[old]]
            before[new[old], path] = np.array([node.get(path, REST[path])], dtype=np.float64)
            node[path] = [round(float(v), 6) for v in values[0, values.shape[1] // 2]]
        return before

    def moves(
        self, new: Mapping[int, int], placed: Placed, before: Mapping[tuple[int, str], Floats]
    ) -> Iterator[tuple[str, list[_Track]]]:
        seen: dict[str, int] = {}
        for animation, (own, seconds) in zip(self.doc.get("animations", []), self.glb.clips, strict=True):
            seen[own] = seen.get(own, 0) + 1
            name = placed.moves.get(own, own) + (f" {seen[own]}" if seen[own] > 1 else "")
            tracks = [
                _Track(self, new[c["target"]["node"]], c["target"]["path"], animation["samplers"][c["sampler"]],
                       seconds, own in placed.backwards)
                for c in animation["channels"]
                if c["target"].get("node") in new
            ]  # fmt: skip
            moved = {(t.node, t.path) for t in tracks}
            # A move says nothing of what it leaves where the file has it, and that is no longer where it stands.
            tracks += [_Track(self, *k, {}, seconds, False, v) for k, v in before.items() if tracks and k not in moved]
            yield name, tracks


def _keys(t: _Track) -> tuple[Floats, Floats]:
    """A track's times, and its values as (keys, what each key holds, numbers): a curve's key holds three."""
    if t.still is not None:
        return np.zeros(1), t.still[None]
    times = t.source.glb.numbers(t.sampler["input"])[:, 0]
    held = 3 if t.sampler.get("interpolation") == "CUBICSPLINE" else 1
    values = t.source.glb.numbers(t.sampler["output"]).reshape(len(times), held, -1)
    if t.backwards:
        times, values = (t.seconds - times)[::-1], values[::-1]
        if held == 3:  # what led in now leads out, the other way
            values = np.stack([-values[:, 2], values[:, 1], -values[:, 0]], axis=1)
    return times, values


def _goes_round(tracks: Sequence[_Track]) -> bool:
    for t in tracks:
        _, values = _keys(t)
        first, last = values[0, values.shape[1] // 2], values[-1, values.shape[1] // 2]
        apart = np.abs(first - last).max()
        if t.path == "rotation":  # a turn and its opposite are the same place
            apart = min(apart, np.abs(first + last).max())
        if apart > ALIKE:
            return False
    return True


def _together(lengths: Sequence[float]) -> float:
    """How long moves of these lengths take to come round together, near enough."""
    longest = max(lengths)

    def off(total: float) -> float:
        return max(abs(total / max(round(total / n), 1) / n - 1) for n in lengths)

    tries = [longest * k for k in range(1, ROUNDS + 1)]
    return next((t for t in tries if off(t) <= OFF), min(tries, key=off))


def _animation(out: _Out, name: str, members: Sequence[list[_Track]]) -> Json:
    """One move out of each member's own. Alone, a move is left as it is."""
    round_ = [len(members) > 1 and m[0].seconds > 0 and _goes_round(m) for m in members]
    lengths = sorted({m[0].seconds for m, goes in zip(members, round_, strict=True) if goes})
    total = _together(lengths) if lengths else 0.0
    samplers: list[Json] = []
    channels: list[Json] = []
    for member, goes in zip(members, round_, strict=True):
        for t in member:
            way = t.sampler.get("interpolation", "LINEAR")
            changed = goes and abs(total - t.seconds) > 1e-6
            if changed or t.backwards or t.still is not None:
                at, values = _keys(t)
                if changed:
                    at, values = _repeated(at, values, t.seconds, total, way)
                kind = {"rotation": "VEC4", "weights": "SCALAR"}.get(t.path, "VEC3")
                new = {"input": out.numbers(at, "SCALAR"), "output": out.numbers(values, kind)}
            else:
                new = {k: t.source.accessor(t.sampler[k]) for k in ("input", "output")}
            sampler = {**new, "interpolation": way}
            if sampler not in samplers:
                samplers.append(sampler)
            channels.append({"sampler": samplers.index(sampler), "target": {"node": t.node, "path": t.path}})
    return {"name": name, "samplers": samplers, "channels": channels}


def _repeated(at: Floats, values: Floats, seconds: float, total: float, way: str) -> tuple[Floats, Floats]:
    times = max(round(total / seconds), 1)
    pace = total / times / seconds
    if way == "CUBICSPLINE":  # its slopes are per second
        values = values * np.array([1 / pace, 1, 1 / pace])[None, :, None]
        values[-1, 2] = values[0, 2]  # the key where rounds meet leads out as the first does
    # The end of one round is the start of the next, and two keys may not share a moment.
    again = at > 1e-6
    rounds = [(at, values)] + [(at[again] + k * seconds, values[again]) for k in range(1, times)]
    return np.concatenate([a for a, _ in rounds]) * pace, np.concatenate([v for _, v in rounds])


def _extensions(x: object) -> set[str]:
    """Every extension named anywhere in the document."""
    if isinstance(x, list):
        return set[str]().union(*(_extensions(v) for v in cast("list[object]", x)))
    if not isinstance(x, dict):
        return set()
    held = cast("dict[str, Any]", x)
    own = held.get("extensions")
    named: set[str] = set(cast("Json", own)) if isinstance(own, dict) else set()
    return named.union(*(_extensions(v) for k, v in held.items() if k != "extras"))


def compose(files: Mapping[str, bytes], placed: Sequence[Placed], name: str) -> bytes:
    """A GLB of `files` as `placed` says, under one node called `name`. `ModelError` (a ValueError) for a file that cannot
    be read, or needs something that would be lost."""
    out = _Out()
    sources = {key: _Source(files[key], out) for key in dict.fromkeys(p.source for p in placed)}
    tops: list[int] = []
    moves: dict[str, list[list[_Track]]] = {}
    for p in placed:
        source = sources[p.source]
        roots, new = source.place()
        top: Json = {"name": p.name, "children": roots}
        if any(p.at):
            top["translation"] = [round(float(v), 6) for v in p.at]
        if p.turn % 360:
            half = np.radians(p.turn) / 2
            top["rotation"] = [0.0, round(float(np.sin(half)), 7), 0.0, round(float(np.cos(half)), 7)]
        tops.append(out.add("nodes", top))
        before = source.stand(new, p.standing) if p.standing else {}
        for move, tracks in source.moves(new, p, before):
            if tracks:
                moves.setdefault(move, []).append(tracks)
    root = out.add("nodes", {"name": name, "children": tops})
    animations = [_animation(out, move, members) for move, members in moves.items()]
    out.finish()
    lights = out.lists.pop("lights", None)
    doc: Json = {
        "asset": {"version": "2.0", "generator": "strata-etch kits"},
        "scene": 0,
        "scenes": [{"nodes": [root]}],
        **{kind: held for kind, held in out.lists.items() if held},
        **({"animations": animations} if animations else {}),
        "buffers": [{"byteLength": len(out.binary)}],
        **({"extensions": {LIGHTS: {"lights": lights}}} if lights else {}),
    }
    used = _extensions(doc)
    needed = {n for s in sources.values() for n in s.doc.get("extensionsRequired", [])}
    if lost := needed - used - LEFT:
        raise gltf.ModelError(f"The model needs {', '.join(sorted(lost))}, which cannot be put with others.")
    if used:
        doc["extensionsUsed"] = sorted(used)
    if needed & used:
        doc["extensionsRequired"] = sorted(needed & used)
    return gltf.join_glb(doc, bytes(out.binary))
