"""Things made to measure out of pieces: ask for a kit with its sizes and get one GLB, with colours and materials by part.

A kit is a line in `KITS`: which pack its pieces are in, what may be asked of it (a pydantic model, so a wrong size is
refused and `/api/v1/kits` can list the choices), how the pieces go (`kit_layouts`), and, for one that holds things, the
room inside. The routes know nothing of any one kit, so another is another line.

What is put inside is never made to fit: it stands on the floor as big as its file says, and what does not go in is
refused, naming the smallest size that would do. Sizes left out are that smallest size."""

import hashlib
import json
import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from itertools import product
from pathlib import Path
from typing import Any, Literal, cast

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.colours import ColourRequest, Part
from strata_python.contracts import ApiModel
from strata_python.files import write_bytes_atomic
from strata_python.model3d import gltf

from etch import colours, materials, settings
from etch.models import Concept, Model, Pack
from etch.solid import compose, kit_layouts, library
from etch.solid.kit_layouts import Piece, Room, Vec3

KEPT = 400  # composed files kept; the least lately asked for go first, and are made again when wanted
MOST = 12  # things in one holder
GAP = 0.05  # metres between two of them, at least
AT_REST = "idle"  # the move a thing must have room for; the rest of its moves may reach further
MOMENTS = 8  # of it that are measured
RESERVED = ("inside", "texture", "colour", "material")
PREFIXES = (colours.PART_PREFIX, materials.PART_PREFIX)


# ---- what may be asked of each ---------------------------------------------------------------------------------------


class _Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Lorry(_Ask):
    length: int = Field(3, ge=1, le=4, description="The chassis' length in units.")
    width: int = Field(1, ge=1, le=2, description="The chassis' width, and the cab's.")
    bed_length: int | None = Field(None, ge=1, le=4, description="The bed's squares along it: at most one more than the chassis. Left out, the chassis' length.")  # fmt: skip
    bed_width: int | None = Field(None, ge=1, le=3, description="The bed's squares across: the chassis' width, or one more. Left out, the chassis' width.")  # fmt: skip
    bed: Literal["plain", "drop", "stake", "kerb"] = Field("plain", description="The kind of flatbed: its sides, and the deck and headboard that go with them.")  # fmt: skip
    cab: Literal["round", "square", "nose"] = Field("round", description="The shape of the cab.")
    deck: Literal["timber", "ply", "chequer"] | None = Field(None, description="Another deck than the bed's own.")
    lifted: list[Literal["near", "far", "rear"]] = Field([], description="Sides taken off, down to the rim.")


class Van(_Ask):
    length: int = Field(3, ge=2, le=4, description="The load floor's squares along it.")
    width: int = Field(2, ge=1, le=3, description="The load floor's squares across.")
    body: Literal["open", "closed"] = Field("open", description="Open is without its roof and with a low near side, to see in.")  # fmt: skip


class Holder(_Ask):
    length: int | None = Field(None, ge=1, le=4, description="Metres along its front. Left out, the least that holds what is inside.")  # fmt: skip
    width: int | None = Field(None, ge=1, le=3, description="Metres from front to back. Left out, the least that will do.")  # fmt: skip
    height: int | None = Field(None, ge=1, le=3, description="Metres high. Left out, the least that will do.")

    def sized(self) -> tuple[int, int, int]:
        return self.length or 1, self.width or 1, self.height or 1


def _lorry(a: Lorry) -> list[Piece]:
    return kit_layouts.lorry_pieces(
        kit_layouts.lorry_layout(
            a.length,
            a.width,
            a.bed_length or a.length,
            a.bed_width or a.width,
            style=a.bed,
            cab=a.cab,
            deck=a.deck,
            lifted=a.lifted,
        )
    )


def _van(a: Van) -> list[Piece]:
    return kit_layouts.van_pieces(kit_layouts.van_layout(a.length, a.width, closed=a.body == "closed"))


@dataclass(frozen=True)
class Kit:
    title: str
    about: str
    pack: str
    prefix: str  # what the pack's files have before a piece's stem
    main: str  # the part `colour=` alone means
    asks: type[_Ask]
    lay: Callable[[Any], list[Piece]]
    room: Callable[[int, int, int], Room] | None = None  # for a holder, whose `asks` is `Holder`


KITS: dict[str, Kit] = {
    "flatbed-lorry": Kit(
        "Flatbed lorry",
        "A cab, a chassis and a flatbed, each to its own size. The load stands at y = 0 on squares centred on the origin; the road is 0.6 m below.",
        "freight",
        "freight-",
        "paint",
        Lorry,
        _lorry,
    ),
    "box-van": Kit(
        "Box van",
        "A removal van with a shutter at the back. The load stands at y = 0 on squares centred on the origin; the road is 0.6 m below.",
        "freight",
        "freight-",
        "paint",
        Van,
        _van,
    ),
    "cage": Kit(
        "Cage",
        "A barred cage with a door that opens, for fighters. It stands on y = 0 and fills its squares.",
        "holders",
        "",
        "paint",
        Holder,
        lambda a: kit_layouts.cage_layout(*a.sized()),
        lambda length, width, height: kit_layouts.holder_room(kit_layouts.CAGE_FLOOR, length, width, height),
    ),
    "glass-case": Kit(
        "Glass case",
        "A glass display case on a wooden base. It stands on y = 0 and fills its squares.",
        "holders",
        "",
        "wood",
        Holder,
        lambda a: kit_layouts.case_layout(*a.sized()),
        lambda length, width, height: kit_layouts.holder_room(kit_layouts.CASE_FLOOR, length, width, height),
    ),
}


# ---- what is answered ------------------------------------------------------------------------------------------------


class KitParameter(ApiModel):
    """One thing that may be asked, as a query parameter of its name."""

    name: str
    about: str
    least: int | None  # for a number
    most: int | None
    choices: list[str]  # for a word; empty for a number
    several: bool  # may be given more than once
    default: int | str | None  # None: worked out from the others, as `about` says


class KitOut(ApiModel):
    name: str
    title: str
    about: str
    parameters: list[KitParameter]
    main: str  # the part `colour=` and `material=` mean
    holds: bool  # whether things can be put `inside=`


class KitPart(ApiModel):
    """A part to ask for as `colour.<id>` and `material.<id>`: the kit's own, or `<number>.<part>` of a thing inside."""

    id: str
    default: str
    main: bool


class KitPiece(ApiModel):
    model_id: int
    name: str
    at: tuple[float, float, float]
    turn: float


class KitInside(ApiModel):
    """A thing in a holder, by its number from 1 in the order asked. `size` is what it takes up standing (`idle`)."""

    number: int
    model_id: int
    name: str
    variant: str
    at: tuple[float, float, float]
    size: tuple[float, float, float]


class KitMove(ApiModel):
    name: str
    seconds: float


class KitRoom(ApiModel):
    low: tuple[float, float, float]
    high: tuple[float, float, float]


class KitMade(ApiModel):
    """What one request makes: the file at `model.glb` with the same query."""

    kit: str
    asked: dict[str, int | str | list[str] | None]  # every parameter, with what was left out filled in
    low: tuple[float, float, float]  # its lowest and highest corners, in metres
    high: tuple[float, float, float]
    triangles: int
    size_bytes: int
    parts: list[KitPart]
    moves: list[KitMove]
    room: KitRoom | None  # the clear space inside a holder
    inside: list[KitInside]
    pieces: list[KitPiece]


def listing() -> list[KitOut]:
    return [
        KitOut(
            name=name,
            title=kit.title,
            about=kit.about,
            parameters=_parameters(kit),
            main=kit.main,
            holds=kit.room is not None,
        )
        for name, kit in KITS.items()
    ]


def _parameters(kit: Kit) -> list[KitParameter]:
    out: list[KitParameter] = []
    for name, said in cast("dict[str, dict[str, Any]]", kit.asks.model_json_schema()["properties"]).items():
        kind: dict[str, Any] = next((k for k in said.get("anyOf", []) if k.get("type") != "null"), said)
        several = kind.get("type") == "array"
        out.append(
            KitParameter(
                name=name,
                about=said.get("description", ""),
                least=kind.get("minimum"),
                most=kind.get("maximum"),
                choices=(kind["items"] if several else kind).get("enum", []),
                several=several,
                default=None if several else said.get("default"),
            )
        )
    return out


# ---- a request -------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Request:
    """What was asked: the kit's own parameters, still as text, what goes inside, and the colours and materials by part
    ("" for the main one, "2.fur" for the second thing's)."""

    sizes: Mapping[str, str | list[str]] = field(default_factory=dict[str, str | list[str]])
    inside: Sequence[str] = ()
    colours: Mapping[str, str] = field(default_factory=dict[str, str])
    materials: Mapping[str, str] = field(default_factory=dict[str, str])
    texture: int | None = None


def read(kit: str, query: Sequence[tuple[str, str]], texture: int | None = None) -> Request:
    """A request from a URL's query. A name no kit parameter has is kept, so that `_settled` refuses it."""
    several = {p.name for p in _parameters(_kit(kit)) if p.several}
    sizes: dict[str, str | list[str]] = {}
    for key, value in query:
        if key in several:
            cast("list[str]", sizes.setdefault(key, [])).append(value)
        elif key not in RESERVED and not key.startswith(PREFIXES):
            sizes[key] = value

    def by_part(word: str) -> dict[str, str]:
        found = {k.removeprefix(word).removeprefix("."): v for k, v in query if k == word or k.startswith(f"{word}.")}
        return {k: v for k, v in found.items() if v}

    return Request(sizes, [v for k, v in query if k == "inside" and v], by_part("colour"), by_part("material"), texture)


def _kit(name: str) -> Kit:
    if name not in KITS:
        raise KeyError(f"There is no kit {name!r}. There are: {', '.join(KITS)}.")
    return KITS[name]


def _settled(kit: Kit, sizes: Mapping[str, str | list[str]]) -> _Ask:
    try:
        return kit.asks.model_validate(dict(sizes))
    except ValidationError as bad:
        known = ", ".join(kit.asks.model_fields)
        said = [
            f"There is no parameter {e['loc'][0]!r}; there are: {known}."
            if e["type"] == "extra_forbidden"
            else f"{'.'.join(map(str, e['loc'][:1]))}: {e['msg']}, not {e['input']!r}."
            for e in bad.errors()
        ]
        raise ValueError(" ".join(said)) from None


# ---- what goes inside ------------------------------------------------------------------------------------------------


@lru_cache(maxsize=512)
def _reach(sha256: str, home: str) -> tuple[Vec3, Vec3]:
    """The corners of the space a model takes up standing: through its `idle`, or as its file has it when it has none.
    A file never changes, so it is measured once; `home` is only so that two libraries are not mixed up."""
    glb = gltf.Glb(Path(library.glb_path(sha256)).read_bytes())
    idle = next(((i, seconds) for i, (name, seconds) in enumerate(glb.clips) if name.lower() == AT_REST), None)
    poses = [glb.surfaces]
    if idle:
        poses = [glb.posed(idle[0], idle[1] * k / MOMENTS) for k in range(MOMENTS)]
    points = np.concatenate([s.points[s.faces].reshape(-1, 3) for pose in poses for s in pose if len(s.faces)])
    low, high = points.min(axis=0), points.max(axis=0)
    return cast("Vec3", tuple(map(float, low))), cast("Vec3", tuple(map(float, high)))


@dataclass(frozen=True)
class _Thing:
    model: Model
    name: str
    low: Vec3
    high: Vec3

    @property
    def size(self) -> Vec3:
        return (self.high[0] - self.low[0], self.high[1] - self.low[1], self.high[2] - self.low[2])

    @property
    def said(self) -> str:
        w, h, d = self.size
        return f"{self.name} ({w:.2f} m wide, {d:.2f} deep, {h:.2f} high)"


def _found(db: Session, asked: str) -> _Thing:
    """`cow`, `cow/standing` (a name never has a slash in it) or `id/1234`, one exact model."""
    name, _, variant = asked.partition("/")
    if name == "id":
        if not variant.isdecimal():
            raise ValueError(f"A model is asked for by its number as id/1234; not {asked!r}.")
        model = db.get(Model, int(variant))
        if model is None or model.status not in ("approved", "superseded"):  # as `library.instance` has it
            raise KeyError(f"There is no approved model {variant}.")
    else:
        model = library.MODELS.find(db, name, [variant])
    concept = library.MODELS.of(db.get_one(Concept, model.concept_id)).name
    return _Thing(model, concept, *_reach(model.sha256, settings.model_files().path(model.sha256, ".glb")))


def arrange(things: Sequence[Vec3], room: Vec3) -> list[tuple[float, float]] | None:
    """Where the middle of each thing (width, height, depth) goes in a room, from its middle: in rows, the tallest row at
    the back, evenly spread. None when they do not go in. Nothing is turned: a thing looks out of the front."""
    if any(size[1] > room[1] for size in things):
        return None
    for order in (range(len(things)), sorted(range(len(things)), key=lambda i: -things[i][2])):
        rows: list[list[int]] = []
        for i in order:
            along = sum(things[k][0] + GAP for k in rows[-1]) if rows else room[0]
            if not rows or along + things[i][0] > room[0]:
                rows.append([])
            rows[-1].append(i)
        deep = [max(things[i][2] for i in row) for row in rows]
        long = max(sum(things[i][0] for i in row) + GAP * (len(row) - 1) for row in rows)
        if long <= room[0] and sum(deep) + GAP * (len(rows) - 1) <= room[2]:
            break
    else:
        return None
    at: dict[int, tuple[float, float]] = {}
    free = (room[2] - sum(deep)) / (len(rows) + 1)
    z = -room[2] / 2
    for row, depth in sorted(zip(rows, deep, strict=True), key=lambda r: -max(things[i][1] for i in r[0])):
        z += free
        gap = (room[0] - sum(things[i][0] for i in row)) / (len(row) + 1)
        x = -room[0] / 2
        for i in row:
            x += gap
            at[i] = (x + things[i][0] / 2, z + depth / 2)
            x += things[i][0]
        z += depth
    return [at[i] for i in range(len(things))]


def _filled(name: str, kit: Kit, ask: _Ask, things: Sequence[_Thing]) -> tuple[_Ask, Room | None, list[Vec3]]:
    """The request with its sizes settled, the room, and where each thing's own 0 goes."""
    if kit.room is None or not isinstance(ask, Holder):
        if things:
            raise ValueError(f"Nothing can be put inside a {name}; place it on the load floor, at y = 0.")
        return ask, None, []
    sizes = [t.size for t in things]
    every = sorted(product(range(1, 5), range(1, 4), range(1, 4)), key=lambda s: (s[0] * s[1] * s[2], s[2], s[1]))
    given = (ask.length, ask.width, ask.height)
    fits: tuple[int, int, int] | None = None  # the least of any size, to say so when what was asked is too small
    for size in every:
        room = kit.room(*size)
        spots = arrange(sizes, room.size) if sizes else []
        if spots is None:
            continue
        fits = fits or size
        if all(g is None or g == s for g, s in zip(given, size, strict=True)):
            settled = ask.model_copy(update=dict(zip(("length", "width", "height"), size, strict=True)))
            middle = ((room.low[0] + room.high[0]) / 2, (room.low[2] + room.high[2]) / 2)
            at: list[Vec3] = [
                (
                    middle[0] + x - (t.low[0] + t.high[0]) / 2,
                    room.low[1] - t.low[1],
                    middle[1] + z - (t.low[2] + t.high[2]) / 2,
                )
                for t, (x, z) in zip(things, spots, strict=True)
            ]
            return settled, room, at
    what = " and ".join(t.said for t in things)
    asked = ", ".join(f"{k} {v}" for k, v in zip(("length", "width", "height"), given, strict=True) if v)
    least = f"length {fits[0]}, width {fits[1]}, height {fits[2]}" if fits else None
    raise ValueError(
        f"{what} will not go in a {name}" + (f" of {asked}" if asked else "") + ": nothing is shrunk to fit. "
        + (f"The smallest that would do is {least}." if least else "It is too much for the largest there is.")
    )  # fmt: skip


# ---- the file --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Made:
    path: str
    etag: str  # the same for the same file: made from all that went into it
    said: str  # the colours and materials, in one spelling
    about: Callable[[], KitMade]


def _pieces(db: Session, kit: Kit, laid: Sequence[Piece]) -> dict[str, Model]:
    """The approved model of each piece. By its file in its pack, and not by name: only that one fits the others."""
    files = {kit.prefix + p.stem: p.stem for p in laid}
    rows = db.scalars(
        select(Model)
        .join(Pack, Pack.id == Model.pack_id)
        .where(Pack.slug == kit.pack, Model.source_ref.in_(files), Model.status == "approved")
    )
    found = {files[m.source_ref]: m for m in rows if m.source_ref in files}
    if missing := sorted(set(files.values()) - set(found)):
        raise KeyError(
            f"Not every piece is approved yet, or the pack {kit.pack!r} is not imported: {', '.join(missing)}."
        )
    return found


def _for_thing(asked: Mapping[str, str], number: int) -> dict[str, str]:
    mine = {k: v for k, v in asked.items() if k.split(".", 1)[0] == str(number)}
    return {k.partition(".")[2]: v for k, v in mine.items()}


def _own(kit: Kit, asked: Mapping[str, str], inside: int, have: Sequence[str], word: str) -> dict[str, str]:
    """The choices for the kit's own parts, each of which some piece must have."""
    out: dict[str, str] = {}
    for key, value in asked.items():
        first = key.split(".", 1)[0]
        if first.isdecimal():
            if not 1 <= int(first) <= inside:
                raise ValueError(f"{word}.{key} is for the thing numbered {first} inside, and there are {inside}.")
            continue
        part = key or kit.main
        if part not in have:
            raise ValueError(f"There is no part {part!r} here; its parts are: {', '.join(have)}.")
        if out.setdefault(part, value) != value:
            raise ValueError(f"{part} was asked for in two ways: {out[part]} and {value}.")
    return out


def _painted(
    db: Session, m: Model, paint: Mapping[str, str], made_of: Mapping[str, str], texture: int | None
) -> tuple[bytes, str]:
    glb = Path(library.shrunk_path(m.sha256)).read_bytes()
    if not paint and not made_of:
        return glb, ""
    asked = ColourRequest(main=paint.get(""), parts={k: v for k, v in paint.items() if k})
    wanted: dict[str | None, str] = {k or None: v for k, v in made_of.items()}
    # A plain material beside a textured one is only plain: `texture` is for those that have a surface.
    size = texture if texture is not None and materials.has_surface(db, wanted.values()) else None
    return materials.paint_model(db, m, glb, asked, wanted, size)


def _words(said: str) -> list[str]:
    """What `paint_model` says it did, a part at a time: pieces have different parts, and one said twice is said once."""
    return [word for word in re.split("[;,]", said) if word]


def make(db: Session, name: str, r: Request) -> Made:
    """The file for a request, made if it is not kept. ValueError for a size, a part or a thing that cannot be; KeyError
    for a model there is not, or pieces nobody has approved."""
    kit = _kit(name)
    ask = _settled(kit, r.sizes)
    if len(r.inside) > MOST:
        raise ValueError(f"At most {MOST} things go in one {name}; not {len(r.inside)}.")
    things = [_found(db, asked) for asked in r.inside]
    ask, room, spots = _filled(name, kit, ask, things)
    laid = kit.lay(ask)
    models = _pieces(db, kit, laid)
    parts: dict[str, Part] = {}
    for m in models.values():
        for part in colours.parts_of(m):
            parts.setdefault(part.id, part)
    paint = _own(kit, r.colours, len(things), list(parts), "colour")
    made_of = _own(kit, r.materials, len(things), list(parts), "material")
    if r.texture is not None and not materials.has_surface(db, r.materials.values()):
        raise ValueError("None of those materials has a texture; ask without `texture`.")
    files: dict[str, bytes] = {}
    said: dict[str, None] = {}
    for stem, m in models.items():
        ids = {part.id for part in colours.parts_of(m)}
        colour, material = ({k: v for k, v in chosen.items() if k in ids} for chosen in (paint, made_of))
        files[stem], words = _painted(db, m, colour, material, r.texture)
        said |= dict.fromkeys(_words(words))
    placed = [compose.Placed(p.stem, p.stem, p.at, p.turn, p.moves, p.backwards) for p in laid]
    taken = {move for stem in files for move, _ in gltf.Glb(files[stem]).clips}
    for n, (thing, at) in enumerate(zip(things, spots, strict=True), 1):
        body, words = _painted(db, thing.model, _for_thing(r.colours, n), _for_thing(r.materials, n), r.texture)
        said |= dict.fromkeys(f"{n}.{word}" for word in _words(words))
        source = f"inside {hashlib.sha256(body).hexdigest()}"  # two of the same thing are one file
        files[source] = body
        # A thing with an `open` of its own must not move with the door.
        own = [move for move, _ in gltf.Glb(body).clips]
        clash = {move: f"inside {move}" for move in own if move in taken}
        standing = next((move for move in own if move.lower() == AT_REST), "")
        placed.append(compose.Placed(source, f"inside {n}", at, moves=clash, standing=standing))
    key = {
        "version": compose.VERSION,
        "kit": name,
        "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
        "placed": [asdict(p) for p in placed],
    }
    etag = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
    path = _kept(etag, lambda: compose.compose(files, placed, name))

    def about() -> KitMade:
        glb = gltf.Glb(Path(path).read_bytes())
        low, high = glb.bounds
        inside = [
            KitPart(id=f"{n}.{p.id}", default=p.default, main=p.main)
            for n, t in enumerate(things, 1)
            for p in colours.parts_of(t.model)
        ]
        return KitMade(
            kit=name,
            asked={**ask.model_dump(), **_worked_out(ask)},
            low=low,
            high=high,
            triangles=glb.triangles,
            size_bytes=os.path.getsize(path),
            parts=[KitPart(id=p.id, default=p.default, main=p.id == kit.main) for p in parts.values()] + inside,
            moves=[KitMove(name=move, seconds=seconds) for move, seconds in glb.clips],
            room=KitRoom(low=room.low, high=room.high) if room else None,
            inside=[
                KitInside(
                    number=n,
                    model_id=t.model.id,
                    name=t.name,
                    variant=library.variant_words(t.model.tags),
                    at=at,
                    size=t.size,
                )
                for n, (t, at) in enumerate(zip(things, spots, strict=True), 1)
            ],
            pieces=[KitPiece(model_id=models[p.stem].id, name=p.stem, at=p.at, turn=p.turn) for p in laid],
        )

    return Made(path, etag, ";".join(said), about)


def _worked_out(ask: _Ask) -> dict[str, int | str]:
    """What a lorry's bed is when it was left to follow the chassis."""
    if not isinstance(ask, Lorry):
        return {}
    return {
        "bed_length": ask.bed_length or ask.length,
        "bed_width": ask.bed_width or ask.width,
        "deck": ask.deck or kit_layouts.BEDS[ask.bed].deck,
    }


def _kept(key: str, whole: Callable[[], bytes]) -> str:
    folder = os.path.join(settings.cache_dir(), "kits")
    path = os.path.join(folder, f"{key}.glb")
    try:
        os.utime(path)  # asked for again: it is not the next to go
    except FileNotFoundError:
        os.makedirs(folder, exist_ok=True)
        write_bytes_atomic(path, whole())
        _tidy(folder, path)
    return path


def _tidy(folder: str, new: str) -> None:
    """Drop the files longest unasked for. There is no end to the colours a person can ask for."""
    held: list[tuple[float, str]] = []
    for entry in os.scandir(folder):
        try:
            held.append((entry.stat().st_mtime, entry.path))
        except FileNotFoundError:
            continue  # another worker is tidying too
    for _, path in sorted(held, reverse=True)[KEPT:]:
        if path != new:
            try:
                os.remove(path)
            except OSError:  # gone already, or being sent to somebody (Windows): the next tidy has it
                continue
