"""sounds workflow and links

Keeps `sounds` separate from the visual `assets` table while giving it the same review workflow (`status`, `preferred`,
`tags`, `created`, `decided`, `sound_decisions`), optional links to a visual asset (`asset_id`), animation `clip`,
duration and origin, plus `sound_requests`. Pre-existing rows in `sounds` were added directly by a person, so they are
backfilled to `status = 'approved'`.

Revision ID: 758a4d10fdef
Revises: e2cefe99c98f
Create Date: 2026-12-25 23:00:56.061674

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "758a4d10fdef"
down_revision: str | Sequence[str] | None = "e2cefe99c98f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "sound_requests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("asset_id", sa.Integer(), nullable=True),
        sa.Column("clip", sa.String(length=80), server_default="", nullable=False),
        sa.Column("tags", sa.String(length=400), server_default="", nullable=False),
        sa.Column("note", sa.String(length=300), server_default="", nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["assets.id"], name=op.f("fk_sound_requests_asset_id_assets"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sound_requests")),
        sqlite_autoincrement=True,
    )
    with op.batch_alter_table("sound_requests", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_sound_requests_asset_id"), ["asset_id"], unique=False)

    op.create_table(
        "sound_decisions",
        sa.Column("sound_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=20), server_default="", nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("note", sa.String(length=500), server_default="", nullable=False),
        sa.Column("actor", sa.String(length=80), server_default="operator", nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["sound_id"], ["sounds.id"], name=op.f("fk_sound_decisions_sound_id_sounds"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sound_decisions")),
    )
    with op.batch_alter_table("sound_decisions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_sound_decisions_sound_id"), ["sound_id"], unique=False)

    with op.batch_alter_table("sounds", schema=None, table_kwargs={"sqlite_autoincrement": True}) as batch_op:
        batch_op.add_column(sa.Column("asset_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("clip", sa.String(length=80), server_default="", nullable=False))
        batch_op.add_column(sa.Column("duration_s", sa.Float(), server_default="0", nullable=False))
        batch_op.add_column(sa.Column("origin", sa.String(length=20), server_default="imported", nullable=False))
        batch_op.add_column(sa.Column("status", sa.String(length=20), server_default="candidate", nullable=False))
        batch_op.add_column(sa.Column("tags", sa.String(length=400), server_default="", nullable=False))
        batch_op.add_column(sa.Column("preferred", sa.Boolean(), server_default="0", nullable=False))
        batch_op.add_column(sa.Column("source_ref", sa.String(length=200), server_default="", nullable=False))
        batch_op.add_column(
            sa.Column("created", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        )
        batch_op.add_column(sa.Column("decided", sa.DateTime(timezone=True), nullable=True))
        batch_op.alter_column(
            "action",
            existing_type=sa.VARCHAR(length=20),
            type_=sa.String(length=60),
            existing_nullable=False,
        )
        batch_op.alter_column(
            "at",
            existing_type=sa.DOUBLE_PRECISION(precision=53),
            server_default="0",
            existing_nullable=False,
        )
        batch_op.drop_constraint(batch_op.f("uq_sounds_use"), type_="unique")
        batch_op.create_index(batch_op.f("ix_sounds_action"), ["action"], unique=False)
        batch_op.create_index(batch_op.f("ix_sounds_asset_id"), ["asset_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_sounds_sha256"), ["sha256"], unique=False)
        batch_op.create_index(batch_op.f("ix_sounds_status"), ["status"], unique=False)
        batch_op.create_foreign_key(
            batch_op.f("fk_sounds_asset_id_assets"), "assets", ["asset_id"], ["id"], ondelete="SET NULL"
        )

    # Existing rows had already been listened to and accepted directly before the review workflow existed.
    op.execute("UPDATE sounds SET status = 'approved'")
    # Remove the temporary backfill default so column metadata matches `AssetRow.created`.
    with op.batch_alter_table("sounds", schema=None, table_kwargs={"sqlite_autoincrement": True}) as batch_op:
        batch_op.alter_column("created", existing_type=sa.DateTime(timezone=True), server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("sounds", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("fk_sounds_asset_id_assets"), type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_sounds_status"))
        batch_op.drop_index(batch_op.f("ix_sounds_sha256"))
        batch_op.drop_index(batch_op.f("ix_sounds_asset_id"))
        batch_op.drop_index(batch_op.f("ix_sounds_action"))
        batch_op.create_unique_constraint(
            batch_op.f("uq_sounds_use"),
            ["concept_id", "action", "at", "sha256"],
            postgresql_nulls_not_distinct=False,
        )
        batch_op.alter_column(
            "at",
            existing_type=sa.DOUBLE_PRECISION(precision=53),
            server_default=None,
            existing_nullable=False,
        )
        batch_op.alter_column(
            "action",
            existing_type=sa.String(length=60),
            type_=sa.VARCHAR(length=20),
            existing_nullable=False,
        )
        batch_op.drop_column("decided")
        batch_op.drop_column("created")
        batch_op.drop_column("source_ref")
        batch_op.drop_column("preferred")
        batch_op.drop_column("tags")
        batch_op.drop_column("status")
        batch_op.drop_column("origin")
        batch_op.drop_column("duration_s")
        batch_op.drop_column("clip")
        batch_op.drop_column("asset_id")

    with op.batch_alter_table("sound_decisions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_sound_decisions_sound_id"))

    op.drop_table("sound_decisions")
    with op.batch_alter_table("sound_requests", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_sound_requests_asset_id"))

    op.drop_table("sound_requests")
