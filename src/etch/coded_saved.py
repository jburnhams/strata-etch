"""Drawings from code (coded.py) kept in the library: one concept per kind and parameters, filed as a candidate."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from etch import importer, library
from etch.assets import concept_ids
from etch.coded import ATTRIBUTION, Drawn, DrawnRequest, detect, draw
from etch.iconsets import refuse_icon_set
from etch.models import Concept, Look, Picture
from etch.specs import PictureSpec, described, put_picture, save_spec


def switch(db: Session) -> tuple[list[Drawn], dict[str, str]]:
    """File the code drawing of every concept whose name is one ("one o'clock", "ruler", "cube") and whose approved
    pictures are all imported ones (emoji or icons), as a candidate under that name. Approving one does not by itself
    replace the emoji, which is in another look: `concepts.prefer` does that. A concept with any other approved picture is
    someone's choice and is left alone, and so is a brief that asks for more than the name (labels, elements), which a
    code drawing would replace as the latest. A code drawing already approved but with nothing preferred is a run that
    stopped half way, so it is taken up again. Returns what was filed, and the names that could not be drawn with why. Running it
    again files nothing twice."""
    origins: dict[str, set[str]] = {}
    chosen: set[str] = set()
    held = db.execute(
        select(Concept, Picture.origin, Picture.source_ref, Picture.preferred)
        .join(Picture, Picture.concept_id == Concept.id)
        .where(Picture.status == "approved")
    ).all()
    # A concept's name is strata-taxonomy's, so it is ordered here.
    for concept, origin, source_ref, preferred in sorted(held, key=lambda r: r[0].name):
        name = concept.name
        drawn = (source_ref or "").startswith("drawn:")
        origins.setdefault(name, set()).add("drawn" if drawn else origin)
        if preferred:
            chosen.add(name)
    out: list[Drawn] = []
    skipped: dict[str, str] = {}
    for name, seen in origins.items():
        # "diagram:" names are drawings already.
        resumed = seen == {"imported", "drawn"} and name not in chosen
        if not (seen == {"imported"} or resumed) or name.startswith("diagram:") or not (req := detect(name)):
            continue
        if described(db, name):
            skipped[name] = "its brief asks for more than the name"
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
        select(Picture).where(Picture.concept_id.in_(concept_ids(db, out.name)), Picture.svg_sha256 == digest)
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
