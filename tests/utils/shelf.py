"""A library with the pieces of the kits in it, built by their makers, and things of known size to put inside."""

from pathlib import Path

import freight_depot
import freight_lorry
import holders
from shapes import a_pack, boxed
from sqlalchemy.orm import Session

from etch.solid import importer, kit_layouts
from etch.solid.importer import Entry, Manifest

Size = tuple[float, float, float]
PARTS = [
    {
        "id": "coat",
        "default": "#c82828",
        "materials": ["coat"],
        "swatches": [[0, 0, 1, 1]],
        "any_colour": True,
        "main": True,
    }
]

# Boxes with a corner at their own 0, so a thing put in by its 0 and not by its middle would be seen to be wrong.
THINGS: dict[str, bytes] = {
    "hen": boxed({"open": [(0.0, (0, 0, 0)), (0.5, (0, 0.1, 0))]}, node={"scale": [0.4, 0.5, 0.4]}),
    # Its file has it 1.9 m up; it stands on the ground, and hops a little, when it is idle.
    "horse": boxed(
        {
            "idle": [(0.0, (0, 0, 0)), (1.0, (0, 0.1, 0)), (2.0, (0, 0, 0))],
            "leap": [(0.0, (0, 9, 0)), (1.0, (0, 9, 0))],
        },
        node={"scale": [0.8, 1.6, 0.9], "translation": [0, 1.9, 0]},
    ),
    "crane": boxed(node={"scale": [0.8, 3.4, 0.8]}),
}


def lorries() -> dict[str, list[kit_layouts.Laid]]:
    """The one lorry and the one van whose pieces are on the shelf."""
    return {
        "lorry": kit_layouts.lorry_layout(1, 1, 1, 1, style="drop"),
        "van": kit_layouts.van_layout(2, 1),
    }


def build(folder: Path) -> Path:
    """Every holder piece, and the vehicles' pieces in `lorries()`, as files. The slow part: do it once for many tests."""
    for entry in holders.entries():
        holders.build(entry["file"], folder / f"{entry['file']}.glb")
    laid = lorries()
    for maker, stems in ((freight_lorry, laid["lorry"]), (freight_depot, laid["van"])):
        for stem in {piece[0] for piece in stems}:
            maker.build(f"freight-{stem}", folder / f"freight-{stem}.glb")
    return folder


def manifest(slug: str, folder: Path) -> Manifest:
    """A pack of the repository, with only what was built, approved as it comes in."""
    pack = importer.packs()[slug]
    held = [m for m in pack.models if (folder / f"{m.file}.glb").exists()]
    return pack.model_copy(update={"models": held, "review": False})


def fill(db: Session, folder: Path) -> None:
    """The built pieces and `THINGS`, in the library."""
    for slug in ("holders", "freight"):
        got = importer.load(db, slug, manifest(slug, folder), lambda name: (folder / name).read_bytes())
        assert not got.skipped, got.skipped
    things = [Entry(name=name, file=name, category="toy", parts=PARTS) for name in THINGS]
    pack = a_pack(title="Things", ext=".glb", folder="", models=things, own_physics=True)
    got = importer.load(db, "things", pack, lambda name: THINGS[name.removesuffix(".glb")])
    assert not got.skipped, got.skipped
