"""Amazon Berkeley Objects (https://amazon-berkeley-objects.s3.amazonaws.com/index.html): 7,953 real products with a
full 3D model each, in metres, standing on Y=0 and facing +Z, with their shop listings. (c) Amazon.com, CC BY 4.0.

`etch models import-abo` fetches the two metadata files once, then each chosen product's GLB as it is (nothing is
resized or simplified), files it in the pack `amazon-berkeley-objects` under the thing it is, and keeps all of its
listings beside it (`model_products`). A product waits for a person unless `--approve` is given: thousands of newly
approved chairs would change which chair every app is given. Run again it fetches only what it does not have."""

import csv
import gzip
import json
import re
import tarfile
from collections.abc import Callable, Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel
from strata_python.files import write_bytes_atomic
from strata_python.http import Http

from etch import __version__, settings
from etch.models import Model, ModelProduct, Pack
from etch.solid import importer
from etch.solid.products import Product

BASE = "https://amazon-berkeley-objects.s3.amazonaws.com"
PACK = "amazon-berkeley-objects"
LISTINGS = "archives/abo-listings.tar"  # 87 MB, every product's listings
MODELS_CSV = "3dmodels/metadata/3dmodels.csv.gz"
BATCH = 20  # products per commit: a model is some 20 MB, and a long run that stops keeps what it has

# A shop's product type, as the thing and the library category it is filed under. A type that says nothing ("HOME") is
# not here: its products are placed by the last word of their English name that is one of these things, or left out.
KINDS: dict[str, tuple[str, str]] = {
    "AIR_CONDITIONER": ("air conditioner", "home"),
    "BEAN_BAG_CHAIR": ("bean bag", "furniture"),
    "BED": ("bed", "furniture"),
    "BED_FRAME": ("bed frame", "furniture"),
    "BENCH": ("bench", "furniture"),
    "BOTTLE_RACK": ("bottle rack", "household"),
    "CABINET": ("cabinet", "furniture"),
    "CANDLE_HOLDER": ("candle holder", "home"),
    "CHAIR": ("chair", "furniture"),
    "CLOCK": ("clock", "home"),
    "CLOTHES_RACK": ("clothes rack", "household"),
    "CURTAIN": ("curtain", "home"),
    "DEHUMIDIFIER": ("dehumidifier", "home"),
    "DESK": ("desk", "furniture"),
    "DRESSER": ("dresser", "furniture"),
    "ELECTRIC_FAN": ("fan", "home"),
    "HANDBAG": ("handbag", "clothing"),
    "HEADBOARD": ("headboard", "furniture"),
    "HOME_MIRROR": ("mirror", "home"),
    "LADDER": ("ladder", "tool device"),
    "LAMP": ("lamp", "home"),
    "LIGHT_FIXTURE": ("light", "home"),
    "MATTRESS": ("mattress", "furniture"),
    "OTTOMAN": ("ottoman", "furniture"),
    "PICTURE_FRAME": ("picture frame", "home"),
    "PILLOW": ("pillow", "home"),
    "PLANTER": ("planter", "home"),
    "RUG": ("rug", "home"),
    "SAUTE_FRY_PAN": ("frying pan", "kitchen"),
    "SHELF": ("shelf", "furniture"),
    "SOFA": ("sofa", "furniture"),
    "STOOL_SEATING": ("stool", "furniture"),
    "STORAGE_BOX": ("box", "household"),
    "STORAGE_DRAWER": ("drawer", "furniture"),
    "STORAGE_HOOK": ("hook", "household"),
    "TABLE": ("table", "furniture"),
    "VASE": ("vase", "home"),
    "WALL_ART": ("picture", "home"),
}
_NOUNS = {thing: (thing, category) for thing, category in KINDS.values()} | {
    "bookcase": ("bookcase", "furniture"),
    "bookshelf": ("bookcase", "furniture"),
    "couch": ("sofa", "furniture"),
    "nightstand": ("bedside table", "furniture"),
    "wardrobe": ("wardrobe", "furniture"),
    "basket": ("basket", "household"),
}


class Imported(ApiModel):
    added: int
    already_there: int
    skipped: list[str]


def _texts(listings: Sequence[dict[str, Any]], field: str, *, english_only: bool = False) -> list[str]:
    """The field's words, English first, each once."""
    said: list[dict[str, Any]] = []
    for d in listings:
        entries: list[Any] = d.get(field) or []
        said += [cast("dict[str, Any]", v) for v in entries if isinstance(v, dict)]
    said.sort(key=lambda v: not str(v.get("language_tag", "")).startswith("en"))
    if english_only:
        said = [v for v in said if str(v.get("language_tag", "")).startswith("en")]
    return list(dict.fromkeys(str(v["value"]).strip() for v in said if v.get("value")))


def _measure(listings: Sequence[dict[str, Any]], *keys: str) -> float | None:
    """The first listing's figure in metres or kilograms: `item_dimensions` holds one per key, `item_weight` a list."""
    factors = {"inches": 0.0254, "pounds": 0.45359237}
    for d in listings:
        value: Any = d
        for key in keys:
            value = cast("dict[str, Any]", value).get(key) if isinstance(value, dict) else None
        if isinstance(value, list):
            value = next(iter(cast("list[Any]", value)), None)
        said: dict[str, Any] = cast("dict[str, Any]", value).get("normalized_value") or {} if value else {}
        if said.get("unit") in factors and (metric := float(said["value"]) * factors[str(said["unit"])]) > 0:
            return round(metric, 4)
    return None


def kind_of(listings: Sequence[dict[str, Any]]) -> tuple[str, str] | None:
    """The thing a product is and its category, or None when neither its type nor its name says."""
    for d in listings:
        types: list[dict[str, str]] = d.get("product_type") or []
        for t in types:
            if found := KINDS.get(t.get("value", "")):
                return found
    english = [t.lower() for t in _texts(listings, "item_name", english_only=True)]
    if not english:
        return None
    # "Wood Bookshelf with Basket, White" is a bookshelf: what comes after these says what it has, not what it is.
    head = re.split(r",| with | for | - | \| ", english[0])[0]
    words: list[str] = re.findall(r"[a-z]+", head)
    for i in range(len(words) - 1, -1, -1):
        for start in (i - 1, i):
            if start >= 0 and (found := _NOUNS.get(" ".join(words[start : i + 1]).removesuffix("s"))):
                return found
    return None


def products(models_csv: Path, listings_tar: Path) -> Iterator[Product]:
    """Every product with a model that can be named, in the order of its id."""
    with gzip.open(models_csv, "rt", encoding="utf-8", newline="") as f:
        rows = {r["3dmodel_id"]: r for r in csv.DictReader(f)}
    listed: dict[str, list[dict[str, Any]]] = {}
    with tarfile.open(listings_tar) as tar:  # read in memory: nothing from the archive is written anywhere
        for member in tar:
            if not (member.isfile() and member.name.endswith(".json.gz")):
                continue
            if (packed := tar.extractfile(member)) is None:
                continue
            with gzip.open(packed, "rt", encoding="utf-8") as lines:
                for line in lines:
                    d = json.loads(line)
                    if d.get("3dmodel_id") in rows:
                        listed.setdefault(d["3dmodel_id"], []).append(d)
    for model_id in sorted(listed):
        listings = listed[model_id]
        if (found := kind_of(listings)) is None:
            continue
        row = rows[model_id]
        yield Product(
            item_id=model_id,
            path=row["path"],
            thing=found[0],
            category=found[1],
            name=next(iter(_texts(listings, "item_name")), model_id),
            brand=next(iter(_texts(listings, "brand")), ""),
            materials=_texts(listings[:1], "material"),
            colour=next(iter(_texts(listings, "color")), ""),
            width_m=_measure(listings, "item_dimensions", "width"),
            height_m=_measure(listings, "item_dimensions", "height"),
            length_m=_measure(listings, "item_dimensions", "length"),
            mass_kg=_measure(listings, "item_weight"),
            listings=listings,
            model_facts={k: v for k, v in row.items() if k not in ("3dmodel_id", "path")},
        )


def chosen(
    found: Iterable[Product], *, things: Sequence[str] = (), per_thing: int = 0, limit: int = 0
) -> list[Product]:
    taken: dict[str, int] = {}
    out: list[Product] = []
    for p in found:
        if things and p.thing not in things:
            continue
        if per_thing and taken.get(p.thing, 0) >= per_thing:
            continue
        taken[p.thing] = taken.get(p.thing, 0) + 1
        out.append(p)
        if limit and len(out) >= limit:
            break
    return out


def _http() -> Http:
    return Http(f"strata-etch/{__version__}", min_interval=0.02)


def metadata(folder: Path, base: str = BASE) -> tuple[Path, Path]:
    """The two metadata files, fetched when the folder does not have them."""
    folder.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    for name in (MODELS_CSV, LISTINGS):
        path = folder / name.rsplit("/", 1)[1]
        if not path.exists():
            write_bytes_atomic(str(path), _http().get(f"{base}/{name}").raise_for_status().body)
        out.append(path)
    return out[0], out[1]


def fetch(base: str = BASE) -> Callable[[str], bytes]:
    http = _http()
    return lambda path: http.get(f"{base}/3dmodels/original/{path}").raise_for_status().body


def load(db: Session, found: Sequence[Product], read: Callable[[str], bytes], *, approve: bool = False) -> Imported:
    """File each product not already held, with its listings. One that cannot be fetched or kept is skipped."""
    out = Imported(added=0, already_there=0, skipped=[])
    held = set(db.scalars(select(Model.source_ref).join(Pack, Pack.id == Model.pack_id).where(Pack.slug == PACK)))
    new = [p for p in found if p.item_id not in held]
    out.already_there = len(found) - len(new)
    for start in range(0, len(new), BATCH):
        batch = {p.item_id: p for p in new[start : start + BATCH]}
        manifest = importer.Manifest(
            title="Amazon Berkeley Objects",
            author="Amazon.com",
            licence="CC-BY-4.0",
            home=f"{BASE}/index.html",
            ext=".glb",
            real_size=True,
            review=not approve,
            own_physics=True,  # in metres already: never resized
            models=[
                importer.Entry(
                    name=p.thing,
                    file=p.item_id,
                    category=p.category,
                    variant=p.item_id.lower(),
                    source=f"{BASE}/3dmodels/original/{p.path}",
                )
                for p in batch.values()
            ],
        )

        def read_entry(file: str, paths: dict[str, Product] = batch) -> bytes:
            return read(paths[file.removesuffix(".glb")].path)

        done = importer.load(db, PACK, manifest, read_entry)
        out.added += done.added
        out.skipped += done.skipped
        rows = db.execute(
            select(Model.id, Model.source_ref)
            .join(Pack, Pack.id == Model.pack_id)
            .where(Pack.slug == PACK, Model.source_ref.in_(batch))
        )
        for model_id, item_id in rows:
            db.merge(ModelProduct(asset_id=model_id, source="abo", data=batch[item_id].model_dump(mode="json")))
        db.commit()
    return out


def cache() -> Path:
    return Path(settings.SETTINGS.home()) / "abo"
