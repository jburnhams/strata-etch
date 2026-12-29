"""How each kit goes together: which pieces, and where. Only numbers and names, so the server (`kits`), the makers of the
pieces (`makers/`, not shipped) and the tests all follow the one list.

Metres, Y up, a unit is one game square. No piece is ever stretched: a bigger thing has more of them. A piece is named by
its stem; the kit says which pack it is in. A turn is in degrees about Y.

VEHICLES (their pieces are described in `makers/freight_lorry.py` and `makers/freight_depot.py`): y = 0 is the top of the
load floor, the road is `ROAD` below it, the cab is at -X, and the floor's squares are centred on (0, 0, 0).

HOLDERS (`makers/holders.py`): y = 0 is the ground, the footprint is exactly `length` (X) by `width` (Z) squares centred on
the origin, the front is +Z, and every storey is a metre. Each piece's own 0:

    -floor                      the middle of a square
    -edge, -wall, -rim          the middle of a metre of side, on the footprint's edge, made for +Z
    -door-whole, -low, -top     the same; in place of a wall, and the door in it swings outwards by its left side
    -foot, -post, -cap          the footprint's corner, made for +X +Z; a post is one storey tall
    -roof                       the middle of a square, its 0 at the very top
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

Vec3 = tuple[float, float, float]
Laid = tuple[str, Vec3, float]

ROAD = -0.6  # the ground a vehicle stands on, below its load floor
HIGH = 1.5  # the top of the van's walls, where the roof sits
TYRE = 0.25
AXLES: dict[int, tuple[float, ...]] = {1: (0.5,), 2: (0.55,), 3: (0.6,), 4: (0.45, 1.05)}  # in from the chassis' end


@dataclass(frozen=True)
class Piece:
    """One piece in its place. `moves` gives a move another name in the whole (`drop` on the near side is `drop near`), and
    `backwards` lists the moves that play the other way round here: a wheel that was turned about rolls the wrong way."""

    stem: str
    at: Vec3 = (0.0, 0.0, 0.0)
    turn: float = 0.0
    moves: dict[str, str] = field(default_factory=dict[str, str])
    backwards: tuple[str, ...] = ()


@dataclass(frozen=True)
class Room:
    """The clear space inside a holder, as its two corners. What is put in stands on `low[1]`."""

    low: Vec3
    high: Vec3

    @property
    def size(self) -> Vec3:
        return (self.high[0] - self.low[0], self.high[1] - self.low[1], self.high[2] - self.low[2])


def _middles(count: int) -> list[float]:
    return [i - (count - 1) / 2 for i in range(count)]


# ---- the flatbed lorry -----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Bed:
    """A kind of flatbed: its sides, and the deck and headboard it has unless others are asked for."""

    deck: str
    head: str


CABS = ("round", "square", "nose")
BEDS: dict[str, Bed] = {
    "plain": Bed("timber", "boards"),
    "drop": Bed("ply", "panel"),
    "stake": Bed("timber", "boards"),
    "kerb": Bed("chequer", "bars"),
}
DECKS: dict[str, tuple[str, ...]] = {
    "timber": ("lorry-bed-deck-timber", "lorry-bed-deck-timber-b", "lorry-bed-deck-timber-c"),
    "ply": ("lorry-bed-deck-ply",),
    "chequer": ("lorry-bed-deck-chequer",),
}


def lorry_sizes() -> list[tuple[int, int, int, int]]:
    """Every size there is: the chassis' length and width, and the bed's."""
    return [
        (length, width, columns, rows)
        for length in range(1, 5)
        for width in (1, 2)
        for columns in range(1, min(4, length + 1) + 1)
        for rows in (width, width + 1)
    ]


def lorry_layout(
    length: int,
    width: int,
    columns: int,
    rows: int,
    *,
    style: str = "plain",
    cab: str = "round",
    deck: str | None = None,
    lifted: Collection[str] = (),
) -> list[Laid]:
    """Every piece of a lorry: its stem, where it goes, and its turn about Y in degrees.

    The chassis is `length` by `width` units and the bed `columns` by `rows` squares, centred on (0, 0, 0). `style` is the
    bed's sides (`BEDS`), `deck` another deck than the style's own. `lifted` names sides ("near", "far", "rear") that are
    taken off, down to the rim: from above, a tall near side would hide the squares behind it."""
    if not (1 <= length <= 4 and 1 <= width <= 2):
        raise ValueError(f"A lorry's chassis is 1 to 4 units long and 1 or 2 wide; not {length} by {width}.")
    if not (1 <= columns <= 4 and 1 <= rows <= 3):
        raise ValueError(f"A lorry's bed is 1 to 4 squares long and 1 to 3 wide; not {columns} by {rows}.")
    if rows not in (width, width + 1):
        raise ValueError(f"A bed is as wide as its chassis or one square wider; not {rows} on {width}.")
    if columns > length + 1:
        raise ValueError(f"A bed is at most one square longer than its chassis; not {columns} on {length}.")
    for asked, known in ((style, BEDS), (cab, CABS), (deck or "timber", DECKS)):
        if asked not in known:
            raise ValueError(f"There is no {asked!r}; there are {', '.join(known)}.")
    if unknown := set(lifted) - {"near", "far", "rear"}:
        raise ValueError(f"A side is near, far or rear; not {', '.join(sorted(unknown))}.")
    front, side, edge = -columns / 2, width / 2, rows / 2
    end = front + length
    wheels = [end - back for back in AXLES[length]]
    out: list[Laid] = [(f"lorry-cab-{cab}-{width}", (front, 0.0, 0.0), 0.0)]
    out += [(f"lorry-chassis-frame-{width}", (front + i + 0.5, 0.0, 0.0), 0.0) for i in range(length)]
    out += [(f"lorry-chassis-axle-{width}", (x, 0.0, 0.0), 0.0) for x in wheels]
    out.append((f"lorry-chassis-tail-{width}", (end, 0.0, 0.0), 0.0))
    for i in range(length - len(wheels)):  # the units ahead of the wheels have room for something at their sides
        x = front + i + 0.5
        near, far = ("tank", "box") if i % 2 == 0 else ("box", "tank")
        out += [(f"lorry-chassis-{near}", (x, 0.0, side), 0.0), (f"lorry-chassis-{far}", (x, 0.0, -side), 180.0)]
    if rows > width:
        for x in _arms(front, columns, end):
            if all(abs(x - w) > TYRE + 0.09 for w in wheels):
                out += [("lorry-chassis-outrigger", (x, 0.0, s * side), 0.0 if s > 0 else 180.0) for s in (1, -1)]
    cuts = DECKS[deck or BEDS[style].deck]
    xs, zs = _middles(columns), _middles(rows)
    out += [(cuts[(c + 2 * r) % len(cuts)], (x, 0.0, z), 0.0) for c, x in enumerate(xs) for r, z in enumerate(zs)]
    made = {s: "lorry-bed-side-" + ("plain" if s in lifted else style) for s in ("near", "far", "rear")}
    for x in xs:
        out += [(made["near"], (x, 0.0, edge), 0.0), (made["far"], (x, 0.0, -edge), 180.0)]
    for z in zs:
        out += [(made["rear"], (-front, 0.0, z), 90.0), (f"lorry-bed-head-{BEDS[style].head}", (front, 0.0, z), -90.0)]
    out += [(f"lorry-bed-corner-{style}", (-front, 0.0, s * edge), 0.0 if s > 0 else 90.0) for s in (1, -1)]
    out += [("lorry-bed-post", (front, 0.0, s * edge), 0.0) for s in (1, -1)]
    return out


def _arms(front: float, columns: int, end: float) -> list[float]:
    """Where a wide bed is held: between its squares, and just inside each end of the chassis it is held by."""
    inside = [min(max(front + k, front + 0.06), end - 0.06, front + columns - 0.06) for k in range(columns + 1)]
    return sorted(set(inside))


def lorry_pieces(laid: Sequence[Laid]) -> list[Piece]:
    """`lorry_layout`'s list with each side's `drop` under its own name, so that a game can let one side down."""
    sides = {0.0: "near", 180.0: "far", 90.0: "rear"}
    return [
        Piece(stem, at, turn, {"drop": f"drop {sides[turn]}"} if stem == "lorry-bed-side-drop" else {})
        for stem, at, turn in laid
    ]


# ---- the box van -----------------------------------------------------------------------------------------------------


def van_layout(columns: int, rows: int, *, closed: bool = False) -> list[Laid]:
    """Every piece of a van with that load floor: its stem, where it goes, and its turn about Y in degrees."""
    if not (2 <= columns <= 4 and 1 <= rows <= 3):
        raise ValueError(f"A van's floor is 2 to 4 squares by 1 to 3; not {columns} by {rows}.")
    xs, zs = _middles(columns), _middles(rows)
    woods = ("van-floor", "van-floor-b", "van-floor-c")
    out: list[Laid] = []
    for c, x in enumerate(xs):
        out += [(woods[(c + 2 * r) % 3], (x, 0.0, z), 0.0) for r, z in enumerate(zs)]
        arch = "-arch" if c == columns - 1 else ""
        out.append((f"van-wall-far{arch or ('-blanket' if c == 0 else '')}", (x, 0.0, -rows / 2), 0.0))
        near = (f"van-wall-far{arch}", 180.0) if closed else (f"van-wall{arch}", 0.0)
        out.append((near[0], (x, 0.0, rows / 2), near[1]))
        if closed:
            badge = (c, rows // 2)
            out += [
                ("van-roof-emblem" if (c, r) == (columns // 2, badge[1]) else "van-roof", (x, HIGH, z), 0.0)
                for r, z in enumerate(zs)
            ]
    out += [(f"van-cab-{rows}", (-columns / 2, 0.0, 0.0), 0.0), (f"van-shutter-{rows}", (columns / 2, 0.0, 0.0), 0.0)]
    out += [("van-wheel", (xs[-1], ROAD, side * (rows / 2 + 0.01)), 0.0 if side > 0 else 180.0) for side in (1, -1)]
    return out


def van_pieces(laid: Sequence[Laid]) -> list[Piece]:
    """`van_layout`'s list, with the far wheel rolling the way the others do."""
    return [
        Piece(stem, at, turn, backwards=("drive",) if stem == "van-wheel" and turn else ()) for stem, at, turn in laid
    ]


# ---- holders ---------------------------------------------------------------------------------------------------------

DOOR = 2  # storeys: a door is as tall as its cage, but no taller than this
WALL_IN, ROOF_IN = 0.035, 0.05  # how far a holder's sides and roof stand into its footprint and height
CAGE_FLOOR, CASE_FLOOR = 0.10, 0.08


def _sides(length: int, width: int) -> list[tuple[float, float, float]]:
    """Every metre of the sides, as x, z and the turn that takes a piece made for +Z there: front, back, right, left."""
    x, z = length / 2, width / 2
    return [
        *((at, z, 0.0) for at in _middles(length)),
        *((at, -z, 180.0) for at in _middles(length)),
        *((x, at, 90.0) for at in _middles(width)),
        *((-x, at, -90.0) for at in _middles(width)),
    ]


def _shell(kind: str, length: int, width: int, height: int) -> list[Piece]:
    """What a cage and a glass case have alike: all but the walls."""
    x, z = length / 2, width / 2
    out = [Piece(f"{kind}-floor", (a, 0.0, b)) for a in _middles(length) for b in _middles(width)]
    out += [Piece(f"{kind}-roof", (a, float(height), b)) for a in _middles(length) for b in _middles(width)]
    for a, b, turn in _sides(length, width):
        out += [Piece(f"{kind}-edge", (a, 0.0, b), turn), Piece(f"{kind}-rim", (a, float(height), b), turn)]
    for a, b, turn in ((x, z, 0.0), (x, -z, 90.0), (-x, -z, 180.0), (-x, z, -90.0)):
        out += [Piece(f"{kind}-foot", (a, 0.0, b), turn), Piece(f"{kind}-cap", (a, float(height), b), turn)]
        out += [Piece(f"{kind}-post", (a, float(y), b), turn) for y in range(height)]
    return out


def cage_layout(length: int, width: int, height: int) -> list[Piece]:
    """A cage with one door, in the middle of its front (left of the middle when that falls between two metres)."""
    out = _shell("cage", length, width, height)
    tall = min(height, DOOR)
    at = _middles(length)[(length - 1) // 2]
    for a, b, turn in _sides(length, width):
        for y in range(height):
            door = turn == 0.0 and a == at and y < tall
            stem = "wall" if not door else "door-whole" if tall == 1 else ("door-low", "door-top")[y]
            out.append(Piece(f"cage-{stem}", (a, float(y), b), turn))
    return out


def case_layout(length: int, width: int, height: int) -> list[Piece]:
    out = _shell("glass-case", length, width, height)
    out += [
        Piece("glass-case-wall", (a, float(y), b), turn) for a, b, turn in _sides(length, width) for y in range(height)
    ]
    return [*out, Piece("glass-case-plate", (0.0, 0.0, width / 2))]


def holder_room(floor: float, length: int, width: int, height: int) -> Room:
    x, z = length / 2 - WALL_IN, width / 2 - WALL_IN
    return Room((-x, floor, -z), (x, height - ROOF_IN, z))
