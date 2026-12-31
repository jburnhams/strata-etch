"""Amazon Berkeley Objects (https://amazon-berkeley-objects.s3.amazonaws.com/index.html): 7,953 real products with a
full 3D model each, in metres, standing on Y=0 and facing +Z, with their shop listings. (c) Amazon.com, CC BY 4.0.

`etch models import-abo` fetches the two metadata files once, then each chosen product's GLB as it is (nothing is
resized or simplified), files it in the pack `amazon-berkeley-objects` under the thing it is, and keeps all of its
listings beside it (`model_products`). A product waits for a person unless `--approve` is given: thousands of newly
approved chairs would change which chair every app is given. Run again it fetches only what it does not have.
What `health.check` finds wrong with a model and `mend` can put right is put right on the way in."""

import csv
import gzip
import itertools
import json
import math
import re
import tarfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple, cast

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.names import parse_tags
from strata_python.contracts import ApiModel
from strata_python.files import write_bytes_atomic
from strata_python.http import Http
from strata_python.oslib import file_lock

from etch import __version__, settings
from etch.models import Model, ModelProduct, Pack
from etch.solid import importer, mend
from etch.solid.products import Product

BASE = "https://amazon-berkeley-objects.s3.amazonaws.com"
PACK = "amazon-berkeley-objects"
LISTINGS = "archives/abo-listings.tar"  # 87 MB, every product's listings
MODELS_CSV = "3dmodels/metadata/3dmodels.csv.gz"
FILE_BYTES = 300_000_000  # the listings are 87 MB and a model with 4K pictures up to some 100 MB
BATCH = 20  # products per commit: a model is some 20 MB, and a long run that stops keeps what it has
LOOKED_AT = Path(__file__).parent / "abo_looked_at.txt"
SURE = 0.1  # how much better, in summed log ratios, another order of the sides must fit before it is taken
EMAIL = re.compile(r"\S@\S+\.")  # a seller's address is no fact about a thing, and is not kept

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


class Choice(NamedTuple):
    """What a list says a product is; empty leaves it to the listing."""

    thing: str = ""
    variant: str = ""
    category: str = ""
    pieces: int | None = None  # how many the shop's weight is for: a chair sold six at a time is modelled once


def choices(path: Path) -> dict[str, Choice]:
    """A list of products by id, one a line: `id[,thing[,variant[,category[,pieces]]]]`. `#` starts a comment."""
    out: dict[str, Choice] = {}
    for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
        fields = [f.strip() for f in line.split("#")[0].split(",")]
        if fields[0]:
            try:
                thing, variant, category, pieces = (*fields[1:5], "", "", "", "")[:4]
                choice = Choice(thing, variant, category, int(pieces) if pieces else None)
                if choice.pieces is not None and choice.pieces < 1:
                    raise ValueError(f"{choice.pieces} pieces is no set")
                parse_tags([choice.variant])
            except ValueError as e:
                raise ValueError(f"{path.name}, line {number}: {e}") from e
            out[fields[0]] = choice
    return out


def _has_email(value: Any) -> bool:
    if isinstance(value, str):
        return bool(EMAIL.search(value))
    if isinstance(value, dict):
        return any(map(_has_email, cast("dict[str, Any]", value).values()))
    return isinstance(value, list) and any(map(_has_email, cast("list[Any]", value)))


def scrubbed(listing: dict[str, Any]) -> dict[str, Any]:
    """The listing without any text that holds an email address: one entry of a list, else the whole field."""
    out: dict[str, Any] = {}
    for key, value in listing.items():
        if isinstance(value, list):
            out[key] = [v for v in cast("list[Any]", value) if not _has_email(v)]
        elif not _has_email(value):
            out[key] = value
    return out


def standing(sides: Sequence[float | None], model: Sequence[float]) -> list[float | None]:
    """A shop's width, height and length put in the order across, up and front to back. Which side a shop calls which
    differs from one product to the next (a tall mirror is an inch high), and the model says how the thing stands."""
    known = [s for s in sides if s]
    if len(known) < 3 or min(model) <= 0:
        return list(sides)

    def misfit(order: Sequence[float]) -> float:
        return sum(abs(math.log(said / made)) for said, made in zip(order, model, strict=True))

    best = min(itertools.permutations(known), key=misfit)
    return list(best) if misfit(best) < misfit(known) - SURE else list(known)


class Imported(ApiModel):
    added: int
    replaced: int = 0  # waiting models given a new file, for a fault or a lost one
    still_faulty: list[str]  # fetched and mended as far as `mend` can, and a fault is left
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


def _measure(listings: Sequence[dict[str, Any]], *keys: str, pieces: int = 1) -> float | None:
    """The first listing's figure in metres or kilograms, shared by so many pieces: `item_dimensions` holds one per key, `item_weight` a list."""
    factors = {"inches": 0.0254, "pounds": 0.45359237}
    for d in listings:
        value: Any = d
        for key in keys:
            value = cast("dict[str, Any]", value).get(key) if isinstance(value, dict) else None
        if isinstance(value, list):
            value = next(iter(cast("list[Any]", value)), None)
        said: dict[str, Any] = cast("dict[str, Any]", value).get("normalized_value") or {} if value else {}
        if said.get("unit") in factors and (metric := float(said["value"]) * factors[str(said["unit"])]) > 0:
            return round(metric / pieces, 4)
    return None


def _sides(listings: Sequence[dict[str, Any]]) -> list[float | None]:
    """Width, height and length from one listing, the one that says most: two listings may name a side differently."""
    said = [[_measure([d], "item_dimensions", side) for side in ("width", "height", "length")] for d in listings]
    return max(said, key=lambda sides: sum(side is not None for side in sides))


def kind_of(listings: Sequence[dict[str, Any]]) -> tuple[str, str] | None:
    """The thing a product is and its category, or None when neither its type nor its name says."""
    for d in listings:
        types: list[dict[str, str]] = d.get("product_type") or []
        for t in types:
            if found := KINDS.get(t.get("value", "")):
                return found
    english = [t.lower() for t in _texts(listings, "item_name", english_only=True)]
    for title in english:
        # "Wood Bookshelf with Basket, White" is a bookshelf: what comes after these says what it has, not what it is.
        head = re.split(r",| with | for | - | \| ", title)[0]
        words: list[str] = re.findall(r"[a-z]+", head)
        for i in range(len(words) - 1, -1, -1):
            for start in (i - 1, i):
                if start >= 0 and (found := _NOUNS.get(" ".join(words[start : i + 1]).removesuffix("s"))):
                    return found
    return None


def products(models_csv: Path, listings_tar: Path, named: Mapping[str, Choice] | None = None) -> Iterator[Product]:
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
                        listed.setdefault(d["3dmodel_id"], []).append(scrubbed(d))
    for model_id in sorted(listed):
        listings = listed[model_id]
        english = sorted(listings, key=lambda d: not _texts([d], "item_name", english_only=True))
        choice = (named or {}).get(model_id, Choice())
        said = kind_of(listings)
        thing = choice.thing or (said[0] if said else "")
        category = choice.category or (said[1] if said else "")
        if not thing or not category:
            continue
        row = rows[model_id]
        across, up, deep = standing(_sides(english), [float(row.get(f"extent_{axis}") or 0) for axis in "xyz"])
        yield Product(
            item_id=model_id,
            path=row["path"],
            thing=thing,
            variant=choice.variant,
            category=category,
            name=next(iter(_texts(english, "item_name")), model_id),
            brand=next(iter(_texts(english, "brand")), ""),
            materials=_texts(english, "material"),
            colour=next(iter(_texts(english, "color")), ""),
            fabrics=_texts(english, "fabric_type"),
            finishes=_texts(english, "finish_type"),
            styles=_texts(english, "style"),
            patterns=_texts(english, "pattern"),
            shapes=_texts(english, "item_shape"),
            keywords=_texts(english, "item_keywords"),
            points=_texts(english, "bullet_point", english_only=True),
            width_m=across,
            height_m=up,
            length_m=deep,
            mass_kg=_measure(english, "item_weight", pieces=choice.pieces or 1),
            pieces=choice.pieces,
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
    return Http(f"strata-etch/{__version__}", min_interval=0.02, timeout=600.0, max_bytes=FILE_BYTES)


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


def held(db: Session) -> dict[str, list[int]]:
    """The products already filed, by id, with the models of each."""
    rows = db.execute(select(Model.source_ref, Model.id).join(Pack, Pack.id == Model.pack_id).where(Pack.slug == PACK))
    out: dict[str, list[int]] = {}
    for item_id, model_id in rows:
        out.setdefault(item_id, []).append(model_id)
    return out


def _faulty(db: Session) -> set[str]:
    """The products waiting for a person whose file has a fault `mend` knows, or is lost. One a person has decided about
    is left."""
    rows = db.execute(
        select(Model.source_ref, Model.sha256)
        .join(Pack, Pack.id == Model.pack_id)
        .where(Pack.slug == PACK, Model.status == "candidate")
    )
    files = settings.model_files()
    found: set[str] = set()
    for item_id, sha in rows:
        file = Path(files.path(sha, ".glb"))
        if not file.is_file() or mend.needed(file.read_bytes()):
            found.add(item_id)
    return found


def _describe(db: Session, ids: Mapping[str, list[int]], found: Mapping[str, Product]) -> None:
    for item_id, models in ids.items():
        if p := found.get(item_id):
            for model_id in models:
                data = p.model_dump(mode="json")
                if row := db.get(ModelProduct, model_id):  # what it was filed as stays, whatever this run would call it
                    data |= {key: row.data[key] for key in ("thing", "category", "variant")}
                    if p.pieces is None and row.data.get("pieces"):  # a run with no list does not know it was a set
                        data |= {key: row.data[key] for key in ("pieces", "mass_kg")}
                db.merge(ModelProduct(asset_id=model_id, source="abo", data=data))


def load(
    db: Session,
    found: Sequence[Product],
    read: Callable[[str], bytes],
    *,
    approve: bool = False,
    again: bool = False,
) -> Imported:
    """File each product not already held, with its listings; a held one has its listings written again. One that cannot
    be fetched or kept is skipped. With `again`, a waiting model that has a fault, or whose file is lost, is fetched
    and mended, and takes the old one's place, still waiting. One import runs at a time."""
    home = Path(settings.SETTINGS.home())
    home.mkdir(parents=True, exist_ok=True)
    with open(Path(settings.SETTINGS.home()) / "abo-import.lock", "ab") as lock, file_lock(lock):
        out = Imported(added=0, still_faulty=[], already_there=0, skipped=[])
        by_id = {p.item_id: p for p in found}
        before = held(db)
        _describe(db, before, by_id)
        db.commit()
        faulty = _faulty(db) if again else set[str]()
        new = [p for p in found if p.item_id not in before or p.item_id in faulty]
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
                        variant=p.variant or p.item_id.lower(),
                        source=f"{BASE}/3dmodels/original/{p.path}",
                    )
                    for p in batch.values()
                ],
            )

            def read_entry(file: str, paths: dict[str, Product] = batch) -> bytes:
                item_id = file.removesuffix(".glb")
                glb = mend.mended(read(paths[item_id].path))
                if mend.needed(glb):  # lighter is still better than as it came, but nobody should think it is sound
                    out.still_faulty.append(item_id)
                return glb

            done = importer.load(db, PACK, manifest, read_entry, commit=False)
            out.added += done.added
            out.replaced += done.replaced
            out.already_there += done.already_there
            out.skipped += done.skipped
            _describe(db, held(db), batch)
            db.commit()
        return out


def cache() -> Path:
    return Path(settings.SETTINGS.home()) / "abo"
