"""part tags

Revision ID: b7c41a9d2e10
Revises: e2ac766e2291
Create Date: 2026-12-26 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7c41a9d2e10"
down_revision: str | Sequence[str] | None = "e2ac766e2291"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "part_tags",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("asset_id", sa.Integer(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("pieces", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["asset_id"], ["assets.id"], name=op.f("fk_part_tags_asset_id_assets"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_part_tags")),
        sqlite_autoincrement=True,
    )
    with op.batch_alter_table("part_tags", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_part_tags_asset_id"), ["asset_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_part_tags_status"), ["status"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("part_tags")
