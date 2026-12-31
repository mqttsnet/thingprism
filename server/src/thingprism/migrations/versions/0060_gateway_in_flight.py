"""gateway in-flight: track active requests across API replicas for concurrency caps and remote stops

Revision ID: 0060
Revises: 0059
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0060"
down_revision: str | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "gateway_in_flight",
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("app_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("replica_id", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stop_reason", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("request_id"),
    )
    op.create_index("ix_gateway_in_flight_workspace_id", "gateway_in_flight", ["workspace_id"], unique=False)
    op.create_index("ix_gateway_in_flight_app_id", "gateway_in_flight", ["app_id"], unique=False)
    op.create_index("ix_gateway_in_flight_account_id", "gateway_in_flight", ["account_id"], unique=False)
    op.create_index("ix_gateway_in_flight_replica_id", "gateway_in_flight", ["replica_id"], unique=False)
    op.create_index("ix_gateway_in_flight_started_at", "gateway_in_flight", ["started_at"], unique=False)


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
