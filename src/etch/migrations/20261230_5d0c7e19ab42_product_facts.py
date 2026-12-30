"""what a model's maker says of the real product

Only an added column: on SQLite, rebuilding the table would delete the rows that point at it.

Revision ID: 5d0c7e19ab42
Revises: 089d704781b9
Create Date: 2026-12-30

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5d0c7e19ab42"
down_revision: str | Sequence[str] | None = "089d704781b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("assets", sa.Column("product", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE assets DROP COLUMN product")
