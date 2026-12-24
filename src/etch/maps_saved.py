"""Drawn maps kept in the library: one concept per area ("map:europe"), each choice of labels a tagged variant of it
with its own name ("map:europe (capitals, seas)"), filed as a candidate for a person to approve."""

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch import importer, library, mapdraw
from etch.geo import MapRequest
from etch.iconsets import refuse_icon_set
from etch.models import Concept, ConceptAlias, Look, Picture
from etch.specs import MERGED, PictureSpec, put_picture, save_spec

DEFAULT_LOOK = "child-vivid"  # not the `default_look` setting: that may be an icon set's, where maps cannot be filed


class SavedMap(ApiModel):
    name: str
    picture_id: int
    map: mapdraw.MapOut


def draw(db: Session, req: MapRequest) -> mapdraw.MapOut:
    look = req.look or DEFAULT_LOOK
    return mapdraw.draw(req, look, lambda name: library.svg_by_name(db, name, look)[0])


def variant(req: MapRequest) -> list[str]:
    """The tags that set this map apart from the area's blank one."""
    tags = [t for t, on in (("countries", req.countries), ("seas", req.seas), ("capitals", req.capitals)) if on]
    tags += ["cities"] if req.cities else []
    tags += ["continents"] if req.by == "continents" else []
    tags += ["globe"] if req.view == "globe" else []
    tags += [f"label-{mapdraw.slug(n).replace('_', '-')}" for n in req.names]
    tags += [f"highlight-{mapdraw.slug(n).replace('_', '-')}" for n in req.highlight]
    tags += ["click-seas"] if req.click_seas else []
    tags += ["click-cities"] if req.click_capitals or req.click_cities else []
    tags += ["markers"] if req.markers else []
    return tags


def save(db: Session, req: MapRequest) -> SavedMap:
    """Draw and file it. The same request again answers with the picture already filed."""
    out = draw(db, req)
    refuse_icon_set(out.look)
    if db.scalar(select(Look.id).where(Look.name == out.look)) is None:
        if out.look not in mapdraw.STYLES:
            raise KeyError(f"There is no look called {out.look!r}.")
        importer.add_look(db, out.look, out.look.replace("-", " ").capitalize(), "", mapdraw.ATTRIBUTION)
    concept_name, tags = f"map:{out.area}", variant(req)
    name = f"{concept_name} ({', '.join(tags)})" if tags else concept_name
    if len(name) > 120:
        raise ValueError("That is too many labels or highlights to file as one map; draw it without saving.")
    digest = library.digest(out.svg)
    same = db.scalar(
        select(Picture)
        .join(Concept, Concept.id == Picture.concept_id)
        .where(Concept.name == concept_name, Picture.svg_sha256 == digest)
    )
    if same is not None:
        return SavedMap(name=name, picture_id=same.id, map=out)
    spec = PictureSpec(
        kind="map",
        labels=[x.name for x in out.labels],
        forbidden=[] if out.labels else [r.label for r in out.regions][:40],
        canvas={"aspect": out.width / out.height, "geography": req.model_dump(mode="json", exclude_defaults=True)},
        alt=out.alt,
    )
    record = save_spec(db, concept_name, spec, author_model="code", prompt_version="geography")
    picture = put_picture(
        db,
        concept_name,
        out.look,
        out.svg,
        source_ref=f"map:{digest[:12]}",
        regions=out.regions or None,
        spec_version=record.version,
    )
    picture.tags = " ".join(sorted(tags))
    if tags:
        have = db.scalar(
            select(ConceptAlias).where(ConceptAlias.concept_id == picture.concept_id, ConceptAlias.text == name)
        )
        if have is None:
            db.add(ConceptAlias(concept_id=picture.concept_id, text=name, source=MERGED, tags=picture.tags))
    db.commit()
    return SavedMap(name=name, picture_id=picture.id, map=out)
