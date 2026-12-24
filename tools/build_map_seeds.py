"""Redraw the bundled UK and world-continents maps (`src/etch/seeds/maps.json`) from the geography data.

    uv run python tools/build_map_seeds.py

Names, aliases and region ids are kept, so apps that ask for them see the same map, drawn truly."""

import json
import re
from pathlib import Path

from etch import mapdraw
from etch.geo import MapRequest

SEEDS = Path(__file__).resolve().parent.parent / "src" / "etch" / "seeds"
MAPS = {"map:uk": MapRequest(area="uk"), "map:world": MapRequest(area="world", by="continents")}


def main() -> None:
    path = SEEDS / "maps.json"
    bundle = json.loads(path.read_text(encoding="utf-8"))
    for seed in bundle["maps"]:
        out = mapdraw.draw(MAPS[seed["name"]], "educational")
        order = [r["id"] for r in seed["regions"]]
        regions = sorted(out.regions, key=lambda r: order.index(r.id))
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
