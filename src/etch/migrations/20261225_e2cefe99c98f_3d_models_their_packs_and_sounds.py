"""3D models, their packs and sounds

Models join the assets table with their own columns, so a picture's two (`look_id`, `svg`) stop being required by the
database. SQLite can only say so by rebuilding the table, which is safe here: strata-python runs migrations with
foreign keys off and checks them before committing, so nothing that points at a row is lost.

Revision ID: e2cefe99c98f
Revises: b1a5e7c4d9f2
Create Date: 2026-12-25 21:40:25.731681

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e2cefe99c98f"
down_revision: str | Sequence[str] | None = "b1a5e7c4d9f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "packs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=60), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("author", sa.String(length=120), nullable=False),
        sa.Column("licence", sa.String(length=40), nullable=False),
        sa.Column("home", sa.String(length=300), nullable=False),
        sa.Column("revision", sa.String(length=80), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_packs")),
        sa.UniqueConstraint("slug", name=op.f("uq_packs_slug")),
    )
    op.create_table(
        "sounds",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("concept_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("at", sa.Float(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=300), nullable=False),
        sa.Column("licence", sa.String(length=80), nullable=False),
        sa.ForeignKeyConstraint(["concept_id"], ["concepts.id"], name=op.f("fk_sounds_concept_id_concepts")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sounds")),
        sa.UniqueConstraint("concept_id", "action", "at", "sha256", name="uq_sounds_use"),
    )
    with op.batch_alter_table("sounds", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_sounds_concept_id"), ["concept_id"], unique=False)

    with op.batch_alter_table("assets", schema=None, table_kwargs={"sqlite_autoincrement": True}) as batch_op:
        batch_op.add_column(sa.Column("pack_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("author", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("source", sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column("size_bytes", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("triangles", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("width", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("height", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("depth", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("real_size", sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column("legacy_id", sa.Integer(), nullable=True))
        batch_op.alter_column("look_id", existing_type=sa.INTEGER(), nullable=True)
        batch_op.alter_column("svg", existing_type=sa.TEXT(), nullable=True)
        batch_op.create_index(batch_op.f("ix_assets_pack_id"), ["pack_id"], unique=False)
        batch_op.create_index("uq_models_legacy_id", ["legacy_id"], unique=True)
        batch_op.create_index("uq_models_pack_source_sha", ["pack_id", "source_ref", "sha256"], unique=True)
        batch_op.create_foreign_key(batch_op.f("fk_assets_pack_id_packs"), "packs", ["pack_id"], ["id"])


def downgrade() -> None:
    """Downgrade schema. The models themselves go: a picture's columns cannot be required while they are there."""
    op.execute("DELETE FROM decisions WHERE asset_id IN (SELECT id FROM assets WHERE kind = 'model')")
    op.execute("DELETE FROM assets WHERE kind = 'model'")
    with op.batch_alter_table("assets", schema=None, table_kwargs={"sqlite_autoincrement": True}) as batch_op:
        batch_op.drop_constraint(batch_op.f("fk_assets_pack_id_packs"), type_="foreignkey")
        batch_op.drop_index("uq_models_pack_source_sha")
        batch_op.drop_index("uq_models_legacy_id")
        batch_op.drop_index(batch_op.f("ix_assets_pack_id"))
        batch_op.alter_column("svg", existing_type=sa.TEXT(), nullable=False)
        batch_op.alter_column("look_id", existing_type=sa.INTEGER(), nullable=False)
        batch_op.drop_column("legacy_id")
        batch_op.drop_column("real_size")
        batch_op.drop_column("depth")
        batch_op.drop_column("height")
        batch_op.drop_column("width")
        batch_op.drop_column("triangles")
        batch_op.drop_column("size_bytes")
        batch_op.drop_column("source")
        batch_op.drop_column("author")
        batch_op.drop_column("pack_id")

    with op.batch_alter_table("sounds", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_sounds_concept_id"))

    op.drop_table("sounds")
    op.drop_table("packs")
