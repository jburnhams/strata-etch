"""drawing job agent run

Revision ID: c3d9a7e51b20
Revises: 4955d258de61
Create Date: 2026-12-22 11:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3d9a7e51b20"
down_revision: str | Sequence[str] | None = "4955d258de61"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("drawing_jobs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("agent_run_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("drawing_jobs", schema=None) as batch_op:
        batch_op.drop_column("agent_run_id")
