"""drawing verdicts

Revision ID: 3506868b0deb
Revises: e5a1c7f09d42
Create Date: 2026-12-23 08:26:36.634028

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3506868b0deb"
down_revision: str | Sequence[str] | None = "e5a1c7f09d42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "drawing_verdicts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("decision_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=20), server_default="waiting", nullable=False),
        sa.Column("answer", sa.String(length=400), server_default="", nullable=False),
        sa.Column("updated", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["decision_id"],
            ["decisions.id"],
            name=op.f("fk_drawing_verdicts_decision_id_decisions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["drawing_jobs.id"], name=op.f("fk_drawing_verdicts_job_id_drawing_jobs"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_drawing_verdicts")),
        sa.UniqueConstraint("decision_id", name=op.f("uq_drawing_verdicts_decision_id")),
    )
    with op.batch_alter_table("drawing_verdicts", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_drawing_verdicts_job_id"), ["job_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_drawing_verdicts_state"), ["state"], unique=False)

    with op.batch_alter_table("decisions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("reason", sa.String(length=20), server_default="", nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("decisions", schema=None) as batch_op:
        batch_op.drop_column("reason")

    with op.batch_alter_table("drawing_verdicts", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_drawing_verdicts_state"))
        batch_op.drop_index(batch_op.f("ix_drawing_verdicts_job_id"))

    op.drop_table("drawing_verdicts")
