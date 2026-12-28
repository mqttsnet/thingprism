"""official pages of accounts: which are open, where, and what they showed

Revision ID: 0035
Revises: 0034
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from thingprism.core.db import ReasonColumn, UTCDateTime

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = UTCDateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "web_views",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("engine", sa.String(length=16), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("reason", ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("in_app", sa.Boolean(), nullable=False),
        sa.Column("zoom", sa.Integer(), nullable=False),
        sa.Column("signed_in", sa.Boolean(), nullable=True),
        sa.Column("opened_by", sa.Uuid(), nullable=True),
        sa.Column("shown_at", TS, nullable=False),
        sa.Column("quota_read_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("fk_web_views_account_id_accounts"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.id"], name=op.f("fk_web_views_device_id_devices"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["opened_by"], ["users.id"], name=op.f("fk_web_views_opened_by_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_web_views_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_web_views")),
        sa.UniqueConstraint("account_id", name=op.f("uq_web_views_account_id")),
    )
    op.create_index(op.f("ix_web_views_workspace_id"), "web_views", ["workspace_id"])
    op.create_table(
        "web_views_cleared",
        sa.Column("identity_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.PrimaryKeyConstraint("identity_id", name=op.f("pk_web_views_cleared")),
    )


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
