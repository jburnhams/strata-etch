"""material look recipes

Revision ID: a4f7d19c6e52
Revises: c91d5a2f7b34
"""

import sqlalchemy as sa
from alembic import op

revision = "a4f7d19c6e52"
down_revision = "c91d5a2f7b34"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("material_looks", sa.Column("recipe", sa.String(length=100), nullable=True))


def downgrade() -> None:
    op.drop_column("material_looks", "recipe")
