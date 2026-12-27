"""the team: what is shared with whom, seats, monthly limits, and accounts that belong to one person

A login of a subscription belongs to the person who signed it in, and so does a pool made of such logins.
What was granted of pools becomes a share; how much of it could be used in a month was said per pool and is
now said per member, so the largest of the old numbers is taken.

Revision ID: 0030
Revises: 0029
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from thingprism.core.db import UTCDateTime, utcnow
from thingprism.core.ids import uuid7

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = UTCDateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "member_limits",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("own", sa.Boolean(), nullable=False),
        sa.Column("tokens", sa.BigInteger(), nullable=True),
        sa.Column("told_month", sa.String(length=7), nullable=True),
        sa.Column("told_percent", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_member_limits_user_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_member_limits_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", "user_id", name=op.f("pk_member_limits")),
    )
    op.create_table(
        "seat_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("places", sa.Integer(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_seat_plans_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_seat_plans")),
    )
    with op.batch_alter_table("seat_plans", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_seat_plans_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "usage_settings",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("member_tokens", sa.BigInteger(), nullable=True),
        sa.Column("at_limit", sa.String(length=8), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_usage_settings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_usage_settings")),
    )
    op.create_table(
        "shares",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("pool_id", sa.Uuid(), nullable=True),
        sa.Column("proxy_id", sa.Uuid(), nullable=True),
        sa.Column("seat_plan_id", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.CheckConstraint(
            "(kind = 'pool') = (pool_id IS NOT NULL) AND (kind = 'proxy') = (proxy_id IS NOT NULL) AND (kind = 'seat') = (seat_plan_id IS NOT NULL)",
            name=op.f("ck_shares_target"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("fk_shares_account_id_accounts"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_shares_created_by_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["pools.id"], name=op.f("fk_shares_pool_id_pools"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["proxy_id"], ["proxies.id"], name=op.f("fk_shares_proxy_id_proxies"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["seat_plan_id"],
            ["seat_plans.id"],
            name=op.f("fk_shares_seat_plan_id_seat_plans"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_shares_user_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_shares_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shares")),
        sa.UniqueConstraint("user_id", "pool_id", name="uq_shares_user_id_pool_id"),
        sa.UniqueConstraint("user_id", "proxy_id", name="uq_shares_user_id_proxy_id"),
        sa.UniqueConstraint("user_id", "seat_plan_id", name="uq_shares_user_id_seat_plan_id"),
    )
    with op.batch_alter_table("shares", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_shares_account_id"), ["account_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_shares_pool_id"), ["pool_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_shares_proxy_id"), ["proxy_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_shares_seat_plan_id"), ["seat_plan_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_shares_workspace_id"), ["workspace_id"], unique=False)
        batch_op.create_index(
            "uq_shares_toolkit",
            ["workspace_id", "user_id"],
            unique=True,
            sqlite_where=sa.text("kind = 'toolkit'"),
            postgresql_where=sa.text("kind = 'toolkit'"),
        )

    _grants_become_shares()
    with op.batch_alter_table("pool_grants", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_pool_grants_user_id"))
        batch_op.drop_index(batch_op.f("ix_pool_grants_workspace_id"))

    op.drop_table("pool_grants")
    with op.batch_alter_table("accounts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("owner_id", sa.Uuid(), nullable=True))
        batch_op.create_index(batch_op.f("ix_accounts_owner_id"), ["owner_id"], unique=False)
        batch_op.create_foreign_key(
            batch_op.f("fk_accounts_owner_id_users"), "users", ["owner_id"], ["id"], ondelete="CASCADE"
        )

    with op.batch_alter_table("audit_events", schema=None) as batch_op:
        batch_op.add_column(sa.Column("private_to", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            batch_op.f("fk_audit_events_private_to_users"),
            "users",
            ["private_to"],
            ["id"],
            ondelete="CASCADE",
        )

    with op.batch_alter_table("invitations", schema=None) as batch_op:
        batch_op.add_column(sa.Column("shares", sa.JSON(), server_default=sa.text("'[]'"), nullable=False))

    with op.batch_alter_table("pools", schema=None) as batch_op:
        batch_op.add_column(sa.Column("owner_id", sa.Uuid(), nullable=True))
        batch_op.create_index(batch_op.f("ix_pools_owner_id"), ["owner_id"], unique=False)
        batch_op.create_foreign_key(
            batch_op.f("fk_pools_owner_id_users"), "users", ["owner_id"], ["id"], ondelete="CASCADE"
        )

    with op.batch_alter_table("sign_ins", schema=None) as batch_op:
        batch_op.add_column(sa.Column("seat_plan_id", sa.Uuid(), nullable=True))

    with op.batch_alter_table("usage_records", schema=None) as batch_op:
        batch_op.add_column(sa.Column("duration_ms", sa.BigInteger(), nullable=True))
        batch_op.create_index(
            "ix_usage_records_workspace_id_user_id_slot", ["workspace_id", "user_id", "slot"], unique=False
        )
    _give_owners()


def _grants_become_shares() -> None:
    grants = sa.table(
        "pool_grants",
        sa.column("pool_id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("workspace_id", sa.Uuid()),
        sa.column("monthly_tokens", sa.BigInteger()),
    )
    pools = sa.table("pools", sa.column("id", sa.Uuid()), sa.column("use", sa.String()))
    shares = sa.table(
        "shares",
        sa.column("id", sa.Uuid()),
        sa.column("workspace_id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("kind", sa.String()),
        sa.column("pool_id", sa.Uuid()),
        sa.column("created_at", TS),
    )
    limits = sa.table(
        "member_limits",
        sa.column("workspace_id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("own", sa.Boolean()),
        sa.column("tokens", sa.BigInteger()),
        sa.column("told_percent", sa.Integer()),
    )
    connection = op.get_bind()
    # Pools of subscriptions were granted too; they belong to one person now and are not shared.
    rows = connection.execute(
        sa.select(grants.c.workspace_id, grants.c.user_id, grants.c.pool_id, grants.c.monthly_tokens)
        .join(pools, pools.c.id == grants.c.pool_id)
        .where(pools.c.use == "gateway")
    ).all()
    most: dict[tuple[uuid.UUID, uuid.UUID], int | None] = {}
    for workspace_id, user_id, pool_id, tokens in rows:
        connection.execute(
            shares.insert().values(
                id=uuid7(),
                workspace_id=workspace_id,
                user_id=user_id,
                kind="pool",
                pool_id=pool_id,
                created_at=utcnow(),
            )
        )
        key = (workspace_id, user_id)
        before = most.get(key, tokens)
        most[key] = None if tokens is None or before is None else max(before, tokens)
    for (workspace_id, user_id), tokens in most.items():
        if tokens is not None:
            values = {"workspace_id": workspace_id, "user_id": user_id, "tokens": tokens}
            connection.execute(limits.insert().values(own=True, told_percent=0, **values))


def _give_owners() -> None:
    """Whoever signed an account in is its owner; a pool belongs to the owner of what is in it. Where that
    is not known they stay the workspace's, and whoever signs in again becomes the owner."""
    op.execute(
        "UPDATE accounts SET owner_id = (SELECT s.started_by FROM sign_ins s"
        " WHERE s.account_id = accounts.id AND s.state = 'done' ORDER BY s.created_at DESC LIMIT 1)"
        " WHERE kind <> 'api'"
    )
    op.execute(
        "UPDATE pools SET owner_id = (SELECT a.owner_id FROM pool_members m JOIN accounts a"
        " ON a.id = m.account_id WHERE m.pool_id = pools.id AND a.owner_id IS NOT NULL"
        " ORDER BY m.position LIMIT 1) WHERE use = 'launch'"
    )


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
