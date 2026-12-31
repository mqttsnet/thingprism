"""team groups: department groups, membership, group resource shares and monthly token budgets

Revision ID: 0054
Revises: 0053
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from thingprism.core.db import UTCDateTime

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "team_groups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("monthly_tokens", sa.BigInteger(), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "name", name="uq_team_groups_workspace_id_name"),
    )
    op.create_index("ix_team_groups_workspace_id", "team_groups", ["workspace_id"], unique=False)

    op.create_table(
        "team_group_members",
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["team_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("group_id", "user_id"),
    )
    op.create_index(
        "ix_team_group_members_workspace_id", "team_group_members", ["workspace_id"], unique=False
    )

    op.create_table(
        "team_group_shares",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("pool_id", sa.Uuid(), nullable=True),
        sa.Column("proxy_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "(kind = 'pool') = (pool_id IS NOT NULL) AND (kind = 'proxy') = (proxy_id IS NOT NULL)",
            name="group_share_target",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["group_id"], ["team_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pool_id"], ["pools.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["proxy_id"], ["proxies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("group_id", "pool_id", name="uq_team_group_shares_group_id_pool_id"),
        sa.UniqueConstraint("group_id", "proxy_id", name="uq_team_group_shares_group_id_proxy_id"),
    )
    op.create_index("ix_team_group_shares_workspace_id", "team_group_shares", ["workspace_id"], unique=False)
    op.create_index("ix_team_group_shares_group_id", "team_group_shares", ["group_id"], unique=False)
    op.create_index("ix_team_group_shares_pool_id", "team_group_shares", ["pool_id"], unique=False)
    op.create_index("ix_team_group_shares_proxy_id", "team_group_shares", ["proxy_id"], unique=False)
    op.create_index(
        "uq_team_group_shares_toolkit",
        "team_group_shares",
        ["group_id"],
        unique=True,
        sqlite_where=sa.text("kind = 'toolkit'"),
        postgresql_where=sa.text("kind = 'toolkit'"),
    )


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
