"""temporary windows, windows whose folder is to be remembered, and tools added by a command

Revision ID: 0028
Revises: 0027
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from thingprism.core.db import UTCDateTime

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = UTCDateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "device_custom_tools",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("command", sa.String(length=1000), nullable=False),
        sa.Column("home_variable", sa.String(length=80), nullable=True),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_device_custom_tools_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_device_custom_tools_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_device_custom_tools_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_custom_tools")),
    )
    with op.batch_alter_table("device_custom_tools", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_device_custom_tools_device_id"), ["device_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_device_custom_tools_workspace_id"), ["workspace_id"], unique=False
        )

    # The defaults are for the windows that are there already; the program always gives a value.
    with op.batch_alter_table("instances", schema=None) as batch_op:
        batch_op.add_column(sa.Column("temporary", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("temporary_told_at", TS, nullable=True))
        batch_op.add_column(sa.Column("remember", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(
            sa.Column("activity", sa.String(length=8), nullable=False, server_default="unknown")
        )
    # "custom:" and 32 digits: seven more than there was room for.
    for table in ("instances", "conversations"):
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.alter_column(
                "provider",
                existing_type=sa.String(length=32),
                type_=sa.String(length=40),
                existing_nullable=False,
            )


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
