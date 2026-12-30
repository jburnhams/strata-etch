"""The real product a model is of, as kept beside it. `abo.py` writes it; this is apart so that the library can read it
without the importer, which needs the library."""

from typing import Any

from pydantic import Field
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch.models import ModelProduct


class Product(ApiModel):
    """One product: its model's file and everything the dataset says of it."""

    item_id: str
    path: str  # under 3dmodels/original/
    thing: str
    category: str
    variant: str = ""  # what a list chose to call this one of its thing
    name: str  # its English name, else its first
    brand: str
    materials: list[str]
    colour: str
    fabrics: list[str] = Field(default_factory=list[str])
    finishes: list[str] = Field(default_factory=list[str])
    styles: list[str] = Field(default_factory=list[str])
    patterns: list[str] = Field(default_factory=list[str])
    shapes: list[str] = Field(default_factory=list[str])
    keywords: list[str] = Field(default_factory=list[str])
    points: list[str] = Field(default_factory=list[str])  # what the shop says is good about it, a sentence each
    # As it stands: across, up, front to back. A shop names its sides in any order, so these are put in the order that
    # fits the model (inches and pounds converted); the model's own size is measured apart.
    width_m: float | None
    height_m: float | None
    length_m: float | None
    mass_kg: float | None  # of one piece
    pieces: int | None = None  # how many the shop's weight is for, where a list said
    listings: list[dict[str, Any]]  # every marketplace's listing, as published
    model_facts: dict[str, str]  # its row of 3dmodels.csv: meshes, textures, vertices, extent


def of_model(db: Session, model_id: int) -> Product | None:
    row = db.get(ModelProduct, model_id)
    return Product.model_validate(row.data) if row else None
