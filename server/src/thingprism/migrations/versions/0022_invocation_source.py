"""invocation source: audit events say whether a change came through the AI assistant, a schedule or
MCP; AI tasks say where they came from, MCP clients' changes being kept as tasks too

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("audit_events", schema=None) as batch_op:
        batch_op.add_column(sa.Column("via", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("via_label", sa.String(length=120), nullable=True))

    with op.batch_alter_table("agent_tasks", schema=None) as batch_op:
        batch_op.add_column(sa.Column("source", sa.String(length=16), server_default="app", nullable=False))
        batch_op.add_column(sa.Column("source_ref", sa.Uuid(), nullable=True))

    op.execute("UPDATE agent_tasks SET source = 'schedule' WHERE schedule_id IS NOT NULL")


def downgrade() -> None:
    with op.batch_alter_table("agent_tasks", schema=None) as batch_op:
        batch_op.drop_column("source_ref")
        batch_op.drop_column("source")

    with op.batch_alter_table("audit_events", schema=None) as batch_op:
        batch_op.drop_column("via_label")
        batch_op.drop_column("via")
