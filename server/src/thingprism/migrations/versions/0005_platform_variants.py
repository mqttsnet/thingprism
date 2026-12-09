"""content: platform versions (variants) of a work, and their platform fields

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("derived_from_revision_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("synced_hash", sa.String(length=64), nullable=True))
        batch.create_foreign_key(
            "fk_documents_derived_from_revision_id_revisions",
            "revisions",
            ["derived_from_revision_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_unique_constraint("uq_documents_work_id", ["work_id", "platform"])
    for table in ("drafts", "revisions", "ai_suggestions"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("fields", sa.JSON(), nullable=False, server_default="{}"))
