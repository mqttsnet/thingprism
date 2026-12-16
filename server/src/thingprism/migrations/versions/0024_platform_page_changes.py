"""platform page changes: an attempt that found the platform's page changed records the step that
failed, its job keeps the reason, and a platform's publishing queue can be paused per workspace
(by an admin, or by itself after repeated page changes) until an admin resumes it

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import thingprism.core.db

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = thingprism.core.db.UTCDateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table("publish_jobs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("reason", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("reason_step", sa.String(length=80), nullable=True))

    with op.batch_alter_table("publish_attempts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("step", sa.String(length=80), nullable=True))
        batch_op.create_index("ix_publish_attempts_outcome_ended_at", ["outcome", "ended_at"], unique=False)

    op.create_table(
        "platform_queues",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("message", sa.String(length=300), nullable=False),
        sa.Column("step", sa.String(length=80), nullable=True),
        sa.Column("paused_by", sa.Uuid(), nullable=True),
        sa.Column("paused_at", TS, nullable=False),
        sa.Column("resumed_at", TS, nullable=True),
        sa.ForeignKeyConstraint(
            ["paused_by"], ["users.id"], name=op.f("fk_platform_queues_paused_by_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_platform_queues_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", "platform", name=op.f("pk_platform_queues")),
    )


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
