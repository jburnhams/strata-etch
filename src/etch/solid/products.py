"""The real product a model is of, as kept beside it. `abo.py` writes it; this is apart so that the library can read it
without the importer, which needs the library."""

from typing import Any

from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch.models import ModelProduct


class Product(ApiModel):
    """One product: its model's file and everything the dataset says of it."""

    item_id: str
    path: str  # under 3dmodels/original/
    thing: str
    category: str
    name: str  # its English name, else its first
    brand: str
    materials: list[str]
    colour: str
    width_m: float | None  # as the listing says (inches and pounds converted); the model's own size is measured
    height_m: float | None
    length_m: float | None
    mass_kg: float | None
    listings: list[dict[str, Any]]  # every marketplace's listing, as published
    model_facts: dict[str, str]  # its row of 3dmodels.csv: meshes, textures, vertices, extent


def of_model(db: Session, model_id: int) -> Product | None:
    row = db.get(ModelProduct, model_id)
    return Product.model_validate(row.data) if row else None
