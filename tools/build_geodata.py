"""Rebuild `src/etch/geodata/geodata.json.gz` from Natural Earth (public domain).

    python tools/build_geodata.py DIR

DIR holds these files from github.com/nvkelso/natural-earth-vector (geojson/): ne_50m_admin_0_countries,
ne_50m_admin_0_map_units (the UK's four nations), ne_10m_populated_places_simple and ne_50m_geography_marine_polys.
Coordinates are trimmed to 0.01 degrees, about 1 km, which is finer than any picture here is drawn."""

import gzip
import json
import math
import sys
from pathlib import Path
from typing import Any

OUT = Path(__file__).resolve().parent.parent / "src" / "etch" / "geodata" / "geodata.json.gz"
UK = {"England": "England", "Scotland": "Scotland", "Wales": "Wales", "N. Ireland": "Northern Ireland"}
# Natural Earth files the capitals of the UK's nations as region capitals; schools call them capitals.
UK_CAPITALS = {"Edinburgh", "Cardiff", "Belfast", "London"}


def load(folder: Path, name: str) -> list[dict[str, Any]]:
    return json.loads((folder / f"{name}.geojson").read_text(encoding="utf-8"))["features"]


def rings(geometry: dict[str, Any]) -> list[list[list[float]]]:
    """Outer rings and holes alike, rounded, with repeated points dropped."""
    polys = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    out: list[list[list[float]]] = []
    for poly in polys:
        for ring in poly:
            pts: list[list[float]] = []
            for lon, lat in ring:
                p = [round(lon, 2), round(lat, 2)]
                if not pts or p != pts[-1]:
                    pts.append(p)
            if len(pts) > 3:
                out.append(pts[:-1] if pts[0] == pts[-1] else pts)
    return out


def area(ring: list[list[float]]) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1], strict=True))) / 2


def inner_point(all_rings: list[list[list[float]]]) -> list[float]:
    """A point well inside the largest ring, to print a sea's name on: the grid point furthest from the edge."""
    ring = max(all_rings, key=area)
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    edges = list(zip(ring, ring[1:] + ring[:1], strict=True))
    best, score = [sum(xs) / len(xs), sum(ys) / len(ys)], -1.0
    for i in range(1, 30):
        for j in range(1, 30):
            x = min(xs) + (max(xs) - min(xs)) * i / 30
            y = min(ys) + (max(ys) - min(ys)) * j / 30
            inside = False
            for (x1, y1), (x2, y2) in edges:
                if (y1 > y) != (y2 > y) and x < x1 + (y - y1) / (y2 - y1) * (x2 - x1):
                    inside = not inside
            if not inside:
                continue
            d = min(math.hypot(x - a[0], y - a[1]) for a, _ in edges)
            if d > score:
                best, score = [x, y], d
    return [round(best[0], 2), round(best[1], 2)]


def main(folder: Path) -> None:
    countries = []
    for f in load(folder, "ne_50m_admin_0_countries"):
        p = f["properties"]
        countries.append(
            {
                "name": p.get("NAME_EN") or p["NAME"],
                "short": p["NAME"],
                "code": p["ADM0_A3"],
                "continent": p["CONTINENT"],
                "rank": int(p["LABELRANK"]),
                "label": [round(p["LABEL_X"], 2), round(p["LABEL_Y"], 2)],
                "rings": rings(f["geometry"]),
            }
        )
    nations = []
    for f in load(folder, "ne_50m_admin_0_map_units"):
        p = f["properties"]
        if p["ADM0_A3"] == "GBR" and p["NAME"] in UK:
            nations.append(
                {
                    "name": UK[p["NAME"]],
                    "label": [round(p["LABEL_X"], 2), round(p["LABEL_Y"], 2)],
                    "rings": rings(f["geometry"]),
                }
            )
    nations.sort(key=lambda n: list(UK.values()).index(n["name"]))
    waters: dict[str, dict[str, Any]] = {}  # an ocean comes in several pieces under one name
    for f in load(folder, "ne_50m_geography_marine_polys"):
        p = f["properties"]
        name = p.get("name_en") or p.get("name")
        if name and (shape := rings(f["geometry"])):
            rank = 0 if "Ocean" in name else int(p.get("scalerank") or 9)
            waters.setdefault(name, {"name": name, "rank": rank, "rings": []})["rings"] += shape
    seas = [{**sea, "label": inner_point(sea["rings"])} for sea in waters.values()]
    places = []
    for f in load(folder, "ne_10m_populated_places_simple"):
        p = f["properties"]
        capital = p["featurecla"].startswith("Admin-0 capital") or (p["adm0_a3"] == "GBR" and p["name"] in UK_CAPITALS)
        if capital or p["pop_max"] >= 200_000 or (p["adm0_a3"] == "GBR" and p["pop_max"] >= 80_000):
            places.append(
                {
                    "name": p["name"],
                    "code": p["adm0_a3"],
                    "at": [round(p["longitude"], 2), round(p["latitude"], 2)],
                    "capital": capital,
                    "pop": int(p["pop_max"]),
                }
            )
    places.sort(key=lambda c: -c["pop"])
    data = {
        "source": "Natural Earth 5 (public domain)",
        "countries": countries,
        "nations": nations,
        "seas": seas,
        "places": places,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    # mtime=0 so the same input gives the same bytes.
    OUT.write_bytes(
        gzip.compress(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), 9, mtime=0)
    )
    print(f"{OUT}: {OUT.stat().st_size} bytes, {len(countries)} countries, {len(seas)} seas, {len(places)} places")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
