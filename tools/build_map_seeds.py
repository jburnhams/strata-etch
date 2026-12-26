"""Redraw the bundled maps (`src/etch/seeds/maps.json`: countries, continents, oceans, the UK's seas) from the geography
data.

    uv run python tools/build_map_seeds.py

Names, aliases and region ids are kept, so apps that ask for them see the same map, drawn truly."""

import json
import re
from pathlib import Path
from typing import Any

from etch import mapdraw
from etch.geo import MapRequest

SEEDS = Path(__file__).resolve().parent.parent / "src" / "etch" / "seeds"
MAPS = {
    "map:uk": MapRequest(area="uk"),
    "map:world": MapRequest(area="world", by="continents"),
    "map:oceans": MapRequest(area="world", by="continents", click_seas=True),
    "map:uk-seas": MapRequest(area="uk", click_seas=True),
}
# The maps whose tap regions are seas: only these, of all the seas in view (the land is drawn but not tapped).
SEAS = {
    "map:oceans": ("Arctic Ocean", "Atlantic Ocean", "Indian Ocean", "Pacific Ocean", "Southern Ocean"),
    "map:uk-seas": ("Atlantic Ocean", "English Channel", "Irish Sea", "North Sea"),
}


def sea_seed(name: str, seas: tuple[str, ...]) -> dict[str, Any]:
    """A new sea map's entry; `main` fills in its regions, size and SVG."""
    where = "the world" if name == "map:oceans" else "the seas round the United Kingdom"
    ids = [f"sea_{mapdraw.slug(sea)}" for sea in seas]
    return {
        "name": name,
        "heading": name,
        "plural": "",
        "category": "maps",
        "subject_group": "place",
        "aliases": [],
        "tags": ["map", "seas", "oceans" if name == "map:oceans" else "uk", "geography"],
        "aspect": 1.0,
        "spec": {
            "kind": "map",
            "elements": [{"id": i, "role": "region", "description": sea} for i, sea in zip(ids, seas, strict=True)],
            "relations": [],
            "labels": [],
            "forbidden": list(seas),
            "canvas": {},
            "alt": f"Schematic map of {where} without labels",
        },
        "regions": [{"id": i} for i in ids],
        "svg_file": f"svg/{name.replace(':', '-')}.svg",
    }


def main() -> None:
    path = SEEDS / "maps.json"
    bundle = json.loads(path.read_text(encoding="utf-8"))
    held = {seed["name"] for seed in bundle["maps"]}
    bundle["maps"] += [sea_seed(name, seas) for name, seas in SEAS.items() if name not in held]
    for seed in bundle["maps"]:
        out = mapdraw.draw(MAPS[seed["name"]], "educational")
        order = [r["id"] for r in seed["regions"]]
        regions = sorted((r for r in out.regions if r.id in order), key=lambda r: order.index(r.id))
        if len(regions) != len(order):
            raise SystemExit(f"{seed['name']}: a region is not on the map")
        seed["regions"] = [r.model_dump(mode="json", exclude_none=True) for r in regions]
        seed["aspect"] = out.width / out.height
        seed["spec"]["canvas"] = {"width": out.width, "height": out.height, "aspect": out.width / out.height}
        (SEEDS / seed["svg_file"]).write_text(out.svg + "\n", encoding="utf-8")
    text = json.dumps(bundle, indent=2)
    # One line per ring: a coast is hundreds of points, and a line each would bury the rest of the file.
    pair = r"\[\s*(-?[\d.]+),\s*(-?[\d.]+)\s*\]"
    text = re.sub(pair, r"[\1,\2]", text)
    text = re.sub(r"(?<=\]),\s+(?=\[-?[\d.])", ",", text)
    text = re.sub(r"\[\s+(?=\[-?[\d.])", "[", text)
    text = re.sub(r"(?<=\d\])\s+\]", "]", text)
    path.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
