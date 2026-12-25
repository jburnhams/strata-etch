"""one assets table

Pictures become the first kind of asset, so that 3D models can join them: `pictures` is renamed to `assets` with a
`kind`, its hash and the decisions' reference take the general names, and colour parts get a column. Every id is kept.
Only renames and added columns: on SQLite, rebuilding the table would delete the rows that point at it.

Revision ID: b1a5e7c4d9f2
Revises: 3a37d39a75f1
Create Date: 2026-12-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b1a5e7c4d9f2"
down_revision: str | Sequence[str] | None = "3a37d39a75f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rename_names(old: str, new: str) -> None:
    """Indexes and, on Postgres, constraints and the id sequence, named after the table they were made with."""
    found = sa.inspect(op.get_bind())
    for index in found.get_indexes(new):
        name = index["name"]
        if name and old in name and not index.get("duplicates_constraint"):  # the unique constraint keeps its name
            columns = [c for c in index["column_names"] if c is not None]
            op.drop_index(name, table_name=new)
            op.create_index(name.replace(old, new), new, columns, unique=bool(index["unique"]))
    if op.get_bind().dialect.name != "postgresql":
        return
    constraints = sa.text(
        "SELECT c.conname, t.relname FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
        "WHERE t.relnamespace = current_schema()::regnamespace AND strpos(c.conname, :old) > 0 AND c.contype <> 'u'"
    )
    for name, table in op.get_bind().execute(constraints, {"old": old}).all():
        op.execute(f'ALTER TABLE "{table}" RENAME CONSTRAINT "{name}" TO "{name.replace(old, new)}"')
    op.execute(f"ALTER SEQUENCE {old}_id_seq RENAME TO {new}_id_seq")


def upgrade() -> None:
    """Upgrade schema."""
    op.rename_table("pictures", "assets")
    op.alter_column("assets", "svg_sha256", new_column_name="sha256")
    op.alter_column("decisions", "picture_id", new_column_name="asset_id")
    op.add_column("assets", sa.Column("kind", sa.String(length=10), server_default="picture", nullable=False))
    op.add_column("assets", sa.Column("parts", sa.JSON(none_as_null=True), nullable=True))
    op.create_index("ix_assets_kind", "assets", ["kind"])
    op.drop_index("ix_decisions_picture_id", table_name="decisions")
    op.create_index("ix_decisions_asset_id", "decisions", ["asset_id"])
    _rename_names("pictures", "assets")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_assets_kind", table_name="assets")
    op.execute("ALTER TABLE assets DROP COLUMN parts")
    op.execute("ALTER TABLE assets DROP COLUMN kind")
    op.rename_table("assets", "pictures")
    op.alter_column("pictures", "sha256", new_column_name="svg_sha256")
    op.alter_column("decisions", "asset_id", new_column_name="picture_id")
    op.drop_index("ix_decisions_asset_id", table_name="decisions")
    op.create_index("ix_decisions_picture_id", "decisions", ["picture_id"])
    _rename_names("assets", "pictures")
