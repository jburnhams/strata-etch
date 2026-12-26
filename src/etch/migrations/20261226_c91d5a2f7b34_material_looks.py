"""material looks

Revision ID: c91d5a2f7b34
Revises: b7c41a9d2e10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c91d5a2f7b34"
down_revision: str | Sequence[str] | None = "b7c41a9d2e10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "material_looks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("concept_id", sa.Integer(), nullable=False),
        sa.Column("colour", sa.String(length=7), nullable=False),
        sa.Column("metallic", sa.Float(), nullable=False),
        sa.Column("roughness", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_material_looks")),
        sqlite_autoincrement=True,
    )
    op.create_index(op.f("ix_material_looks_concept_id"), "material_looks", ["concept_id"])


def downgrade() -> None:
    op.drop_table("material_looks")
