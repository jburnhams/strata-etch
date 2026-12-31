"""Approving, without a person, what can be checked. Nothing is rejected here: what does not pass stays a candidate for a
person.

A new picture, 3D model or material look passes when nothing is approved yet for its concept, nobody has decided about it
before, and its checks pass:

- picture: it draws something, and the library check does not say it looks like another thing (no check yet: it waits);
- model: its file is there, no surface is inside out on the full or derived `medium` copy, triangle count stays at or
  below 100k with no micro-detail bloat, and the derived `medium` copy retains global and per-side surface area
  (`solid.health.check` and `solid.health.check_level`). A real product's (`solid/abo.py`) always waits: the owner chose
  to approve those in person;
- material: its sample block draws.

These are checks of soundness, not of taste. Sounds and animations are not approved here: nothing checks them yet.

Moving parts pass when there is nothing to see (no part moves) or when only wheels move and turning them leaves the
drawing's outline whole (`motion.wheels_turn_cleanly`). Swinging, sliding and soft parts are left to a person: no model
tried could tell the good from the bad (strata-models evals `part-motion` and `part-motion-vlm`)."""

import io
import logging
import os
from collections.abc import Callable
from pathlib import Path

import resvg_py
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.clients import models as models_client
from strata_python.contracts import ApiModel
from strata_python.model3d import detail as levels
from strata_python.model3d import gltf

from etch import materials, motion, picmatch
from etch.assets import PICTURES
from etch.models import Concept, MaterialLook, Model, ModelProduct, PartTags, Picture, PictureDecision
from etch.solid import health
from etch.solid import library as solid
from etch.tags import Tags

PREFIX = "auto: "
ACTOR = "auto"
log = logging.getLogger(__name__)


class Passed(ApiModel):
    kind: str
    id: int
    why: str


def why_passes(drawing: str, tags: Tags) -> str:
    """Why this set needs no person, or "" when it does."""
    parts = motion.moving(tags)
    if not parts:
        return "nothing moves"
    if all(p.moves == "wheel" for p in parts) and motion.wheels_turn_cleanly(drawing, tags):
        return "only wheels move, and they turn cleanly"
    return ""


def moving_parts(db: Session, *, only: int | None = None, apply: bool = True) -> list[Passed]:
    """Approve the waiting sets that pass (the newest of each picture; just the set `only`), where no other set of the
    picture has been approved or rejected: a person has had a say there. With `apply` false, only say which would."""
    newest = select(func.max(PartTags.id)).group_by(PartTags.asset_id)
    decided = select(PartTags.asset_id).where(PartTags.status != "candidate")
    query = (
        select(PartTags)
        .where(PartTags.id.in_(newest), PartTags.status == "candidate", PartTags.asset_id.not_in(decided))
        .order_by(PartTags.id)
    )
    if only is not None:
        query = query.where(PartTags.id == only)
    passed: list[Passed] = []
    for row in db.scalars(query).all():
        why = why_passes(db.get_one(Picture, row.asset_id).svg, Tags.model_validate(row.tags))
        if not why:
            continue
        passed.append(Passed(kind="moving parts", id=row.id, why=why))
        if apply:
            row.status, row.note = "approved", PREFIX + why
    if apply:
        db.commit()
    return passed


def _draws(svg: str) -> bool:
    png = resvg_py.svg_to_bytes(svg_string=svg, width=128, height=128)
    return Image.open(io.BytesIO(bytes(png))).convert("RGBA").getchannel("A").getbbox() is not None


def _picture_passes(db: Session, picture: Picture, apply: bool) -> str:
    if not _draws(picture.svg):
        return ""
    check = picmatch.kept(db, picture.id)
    if check is None and apply and picmatch.built(db):  # building and checking both write
        picmatch.build(db)
        picmatch.check(db, picture.id)
        check = picmatch.kept(db, picture.id)
    if check is None or check.verdict == "looks-like-other":
        return ""
    return f"first for its concept; draws, and the library check says {check.verdict}"


def _model_passes(db: Session, model: Model, apply: bool, *, semantic: bool = False) -> str:
    data = Path(solid.glb_path(model.sha256)).read_bytes()
    real_size = bool(getattr(model, "real_size", False))
    findings = health.check(data, real_size=real_size)
    if any(
        getattr(f, "severity", "fail") == "fail" or getattr(f, "check", "") in {"many triangles", "many parts"}
        for f in findings
    ):
        return ""
    concept_id = getattr(model, "concept_id", None)
    said = None
    variant = ""
    if concept_id is not None:
        said = solid.MODELS.of(db.get_one(Concept, concept_id))
        variant = solid.variant_words(getattr(model, "tags", ""))
        if real_size and health.check_scale(
            (model.width, model.height, model.depth), health.expected_size(said, variant), real_size=True
        ):
            return ""
    doc, _ = gltf.split_glb(data)
    med_data: bytes | None = None
    if levels.supported(doc):
        med_path = solid._level_path(model.sha256, "medium")  # pyright: ignore[reportPrivateUsage]
        med_data = Path(med_path).read_bytes() if os.path.isfile(med_path) else levels.lighten(data, "medium")
        if any(f.severity == "fail" for f in health.check_level(data, med_data)):
            return ""
    if any(f.severity == "fail" for f in health.check_render(data, med_data)):
        return ""
    if said is not None:
        if semantic:
            try:
                sem_findings = health.check_semantic(
                    data, said.name, variant=variant, sha256=model.sha256, use_cache=True, write_cache=apply
                )
            except (models_client.Unavailable, models_client.JobFailed, ValueError):
                log.warning(
                    "semantic check unavailable for model %s", getattr(model, "id", model.sha256), exc_info=True
                )
                return ""
            if sem_findings:
                return ""
        elif (cached := health.cached_semantic(model.sha256, said.name, variant)) is not None and any(
            f.severity == "fail" for f in cached
        ):
            return ""
    if semantic and said is not None:
        return "first for its concept; passed geometry, render, medium-level, and semantic checks"
    return "first for its concept; passed geometry, render and medium-level checks"


def _new_assets[A: (Picture, Model)](
    db: Session,
    table: type[A],
    passes: Callable[[Session, A, bool], str],
    approve: Callable[[Session, int], object],
    apply: bool,
) -> list[Passed]:
    kind = "picture" if table is Picture else "model"
    held = set(db.scalars(select(table.concept_id).where(table.status == "approved")))
    decided = select(PictureDecision.asset_id)
    waiting = (
        select(table)
        .where(table.status == "candidate", table.id.not_in(decided), table.id.not_in(select(ModelProduct.asset_id)))
        .order_by(table.id)
    )
    passed: list[Passed] = []
    for row in db.scalars(waiting).all():
        found, concept = row.id, row.concept_id
        if concept in held:
            continue
        try:
            why = passes(db, row, apply)
            if not why:
                continue
            if apply:
                approve(db, found)
        except Exception:  # one broken file or a service that is down must not stop the rest
            log.warning("could not check %s %s", kind, found, exc_info=True)
            db.rollback()
            continue
        held.add(concept)
        passed.append(Passed(kind=kind, id=found, why=why))
    return passed


def material_looks(db: Session, *, apply: bool = True) -> list[Passed]:
    """The first look of a material, when its sample block draws. A look put back to waiting after being approved is
    approved again: reject it to keep it out."""
    held = set(db.scalars(select(MaterialLook.concept_id).where(MaterialLook.status == "approved")))
    waiting = select(MaterialLook).where(MaterialLook.status == "candidate").order_by(MaterialLook.id)
    passed: list[Passed] = []
    for row in db.scalars(waiting).all():
        found, concept, of = row.id, row.concept_id, materials.surfaced(row)
        if concept in held or not materials.can_draw(of):
            continue
        if apply:  # drawing the sample writes its file, so a dry run takes a look that can be drawn as one that will
            db.commit()  # a bake takes long enough for Postgres to drop a connection idle in a transaction
            try:
                materials.draw_swatch(of)
            except Exception:
                log.warning("could not draw material look %s", found, exc_info=True)
                continue
            materials.set_status(db, found, "approved")
        held.add(concept)
        passed.append(Passed(kind="material", id=found, why="first look for its material; its sample draws"))
    return passed


def sweep(db: Session, *, apply: bool = True, semantic: bool = False) -> list[Passed]:
    """Approve everything waiting that passes. With `apply` false, only say what would be, writing nothing: a picture
    with no library check yet is left out, and a material's sample is not drawn."""
    return [
        *_new_assets(db, Picture, _picture_passes, lambda s, i: PICTURES.approve(s, i, "passed checks", ACTOR), apply),
        *_new_assets(
            db,
            Model,
            lambda s, m, a: _model_passes(s, m, a, semantic=semantic),
            lambda s, i: solid.MODELS.approve(s, i, "passed checks", ACTOR),
            apply,
        ),
        *material_looks(db, apply=apply),
        *moving_parts(db, apply=apply),
    ]
