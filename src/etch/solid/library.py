"""The 3D models in the library. Finding models: by name for an app that wants one, by search for a person looking through them; and what a person
decides about one. Functions take the caller's `Session` and answer `ApiModel`s, which the routes declare."""

import contextlib
import datetime
import hashlib
import json
import os
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from typing import Literal, cast

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.assets.names import parse_tags
from strata_python.assets.referenced import ReferencedLibrary
from strata_python.assets.store import NOT_NAMES, DecisionOut, Status, as_utc
from strata_python.clients.taxonomy import Concept as TaxonomyConcept
from strata_python.colours import Part
from strata_python.contracts import ApiModel, Page
from strata_python.files import write_bytes_atomic
from strata_python.model3d import detail as levels
from strata_python.model3d import gltf, realistic
from strata_python.model3d import still as thumbs
from strata_python.oslib import file_lock

from etch import cache, settings
from etch.generators import canopy
from etch.models import Concept, Model, Pack, PictureDecision
from etch.solid import health, products, shrink, sounds
from etch.words import VOCABULARY

Action = Literal["approve", "reject", "reopen", "prefer"]

NEAR_POOL = 50  # how many of the nearest concepts `match` reads: strata-taxonomy's most
MIN_SIZE = 16  # the smallest still worth drawing

# Finding, searching and deciding, as Etch does it. One version of a pack's file is in use at a time; two packs' chairs
# are both approved, and a person prefers one.
MODELS = ReferencedLibrary(
    Concept, Model, PictureDecision, VOCABULARY, noun="model", slot=(Model.pack_id, Model.source_ref)
)


class ModelSummary(ApiModel):
    """A model in a list. Its file and its still are at `/api/models/{id}/model.glb` and `/api/models/{id}/still.png`."""

    id: int
    name: str
    variant: str
    category: str
    status: Status
    pack: str


class LevelOut(ApiModel):
    """One level of detail a model can be had at."""

    level: levels.Level
    triangles: int
    size_bytes: int


class Candidate(ModelSummary):
    """One of the models of a thing, with what tells it from the others."""

    preferred: bool
    answers: bool
    triangles: int
    size_bytes: int
    width: float
    height: float
    depth: float
    real_size: bool
    author: str
    pack_title: str


class Contested(ApiModel):
    """A thing with more than one model to choose between."""

    name: str
    category: str
    models: int
    waiting: int
    ids: list[int]  # the models, best first: what to show of it


class ModelMatch(ApiModel):
    """A thing near a name in meaning. `distance` is cosine distance (0 the same, up to 2); `close` is strata-taxonomy's
    word on whether it is near enough to count; `model_id` is the model a request for its name would be given."""

    concept_id: int
    name: str
    category: str
    distance: float | None  # None when meaning could not be looked up and words alone ranked it
    close: bool
    model_id: int


class ModelDecisionOut(DecisionOut):
    """A decision on a model: the shared shape, under its own name beside the pictures', which says more."""


class ModelDetail(ModelSummary):
    """One model with where it came from and what is in it."""

    concept_id: int  # strata-taxonomy's, so it names the same thing in every app
    aliases: list[str]
    meaning: str  # an Open English WordNet id, the same one in every strata app; empty when nobody has said
    tags: list[str]
    preferred: bool
    answers: bool  # whether an app that asks for its name (and variant) is given this one
    sha256: str
    size_bytes: int
    triangles: int
    width: float
    height: float
    depth: float
    real_size: bool
    physics: bool  # its file has a body with a mass, so it can be played with
    vehicle: str  # what its file says can be ridden ("bicycle"); empty for a model nobody rides
    author: str
    source: str
    pack_title: str
    licence: str
    created: datetime.datetime
    decisions: list[ModelDecisionOut]
    sounds: list[sounds.SoundOut]
    levels: list[LevelOut]  # empty when there is only the model as it was made
    health: list[health.Finding]
    parts: list[Part]  # what can be recoloured in its file (`?colour=`); empty when nothing is declared
    product: products.Product | None = None  # the real product it is a model of; only where a model is described


class PackOut(ApiModel):
    slug: str
    title: str
    author: str
    licence: str
    home: str
    models: int


class ModelFacets(ApiModel):
    """What the library holds, for its filters. Counts are of approved models."""

    models: int
    concepts: int
    categories: dict[str, int]
    packs: list[PackOut]


def find_row(db: Session, name: str, variant: str = "") -> Model:
    """The model row an app gets for a name and optional variant, without loading detail metadata or files."""
    return MODELS.find(db, name, [variant])


def find(db: Session, name: str, variant: str = "") -> ModelDetail:
    """The model an app gets for a name, and for a variant of it when it asks for one. KeyError (a 404) when there is
    none, so the caller can use a picture instead."""
    return detail(db, find_row(db, name, variant).id)


def match(db: Session, name: str, limit: int = 5) -> list[ModelMatch]:
    """The things with a model here nearest to `name` in meaning, closest first: for a name nothing is called.
    `Unavailable` (a 503) when strata-taxonomy, or the model it asks, is down."""
    clean = " ".join(name.split())
    if not clean:
        raise ValueError("Say what the model should be of.")
    out: list[ModelMatch] = []
    # Every concept with a row is ranked, so read past `limit` and keep those with a model to give.
    for row, near in MODELS.nearest(db, clean, limit=NEAR_POOL):
        best = MODELS.best(db, row)
        if best is None:
            continue
        said = MODELS.of(row)
        out.append(
            ModelMatch(
                concept_id=said.id,
                name=said.name,
                category=said.category,
                distance=near.distance,
                close=near.close,
                model_id=best.id,
            )
        )
        if len(out) == limit:
            break
    return out


def of_concept_row(db: Session, concept_id: int, variant: str = "") -> Model:
    """The model row an app gets for a concept, without loading detail metadata or files."""
    said = VOCABULARY.get(concept_id)
    row = db.scalars(select(Concept).where(Concept.ref.in_([said.id, *said.merged])).order_by(Concept.id)).first()
    best = None if row is None else MODELS.best(db, row, parse_tags([variant]))
    if best is None:
        tagged = f" {variant!r}" if variant else ""
        raise KeyError(f"There is no approved model of{tagged} {said.name!r}.")
    return best


def of_concept(db: Session, concept_id: int, variant: str = "") -> ModelDetail:
    """The model an app gets for a concept, by strata-taxonomy's id (one since merged into another still works)."""
    return detail(db, of_concept_row(db, concept_id, variant).id)


def instance_row(db: Session, model_id: int) -> Model:
    """One exact model row by its id, without loading detail metadata or files."""
    row = _get(db, model_id)
    if row.status not in ("approved", "superseded"):
        raise KeyError(f"Model {model_id} is not approved.")
    return row


def instance(db: Session, model_id: int) -> ModelDetail:
    """One exact model by its id. It stays answerable once a newer one has replaced it; a candidate or a rejected model
    was never for use."""
    return detail(db, instance_row(db, model_id).id)


def variant_words(tags: str) -> str:
    """A model's variant as a person reads it, and as `find` takes it: "with cushions"."""
    return tags.replace("-", " ")


def files(db: Session, packs: list[str]) -> list[tuple[int, str, str]]:
    """Number, name and file of every model still on offer, or of the named packs', for checking them over."""
    return [(m.id, c.name, glb_path(m.sha256)) for m, c, p in _open_rows(db) if not packs or p.slug in packs]


def check_targets(db: Session, packs: list[str]) -> list[tuple[Model, TaxonomyConcept, str]]:
    """Model row, Taxonomy concept, and GLB path for every open model (or those in `packs`)."""
    return [(m, MODELS.of(c), glb_path(m.sha256)) for m, c, p in _open_rows(db) if not packs or p.slug in packs]


def _summary(m: Model, c: Concept, p: Pack) -> ModelSummary:
    said = MODELS.of(c)
    return ModelSummary(
        id=m.id,
        name=said.name,
        variant=variant_words(m.tags),
        category=said.category,
        status=cast("Status", m.status),
        pack=p.slug,
    )


def _rows_in(db: Session, category: str) -> list[int]:
    """The app's concept rows whose thing is in a category, which only strata-taxonomy knows."""
    return [c.id for c in db.scalars(select(Concept)) if MODELS.of(c).category == category]


def page(
    db: Session,
    q: str = "",
    category: str = "",
    pack: str = "",
    status: Status = "approved",
    after: int | None = None,
    limit: int = 60,
    concepts: set[int] | None = None,
) -> Page[ModelSummary]:
    """One page of the library, in the order models came in, after the one with id `after`."""
    s = select(Model, Concept, Pack).join(Concept, Concept.id == Model.concept_id).join(Pack, Pack.id == Model.pack_id)
    s = s.where(Model.status == status)
    if category:
        s = s.where(Concept.id.in_(_rows_in(db, category)))
    if pack:
        s = s.where(Pack.slug == pack)
    if concepts is not None:
        s = s.where(Concept.id.in_(sorted(concepts)))
    return MODELS.page(db, MODELS.matching(s, q), make=lambda row: _summary(*row), after=after, limit=limit)


def _get(db: Session, model_id: int) -> Model:
    row = db.get(Model, model_id)
    if row is None:
        raise KeyError(f"There is no model {model_id}.")
    return row


def _played(sha256: str) -> tuple[bool, str]:
    """Whether the file has a body physics can move (`KHR_physics_rigid_bodies` motion), and the kind of vehicle it
    declares (`scenes[].extras.strata.vehicle`, as modelkit writes it). Read from the file rather than stored: an id's
    bytes never change, and only the model page asks."""
    try:
        doc = gltf.split_glb(Path(glb_path(sha256)).read_bytes())[0]
    except (OSError, gltf.ModelError, LookupError):
        return False, ""  # no file: nothing to play with, and the page still opens
    try:
        nodes = doc.get("nodes", [])
        physics = any("motion" in n.get("extensions", {}).get("KHR_physics_rigid_bodies", {}) for n in nodes)
    except (AttributeError, TypeError):
        return False, ""  # not shaped as glTF: nothing to play with, and the page still opens
    try:
        return physics, str(doc["scenes"][0]["extras"]["strata"]["vehicle"]["kind"])
    except (LookupError, TypeError):
        return physics, ""


def detail(db: Session, model_id: int) -> ModelDetail:
    m = _get(db, model_id)
    c, p = db.get_one(Concept, m.concept_id), db.get_one(Pack, m.pack_id)
    given = MODELS.best(db, c, m.tags)
    said = MODELS.of(c)
    physics, vehicle = _played(m.sha256)
    return ModelDetail(
        **_summary(m, c, p).model_dump(),
        concept_id=said.id,
        aliases=sorted(n.text for n in said.names if n.source not in NOT_NAMES),
        meaning=said.meaning,
        tags=sorted(n.text for n in said.names if n.source == "keyword"),
        preferred=m.preferred,
        answers=given is not None and given.id == m.id,
        sha256=m.sha256,
        size_bytes=m.size_bytes,
        triangles=m.triangles,
        width=m.width,
        height=m.height,
        depth=m.depth,
        real_size=m.real_size,
        physics=physics,
        vehicle=vehicle,
        author=m.author,
        source=m.source,
        pack_title=p.title,
        licence=p.licence,
        created=as_utc(m.created),
        decisions=[ModelDecisionOut(**d.model_dump()) for d in MODELS.decisions(db, m.id)],
        sounds=sounds.of_model(db, m.id, sounds.clip_names(settings.model_files().path(m.sha256, ".glb"))),
        levels=_levels(m),
        health=_health(m, concept=said),
        parts=[Part.model_validate(p) for p in m.parts or []],
    )


def _levels(m: Model) -> list[LevelOut]:
    """The levels a model can be had at, made together in one pass if any are missing. Not an error when its file is
    missing or a simplifier cannot help: the page is then about the model as it is."""
    try:
        if not levels.supported(gltf.split_glb(_bytes(glb_path(m.sha256)))[0]):
            return []
        paths = _ensure_all_levels(m.sha256)
        out = [LevelOut(level="full", triangles=m.triangles, size_bytes=m.size_bytes)]
        for level, level_path in paths.items():
            data = _bytes(level_path)
            out.append(LevelOut(level=level, triangles=gltf.Glb(data).triangles, size_bytes=len(data)))
    except (KeyError, gltf.ModelError):
        return []
    return out


def _health(m: Model, *, concept: TaxonomyConcept | None = None) -> list[health.Finding]:
    """The quick checks, run as the page is asked for: milliseconds, so nothing is kept. Includes real-world scale,
    derived `medium` LOD checks when cached, and any cached semantic VLM verdict. Empty for a missing or unreadable full
    file."""
    try:
        full_data = _bytes(glb_path(m.sha256))
        findings = health.check(full_data, real_size=bool(m.real_size))
    except (KeyError, gltf.ModelError):
        return []
    if concept is not None:
        variant = variant_words(m.tags)
        findings.extend(
            health.check_scale(
                (m.width, m.height, m.depth), health.expected_size(concept, variant), real_size=bool(m.real_size)
            )
        )
    med_path = _level_path(m.sha256, "medium")
    if os.path.isfile(med_path):
        with contextlib.suppress(OSError, gltf.ModelError):
            findings.extend(health.check_level(full_data, _bytes(med_path)))
    if (
        concept is not None
        and (cached := health.cached_semantic(m.sha256, concept.name, variant_words(m.tags))) is not None
    ):
        findings.extend(cached)
    return findings


def _bytes(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


# The order candidates are shown in: what an app is given first, then what waits for a decision.
_ORDER = {"approved": 0, "candidate": 1, "rejected": 2, "superseded": 3}


def _open_rows(db: Session) -> list[tuple[Model, Concept, Pack]]:
    """Every model that is still a choice (a superseded one is an older copy of another), with its concept and pack."""
    s = select(Model, Concept, Pack).join(Concept, Concept.id == Model.concept_id).join(Pack, Pack.id == Model.pack_id)
    return [(m, c, p) for m, c, p in db.execute(s.where(Model.status != "superseded"))]


def _ranked(rows: list[tuple[Model, Concept, Pack]]) -> list[tuple[Model, Concept, Pack]]:
    return sorted(rows, key=lambda r: (_ORDER[r[0].status], not r[0].preferred, r[0].tags, r[0].id))


def candidates(db: Session, model_id: int) -> list[Candidate]:
    """The models of the same thing as this one, itself among them."""
    m = _get(db, model_id)
    c = db.get_one(Concept, m.concept_id)
    mine = set(MODELS.same(db, c))
    rows = [r for r in _open_rows(db) if r[1].id in mine or r[0].id == m.id]
    given = {tags: MODELS.best(db, c, tags) for tags in {r[0].tags for r in rows}}
    return [
        Candidate(
            **_summary(row, concept, pack).model_dump(),
            preferred=row.preferred,
            answers=(best := given[row.tags]) is not None and best.id == row.id,
            triangles=row.triangles,
            size_bytes=row.size_bytes,
            width=row.width,
            height=row.height,
            depth=row.depth,
            real_size=row.real_size,
            author=row.author,
            pack_title=pack.title,
        )
        for row, concept, pack in _ranked(rows)
    ]


def contested(db: Session) -> list[Contested]:
    """The things with more than one model that is approved or waiting, those with most waiting first."""
    things: dict[object, list[tuple[Model, Concept, Pack]]] = {}
    for row in _open_rows(db):
        if row[0].status != "rejected":
            things.setdefault(MODELS.of(row[1]).id, []).append(row)
    out: list[Contested] = []
    for rows in things.values():
        if len(rows) < 2:
            continue
        said = MODELS.of(rows[0][1])
        out.append(
            Contested(
                name=said.name,
                category=said.category,
                models=len(rows),
                waiting=sum(r[0].status == "candidate" for r in rows),
                ids=[r[0].id for r in _ranked(rows)],
            )
        )
    return sorted(out, key=lambda t: (-t.waiting, t.name))


def facets(db: Session) -> ModelFacets:
    approved = Model.status == "approved"
    per_pack = select(Pack, func.count(Model.id)).outerjoin(Model, (Model.pack_id == Pack.id) & approved)
    per_row = select(Concept, func.count(Model.id)).join(Model, Model.concept_id == Concept.id).where(approved)
    models, things, categories = 0, set[int](), Counter[str]()
    for row, n in db.execute(per_row.group_by(Concept.id)):
        said = MODELS.of(row)
        models += n
        things.add(said.id)
        if said.category:
            categories[said.category] += n
    return ModelFacets(
        models=models,
        concepts=len(things),
        categories=dict(sorted(categories.items())),
        packs=[
            PackOut(slug=p.slug, title=p.title, author=p.author, licence=p.licence, home=p.home, models=n)
            for p, n in db.execute(per_pack.group_by(Pack.id).order_by(Pack.title))
        ],
    )


def decide(db: Session, model_id: int, action: Action, note: str = "") -> ModelDetail:
    """A person approves, rejects or reopens a model, or prefers it: gives it for its name."""
    if action == "prefer":
        MODELS.prefer(db, model_id)
    else:
        {"approve": MODELS.approve, "reject": MODELS.reject, "reopen": MODELS.reopen}[action](db, model_id, note)
    return detail(db, model_id)


def _level_path(sha256: str, level: levels.Lighter) -> str:
    return os.path.join(settings.cache_dir(), f"{sha256}-detail{levels.VERSION}.{shrink.VERSION}-{level}.glb")


def _levels_lock_path(sha256: str) -> str:
    return os.path.join(settings.cache_dir(), f"{sha256}-detail{levels.VERSION}.{shrink.VERSION}.all.lock")


def _ensure_all_levels(sha256: str) -> dict[levels.Lighter, str]:
    """Return paths for every lighter level of `sha256`, generating missing ones together in a single pass."""
    path = glb_path(sha256)
    paths: dict[levels.Lighter, str] = {lvl: _level_path(sha256, lvl) for lvl in levels.LEVELS}
    if all(os.path.isfile(p) for p in paths.values()):
        return {lvl: cache.used(p) for lvl, p in paths.items()}
    os.makedirs(settings.cache_dir(), exist_ok=True)
    with open(_levels_lock_path(sha256), "a+b") as lock, file_lock(lock):
        missing: list[levels.Lighter] = [lvl for lvl, p in paths.items() if not os.path.isfile(p)]
        if missing:
            built = levels.lighten_all(_bytes(path))
            for lvl in missing:
                write_bytes_atomic(paths[lvl], shrink.sent(built[lvl], lvl))
    return {lvl: cache.used(p) for lvl, p in paths.items()}


def glb_path(sha256: str, level: levels.Level = "full") -> str:
    """The model's file, or a lighter copy of it, made the first time it is asked for. KeyError (a 404) when the record
    outlived the file: the folder was not restored with the database. ValueError for a level a model does not have."""
    path = settings.model_files().path(sha256, ".glb")
    if not os.path.isfile(path):
        raise KeyError("The model's file is not in the library's folder; import its pack again.")
    if level == "full":
        return path
    lighter = _level_path(sha256, level)
    if not os.path.isfile(lighter):
        os.makedirs(settings.cache_dir(), exist_ok=True)
        with open(_levels_lock_path(sha256), "a+b") as lock, file_lock(lock):
            if not os.path.isfile(lighter):
                write_bytes_atomic(lighter, shrink.sent(levels.lighten(_bytes(path), level), level))
    return cache.used(lighter)


def shrunk_path(sha256: str) -> str:
    """The model with every triangle it has and its pictures at the size a viewer is sent; the file itself when it has
    none. For what has no lighter mesh, and for things put together out of whole models."""
    path = glb_path(sha256)
    if not _has_pictures(path):
        return path
    smaller = os.path.join(settings.cache_dir(), f"{sha256}-shrunk{shrink.VERSION}.glb")
    if not os.path.isfile(smaller):
        os.makedirs(settings.cache_dir(), exist_ok=True)
        with open(f"{smaller}.lock", "a+b") as lock, file_lock(lock):
            if not os.path.isfile(smaller):
                write_bytes_atomic(smaller, shrink.sent(_bytes(path)))
    return cache.used(smaller)


@lru_cache(maxsize=4096)
def _has_pictures(path: str) -> bool:  # a file is named by its bytes, so the answer never changes
    return shrink.has_pictures(_bytes(path))


def web_glb_path(sha256: str, level: levels.Level | None) -> str:
    """The file a viewer is sent. With no level asked for it is the medium copy, which looks the same at screen sizes and
    is far smaller, or for a model with no levels the whole mesh with smaller pictures. Rendering here and exports take the
    full one."""
    if level:
        return glb_path(sha256, level)
    try:
        return glb_path(sha256, "medium")
    except (ValueError, gltf.ModelError):
        return shrunk_path(sha256)


def still_path(
    sha256: str, look: thumbs.Look = "standard", size: int | None = None, level: levels.Level = "full"
) -> str:
    """The model's picture in one look, drawn the first time it is asked for. ValueError when a realistic one is asked
    for and there is no Blender to draw it. `size` is the side in pixels, the look's own when not given."""
    usual = realistic.SIZE if look == "realistic" else thumbs.SIZE
    size = usual if size is None else size
    if not MIN_SIZE <= size <= usual:
        raise ValueError(f"A {look} picture is {MIN_SIZE} to {usual} pixels; not {size}.")
    suffix = "" if look == "standard" else f"-{look}"
    if level != "full":
        suffix += f"-detail{levels.VERSION}-{level}"
    suffix += "" if size == usual else f"-{size}"
    path = os.path.join(settings.cache_dir(), f"{sha256}-v{thumbs.VERSION}{suffix}.png")
    if not os.path.isfile(path):
        os.makedirs(settings.cache_dir(), exist_ok=True)
        with open(f"{path}.lock", "a+b") as lock, file_lock(lock):
            if not os.path.isfile(path):
                source = glb_path(sha256, level)
                if look == "realistic":
                    write_bytes_atomic(path, realistic.draw(source, settings.blender_python(), size))
                else:
                    write_bytes_atomic(path, thumbs.draw(gltf.Glb(_bytes(source)), size, look=look))
    return cache.used(path)


def canopy_path(shas: Sequence[str], cfg: canopy.Settings, normals: bool) -> str:
    """The foliage picture made from these models (`generators/canopy.py`), drawn the first time it is asked for: both of
    its maps at once, as one heap gives both."""
    cfg.check()
    asked = json.dumps([canopy.VERSION, list(shas), asdict(cfg)])
    stem = os.path.join(settings.cache_dir(), f"canopy-{hashlib.sha256(asked.encode()).hexdigest()[:32]}")
    path = f"{stem}-{'normals' if normals else 'colour'}.png"
    if not os.path.isfile(path):
        os.makedirs(settings.cache_dir(), exist_ok=True)
        # Both maps are asked for together: the second waits for the first's heap instead of making its own.
        with open(f"{stem}.lock", "a+b") as lock, file_lock(lock):
            if not os.path.isfile(path):
                colour, relief = canopy.render([_bytes(glb_path(sha)) for sha in shas], cfg)
                write_bytes_atomic(f"{stem}-colour.png", colour)
                write_bytes_atomic(f"{stem}-normals.png", relief)
    return cache.used(path)


def sha_of(db: Session, model_id: int) -> str:
    return _get(db, model_id).sha256


def described(db: Session, one: ModelDetail) -> ModelDetail:
    """With its product's listings, which are long: for the answers that describe a model, not those that send its file."""
    return one.model_copy(update={"product": products.of_model(db, one.id)})
