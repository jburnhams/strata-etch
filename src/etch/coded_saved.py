"""Drawings from code (coded.py) kept in the library: one concept per kind and parameters, filed as a candidate."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import importer, library
from etch.coded import Drawn, DrawnRequest, draw
from etch.iconsets import refuse_icon_set
from etch.models import Concept, Look, Picture
from etch.specs import PictureSpec, put_picture, save_spec

ATTRIBUTION = "Drawn by Etch from strata-react."


def save(db: Session, req: DrawnRequest) -> Drawn:
    """Draw and file it as a candidate. The same ask again answers with the picture already filed."""
    out = draw(req)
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
        record = save_spec(db, out.name, spec, author_model="code", prompt_version="drawn")
        same = put_picture(
            db, out.name, out.look, out.svg, source_ref=f"drawn:{digest[:12]}", spec_version=record.version
        )
        db.commit()
    out.picture_id = same.id
    return out
