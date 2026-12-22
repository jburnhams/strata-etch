"""drawing job cost ceiling

Revision ID: d7e2b4a91c33
Revises: c3d9a7e51b20
Create Date: 2026-12-22 17:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d7e2b4a91c33"
down_revision: str | Sequence[str] | None = "c3d9a7e51b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("drawing_jobs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("max_cost_usd", sa.Float(), server_default="0", nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("drawing_jobs", schema=None) as batch_op:
        batch_op.drop_column("max_cost_usd")
