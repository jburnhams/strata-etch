"""The app's records: SQLAlchemy models, migrated by Alembic (`src/etch/migrations/`, declared in `src/etch/strata-db.toml`).

Five tables, the first slice of docs/design.md §5: `looks` (a visual family: `noto`, `lucide`; the audience variants of
the design come later), `concepts` (what a picture shows: the name people ask for, its plural, category and tags),
`pictures` (one SVG of a concept in a look, with where it came from and whether it is approved) and `requests` (what
someone asked for). `concept_embeddings` holds the text vector of each concept (matching by meaning, `embeddings.py`). Not here yet: specs,
aliases, picture embeddings and jobs (they arrive with generation and the taxonomy).

Each model change comes with a reviewed revision: `uv run strata-db revision -m "..."` writes it from the difference
between these models and the migrations (a rename reads as drop + add, so read it), and `uv run strata-db check` (CI)
fails when they disagree. Models stay portable (generic types) so the same code runs on the local SQLite fallback and on
the shared Postgres; see strata-python's README, "Database"."""

import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, MetaData, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column
from strata_python.db import NAMING_CONVENTION
from strata_python.db.vectors import Vector


class Base(MappedAsDataclass, DeclarativeBase):
    # Written out rather than `make_base()`: ty refuses a function's result as a base class. The shared naming convention
    # gives every constraint the same name on every app and engine, so migrations never drift on a name.
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Look(Base):
    """A visual family of pictures. Today the two icon sets flashtap uses; later the audience variants Etch draws itself."""

    __tablename__ = "looks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    name: Mapped[str] = mapped_column(String(40), unique=True)  # the short word a request and a URL use: "noto"
    title: Mapped[str] = mapped_column(String(120))  # what a person reads: "Noto colour emoji"
    licence: Mapped[str] = mapped_column(String(120), default="")
    attribution: Mapped[str] = mapped_column(String(300), default="")


class Concept(Base):
    """What a picture shows. `name` is what is asked for ("cat"); a concept's pictures are its looks. `tags` is
    space-separated lower-case words, searched with `name` and `plural`; real aliases come with the taxonomy."""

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


class Picture(Base):
    """One SVG of a concept in a look. The drawn content (`svg`, `svg_sha256`) never changes; only `status` does
    (`candidate` or `approved`, the design's review step) and the time it last changed. Ids grow and are never reused,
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
