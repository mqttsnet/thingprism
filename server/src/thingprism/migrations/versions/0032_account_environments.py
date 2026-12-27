"""the environment of an account: what its web pages are opened with

Time zone and language move here from ``accounts``, where every login of an account held a copy.

Revision ID: 0032
Revises: 0031
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from thingprism.core.db import ReasonColumn, UTCDateTime, utcnow

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = UTCDateTime(timezone=True)


def upgrade() -> None:
    environments = op.create_table(
        "account_environments",
        sa.Column("identity_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=True),
        sa.Column("locale", sa.String(length=16), nullable=True),
        sa.Column("geolocation", sa.String(length=8), nullable=False),
        sa.Column("webrtc_proxy_only", sa.Boolean(), nullable=False),
        sa.Column("block_local", sa.Boolean(), nullable=False),
        sa.Column("stop_when_proxy_down", sa.Boolean(), nullable=False),
        sa.Column("on_ip_change", sa.String(length=8), nullable=False),
        sa.Column("stop_on_country_change", sa.Boolean(), nullable=False),
        sa.Column("engine", sa.String(length=16), nullable=False),
        sa.Column("window", sa.JSON(), nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_account_environments_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("identity_id", name=op.f("pk_account_environments")),
    )
    op.create_index(op.f("ix_account_environments_workspace_id"), "account_environments", ["workspace_id"])
    op.create_table(
        "environment_places",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("identity_id", sa.Uuid(), nullable=True),
        sa.Column("opened_at", TS, nullable=True),
        sa.Column("exit_ip", sa.String(length=64), nullable=True),
        sa.Column("check_state", sa.String(length=8), nullable=False),
        sa.Column("check_reason", ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("seen", sa.JSON(), nullable=True),
        sa.Column("checked_at", TS, nullable=True),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_environment_places_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_environment_places_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_environment_places")),
        sa.UniqueConstraint("device_id", "identity_id", name=op.f("uq_environment_places_device_id")),
    )
    op.create_index(op.f("ix_environment_places_identity_id"), "environment_places", ["identity_id"])
    op.create_index(op.f("ix_environment_places_workspace_id"), "environment_places", ["workspace_id"])

    _move_regions(environments)
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.drop_column("timezone")
        batch_op.drop_column("locale")


def _move_regions(environments: sa.Table) -> None:
    """The rows of one account held the same values; the oldest speaks for all."""
    accounts = sa.table(
        "accounts",
        *(sa.column(name, sa.Uuid()) for name in ("identity_id", "workspace_id")),
        *(sa.column(name, sa.String()) for name in ("timezone", "locale")),
        sa.column("created_at", TS),
    )
    connection = op.get_bind()
    chosen = connection.execute(
        sa.select(accounts)
        .where(sa.or_(accounts.c.timezone.is_not(None), accounts.c.locale.is_not(None)))
        .order_by(accounts.c.created_at)
    )
    rows: dict[object, dict[str, object]] = {}
    for row in chosen:
        rows.setdefault(
            row.identity_id,
            {
                "identity_id": row.identity_id,
                "workspace_id": row.workspace_id,
                "timezone": row.timezone,
                "locale": row.locale,
                "geolocation": "deny",
                "webrtc_proxy_only": True,
                "block_local": True,
                "stop_when_proxy_down": True,
                "on_ip_change": "tell",
                "stop_on_country_change": True,
                "engine": "auto",
                "window": {"mode": "auto", "width": 1280, "height": 860},
                "updated_at": utcnow(),
            },
        )
    if rows:
        op.bulk_insert(environments, list(rows.values()))


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
