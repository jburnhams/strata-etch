"""What a shop says of the real product a model was made from: its measured size and weight, what it is made of, its
colours, and the words it is sold with.

A pack whose models are of real products has a JSON file of these beside its TOML, by file (`tools/amazon_products.py`
writes the one for Amazon Berkeley Objects). They are kept with the model, so an app reads facts somebody measured."""

from pydantic import Field
from strata_python.contracts import ApiModel


class Product(ApiModel):
    """One product. What the shop did not say is empty or null."""

    id: str  # the shop's own number for it
    kind: str = ""  # the shop's word for what it is, as it writes it: "CHAIR"
    title: str = ""
    brand: str = ""
    model_name: str = ""
    model_number: str = ""
    model_year: int | None = None
    # As it stands: how far it goes across, up and from front to back. A shop names its sides in any order, so
    # these are put in the order that fits the model.
    width_m: float | None = None
    height_m: float | None = None
    length_m: float | None = None
    weight_kg: float | None = None
    colours: list[str] = Field(default_factory=list[str])
    colour_codes: list[str] = Field(default_factory=list[str])
    materials: list[str] = Field(default_factory=list[str])
    fabrics: list[str] = Field(default_factory=list[str])
    finishes: list[str] = Field(default_factory=list[str])
    styles: list[str] = Field(default_factory=list[str])
    patterns: list[str] = Field(default_factory=list[str])
    shapes: list[str] = Field(default_factory=list[str])
    keywords: list[str] = Field(default_factory=list[str])
    points: list[str] = Field(default_factory=list[str])  # what the shop says is good about it, a sentence each
    description: str = ""
    categories: list[str] = Field(default_factory=list[str])  # its places in the shop's tree of departments
    shop: str = ""
    country: str = ""
    images: list[str] = Field(default_factory=list[str])  # the data set's ids of its photographs, the main one first
    spin: str = ""  # and of its photographs from all round


class Known(ApiModel):
    """What is known of one file of a pack before it is read."""

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")  # of the file as published: its address does not promise the bytes
    product: Product
