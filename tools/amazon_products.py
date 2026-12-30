"""Write `src/etch/solid/packs/amazon-berkeley.json`: what Amazon Berkeley Objects says of each model in the pack
`amazon-berkeley.toml`, and the hash of its file.

    uv run python tools/amazon_products.py LISTINGS MODELS

LISTINGS holds the data set's `listings/metadata/listings_*.json.gz`; MODELS the packs' GLB files, by name
(https://amazon-berkeley-objects.s3.amazonaws.com/index.html, CC BY 4.0). Run it again after adding a line to the TOML.
A listing says most things in many languages; the English ones are kept, or all of them when there is none."""

import gzip
import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

from etch.solid.product import Known, Product

PACK = Path(__file__).resolve().parent.parent / "src" / "etch" / "solid" / "packs" / "amazon-berkeley"
INCH_M, POUND_KG = 0.0254, 0.45359237  # `normalized_value` is always in these, whatever the shop wrote
EMAIL = re.compile(r"\S@\S+\.")
METRES = {"inches": INCH_M}
KILOS = {"pounds": POUND_KG}


def words(listing: dict[str, Any], key: str) -> list[str]:
    said: list[dict[str, Any]] = listing.get(key) or []
    english = [s for s in said if str(s.get("language_tag", "")).startswith("en")]
    texts = [str(s["value"]).strip() for s in english or said]
    return list(dict.fromkeys(t for t in texts if not EMAIL.search(t)))  # a seller's address is no fact about a thing


def word(listing: dict[str, Any], key: str) -> str:
    return next(iter(words(listing, key)), "")


def measured(value: dict[str, Any] | None, units: dict[str, float]) -> float | None:
    if not value:
        return None
    normal = value["normalized_value"]
    return round(normal["value"] * units[normal["unit"]], 4)


def product(listing: dict[str, Any]) -> Product:
    sides: dict[str, Any] = listing.get("item_dimensions") or {}
    year = word(listing, "model_year")
    photographs = [listing.get("main_image_id"), *(listing.get("other_image_id") or [])]
    return Product(
        id=listing["item_id"],
        kind=word(listing, "product_type"),
        title=word(listing, "item_name"),
        brand=word(listing, "brand"),
        model_name=word(listing, "model_name"),
        model_number=word(listing, "model_number"),
        model_year=int(year) if year else None,
        width_m=measured(sides.get("width"), METRES),
        height_m=measured(sides.get("height"), METRES),
        length_m=measured(sides.get("length"), METRES),
        weight_kg=measured(next(iter(listing.get("item_weight") or []), None), KILOS),
        colours=words(listing, "color"),
        colour_codes=listing.get("color_code") or [],
        materials=words(listing, "material"),
        fabrics=words(listing, "fabric_type"),
        finishes=words(listing, "finish_type"),
        styles=words(listing, "style"),
        patterns=words(listing, "pattern"),
        shapes=words(listing, "item_shape"),
        keywords=words(listing, "item_keywords"),
        points=words(listing, "bullet_point"),
        description=word(listing, "product_description"),
        categories=[n["node_name"] for n in listing.get("node") or []],
        shop=listing.get("domain_name", ""),
        country=listing.get("country", ""),
        images=[p for p in photographs if p],
        spin=listing.get("spin_id", ""),
    )


def model_id(listing: dict[str, Any]) -> str:
    found = listing.get("3dmodel_id") or ""
    return str(found[0]["value"]) if isinstance(found, list) else str(found)


def main(listings: Path, models: Path) -> None:
    pack = tomllib.loads(PACK.with_suffix(".toml").read_text("utf-8"))
    wanted = {Path(m["file"]).name: m["file"] for m in pack["models"]}
    found: dict[str, dict[str, Any]] = {}
    for path in sorted(listings.glob("listings_*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as lines:
            for line in lines:
                listing = json.loads(line)
                name = model_id(listing)
                # A product sold in several countries is listed in each: one with an English title is the one to read.
                if name in wanted and (name not in found or not english(found[name])):
                    found[name] = listing
    if missing := wanted.keys() - found.keys():
        sys.exit(f"Not in the listings: {', '.join(sorted(missing))}")
    known = {
        file: Known(
            sha256=hashlib.sha256((models / f"{name}.glb").read_bytes()).hexdigest(), product=product(found[name])
        ).model_dump(mode="json", exclude_defaults=True)
        for name, file in sorted(wanted.items())
    }
    text = json.dumps(known, ensure_ascii=False, indent=1, sort_keys=True)
    PACK.with_suffix(".json").write_text(text + "\n", encoding="utf-8")
    print(f"{len(known)} products, {len(text):,} characters")


def english(listing: dict[str, Any]) -> bool:
    return any(str(s.get("language_tag", "")).startswith("en") for s in listing.get("item_name") or [])


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
