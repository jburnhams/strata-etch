"""What a material looks like, so a model's part can be asked for in leather or steel.

Which materials there are, and their names and families, are strata-taxonomy's; a look holds only its concept's id and
the factors a part is drawn with (`strata_python.materials`). One is offered once a person has approved it."""

import datetime
import hashlib
import json
import os
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, cast

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python import colours, materials
from strata_python.assets.store import as_utc
from strata_python.clients.taxonomy import Material
from strata_python.contracts import ApiModel, Page
from strata_python.files import write_bytes_atomic
from strata_python.model3d import still
from strata_python.model3d.builder import MaterialSpec, SceneBuilder
from strata_python.model3d.gltf import Glb
from strata_python.oslib import file_lock

from etch import scans, settings, textures
from etch.colours import names, names_for, parts_of
from etch.models import MaterialLook, Model
from etch.words import VOCABULARY

SEED = Path(__file__).with_name("seeds") / "materials.json"
PART_PREFIX = "material."
WHOLE = ""  # the choice that stands for everything in a model with no parts declared
Status = Literal["candidate", "approved", "rejected"]
Backend = Literal["procedural", "scanned", "infinigen", "plain"]
MaterialAction = Literal["approve", "reject", "reopen"]
SWATCH = "swatch"  # the sample block's one material, named so the baker finds it
SWATCH_VERSION = 2  # v2 switches from flat-shaded sphere to 1m bevelled block
SWATCH_TEXTURE_SIZE = 256
SWATCH_SIZES: tuple[int, ...] = (64, 128, 256, 512, 1024)


class Offer(ApiModel):
    id: int
    concept_id: int
    name: str
    variant: str  # a look asked for by its own name ("red leather"); empty for the material's usual look
    family: str
    colour: str
    metallic: float
    roughness: float
    status: str
    textured: bool  # it can be asked for with `texture=`


class MaterialDetail(ApiModel):
    id: int
    concept_id: int
    name: str
    variant: str  # a look asked for by its own name ("red leather"); empty for the material's usual look
    family: str
    colour: str
    metallic: float
    roughness: float
    status: Status
    textured: bool
    recipe: str | None
    backend: Backend
    credit: str | None  # where a scanned surface came from, and its licence
    created_at: datetime.datetime


class MaterialFacets(ApiModel):
    materials: int
    textured: int
    waiting: int
    families: dict[str, int]
    families_by_status: dict[str, dict[str, int]]
    statuses: dict[str, int]


class MaterialDecisionIn(ApiModel):
    action: MaterialAction
    note: str = ""


def _plain(name: str) -> str:
    """strata-taxonomy says "oak material" where "oak" alone is the tree; asked for a material, "oak" will do."""
    return name.removesuffix(" material")


def _known(materials: Sequence[Material] | None = None) -> dict[int, Material]:
    return {m.concept_id: m for m in (VOCABULARY.client.materials() if materials is None else materials)}


def _backend_of(recipe: str | None) -> Backend:
    if not recipe:
        return "plain"
    if textures.is_scanned_recipe(recipe):
        return "scanned"
    return "procedural" if textures.is_procedural_recipe(recipe) else "infinigen"


def _offer_of(r: MaterialLook, material: Material, *, check_bake: bool = False) -> Offer:
    return Offer(
        id=r.id,
        concept_id=r.concept_id,
        name=material.name,
        variant=scans.variant(r.recipe),
        family=material.family,
        colour=r.colour,
        metallic=r.metallic,
        roughness=r.roughness,
        status=r.status,
        textured=_can_bake(r.recipe) if check_bake else r.recipe is not None,
    )


def listed(db: Session, status: Status = "approved") -> list[Offer]:
    """The looks with that status, newest first, named as strata-taxonomy names them. One whose concept is no longer a
    material is left out."""
    rows = db.scalars(select(MaterialLook).where(MaterialLook.status == status).order_by(MaterialLook.id.desc())).all()
    known = _known() if rows else {}
    return [_offer_of(r, known[r.concept_id]) for r in rows if r.concept_id in known]


def page(
    db: Session,
    q: str = "",
    family: str = "",
    status: Status = "approved",
    after: int | None = None,
    limit: int = 48,
    concepts: set[int] | None = None,
    listed_materials: Sequence[Material] | None = None,
) -> Page[Offer]:
    """One cursor-paged slice of material looks matching `status`, optional `family`, and all words in `q`."""
    query = select(MaterialLook).where(MaterialLook.status == status).order_by(MaterialLook.id)
    if after is not None:
        query = query.where(MaterialLook.id > after)
    if concepts is not None:
        query = query.where(MaterialLook.concept_id.in_(sorted(concepts)))
    rows = db.scalars(query).all()
    known = _known(listed_materials) if rows else {}
    words = q.lower().split()
    fam = family.strip().lower()
    found: list[Offer] = []
    for r in rows:
        mat = known.get(r.concept_id)
        if mat is None:
            continue
        if fam and mat.family.lower() != fam:
            continue
        haystack = f"{mat.name} {scans.variant(r.recipe)} {mat.family} {r.recipe or ''}".lower()
        if not all(w in haystack for w in words):
            continue
        found.append(_offer_of(r, mat, check_bake=True))
        if len(found) > limit:
            break
    items = found[:limit]
    return Page[Offer](items=items, next=str(items[-1].id) if len(found) > limit else None)


def facets(db: Session) -> MaterialFacets:
    """Library counts across approved, candidate, and rejected material looks known to strata-taxonomy."""
    rows = db.scalars(select(MaterialLook)).all()
    known = _known() if rows else {}
    families_by_status: dict[str, dict[str, int]] = {"approved": {}, "candidate": {}, "rejected": {}}
    statuses: dict[str, int] = {"approved": 0, "candidate": 0, "rejected": 0}
    approved = 0
    textured = 0
    waiting = 0
    for r in rows:
        mat = known.get(r.concept_id)
        if mat is None:
            continue
        statuses[r.status] = statuses.get(r.status, 0) + 1
        by_family = families_by_status.setdefault(r.status, {})
        by_family[mat.family] = by_family.get(mat.family, 0) + 1
        if r.status == "approved":
            approved += 1
            if _can_bake(r.recipe):
                textured += 1
        elif r.status == "candidate":
            waiting += 1
    sorted_by_status = {k: dict(sorted(v.items())) for k, v in families_by_status.items()}
    return MaterialFacets(
        materials=approved,
        textured=textured,
        waiting=waiting,
        families=sorted_by_status["approved"],
        families_by_status=sorted_by_status,
        statuses=statuses,
    )


def _detail_of(look: MaterialLook, mat: Material) -> MaterialDetail:
    return MaterialDetail(
        id=look.id,
        concept_id=look.concept_id,
        name=mat.name,
        variant=scans.variant(look.recipe),
        family=mat.family,
        colour=look.colour,
        metallic=look.metallic,
        roughness=look.roughness,
        status=cast("Status", look.status),
        textured=_can_bake(look.recipe),
        recipe=look.recipe,
        backend=_backend_of(look.recipe),
        credit=scans.credit(look.recipe.removeprefix("scanned:"))
        if look.recipe and textures.is_scanned_recipe(look.recipe)
        else None,
        created_at=as_utc(look.created_at),
    )


def detail(db: Session, look_id: int) -> MaterialDetail:
    """Full record for one material look. KeyError when missing or unknown to strata-taxonomy."""
    look = db.get(MaterialLook, look_id)
    if look is None:
        raise KeyError(f"There is no material look {look_id}.")
    mat = _known().get(look.concept_id)
    if mat is None:
        raise KeyError(f"Material look {look_id} is no longer in strata-taxonomy.")
    return _detail_of(look, mat)


def decide(db: Session, look_id: int, action: MaterialAction) -> MaterialDetail:
    """Apply an approve, reject, or reopen decision after validating the taxonomy entry exists."""
    look = db.get(MaterialLook, look_id)
    if look is None:
        raise KeyError(f"There is no material look {look_id}.")
    mat = _known().get(look.concept_id)
    if mat is None:
        raise KeyError(f"Material look {look_id} is no longer in strata-taxonomy.")
    status: Status = "approved" if action == "approve" else "rejected" if action == "reject" else "candidate"
    look.status = status
    db.commit()
    return _detail_of(look, mat)


def load(db: Session, file: Path = SEED) -> list[int]:
    """Add the looks in `file` (name, colour, metallic, roughness) as candidates; one already held is not added again.
    The ids added."""
    known = _known().values()
    by_name = {_plain(m.name): m.concept_id for m in known} | {m.name: m.concept_id for m in known}
    rows = json.loads(file.read_text(encoding="utf-8"))
    unknown = sorted(r["name"] for r in rows if r["name"] not in by_name)
    if unknown:
        raise ValueError(f"strata-taxonomy has no material called {', '.join(unknown)}.")

    # A scan is a look of its own beside one with the same factors, never a new surface for it: a person compares them.
    # It is known by its recipe, not its colour, so a scan that is retinted keeps its row (and the decision on it).
    def key(concept: int, colour: str, metallic: float, roughness: float, recipe: str | None) -> tuple[object, ...]:
        if recipe and textures.is_scanned_recipe(recipe):
            return concept, recipe
        return concept, colour, metallic, roughness

    held = {key(r.concept_id, r.colour, r.metallic, r.roughness, r.recipe): r for r in db.scalars(select(MaterialLook))}
    added: list[MaterialLook] = []
    for r in rows:
        # Validated as the painter will read it, so a bad value fails here and not at the first request.
        recipe = textures.check_recipe(r["recipe"]) if r.get("recipe") else None
        look = materials.Look.model_validate({k: v for k, v in r.items() if k != "recipe"})
        of = (by_name[look.name], colours.hex_value(look.colour), look.metallic, look.roughness)
        already = held.get(key(*of, recipe))
        if already:
            already.recipe = recipe or already.recipe  # a surface found later for a look already held
            already.colour, already.metallic, already.roughness = of[1], of[2], of[3]
        else:
            added.append(MaterialLook(concept_id=of[0], colour=of[1], metallic=of[2], roughness=of[3], recipe=recipe))
    db.add_all(added)
    db.commit()
    return [a.id for a in added]


def set_status(db: Session, look_id: int, status: Status) -> None:
    look = db.get(MaterialLook, look_id)
    if look is None:
        raise KeyError(f"There is no material look {look_id}.")
    look.status = status
    db.commit()


@dataclass(frozen=True)
class Surfaced:
    """What a sample block of one look is made from: plain values, so a job in another process can be handed them."""

    colour: str
    metallic: float
    roughness: float
    recipe: str | None


def surfaced(look: MaterialLook) -> Surfaced:
    return Surfaced(look.colour, look.metallic, look.roughness, look.recipe)


def _bare_swatch_glb(of: Surfaced) -> bytes:
    """A 1-metre bevelled sample block carrying the look's PBR base colour, metalness, and roughness."""
    sc = SceneBuilder()
    sc.define_material(MaterialSpec(SWATCH, of.colour, metallic=of.metallic, roughness=of.roughness))
    node = sc.add_node(SWATCH)
    sc.mesh(node, SWATCH).add_beveled_box((0.0, 0.5, 0.0), (0.95, 0.95, 0.95), 0.08, uv_scale=1.0)
    sc.ground_and_center()
    return sc.to_glb(physics_static=False)


def swatch_glb_of(of: Surfaced, size: int = SWATCH_TEXTURE_SIZE) -> bytes:
    """Sample block GLB for `of`, baked with its PBR recipe when this machine can bake it."""
    bare = _bare_swatch_glb(of)
    if of.recipe and _can_bake(of.recipe):
        return Path(textures.bake(bare, {SWATCH: of.recipe}, size)).read_bytes()
    return bare


def picture_path(of: Surfaced, size: int = SWATCH_TEXTURE_SIZE) -> str:
    """Where the still of this sample block is kept, named by everything it is drawn from."""
    key_data = {
        "of": asdict(of),
        "can_bake": _can_bake(of.recipe),
        "size": size,
        "tex_size": SWATCH_TEXTURE_SIZE,
        "swatch_v": SWATCH_VERSION,
        "tex_v": textures.VERSION,
        "still_v": still.VERSION,
    }
    digest = hashlib.sha256(json.dumps(key_data, sort_keys=True).encode()).hexdigest()[:32]
    return os.path.join(settings.cache_dir(), "swatches", f"{digest}.png")


def draw_swatch(of: Surfaced, size: int = SWATCH_TEXTURE_SIZE) -> str:
    """Render and cache a PNG thumbnail of `of`'s bevelled sample block, locked across workers."""
    path = picture_path(of, size=size)
    if os.path.isfile(path):
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(f"{path}.lock", "a+b") as lock, file_lock(lock):
        if not os.path.isfile(path):
            glb = swatch_glb_of(of, SWATCH_TEXTURE_SIZE)
            write_bytes_atomic(path, still.draw(Glb(glb), size=size, look="standard"))
    return path


def draw_ball(of: Surfaced) -> str:
    """Background worker entry point (kept under the existing `ball` job name for queued jobs)."""
    return draw_swatch(of)


def can_draw(of: Surfaced) -> bool:
    return of.recipe is None or _can_bake(of.recipe)


def _held(db: Session, look_id: int) -> Surfaced:
    look = db.get(MaterialLook, look_id)
    if look is None:
        raise KeyError(f"There is no material look {look_id}.")
    of = surfaced(look)
    # A bake takes seconds to minutes, and Postgres drops a connection left idle in a transaction.
    db.commit()
    return of


def swatch_glb(db: Session, look_id: int, size: int = SWATCH_TEXTURE_SIZE) -> bytes:
    """Sample block GLB for `look_id`, baked with its PBR recipe when available."""
    return swatch_glb_of(_held(db, look_id), size)


def swatch_png(db: Session, look_id: int, size: int = SWATCH_TEXTURE_SIZE) -> str:
    """Path to a cached PNG thumbnail rendered from `look_id`'s bevelled sample block GLB."""
    if size not in SWATCH_SIZES:
        raise ValueError(f"A swatch size must be one of {', '.join(map(str, SWATCH_SIZES))}; not {size}.")
    return draw_swatch(_held(db, look_id), size=size)


def prebake_swatches(
    db: Session,
    *,
    prepare: Callable[[bytes], object] | None = None,
    report: Callable[[str], None] = lambda _: None,
) -> int:
    """Pre-render `swatch.png` (and optional WebGPU viewer scenes via `prepare`) for approved and candidate looks."""
    rows = db.scalars(
        select(MaterialLook).where(MaterialLook.status.in_(("approved", "candidate"))).order_by(MaterialLook.id)
    ).all()
    items = [(r.id, surfaced(r)) for r in rows]
    # Release any open Postgres transaction before shelling out to bake textures.
    db.commit()
    for look_id, of in items:
        report(f"Prebaking material swatch {look_id}…")
        draw_swatch(of)
        if prepare is not None:
            prepare(swatch_glb_of(of))
    return len(items)


class PartChoice(ApiModel):
    """A part that can be chosen for, and the colours to offer for it."""

    id: str  # for `material.<id>` and `colour.<id>`; empty for the whole model, asked for as `material`
    colours: list[colours.Colour]


class Choices(ApiModel):
    """What a person can pick for a model; as made is always one of the choices."""

    parts: list[PartChoice]
    materials: list[Offer]
    bakes: bool  # textured materials can be drawn with their surface (`texture=`)


def _offered(part: colours.Part) -> list[colours.Colour]:
    """The part's set colours, or else every named colour it may be."""
    if part.colours:
        return part.colours
    named: dict[str, str] = {}
    for name, value in names().items():
        if part.allows(value):
            named.setdefault(value, name)  # grey and gray are one colour
    return [colours.Colour(name=name, value=value) for value, name in named.items()]


def _can_bake(recipe: str | None) -> bool:
    if recipe is None:
        return False
    in_process = textures.is_procedural_recipe(recipe) or textures.is_scanned_recipe(recipe)
    return in_process or bool(settings.infinigen_python())


def _takes_a_whole_material(parts: Sequence[colours.Part]) -> bool:
    """Parts that only tint over a model's shading, none of them the main one, leave `material=` meaning all of it."""
    return all(p.shaded and not p.main for p in parts)  # true of no parts at all


def choices(db: Session, m: Model) -> Choices:
    parts = sorted(parts_of(m), key=lambda p: not p.main)
    found = [PartChoice(id=p.id, colours=_offered(p)) for p in parts]
    if _takes_a_whole_material(parts):
        found.append(PartChoice(id=WHOLE, colours=[]))
    recipe_by_id = dict(
        db.execute(select(MaterialLook.id, MaterialLook.recipe).where(MaterialLook.status == "approved")).all()
    )
    offers = [o.model_copy(update={"textured": _can_bake(recipe_by_id.get(o.id))}) for o in listed(db)]
    return Choices(parts=found, materials=offers, bakes=any(o.textured for o in offers))


def asked(params: Mapping[str, str]) -> dict[str | None, str]:
    """`?material=leather&material.legs=oak` as part id (None for the main one) to what was asked."""
    found: dict[str | None, str] = {None: params["material"]} if params.get("material") else {}
    return found | {k[len(PART_PREFIX) :]: v for k, v in params.items() if k.startswith(PART_PREFIX) and v}


def _named(word: str, offers: list[Offer]) -> Offer:
    """The newest look of the variant called `word` ("red leather"); or else of the material, or the family ("wood"),
    taking a usual look before a variant, so approving "black marble" never makes `marble` black."""
    wanted = word.strip().lower()
    found = next((o for o in offers if o.variant == wanted), None)
    if found:
        return found
    offers = sorted(offers, key=lambda o: bool(o.variant))  # stable: still newest first within each
    for field in ("name", "family"):
        found = next((o for o in offers if _plain(getattr(o, field)) == _plain(wanted)), None)
        if found:
            return found
    have = ", ".join(sorted({o.variant or o.name for o in offers})) or "none yet"
    raise ValueError(f"There is no look for the material {word!r}. There are: {have}.")


def has_surface(db: Session, words: Collection[str]) -> bool:
    """Whether any of those materials can be asked for with `texture=`. ValueError for one there is no look for."""
    offers = listed(db) if words else []
    named = [_named(w, offers) for w in words]  # every one, so that a wrong name is always said
    return any(o.textured for o in named)


@dataclass(frozen=True)
class PaintPlan:
    """Resolved colours, materials, and bake recipes for one model, decoupled from the DB session."""

    parts: list[colours.Part]
    chosen: dict[str, str]
    looks: dict[str, materials.Look]
    whole: materials.Look | None
    recipes: dict[str, str]
    texture: int | None
    key: str


def plan_paint(
    db: Session,
    m: Model,
    colour: colours.ColourRequest,
    wanted: Mapping[str | None, str],
    texture: int | None = None,
) -> PaintPlan:
    """Resolve parts, colours, materials, and texture bake recipes using the DB session (no CPU/disk work)."""
    parts = parts_of(m)
    values = colour.asked()
    chosen = colours.resolve(parts, values, names_for(values.values()))
    main = next((p for p in parts if p.main), parts[0] if len(parts) == 1 and not parts[0].shaded else None)
    offers = listed(db) if wanted else []
    looks: dict[str, materials.Look] = {}
    whole: materials.Look | None = None
    recipes: dict[str, str] = {}
    said: dict[str, str] = {}
    for part, word in wanted.items():
        to = main if part is None else next((p for p in parts if p.id == part), None)
        everything = part is None and _takes_a_whole_material(parts)
        if to is None and not everything:
            have = ", ".join(p.id for p in parts) or "none declared"
            raise ValueError(f"This model has no {'main' if part is None else part} part. Its parts: {have}.")
        o = _named(word, offers)
        key = to.id if to else "all"
        name = said[key] = o.variant or o.name
        recipe = db.get_one(MaterialLook, o.id).recipe if texture is not None else None
        if recipe:
            if key in chosen:
                raise ValueError("A textured material has its own colour: ask for a colour or a texture, not both.")
            # A name no file already has, which is how the baker finds what to replace.
            name = f"etch-bake-{key}"
            recipes[name] = recipe
        look = materials.Look(name=name, colour=chosen.get(key, o.colour), metallic=o.metallic, roughness=o.roughness)
        if to:
            looks[to.id] = look
        else:
            whole = look
    if texture is not None and not recipes:
        raise ValueError("None of those materials has a texture; ask without `texture`.")
    words = [colours.key(parts, chosen), *(f"{PART_PREFIX}{part}={name}" for part, name in sorted(said.items()))]
    if texture is not None:
        words.append(f"texture={texture}")
    return PaintPlan(
        parts=parts,
        chosen=chosen,
        looks=looks,
        whole=whole,
        recipes=recipes,
        texture=texture,
        key=";".join(w for w in words if w),
    )


def apply_paint(glb: bytes, plan: PaintPlan) -> tuple[bytes, str]:
    """Apply a resolved `PaintPlan` to GLB bytes with no DB session held."""
    body = colours.recolour_glb(glb, plan.parts, {k: v for k, v in plan.chosen.items() if k not in plan.looks})
    body = (
        materials.with_material(body, plan.whole)
        if plan.whole
        else materials.with_materials(body, plan.parts, plan.looks)
    )
    if plan.texture is not None:
        with open(textures.bake(body, plan.recipes, plan.texture), "rb") as f:
            body = f.read()
    return body, plan.key


def paint_model(
    db: Session,
    m: Model,
    glb: bytes,
    colour: colours.ColourRequest,
    wanted: Mapping[str | None, str],
    texture: int | None = None,
) -> tuple[bytes, str]:
    """A model's file in the colours and materials asked, and one spelling of the choice. A part given both is drawn in
    the material, in that colour. With `texture` (a size in pixels) the materials that have a surface are baked on."""
    plan = plan_paint(db, m, colour, wanted, texture)
    if texture is not None:
        # A bake takes seconds to minutes, and Postgres drops a connection left idle in a transaction.
        db.commit()
    return apply_paint(glb, plan)


def bake_ahead(
    db: Session,
    models: list[tuple[Model, bytes]],
    sizes: tuple[int, ...] = textures.AHEAD,
    report: Callable[[str], None] = lambda _: None,
) -> list[str]:
    """Bake the main part of each model in every textured look, so that the first request is already a file. What could
    not be baked, and why; `report` hears each as it happens, so a run that dies has still said."""
    failed: list[str] = []
    textured = [o for o in listed(db) if o.textured]
    for m, glb in models:
        for o in textured:
            for size in sizes:
                try:
                    paint_model(db, m, glb, colours.ColourRequest(), {None: o.name}, size)
                except ValueError as e:
                    failed.append(f"model {m.id}, {o.name}, {size}: {e}")
                    report(failed[-1])
    return failed
