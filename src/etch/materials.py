"""What a material looks like, so a model's part can be asked for in leather or steel.

Which materials there are, and their names and families, are strata-taxonomy's; a look holds only its concept's id and
the factors a part is drawn with (`strata_python.materials`). One is offered once a person has approved it."""

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python import colours, materials
from strata_python.clients.taxonomy import Material
from strata_python.contracts import ApiModel

from etch import settings, textures
from etch.colours import names, names_for, parts_of
from etch.models import MaterialLook, Model
from etch.words import VOCABULARY

SEED = Path(__file__).with_name("seeds") / "materials.json"
PART_PREFIX = "material."
WHOLE = ""  # the choice that stands for everything in a model with no parts declared
Status = Literal["candidate", "approved", "rejected"]


class Offer(ApiModel):
    id: int
    concept_id: int
    name: str
    family: str
    colour: str
    metallic: float
    roughness: float
    status: str
    textured: bool  # it can be asked for with `texture=`


def _plain(name: str) -> str:
    """strata-taxonomy says "oak material" where "oak" alone is the tree; asked for a material, "oak" will do."""
    return name.removesuffix(" material")


def _known() -> dict[int, Material]:
    return {m.concept_id: m for m in VOCABULARY.client.materials()}


def listed(db: Session, status: Status = "approved") -> list[Offer]:
    """The looks with that status, newest first, named as strata-taxonomy names them. One whose concept is no longer a
    material is left out."""
    rows = db.scalars(select(MaterialLook).where(MaterialLook.status == status).order_by(MaterialLook.id.desc())).all()
    known = _known() if rows else {}
    return [
        Offer(
            id=r.id,
            concept_id=r.concept_id,
            name=known[r.concept_id].name,
            family=known[r.concept_id].family,
            colour=r.colour,
            metallic=r.metallic,
            roughness=r.roughness,
            status=r.status,
            textured=r.recipe is not None,
        )
        for r in rows
        if r.concept_id in known
    ]


def load(db: Session, file: Path = SEED) -> list[int]:
    """Add the looks in `file` (name, colour, metallic, roughness) as candidates; one already held is not added again.
    The ids added."""
    known = _known().values()
    by_name = {_plain(m.name): m.concept_id for m in known} | {m.name: m.concept_id for m in known}
    rows = json.loads(file.read_text(encoding="utf-8"))
    unknown = sorted(r["name"] for r in rows if r["name"] not in by_name)
    if unknown:
        raise ValueError(f"strata-taxonomy has no material called {', '.join(unknown)}.")
    held = {(r.concept_id, r.colour, r.metallic, r.roughness): r for r in db.scalars(select(MaterialLook))}
    added: list[MaterialLook] = []
    for r in rows:
        # Validated as the painter will read it, so a bad value fails here and not at the first request.
        recipe = textures.check_recipe(r["recipe"]) if r.get("recipe") else None
        look = materials.Look.model_validate({k: v for k, v in r.items() if k != "recipe"})
        of = (by_name[look.name], colours.hex_value(look.colour), look.metallic, look.roughness)
        if of in held:
            held[of].recipe = recipe or held[of].recipe  # a surface found later for a look already held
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


def swatch(db: Session, look_id: int) -> str:
    """A ball of the material, for a person to judge it by: a tighter, brighter highlight the smoother it is."""
    look = db.get(MaterialLook, look_id)
    if look is None:
        raise KeyError(f"There is no material look {look_id}.")
    shine, size = 1 - look.roughness * 0.8, 0.15 + look.roughness * 0.6
    edge = 0.75 if look.metallic else 0.35
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs>'
        f'<radialGradient id="s" cx="0.35" cy="0.3" r="{size:.2f}"><stop offset="0" stop-color="#fff" '
        f'stop-opacity="{shine:.2f}"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="d" cx="0.4" cy="0.35" r="0.7"><stop offset="0.5" stop-color="#000" stop-opacity="0"/>'
        f'<stop offset="1" stop-color="#000" stop-opacity="{edge}"/></radialGradient></defs>'
        f'<circle cx="50" cy="50" r="46" fill="{look.colour}"/><circle cx="50" cy="50" r="46" fill="url(#d)"/>'
        '<circle cx="50" cy="50" r="46" fill="url(#s)"/></svg>'
    )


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
    return recipe is not None and (textures.is_procedural_recipe(recipe) or bool(settings.infinigen_python()))


def choices(db: Session, m: Model) -> Choices:
    parts = sorted(parts_of(m), key=lambda p: not p.main)
    found = [PartChoice(id=p.id, colours=_offered(p)) for p in parts] or [PartChoice(id=WHOLE, colours=[])]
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
    """The newest look of the material called `word`, or else of the family called it ("wood")."""
    wanted = word.strip().lower()
    for field in ("name", "family"):
        found = next((o for o in offers if _plain(getattr(o, field)) == _plain(wanted)), None)
        if found:
            return found
    have = ", ".join(sorted({o.name for o in offers})) or "none yet"
    raise ValueError(f"There is no look for the material {word!r}. There are: {have}.")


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
    parts = parts_of(m)
    values = colour.asked()
    chosen = colours.resolve(parts, values, names_for(values.values()))
    main = next((p for p in parts if p.main), parts[0] if len(parts) == 1 else None)
    offers = listed(db)
    looks: dict[str, materials.Look] = {}
    whole: materials.Look | None = None
    recipes: dict[str, str] = {}
    said: dict[str, str] = {}
    for part, word in wanted.items():
        to = main if part is None else next((p for p in parts if p.id == part), None)
        everything = part is None and not parts  # nothing declared, as for a model painted from one atlas
        if to is None and not everything:
            have = ", ".join(p.id for p in parts) or "none declared"
            raise ValueError(f"This model has no {'main' if part is None else part} part. Its parts: {have}.")
        o = _named(word, offers)
        key = to.id if to else "all"
        name = said[key] = o.name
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
    body = colours.recolour_glb(glb, parts, {k: v for k, v in chosen.items() if k not in looks})
    body = materials.with_material(body, whole) if whole else materials.with_materials(body, parts, looks)
    if texture is not None:
        # A bake takes seconds to minutes, and Postgres drops a connection left idle in a transaction.
        db.commit()
        with open(textures.bake(body, recipes, texture), "rb") as f:
            body = f.read()
    words = [colours.key(parts, chosen), *(f"{PART_PREFIX}{part}={name}" for part, name in sorted(said.items()))]
    if texture is not None:
        words.append(f"texture={texture}")
    return body, ";".join(w for w in words if w)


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
