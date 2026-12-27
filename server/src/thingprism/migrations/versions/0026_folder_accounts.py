"""a folder remembers its account or pool, in one place for both

``accounts.projects`` and ``pools.projects`` held the same in two places. No published version had them,
so nothing is carried over.

Revision ID: 0026
Revises: 0025
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from thingprism.core.db import UTCDateTime

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = UTCDateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "folder_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("path_key", sa.String(length=64), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("pool_id", sa.Uuid(), nullable=True),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint(
            "(account_id IS NULL) <> (pool_id IS NULL)", name=op.f("ck_folder_accounts_one_target")
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_folder_accounts_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_folder_accounts_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["pools.id"], name=op.f("fk_folder_accounts_pool_id_pools"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_folder_accounts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_folder_accounts")),
        sa.UniqueConstraint("device_id", "provider", "path_key", name=op.f("uq_folder_accounts_device_id")),
    )
    with op.batch_alter_table("folder_accounts", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_folder_accounts_account_id"), ["account_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_folder_accounts_pool_id"), ["pool_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_folder_accounts_workspace_id"), ["workspace_id"], unique=False)

    with op.batch_alter_table("accounts", schema=None) as batch_op:
        batch_op.drop_column("projects")

    with op.batch_alter_table("pools", schema=None) as batch_op:
        batch_op.drop_column("projects")


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
