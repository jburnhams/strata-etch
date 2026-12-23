"""picture tags and preferred picture

Revision ID: e5a1c7f09d42
Revises: d7e2b4a91c33
Create Date: 2026-12-23 06:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5a1c7f09d42"
down_revision: str | Sequence[str] | None = "d7e2b4a91c33"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("aliases", schema=None) as batch_op:
        batch_op.add_column(sa.Column("tags", sa.String(length=400), server_default="", nullable=False))
    with op.batch_alter_table("pictures", schema=None) as batch_op:
        batch_op.add_column(sa.Column("tags", sa.String(length=400), server_default="", nullable=False))
        batch_op.add_column(sa.Column("preferred", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("pictures", schema=None) as batch_op:
        batch_op.drop_column("preferred")
        batch_op.drop_column("tags")
    with op.batch_alter_table("aliases", schema=None) as batch_op:
        batch_op.drop_column("tags")
