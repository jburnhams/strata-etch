"""Drawings from code (coded.py) kept in the library: one concept per kind and parameters, filed as a candidate."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import importer, library
from etch.coded import ATTRIBUTION, Drawn, DrawnRequest, detect, draw
from etch.iconsets import refuse_icon_set
from etch.models import Concept, Look, Picture
from etch.specs import PictureSpec, put_picture, save_spec


def switch(db: Session) -> list[Drawn]:
    """File the code drawing of every concept whose name is one ("one o'clock", "ruler", "cube"), as a candidate under
    that name, so approving it replaces the imported emoji. Running it again files nothing twice."""
    out: list[Drawn] = []
    for name in db.scalars(select(Concept.name).order_by(Concept.name)).all():
        # "diagram:" names are drawings already.
        if not name.startswith("diagram:") and (req := detect(name)):
            out.append(save(db, req, name))
    return out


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
        # An existing concept keeps its own spec: the drawing is one more picture of it.
        version = None
        if concept_name is None:
            version = save_spec(db, out.name, spec, author_model="code", prompt_version="drawn").version
        same = put_picture(db, out.name, out.look, out.svg, source_ref=f"drawn:{digest[:12]}", spec_version=version)
        db.commit()
    out.picture_id = same.id
    return out
