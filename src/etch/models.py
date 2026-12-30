"""The app's records: SQLAlchemy models, migrated by Alembic (`src/etch/migrations/`, declared in `src/etch/strata-db.toml`).

Seventeen tables:
- `looks`: a visual family (`noto`, `lucide`, and future audience variants).
- `concepts`: what a picture shows, as a reference to strata-taxonomy (`words.py`), which holds its names and variants.
- `specs`: versioned, look-independent `PictureSpec` JSON briefs for complex diagrams, maps and scenes.
- `assets`: one immutable asset of a concept; a model is one GLB file (below, `packs` and `sounds`) and a picture is one SVG in a look, optionally linked to a `spec` and carrying normalised `regions`
  (`0..1` polygons/rects/circles for interactive `Hotspots`).
- `packs`: a set of models published together by one maker under one licence (`solid/`).
- `sounds`: a sound a thing makes when it does one of the game actions, for every asset of the thing.
- `physics` and `physics_links`: how a thing behaves when it moves (size, mass, bounce), linked to any number of assets.
- `animations` and `animation_decisions`: one asset moving in a scene, baked once, and what a person made of it.
- `requests`: picture requests by name (and optionally look and structured `spec`).
- `decisions`: append-only review history for assets, with status, note, operator and time. Never invented for old imports.
- `prepare_jobs`: scenes and models waiting to be prepared for a viewer (`solid/ahead.py`).
- `render_jobs`: lamplit pictures waiting to be drawn (`solid/lamplit.py`; strata-python's job queue).
- `drawing_jobs`: a drawing asked of strata-agent for one spec in one look, and what came back (`drawing.py`).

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
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column
from strata_python.assets.referenced import RefRow
from strata_python.assets.store import NOT_NAMES, AssetRow, DecisionRow
from strata_python.clients import taxonomy
from strata_python.db import NAMING_CONVENTION
from strata_python.db.vectors import Vector
from strata_python.tasks.queue import jobs_table

from etch.words import VOCABULARY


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


class Concept(RefRow, Base):
    """What a picture shows: a reference to its entry in strata-taxonomy, which holds everything said about it. The
    properties read that entry, so they cannot be set or queried: find rows by name through `assets`."""

    __tablename__ = "concepts"

    @property
    def said(self) -> taxonomy.Concept:
        return VOCABULARY.get(self.ref)

    @property
    def name(self) -> str:
        return self.said.name

    @property
    def heading(self) -> str:
        return self.said.heading

    @property
    def plural(self) -> str:
        return self.said.plural

    @property
    def category(self) -> str:
        return self.said.category

    @property
    def tags(self) -> str:
        """Its search words, which find it in a search and never answer for it."""
        return " ".join(n.text for n in self.said.names if n.source in NOT_NAMES)

    @property
    def subject_group(self) -> str:
        return self.said.subject_group

    @property
    def kind(self) -> str:
        return self.said.kind

    @property
    def description(self) -> str:
        return self.said.description

    @property
    def variants(self) -> str:
        return self.said.variants

    @property
    def meaning(self) -> str:
        return self.said.meaning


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


class Asset(AssetRow, Base, kw_only=True):
    """One asset of a concept. Whether it is flat or solid is an attribute (`kind`), so what every asset has, approval,
    tags, source and colour parts, is kept once; each kind's class adds what only it has and, queried, gives only its
    own rows. The content never changes (`sha256` names it); only `status` does (`candidate`, `approved`, `rejected`
    or `superseded`) and the time it last changed. Ids grow and are never reused, so the library pages by `after=<id>`:
    hence AUTOINCREMENT on SQLite. `tags` are what sets it apart from the concept's others ("flying side-view")."""

    __tablename__ = "assets"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - SQLAlchemy reads it from the class

    kind: Mapped[str] = mapped_column(String(10), init=False, server_default="picture", index=True)
    concept_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    sha256: Mapped[str] = mapped_column(String(64))
    origin: Mapped[str] = mapped_column(String(20))  # "imported", "seeded", "drawn" or "generated"
    status: Mapped[str] = mapped_column(String(20), default="candidate", index=True)  # as made: no database default
    source_ref: Mapped[str] = mapped_column(String(160), default="")  # where an import came from: "noto:cat"
    # The recolourable parts, when it has any: a list of {id, default, ...}, the same shape for every kind.
    parts: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON(none_as_null=True), default=None)
    # How it moves (`animation.Rig`): its shape for physics and what stays with the light. None: not rigged.
    rig: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True), default=None)

    __mapper_args__ = {"polymorphic_on": "kind"}  # noqa: RUF012 - SQLAlchemy reads it from the class


class Picture(Asset, kw_only=True):
    """An asset that is one SVG, in a look; one is approved per concept, look and set of tags."""

    __mapper_args__ = {"polymorphic_identity": "picture"}  # noqa: RUF012 - SQLAlchemy reads it from the class

    # Every picture has these; the columns take no value in the database only because a model shares the table.
    look_id: Mapped[int] = mapped_column(ForeignKey("looks.id"), index=True, nullable=True)
    svg: Mapped[str] = mapped_column(Text, nullable=True)
    spec_id: Mapped[int | None] = mapped_column(ForeignKey("specs.id", ondelete="SET NULL"), default=None, index=True)
    regions: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, default=None)
    # What it can be seen to show (`specs.Shows`), the facts that are set only. None: nobody has recorded any.
    shows: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True), default=None)


# Here, not in `__table_args__`: `look_id` joins the shared table only when `Picture` is declared. The constraint
# keeps its first name: SQLite can only rename one by rebuilding the table.
_assets = Base.metadata.tables["assets"]
_assets.append_constraint(
    UniqueConstraint(
        _assets.c.concept_id, _assets.c.look_id, _assets.c.source_ref, name="uq_pictures_concept_look_source"
    )
)


class Model(Asset, kw_only=True):
    """An asset that is one GLB file, from a pack. The file (`sha256` names it) and what was measured in it never change;
    one version of a pack's file is in use at a time. The columns take no value in the database only because a picture
    shares the table."""

    __mapper_args__ = {"polymorphic_identity": "model"}  # noqa: RUF012 - SQLAlchemy reads it from the class

    pack_id: Mapped[int] = mapped_column(ForeignKey("packs.id"), index=True, nullable=True)
    author: Mapped[str] = mapped_column(String(120), nullable=True)
    source: Mapped[str] = mapped_column(
        String(300), nullable=True
    )  # a page where a person can check where it came from
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=True)
    triangles: Mapped[int] = mapped_column(Integer, nullable=True)
    # In the file's units, which glTF calls metres; `real_size` says whether the maker meant it.
    width: Mapped[float] = mapped_column(Float, nullable=True)
    height: Mapped[float] = mapped_column(Float, nullable=True)
    depth: Mapped[float] = mapped_column(Float, nullable=True)
    real_size: Mapped[bool] = mapped_column(Boolean, nullable=True)
    # The id strata-threedee gave it, so that a link or an app that holds the old number still finds it.
    legacy_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True)
    # The hash of the file as it came, before its pictures were made smaller; none for a file kept byte for byte.
    came_as: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True)


class ModelProduct(Base):
    """What a model is a real product's: the dataset's facts and every listing of it (`solid/abo.py`)."""

    __tablename__ = "model_products"

    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True)
    source: Mapped[str] = mapped_column(String(20))
    data: Mapped[dict[str, Any]] = mapped_column(JSON)


class Pack(Base):
    """A set of models published together, at the revision last imported."""

    __tablename__ = "packs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    title: Mapped[str] = mapped_column(String(120))
    author: Mapped[str] = mapped_column(String(120))
    licence: Mapped[str] = mapped_column(String(40))  # an SPDX id: "CC0-1.0"
    home: Mapped[str] = mapped_column(String(300))
    revision: Mapped[str] = mapped_column(String(80))


class Sound(AssetRow, Base, kw_only=True):
    """A sound a thing makes for a taxonomy-governed `action` (e.g. "moo", "bounce", "walk", "death"). Kept in its own
    library separate from visual `assets`: a sound applies to a concept and may optionally narrow to one visual `asset`
    (picture or model), an animation `clip`, a timing offset `at`, and `tags` (variants or audio style). Multiple
    approved takes may coexist; `preferred` picks the default for single-sound callers."""

    __tablename__ = "sounds"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - SQLAlchemy reads it from the class

    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"), default=None, index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    clip: Mapped[str] = mapped_column(String(80), default="", server_default="")
    at: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    origin: Mapped[str] = mapped_column(String(20), default="imported", server_default="imported")
    source: Mapped[str] = mapped_column(String(300))  # the model and prompt, or the recording's page and author
    licence: Mapped[str] = mapped_column(String(80))


class SoundDecision(DecisionRow, Base):
    """An append-only audit record of a review decision on a sound."""

    __tablename__ = "sound_decisions"

    asset_id: Mapped[int] = mapped_column("sound_id", ForeignKey("sounds.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(20), default="", server_default="")


class SoundRequest(Base):
    """Someone asked for a sound by concept name and action. State (`answered`, `unapproved`, `open`) is read live."""

    __tablename__ = "sound_requests"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - SQLAlchemy reads it from the class

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    name: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60))
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"), default=None, index=True)
    clip: Mapped[str] = mapped_column(String(80), default="", server_default="")
    tags: Mapped[str] = mapped_column(String(400), default="", server_default="")
    note: Mapped[str] = mapped_column(String(300), default="", server_default="")
    created: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default_factory=lambda: datetime.datetime.now(datetime.UTC)
    )


# Appended like the pictures' constraint: the columns join the table with `Model`.
Index("uq_models_pack_source_sha", _assets.c.pack_id, _assets.c.source_ref, _assets.c.sha256, unique=True)
Index("uq_models_legacy_id", _assets.c.legacy_id, unique=True)


class PictureDecision(DecisionRow, Base):
    """An audit record of an actual review decision. Old approved imports have no invented human decision event."""

    __tablename__ = "decisions"

    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(String(20), default="", server_default="")  # the quick one, `verdicts.Reason`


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


class PictureEmbedding(Base):
    """The CLIP vector of a picture's rendering (`etch check`, picmatch.py). `svg_sha256` is the drawing that was
    rendered, so a vector is never trusted for a different drawing; `model` is the one that made it."""

    __tablename__ = "picture_embeddings"
    __table_args__ = (UniqueConstraint("picture_id", name="uq_picture_embeddings_picture"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    picture_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"))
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
    picture_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"))
    model: Mapped[str] = mapped_column(String(120))
    verdict: Mapped[str] = mapped_column(String(20))
    best_concept_id: Mapped[int | None] = mapped_column(ForeignKey("concepts.id", ondelete="SET NULL"), default=None)
    best_score: Mapped[float | None] = mapped_column(Float, default=None)
    own_score: Mapped[float | None] = mapped_column(Float, default=None)
    own_rank: Mapped[int | None] = mapped_column(Integer, default=None)
    nearest_picture_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"), default=None)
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
    picture_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"), default=None)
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


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


class Physics(Base):
    """How a thing behaves when it moves (`animation.PhysicsBody`). Its own record, not a column, so that every picture
    and model of a thing can share it. A change is a new record: animations keep the values they were baked with."""

    __tablename__ = "physics"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - SQLAlchemy reads it from the class

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    body: Mapped[dict[str, Any]] = mapped_column(JSON)
    created: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default_factory=_now)


class PhysicsLink(Base):
    """An asset behaves as this record says; an asset has at most one."""

    __tablename__ = "physics_links"

    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True)
    physics_id: Mapped[int] = mapped_column(ForeignKey("physics.id", ondelete="CASCADE"), index=True)


class PartTags(Base):
    """Which elements of one picture move and how (`tags.Tags`), proposed and then approved or not. `pieces` is the version
    of the rule that numbered the elements."""

    __tablename__ = "part_tags"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - SQLAlchemy reads it from the class

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    tags: Mapped[dict[str, Any]] = mapped_column(JSON)
    pieces: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="candidate", index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default_factory=_now)


class Animation(Base):
    """One asset moving in a scene. Everything needed to draw it again is kept: the scene, the physics and rig it was
    baked with, and the baked motion, so later changes to either leave it as it was approved."""

    __tablename__ = "animations"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - SQLAlchemy reads it from the class

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    scene: Mapped[dict[str, Any]] = mapped_column(JSON)
    physics: Mapped[dict[str, Any]] = mapped_column(JSON)
    rig: Mapped[dict[str, Any]] = mapped_column(JSON)
    motion: Mapped[dict[str, Any]] = mapped_column(JSON)
    engine: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="candidate", index=True)
    created: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default_factory=_now)


class AnimationDecision(Base):
    """An audit record of a person's review of an animation."""

    __tablename__ = "animation_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    animation_id: Mapped[int] = mapped_column(ForeignKey("animations.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(500), default="")
    created: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default_factory=_now)


class MaterialLook(Base):
    __tablename__ = "material_looks"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - SQLAlchemy reads it from the class

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    concept_id: Mapped[int] = mapped_column(Integer, index=True)  # strata-taxonomy's
    colour: Mapped[str] = mapped_column(String(7))
    metallic: Mapped[float] = mapped_column(Float)
    roughness: Mapped[float] = mapped_column(Float)
    recipe: Mapped[str | None] = mapped_column(String(100), default=None)  # a shader preset (`textures`)
    status: Mapped[str] = mapped_column(String(20), default="candidate")
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), init=False
    )


# Pictures waiting to be drawn outside a request (`solid/looks.py`); the queue's own table.
RENDER_JOBS = jobs_table(Base.metadata, "render_jobs")
# Scenes and models waiting to be prepared for a viewer (`solid/ahead.py`); apart, so it never holds a restart back.
PREPARE_JOBS = jobs_table(Base.metadata, "prepare_jobs")
