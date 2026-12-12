"""AI content label: a work records when an AI suggestion was last accepted in it, and when an
admin cleared the 含 AI 生成内容 label. Works with accepted suggestions are labelled from the start.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import thingprism.core.db

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = thingprism.core.db.UTCDateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table("works", schema=None) as batch_op:
        batch_op.add_column(sa.Column("ai_generated_at", TS, nullable=True))
        batch_op.add_column(sa.Column("ai_cleared_at", TS, nullable=True))
        batch_op.add_column(sa.Column("ai_cleared_by", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            "fk_works_ai_cleared_by_users", "users", ["ai_cleared_by"], ["id"], ondelete="SET NULL"
        )

    works = sa.table("works", sa.column("id", sa.Uuid()), sa.column("ai_generated_at", TS))
    documents = sa.table("documents", sa.column("id", sa.Uuid()), sa.column("work_id", sa.Uuid()))
    revisions = sa.table(
        "revisions",
        sa.column("document_id", sa.Uuid()),
        sa.column("reason", sa.String()),
        sa.column("created_at", TS),
    )
    latest = (
        sa.select(sa.func.max(revisions.c.created_at))
        .select_from(revisions.join(documents, documents.c.id == revisions.c.document_id))
        .where(documents.c.work_id == works.c.id, revisions.c.reason == "ai_accept")
        .scalar_subquery()
    )
    op.execute(works.update().values(ai_generated_at=latest))


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
