"""words in strata-taxonomy

A concept becomes a reference. Everything it said, and its other names, are first handed to strata-taxonomy (which must
be running: STRATA_TAXONOMY_URL), then dropped here. Handing over only adds, so a run that stops half way is safe to run
again. There is no way back but a backup.

Revision ID: f3a91c6d2b47
Revises: d7adbc7c9eef
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3a91c6d2b47"
down_revision: str | None = "d7adbc7c9eef"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FIELDS = ("heading", "plural", "category", "subject_group", "kind", "description", "variants", "meaning")


def _hand_over() -> None:
    from strata_python.clients.taxonomy import ConceptName, TaxonomyClient

    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT * FROM concepts ORDER BY id")).mappings().all()
    if not rows:
        return  # a new database: nothing to say, and no service needed
    client = TaxonomyClient(app="strata-etch", timeout=120)
    aliases: dict[int, list[sa.RowMapping]] = {}
    for a in conn.execute(sa.text("SELECT concept_id, text, source, tags FROM aliases ORDER BY id")).mappings():
        aliases.setdefault(a["concept_id"], []).append(a)
    refs: dict[int, int] = {}
    held: dict[int, str] = {}
    for c in rows:
        names = [ConceptName(t, "", "keyword") for t in (c["tags"] or "").split()]
        for a in aliases.get(c["id"], []):
            source = a["source"] if a["source"] in ("keyword", "merged", "merged-word", "word") else "added"
            names.append(ConceptName(a["text"], a["tags"] or "", source))
        made = client.ensure_concept(c["name"], names=names, strict=True, **{f: c[f] or "" for f in FIELDS})
        ref = made.concept.id
        if made.concept.kind != c["kind"]:  # ensure keeps what was there; a map must stay a map
            client.change_concept(ref, kind=c["kind"])
        if made.tags:  # the taxonomy folds this one into another, so say which of its pictures these are
            conn.execute(
                sa.text("UPDATE pictures SET tags = :tags WHERE concept_id = :id AND tags = ''"),
                {"tags": made.tags, "id": c["id"]},
            )
        if ref in held:
            raise RuntimeError(
                f"strata-taxonomy takes {held[ref]!r} and {c['name']!r} for one thing (concept {ref}). Nothing here "
                "has changed: merge them with `etch concepts merge` from the release before this one, or separate "
                "them there."
            )
        refs[c["id"]], held[ref] = ref, c["name"]
    # A name merged here may still be a concept of its own there ("airplane"), which would answer for it instead.
    own = {c.name: c.id for c in client.concepts().concepts}
    for c in rows:
        for a in aliases.get(c["id"], []):
            other = own.get(a["text"])
            if a["source"] == "merged" and other is not None and other not in held:
                client.merge_concepts(refs[c["id"]], other, (a["tags"] or "").split())
                own.pop(a["text"])
    for local, ref in refs.items():
        conn.execute(sa.text("UPDATE concepts SET ref = :ref WHERE id = :id"), {"ref": ref, "id": local})


def upgrade() -> None:
    op.add_column("concepts", sa.Column("ref", sa.Integer(), nullable=True))
    _hand_over()
    op.drop_table("aliases")
    with op.batch_alter_table("concepts") as batch:
        batch.drop_index("ix_concepts_subject_group")
        batch.drop_index("ix_concepts_kind")
        batch.drop_index("ix_concepts_meaning")
        batch.drop_constraint("uq_concepts_name", type_="unique")
        for column in ("name", "tags", "taxonomy_version", *FIELDS):
            batch.drop_column(column)
        batch.alter_column("ref", existing_type=sa.Integer(), nullable=False)
        batch.create_unique_constraint("uq_concepts_ref", ["ref"])


def downgrade() -> None:
    """The columns come back empty but for a placeholder name: the words are in strata-taxonomy and a backup."""
    with op.batch_alter_table("concepts") as batch:
        batch.add_column(sa.Column("name", sa.String(120), nullable=False, server_default=""))
        for column, size in (("heading", 160), ("plural", 120), ("category", 60), ("subject_group", 40)):
            batch.add_column(sa.Column(column, sa.String(size), nullable=False, server_default=""))
        batch.add_column(sa.Column("kind", sa.String(20), nullable=False, server_default="illustration"))
        batch.add_column(sa.Column("description", sa.String(400), nullable=False, server_default=""))
        batch.add_column(sa.Column("variants", sa.String(400), nullable=False, server_default=""))
        batch.add_column(sa.Column("meaning", sa.String(40), nullable=False, server_default=""))
        batch.add_column(sa.Column("tags", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("taxonomy_version", sa.String(40), nullable=False, server_default=""))
    op.execute("UPDATE concepts SET name = 'concept ' || CAST(ref AS VARCHAR)")
    with op.batch_alter_table("concepts") as batch:
        batch.drop_constraint("uq_concepts_ref", type_="unique")
        batch.drop_column("ref")
        batch.create_unique_constraint("uq_concepts_name", ["name"])
        batch.create_index("ix_concepts_subject_group", ["subject_group"])
        batch.create_index("ix_concepts_kind", ["kind"])
        batch.create_index("ix_concepts_meaning", ["meaning"])
    op.create_table(
        "aliases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("concept_id", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(120), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("request_ref", sa.String(120), nullable=False, server_default=""),
        sa.Column("tags", sa.String(400), nullable=False, server_default=""),
        sa.ForeignKeyConstraint(
            ["concept_id"], ["concepts.id"], name="fk_aliases_concept_id_concepts", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_aliases"),
        sa.UniqueConstraint("concept_id", "text", name="uq_aliases_concept_text"),
    )
    op.create_index("ix_aliases_concept_id", "aliases", ["concept_id"])
    op.create_index("ix_aliases_text", "aliases", ["text"])
