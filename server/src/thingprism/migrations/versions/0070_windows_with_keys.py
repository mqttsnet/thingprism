"""windows that work with an API key or the gateway instead of a sign-in

Revision ID: 0070
Revises: 0069
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0070"
down_revision: str | None = "0069"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("instances", schema=None) as batch_op:
        batch_op.add_column(sa.Column("via", sa.String(length=8), server_default="login", nullable=False))
        batch_op.add_column(
            sa.Column("active_via", sa.String(length=8), server_default="login", nullable=False)
        )
        batch_op.add_column(sa.Column("model", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("small_model", sa.String(length=200), nullable=True))
    with op.batch_alter_table("instance_runs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("service", sa.JSON(none_as_null=True), nullable=True))
    with op.batch_alter_table("gateway_apps", schema=None) as batch_op:
        batch_op.add_column(sa.Column("window_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("key_sealed", sa.Text(), nullable=True))
        batch_op.create_index(batch_op.f("ix_gateway_apps_window_id"), ["window_id"], unique=False)
        batch_op.create_foreign_key(
            batch_op.f("fk_gateway_apps_window_id_instances"),
            "instances",
            ["window_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
