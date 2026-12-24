"""The app's records: SQLAlchemy models, migrated by Alembic (`src/etch/migrations/`, declared in `src/etch/strata-db.toml`).

Nine tables:
- `looks`: a visual family (`noto`, `lucide`, and future audience variants).
- `concepts`: what a picture shows (`name`, `plural`, `category`, `tags`, taxonomy `heading`/`subject_group`/`taxonomy_version`,
  and `kind`: `illustration`, `diagram` or `map`).
- `aliases`: alternate lookup names for a concept (`taxonomy` or `proposed`).
- `specs`: versioned, look-independent `PictureSpec` JSON briefs for complex diagrams, maps and scenes.
- `pictures`: one immutable SVG of a concept in a look, optionally linked to a `spec` and carrying normalised `regions`
  (`0..1` polygons/rects/circles for interactive `Hotspots`).
- `requests`: picture requests by name (and optionally look and structured `spec`).
- `decisions`: append-only review history for pictures, with status, note, operator and time. Never invented for old imports.
- `drawing_jobs`: a drawing asked of strata-agent for one spec in one look, and what came back (`drawing.py`).
- `concept_embeddings`: text vector of each concept (matching by meaning, `embeddings.py`).

Each model change comes with a reviewed revision: `uv run strata-db revision -m "..."` writes it from the difference
between these models and the migrations (a rename reads as drop + add, so read it), and `uv run strata-db check` (CI)
fails when they disagree. Models stay portable (generic types) so the same code runs on the local SQLite fallback and on
the shared Postgres; see strata-python's README, "Database"."""

import datetime
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column
from strata_python.db import NAMING_CONVENTION
from strata_python.db.vectors import Vector


class Base(MappedAsDataclass, DeclarativeBase):
    # Written out rather than `make_base()`: ty refuses a function's result as a base class. The shared naming convention
    # gives every constraint the same name on every app and engine, so migrations never drift on a name.
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        dict[str, Any]: JSON,
        list[dict[str, Any]]: JSON,
    }


class Look(Base):
    """A visual family of pictures. Today the two icon sets flashtap uses; later the audience variants Etch draws itself."""

    __tablename__ = "looks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    name: Mapped[str] = mapped_column(String(40), unique=True)  # the short word a request and a URL use: "noto"
    title: Mapped[str] = mapped_column(String(120))  # what a person reads: "Noto colour emoji"
    licence: Mapped[str] = mapped_column(String(120), default="")
    attribution: Mapped[str] = mapped_column(String(300), default="")


class Concept(Base):
    """What a picture shows. `name` is what is asked for ("cat", or prefixed "map:uk-countries"); a concept's pictures
    are its looks. `tags` is space-separated lower-case words, searched with `name`, `heading` and `plural` in
    `library.search`; by-name lookups and requests resolve `heading`, `name`, `plural` and `ConceptAlias` rows."""

    __tablename__ = "concepts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    plural: Mapped[str] = mapped_column(String(120), default="")
    category: Mapped[str] = mapped_column(String(60), default="")
    tags: Mapped[str] = mapped_column(Text, default="")
    # From the taxonomy (`etch taxonomy load`, taxonomy.py): empty until a file has been loaded. `heading` is the
    # taxonomy's word for the concept, qualified where a name has two senses ("bat (animal)"); `name` stays what
    # an import or a request used, so nothing that already resolves stops resolving.
    heading: Mapped[str] = mapped_column(String(160), default="", server_default="")
    subject_group: Mapped[str] = mapped_column(String(40), default="", server_default="", index=True)
    taxonomy_version: Mapped[str] = mapped_column(String(40), default="", server_default="")
    kind: Mapped[str] = mapped_column(String(20), default="illustration", server_default="illustration", index=True)
    # One plain sentence on what a picture of it shows, written by a model (`etch describe`); empty until then. It is
    # part of the text that is embedded for matching names (strata-models' picture-match eval matched on it).
    description: Mapped[str] = mapped_column(String(400), default="", server_default="")
    # The variants its pictures should cover, from the taxonomy: "cut: whole sliced" (`specs.parse_variants`). The first
    # value is what a plain request means; a value is matched by a picture with that tag, and may have none.
    variants: Mapped[str] = mapped_column(String(400), default="", server_default="")
    # What it shows, as an id in Open English WordNet ("oewn-02141851-n"), when that fits exactly; from strata-taxonomy.
    # Other apps' words and models of the same thing carry the same id.
    meaning: Mapped[str] = mapped_column(String(40), default="", server_default="", index=True)


class ConceptAlias(Base):
    """Another word for a concept: a name that resolves to it, from the taxonomy (`source="taxonomy"`, or `"word"`, an
    everyday word that means it), a merge (`merged`) or a caller (`proposed`); or a search word that does not
    (`specs.NOT_NAMES`)."""

    __tablename__ = "aliases"
    __table_args__ = (UniqueConstraint("concept_id", "text", name="uq_aliases_concept_text"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    concept_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(String(120), index=True)
    source: Mapped[str] = mapped_column(String(20))
    request_ref: Mapped[str] = mapped_column(String(120), default="", server_default="")
    # On a `merged` name: the tags of the pictures it meant ("cat face" is cat, tagged face), so it still finds them.
    tags: Mapped[str] = mapped_column(String(400), default="", server_default="")


class PictureSpecRecord(Base):
    """One immutable version of a look-independent `PictureSpec` brief for a concept (diagrams, maps, scenes)."""

    __tablename__ = "specs"
    __table_args__ = (
        UniqueConstraint("concept_id", "version", name="uq_specs_concept_version"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    concept_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    body: Mapped[dict[str, Any]] = mapped_column(JSON)
    author_model: Mapped[str] = mapped_column(String(120), default="", server_default="")
    prompt_version: Mapped[str] = mapped_column(String(40), default="", server_default="")
    created: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default_factory=lambda: datetime.datetime.now(datetime.UTC)
    )


class Picture(Base):
    """One SVG of a concept in a look. The drawn content (`svg`, `svg_sha256`) never changes; only `status` does
    (`candidate`, `approved`, `rejected` or `superseded`) and the time it last changed. Ids grow and are never reused,
    so the library pages by `after=<id>`: hence AUTOINCREMENT on SQLite."""

    __tablename__ = "pictures"
    __table_args__ = (
        UniqueConstraint("concept_id", "look_id", "source_ref", name="uq_pictures_concept_look_source"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    concept_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    look_id: Mapped[int] = mapped_column(ForeignKey("looks.id"), index=True)
    svg: Mapped[str] = mapped_column(Text)
    svg_sha256: Mapped[str] = mapped_column(String(64))
    origin: Mapped[str] = mapped_column(String(20))  # "imported" now; "generated" with the drawing step
    source_ref: Mapped[str] = mapped_column(String(160), default="")  # where an import came from: "noto:cat"
    status: Mapped[str] = mapped_column(String(20), default="candidate", index=True)
    created: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default_factory=lambda: datetime.datetime.now(datetime.UTC)
    )
    decided: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    spec_id: Mapped[int | None] = mapped_column(ForeignKey("specs.id", ondelete="SET NULL"), default=None, index=True)
    regions: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, default=None)
    # What sets this picture apart from the concept's others ("flying side-view"): sorted, spaces between. One approved
    # picture per concept, look and set of tags.
    tags: Mapped[str] = mapped_column(String(400), default="", server_default="")
    # The concept's picture when a request names no look; at most one per concept, always an approved one.
    preferred: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class PictureDecision(Base):
    """An audit record of an actual review decision. Old approved imports have no invented human decision event."""

    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    picture_id: Mapped[int] = mapped_column(ForeignKey("pictures.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(500), default="", server_default="")
    actor: Mapped[str] = mapped_column(String(80), default="operator", server_default="operator")
    reason: Mapped[str] = mapped_column(String(20), default="", server_default="")  # the quick one, `verdicts.Reason`
    created: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default_factory=lambda: datetime.datetime.now(datetime.UTC)
    )


class PictureRequest(Base):
    """Someone asked for a picture. Only the ask is kept: whether it is answered is read from the library each time, so
    approving a picture turns the requests for it into answered ones with nothing to update."""

    __tablename__ = "requests"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - SQLAlchemy reads it from the class

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    name: Mapped[str] = mapped_column(String(120))
    audience: Mapped[str | None] = mapped_column(
        String(40), default=None
    )  # a look's name, or none for the default look
    note: Mapped[str] = mapped_column(String(300), default="")
    created: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default_factory=lambda: datetime.datetime.now(datetime.UTC)
    )
    spec: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)


class ConceptEmbedding(Base):
    """The vector of a concept's text, for finding it by meaning (docs/design.md §4, §5). `text` is what was embedded, kept
    so a concept whose words changed is found stale without calling the model; `model` is the one that made the vector,
    because vectors of two models are not comparable and a query must be made by the model of the rows it searches.
    The column has no fixed dimension (the model decides it, and a model change replaces the rows); with a few
    thousand concepts Postgres scans them in the database without the HNSW index, which needs a dimension."""

    __tablename__ = "concept_embeddings"
    __table_args__ = (UniqueConstraint("concept_id", name="uq_concept_embeddings_concept"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    concept_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"))
    model: Mapped[str] = mapped_column(String(120), index=True)
    text: Mapped[str] = mapped_column(Text)
    vector: Mapped[list[float]] = mapped_column(Vector())


class PictureEmbedding(Base):
    """The CLIP vector of a picture's rendering (`etch check`, picmatch.py). `svg_sha256` is the drawing that was
    rendered, so a vector is never trusted for a different drawing; `model` is the one that made it."""

    __tablename__ = "picture_embeddings"
    __table_args__ = (UniqueConstraint("picture_id", name="uq_picture_embeddings_picture"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    picture_id: Mapped[int] = mapped_column(ForeignKey("pictures.id", ondelete="CASCADE"))
    model: Mapped[str] = mapped_column(String(120))
    svg_sha256: Mapped[str] = mapped_column(String(64))
    vector: Mapped[list[float]] = mapped_column(Vector())


class ConceptClipText(Base):
    """The CLIP text vector of a concept's description, the text half of picture matching (picmatch.py)."""

    __tablename__ = "concept_clip_texts"
    __table_args__ = (UniqueConstraint("concept_id", name="uq_concept_clip_texts_concept"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    concept_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"))
    model: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text)
    vector: Mapped[list[float]] = mapped_column(Vector())


class PictureCheck(Base):
    """What matching the picture against the library found, kept for review: the concept it matched best and how well
    (`best_*`), how well it matched its own concept (`own_score`, `own_rank`; none when the concept has no other
    picture to compare with), the closest other picture of its own concept, and the `verdict`: `matches`,
    `looks-like-other` or `unclear`. Nothing here changes a picture's status; a person still decides."""

    __tablename__ = "picture_checks"
    __table_args__ = (UniqueConstraint("picture_id", name="uq_picture_checks_picture"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    picture_id: Mapped[int] = mapped_column(ForeignKey("pictures.id", ondelete="CASCADE"))
    model: Mapped[str] = mapped_column(String(120))
    verdict: Mapped[str] = mapped_column(String(20))
    best_concept_id: Mapped[int | None] = mapped_column(ForeignKey("concepts.id", ondelete="SET NULL"), default=None)
    best_score: Mapped[float | None] = mapped_column(Float, default=None)
    own_score: Mapped[float | None] = mapped_column(Float, default=None)
    own_rank: Mapped[int | None] = mapped_column(Integer, default=None)
    nearest_picture_id: Mapped[int | None] = mapped_column(ForeignKey("pictures.id", ondelete="SET NULL"), default=None)
    nearest_similarity: Mapped[float | None] = mapped_column(Float, default=None)
    checked: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default_factory=lambda: datetime.datetime.now(datetime.UTC)
    )


class DrawingJob(Base):
    """A drawing asked of strata-agent: one spec version of a concept, in one look. Etch owns the job and the picture;
    strata-agent owns the run (`remote_id`). `status` is `submitted`, `running`, `failed`, `cancelled` or `stored` (the
    drawing came back, was kept as a `candidate` picture and handed back as consumed). Nothing drawn is ever live until a
    person approves it."""

    __tablename__ = "drawing_jobs"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - SQLAlchemy reads it from the class

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    concept_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    spec_id: Mapped[int] = mapped_column(ForeignKey("specs.id", ondelete="CASCADE"), index=True)
    look_id: Mapped[int] = mapped_column(ForeignKey("looks.id"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True)
    author_model: Mapped[str] = mapped_column(String(120))
    judge_model: Mapped[str] = mapped_column(String(120))
    remote_id: Mapped[str] = mapped_column(String(80), default="", server_default="")
    status: Mapped[str] = mapped_column(String(20), default="submitted", server_default="submitted", index=True)
    failure: Mapped[str] = mapped_column(String(400), default="", server_default="")
    picture_id: Mapped[int | None] = mapped_column(ForeignKey("pictures.id", ondelete="SET NULL"), default=None)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    max_cost_usd: Mapped[float] = mapped_column(
        Float, default=0.0, server_default="0"
    )  # the ceiling asked for; 0 is free
    agent_run_id: Mapped[int | None] = mapped_column(Integer, default=None)  # strata-agent's run page for this drawing
    created: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default_factory=lambda: datetime.datetime.now(datetime.UTC)
    )
    updated: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default_factory=lambda: datetime.datetime.now(datetime.UTC)
    )


class DrawingVerdict(Base):
    """What strata-agent is to be told of a decision on its drawing. The decision itself stays as it was made; this row
    is the delivery. `state` is `waiting`, `sent`, `refused` (`answer` says why) or `replaced` (a newer decision on the
    same drawing went instead)."""

    __tablename__ = "drawing_verdicts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    decision_id: Mapped[int] = mapped_column(ForeignKey("decisions.id", ondelete="CASCADE"), unique=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("drawing_jobs.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(20), default="waiting", server_default="waiting", index=True)
    answer: Mapped[str] = mapped_column(String(400), default="", server_default="")
    updated: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default_factory=lambda: datetime.datetime.now(datetime.UTC)
    )
