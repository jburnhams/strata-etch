"""Pictures in other colours: a picture's parts (`strata_python.colours`), answering a request for colours, and finding
what is or could be a colour. The stored drawing never changes; a coloured one is painted when asked for.

A request is already structured (a main colour and colours for named parts); reading words into one is
strata-taxonomy's. So is the list of colour words, which it does not serve yet: `NAMES` stands in until it does."""

from collections.abc import Collection, Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session, defer
from strata_python import colours
from strata_python.contracts import ApiModel

from etch.models import Concept, Picture

# Temporary, for the colours `specs.Colour` names: replace with strata-taxonomy's list once it serves one.
NAMES = {
    "red": "#d32f2f",
    "orange": "#f57c00",
    "yellow": "#fbc02d",
    "green": "#388e3c",
    "blue": "#1565c0",
    "purple": "#7b1fa2",
    "pink": "#f06292",
    "brown": "#6d4c41",
    "black": "#212121",
    "white": "#fafafa",
    "grey": "#9e9e9e",
    "gray": "#9e9e9e",
    "silver": "#b8bec6",
    "gold": "#f2bc1a",
}

PART_PREFIX = "colour."


class Coloured(ApiModel):
    """A concept that is or can be the colour asked, and the picture to ask for it."""

    concept_id: int  # strata-taxonomy's
    picture_id: int
    value: str  # ask for this value; unused when `as_drawn`
    part: str  # "" when the picture has no parts and its colour is only recorded
    as_drawn: bool


def request(params: Mapping[str, str]) -> colours.ColourRequest:
    """`?colour=red&colour.buttons=green` as a request."""
    return colours.ColourRequest(
        main=params.get("colour"),
        parts={k[len(PART_PREFIX) :]: v for k, v in params.items() if k.startswith(PART_PREFIX)},
    )


def parts_of(p: Picture) -> list[colours.Part]:
    return [colours.Part.model_validate(part) for part in p.parts or []]


def paint(p: Picture, asked: colours.ColourRequest) -> tuple[str, str]:
    """The picture's SVG as asked, and one spelling of the choice ("" as drawn). `ColourError` (a 400) says what each
    part allows."""
    parts = parts_of(p)
    chosen = colours.resolve(parts, asked.asked(), NAMES)
    return colours.recolour_svg(p.svg, parts, chosen), colours.key(parts, chosen)


def can(p: Picture, asked: colours.ColourRequest) -> bool:
    try:
        colours.resolve(parts_of(p), asked.asked(), NAMES)
    except colours.ColourError:
        return False
    return True


def _offer(p: Picture, colour: str, part: str | None) -> tuple[str, str, bool] | None:
    parts = parts_of(p)
    if parts:
        offer = colours.offers(parts, colour, NAMES, part)
        return (offer.part, offer.value, offer.as_drawn) if offer else None
    # No parts: only the colour a person recorded for the picture can be matched.
    word = " ".join(colour.casefold().split()).replace("gray", "grey")
    recorded = (p.shows or {}).get("colour")
    return ("", NAMES.get(word, ""), True) if part is None and recorded == word else None


def offering(
    db: Session, colour: str, concept_ids: Collection[int] | None = None, part: str | None = None
) -> list[Coloured]:
    """One approved picture for each concept that is or could be `colour` (a name or a `#` value), of `concept_ids`
    (strata-taxonomy's) or of all. A picture already that colour wins over one repainted, then the newest."""
    if not colour.startswith("#") and colour.casefold().strip() not in NAMES:
        raise ValueError(f"{colour!r} is not a known colour; use one of {', '.join(NAMES)} or a # value.")
    if colour.startswith("#"):
        colour = colours.hex_value(colour)
    rows = db.execute(
        select(Picture, Concept)
        .join(Concept, Picture.concept_id == Concept.id)
        .where(Picture.status == "approved")
        .options(defer(Picture.svg))
    )
    best: dict[int, Coloured] = {}
    for p, c in rows:
        concept = c.said.id
        if concept_ids is not None and not {concept, *c.said.merged} & set(concept_ids):
            continue
        offer = _offer(p, colour, part)
        if offer is None:
            continue
        found = Coloured(concept_id=concept, picture_id=p.id, part=offer[0], value=offer[1], as_drawn=offer[2])
        held = best.get(concept)
        if held is None or (found.as_drawn, found.picture_id) > (held.as_drawn, held.picture_id):
            best[concept] = found
    return [best[k] for k in sorted(best)]


def set_parts(db: Session, picture_id: int, parts: list[colours.Part]) -> list[colours.Part]:
    """Declare what can be recoloured in a picture (none clears it), refusing parts that do not fit its drawing."""
    p = db.get(Picture, picture_id)
    if p is None:
        raise KeyError(f"There is no picture {picture_id}.")
    colours.check_parts(parts)
    # A repaint checks that every shade and shape named is in the file.
    trial = {part.id: "#010203" if part.default != "#010203" else "#030201" for part in parts}
    colours.recolour_svg(p.svg, parts, trial)
    p.parts = [part.model_dump(mode="json", exclude_defaults=True) for part in parts] or None
    db.commit()
    return parts
