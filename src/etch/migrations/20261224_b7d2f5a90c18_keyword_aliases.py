"""search words stop being names

Every single word a taxonomy load had filed as a name is one of the search words the pictures' emoji came with ("car" for
aerial tramway), so it becomes a `keyword`, which no lookup by name answers from. A phrase or an exact id (with a colon)
stays a name. A single word the file does give as a name comes back with the next `etch taxonomy load`.

Revision ID: b7d2f5a90c18
Revises: 3506868b0deb
Create Date: 2026-12-24 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7d2f5a90c18"
down_revision: str | Sequence[str] | None = "3506868b0deb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

aliases = sa.table("aliases", sa.column("text", sa.String), sa.column("source", sa.String))


def upgrade() -> None:
    """Upgrade data; the schema does not change."""
    word = sa.and_(aliases.c.text.not_like("% %"), aliases.c.text.not_like("%:%"))
    op.execute(aliases.update().where(aliases.c.source == "taxonomy", word).values(source="keyword"))


def downgrade() -> None:
    """Downgrade data."""
    op.execute(aliases.update().where(aliases.c.source == "keyword").values(source="taxonomy"))
