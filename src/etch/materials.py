"""What a material looks like, so a model's part can be asked for in leather or steel.

Which materials there are, and their names and families, are strata-taxonomy's; a look holds only its concept's id and
the factors a part is drawn with (`strata_python.materials`). One is offered once a person has approved it."""

import json
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Literal

from sqlalchemy import DateTime, Float, Integer, String, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column
from strata_python import colours, materials
from strata_python.clients.taxonomy import Material
from strata_python.contracts import ApiModel

from etch.colours import NAMES, parts_of
from etch.models import Base, Model
from etch.words import VOCABULARY

SEED = Path(__file__).with_name("seeds") / "materials.json"
PART_PREFIX = "material."
Status = Literal["candidate", "approved", "rejected"]


class MaterialLook(Base):
    __tablename__ = "material_looks"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - SQLAlchemy reads it from the class

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    concept_id: Mapped[int] = mapped_column(Integer, index=True)  # strata-taxonomy's
    colour: Mapped[str] = mapped_column(String(7))
    metallic: Mapped[float] = mapped_column(Float)
    roughness: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="candidate")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), init=False)


class Offer(ApiModel):
    id: int
    concept_id: int
    name: str
    family: str
    colour: str
    metallic: float
    roughness: float
    status: str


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
        )
        for r in rows
        if r.concept_id in known
    ]


def load(db: Session, file: Path = SEED) -> list[int]:
    """Add the looks in `file` (name, colour, metallic, roughness) as candidates; one already held is not added again.
    The ids added."""
    by_name = {m.name: m.concept_id for m in _known().values()}
    rows = json.loads(file.read_text(encoding="utf-8"))
    unknown = sorted(r["name"] for r in rows if r["name"] not in by_name)
    if unknown:
        raise ValueError(f"strata-taxonomy has no material called {', '.join(unknown)}.")
    held = {(r.concept_id, r.colour, r.metallic, r.roughness) for r in db.scalars(select(MaterialLook))}
    added: list[MaterialLook] = []
    for r in rows:
        # Validated as the painter will read it, so a bad value fails here and not at the first request.
        look = materials.Look.model_validate(r)
        of = (by_name[look.name], colours.hex_value(look.colour), look.metallic, look.roughness)
        if of not in held:
            added.append(MaterialLook(concept_id=of[0], colour=of[1], metallic=of[2], roughness=of[3]))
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


def asked(params: Mapping[str, str]) -> dict[str | None, str]:
    """`?material=leather&material.legs=oak` as part id (None for the main one) to what was asked."""
    found: dict[str | None, str] = {None: params["material"]} if params.get("material") else {}
    return found | {k[len(PART_PREFIX) :]: v for k, v in params.items() if k.startswith(PART_PREFIX) and v}


def _named(word: str, offers: list[Offer]) -> Offer:
    """The newest look of the material called `word`, or else of the family called it ("wood")."""
    wanted = word.strip().lower()
    for field in ("name", "family"):
        found = next((o for o in offers if getattr(o, field) == wanted), None)
        if found:
            return found
    have = ", ".join(sorted({o.name for o in offers})) or "none yet"
    raise ValueError(f"There is no look for the material {word!r}. There are: {have}.")


def paint_model(
    db: Session, m: Model, glb: bytes, colour: colours.ColourRequest, wanted: Mapping[str | None, str]
) -> tuple[bytes, str]:
    """A model's file in the colours and materials asked, and one spelling of the choice. A part given both is drawn in
    the material, in that colour."""
    parts = parts_of(m)
    chosen = colours.resolve(parts, colour.asked(), NAMES)
    main = next((p for p in parts if p.main), parts[0] if len(parts) == 1 else None)
    offers = listed(db)
    looks: dict[str, materials.Look] = {}
    for part, word in wanted.items():
        to = main if part is None else next((p for p in parts if p.id == part), None)
        if to is None:
            have = ", ".join(p.id for p in parts) or "none declared"
            raise ValueError(f"This model has no {'main' if part is None else part} part. Its parts: {have}.")
        o = _named(word, offers)
        looks[to.id] = materials.Look(
            name=o.name, colour=chosen.get(to.id, o.colour), metallic=o.metallic, roughness=o.roughness
        )
    painted = colours.recolour_glb(glb, parts, {k: v for k, v in chosen.items() if k not in looks})
    said = [f"{PART_PREFIX}{part}={look.name}" for part, look in sorted(looks.items())]
    key = colours.key(parts, chosen)
    return materials.with_materials(painted, parts, looks), ";".join([s for s in (key, *said) if s])
