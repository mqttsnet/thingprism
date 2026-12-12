"""platform users: platform roles and user status, sign-up by link or approval, workspace features
and limits

``users.is_superadmin`` becomes ``platform_role`` (super admins stay super admins, everyone else is
a user) and ``users.is_active`` becomes ``status`` (active or disabled). Registration that was open
stays open with email codes; closed stays closed. Every existing workspace keeps every feature and
has no limits.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-11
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
ALL_FEATURES = ["content", "ai", "accounts", "publishing"]


def upgrade() -> None:
    op.create_table(
        "signup_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code_digest", sa.String(length=64), nullable=False),
        sa.Column("code_sealed", sa.String(length=255), nullable=False),
        sa.Column("note", sa.String(length=80), nullable=False),
        sa.Column("max_uses", sa.Integer(), nullable=True),
        sa.Column("used_count", sa.Integer(), nullable=False),
        sa.Column("expires_at", TS, nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_signup_links_created_by_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signup_links")),
        sa.UniqueConstraint("code_digest", name=op.f("uq_signup_links_code_digest")),
    )

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("platform_role", sa.String(length=16), server_default="user", nullable=False)
        )
        batch_op.add_column(
            sa.Column("status", sa.String(length=16), server_default="active", nullable=False)
        )
        batch_op.add_column(sa.Column("signup_link_id", sa.Uuid(), nullable=True))
    users = sa.table(
        "users",
        sa.column("is_superadmin", sa.Boolean()),
        sa.column("is_active", sa.Boolean()),
        sa.column("platform_role", sa.String()),
        sa.column("status", sa.String()),
    )
    op.execute(users.update().where(users.c.is_superadmin.is_(True)).values(platform_role="superadmin"))
    op.execute(users.update().where(users.c.is_active.is_(False)).values(status="disabled"))
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("is_superadmin")
        batch_op.drop_column("is_active")

    with op.batch_alter_table("system_settings", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("registration_mode", sa.String(length=16), server_default="closed", nullable=False)
        )
        batch_op.add_column(
            sa.Column("email_verification", sa.Boolean(), server_default=sa.true(), nullable=False)
        )
        batch_op.add_column(
            sa.Column("approval_required", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    settings = sa.table(
        "system_settings",
        sa.column("registration_open", sa.Boolean()),
        sa.column("registration_mode", sa.String()),
    )
    op.execute(
        settings.update().where(settings.c.registration_open.is_(True)).values(registration_mode="open")
    )
    with op.batch_alter_table("system_settings", schema=None) as batch_op:
        batch_op.drop_column("registration_open")

    with op.batch_alter_table("workspaces", schema=None) as batch_op:
        batch_op.add_column(sa.Column("features", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("max_members", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("max_accounts", sa.Integer(), nullable=True))
    workspaces = sa.table("workspaces", sa.column("features", sa.JSON()))
    op.execute(workspaces.update().values(features=ALL_FEATURES))
    with op.batch_alter_table("workspaces", schema=None) as batch_op:
        batch_op.alter_column("features", existing_type=sa.JSON(), nullable=False)

    op.create_table(
        "workspace_defaults",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("max_members", sa.Integer(), nullable=True),
        sa.Column("max_accounts", sa.Integer(), nullable=True),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_workspace_defaults_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workspace_defaults")),
    )


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
