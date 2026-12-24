"""Drawings from code (coded.py) kept in the library: one concept per kind and parameters, filed as a candidate."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import importer, library
from etch.coded import ATTRIBUTION, Drawn, DrawnRequest, detect, draw
from etch.iconsets import refuse_icon_set
from etch.models import Concept, Look, Picture
from etch.specs import PictureSpec, put_picture, save_spec


def switch(db: Session) -> tuple[list[Drawn], dict[str, str]]:
    """File the code drawing of every concept whose name is one ("one o'clock", "ruler", "cube") and whose approved
    pictures are all imported ones (emoji or icons), as a candidate under that name. Approving one does not by itself
    replace the emoji, which is in another look: `concepts.prefer` does that. A concept with any other approved picture is
    someone's choice and is left alone. Returns what was filed, and the names that could not be drawn with why. Running it
    again files nothing twice."""
    origins: dict[str, set[str]] = {}
    for name, origin in db.execute(
        select(Concept.name, Picture.origin)
        .join(Picture, Picture.concept_id == Concept.id)
        .where(Picture.status == "approved")
        .order_by(Concept.name)
    ):
        origins.setdefault(name, set()).add(origin)
    out: list[Drawn] = []
    skipped: dict[str, str] = {}
    for name, seen in origins.items():
        # "diagram:" names are drawings already.
        if seen != {"imported"} or name.startswith("diagram:") or not (req := detect(name)):
            continue
        try:
            out.append(save(db, req, name))
        except ValueError as e:  # a size the renderer refuses ("40 cm ruler") must not stop the rest
            db.rollback()
            skipped[name] = str(e)
    return out, skipped


def save(db: Session, req: DrawnRequest, concept_name: str | None = None) -> Drawn:
    """Draw and file it as a candidate, under its own name or an existing concept's. The same ask again answers with the
    picture already filed."""
    out = draw(req)
    if concept_name:
        out.name = concept_name
    refuse_icon_set(out.look)
    if db.scalar(select(Look.id).where(Look.name == out.look)) is None:
        importer.add_look(db, out.look, out.look.replace("-", " ").capitalize(), "", ATTRIBUTION)
    digest = library.digest(out.svg)
    same = db.scalar(
        select(Picture)
        .join(Concept, Concept.id == Picture.concept_id)
        .where(Concept.name == out.name, Picture.svg_sha256 == digest)
    )
    if same is None:
        canvas = {"drawn": {"kind": req.kind, "params": req.params}}
        spec = PictureSpec(kind="diagram", canvas=canvas, alt=out.alt)
        # The spec carries the drawing's alt text and says it is drawn by code, for an existing concept too.
        record = save_spec(db, out.name, spec, author_model="code", prompt_version="drawn")
        same = put_picture(
            db, out.name, out.look, out.svg, source_ref=f"drawn:{digest[:12]}", spec_version=record.version
        )
        db.commit()
    out.picture_id = same.id
    return out
