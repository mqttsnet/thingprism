"""the account hub: what belonged to writing and publishing goes, accounts and everything around them
come in

Users with their sign-in settings, workspaces with their members, and a workspace's mail server are
kept. Everything else of the old product is dropped, together with the messages and records about it;
SQLite is backed up before (``core.migrate``). Operators and editors become members, and every
workspace gets the new features.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import thingprism.core.db

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = thingprism.core.db.UTCDateTime(timezone=True)

# Two tables that point at each other: this link goes first. Every other dropped table is only pointed at
# by tables dropped before it, and by none that is kept; PostgreSQL would refuse otherwise.
LINKS = (("documents", "fk_documents_derived_from_revision_id_revisions"),)
# Children before the tables they point to.
DROPPED = (
    "publish_attempts",
    "post_metrics",
    "metric_pulls",
    "publish_jobs",
    "publication_snapshots",
    "drafts",
    "ai_suggestions",
    "agent_steps",
    "ai_messages",
    "agent_tasks",
    "source_excerpts",
    "revisions",
    "environments",
    "documents",
    "browser_sessions",
    "asset_references",
    "ai_conversations",
    "agent_schedules",
    "account_leases",
    "account_grants",
    "account_connections",
    "works",
    "sources",
    "search_settings",
    "runners",
    "publish_requests",
    "proxies",
    "platform_queues",
    "platform_accounts",
    "official_apps",
    "legacy_imports",
    "channel_settings",
    "assets",
    "ai_providers",
    "blobs",
)
# Kept tables whose rows are about what is gone.
EMPTIED = (
    "announcement_reads",
    "announcements",
    "notification_events",
    "notifications",
    "notification_preferences",
    "outbound_mail",
    "audit_events",
    "access_tokens",
)
FEATURES = ["accounts", "gateway"]


def upgrade() -> None:
    for table in EMPTIED:
        op.execute(sa.table(table).delete())
    for table, link in LINKS:
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_constraint(link, type_="foreignkey")
    for table in DROPPED:
        op.drop_table(table)
    _keep_people()
    _create()


def _keep_people() -> None:
    for name in ("memberships", "invitations"):
        table = sa.table(name, sa.column("role", sa.String()))
        op.execute(table.update().where(table.c.role.in_(["operator", "editor"])).values(role="member"))
    for name in ("workspaces", "workspace_defaults"):
        table = sa.table(name, sa.column("features", sa.JSON()))
        op.execute(table.update().values(features=sa.literal(FEATURES, sa.JSON())))


def _create() -> None:
    op.create_table(
        "ip_quality",
        sa.Column("ip", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=24), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("checked_at", TS, nullable=True),
        sa.Column("tried_at", TS, nullable=False),
        sa.Column("error_code", sa.String(length=48), nullable=True),
        sa.PrimaryKeyConstraint("ip", "source", name=op.f("pk_ip_quality")),
    )
    op.create_table(
        "account_settings",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("quota_refresh_minutes", sa.Integer(), nullable=False),
        sa.Column("low_quota_percent", sa.Integer(), nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_account_settings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_account_settings")),
    )
    op.create_table(
        "devices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("os", sa.String(length=80), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=True),
        sa.Column("session_id", sa.Uuid(), nullable=True),
        sa.Column("peer_secret_sealed", sa.Text(), nullable=True),
        sa.Column("tools", sa.JSON(), nullable=False),
        sa.Column("tool_paths", sa.JSON(), nullable=False),
        sa.Column("terminals", sa.JSON(), nullable=False),
        sa.Column("sign_ins", sa.JSON(), nullable=False),
        sa.Column("addresses", sa.JSON(), nullable=False),
        sa.Column("routes", sa.JSON(), nullable=False),
        sa.Column("route", sa.String(length=16), nullable=True),
        sa.Column("route_wanted", sa.String(length=16), nullable=True),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("access", sa.String(length=16), nullable=False),
        sa.Column("allow_view", sa.Boolean(), nullable=False),
        sa.Column("allow_run", sa.Boolean(), nullable=False),
        sa.Column("allow_manage", sa.Boolean(), nullable=False),
        sa.Column("granted", sa.JSON(), nullable=False),
        sa.Column("last_seen_at", TS, nullable=True),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_devices_owner_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_devices_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_devices")),
        sa.UniqueConstraint("token_digest", name=op.f("uq_devices_token_digest")),
    )
    with op.batch_alter_table("devices", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_devices_owner_id"), ["owner_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_devices_workspace_id"), ["workspace_id"], unique=False)
        batch_op.create_index(
            "uq_devices_embedded_workspace_id",
            ["workspace_id"],
            unique=True,
            sqlite_where=sa.text("kind = 'embedded'"),
            postgresql_where=sa.text("kind = 'embedded'"),
        )

    op.create_table(
        "gateway_models",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("alias_of", sa.String(length=200), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("order", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_gateway_models_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gateway_models")),
        sa.UniqueConstraint("workspace_id", "name", name=op.f("uq_gateway_models_workspace_id")),
    )
    with op.batch_alter_table("gateway_models", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_gateway_models_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "gateway_settings",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("scope", sa.String(length=8), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_gateway_settings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_gateway_settings")),
    )
    op.create_table(
        "log_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("at", TS, nullable=False),
        sa.Column("trace_id", sa.String(length=32), nullable=False),
        sa.Column("level", sa.String(length=8), nullable=False),
        sa.Column("area", sa.String(length=16), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("text", sa.String(length=300), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("step", sa.String(length=48), nullable=True),
        sa.Column("state", sa.String(length=8), nullable=True),
        sa.Column("reason", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("refs", sa.JSON(), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.Column("hint", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("action", sa.String(length=32), nullable=True),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_log_events_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_log_events")),
    )
    with op.batch_alter_table("log_events", schema=None) as batch_op:
        batch_op.create_index("ix_log_events_at", ["at"], unique=False)
        batch_op.create_index("ix_log_events_trace_id", ["trace_id"], unique=False)
        batch_op.create_index("ix_log_events_workspace_id_id", ["workspace_id", "id"], unique=False)

    op.create_table(
        "log_settings",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("keep_days", sa.Integer(), nullable=False),
        sa.Column("detailed_until", TS, nullable=True),
        sa.Column("updated_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_log_settings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_log_settings")),
    )
    op.create_table(
        "toolkit_settings",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("sources_off", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_toolkit_settings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_toolkit_settings")),
    )
    op.create_table(
        "usage_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=8), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("external_id", sa.String(length=200), nullable=False),
        sa.Column("response_id", sa.String(length=200), nullable=False),
        sa.Column("superseded", sa.Boolean(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("instance_id", sa.Uuid(), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("project", sa.String(length=500), nullable=False),
        sa.Column("conversation_id", sa.String(length=200), nullable=False),
        sa.Column("at", TS, nullable=False),
        sa.Column("slot", sa.Integer(), nullable=False),
        sa.Column("known", sa.Boolean(), nullable=False),
        sa.Column("input", sa.BigInteger(), nullable=False),
        sa.Column("cache_read", sa.BigInteger(), nullable=False),
        sa.Column("cache_write", sa.BigInteger(), nullable=False),
        sa.Column("output", sa.BigInteger(), nullable=False),
        sa.Column("reasoning", sa.BigInteger(), nullable=True),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("raw", sa.JSON(), nullable=True),
        sa.Column("recorded_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_usage_records_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_records")),
    )
    with op.batch_alter_table("usage_records", schema=None) as batch_op:
        batch_op.create_index(
            "ix_usage_records_workspace_id_response_id", ["workspace_id", "response_id"], unique=False
        )
        batch_op.create_index("ix_usage_records_workspace_id_slot", ["workspace_id", "slot"], unique=False)
        batch_op.create_index(
            "uq_usage_records_key", ["workspace_id", "source", "provider", "external_id"], unique=True
        )

    op.create_table(
        "device_commands",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("ref", sa.String(length=64), nullable=True),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        sa.Column("origin_device_id", sa.Uuid(), nullable=True),
        sa.Column("origin_command_id", sa.Uuid(), nullable=True),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("payload_sealed", sa.Text(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("sent_at", TS, nullable=True),
        sa.Column("finished_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_device_commands_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["origin_device_id"],
            ["devices.id"],
            name=op.f("fk_device_commands_origin_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_device_commands_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_commands")),
    )
    with op.batch_alter_table("device_commands", schema=None) as batch_op:
        batch_op.create_index("ix_device_commands_device_id_state", ["device_id", "state"], unique=False)
        batch_op.create_index(batch_op.f("ix_device_commands_finished_at"), ["finished_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_device_commands_ref"), ["ref"], unique=False)

    op.create_table(
        "device_pairings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("code_sealed", sa.Text(), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("used_at", TS, nullable=True),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_device_pairings_created_by_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_device_pairings_device_id_devices"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_device_pairings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_pairings")),
    )
    with op.batch_alter_table("device_pairings", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_device_pairings_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "log_refs",
        sa.Column("ref_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["event_id"], ["log_events.id"], name=op.f("fk_log_refs_event_id_log_events"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("ref_id", "event_id", name=op.f("pk_log_refs")),
    )
    with op.batch_alter_table("log_refs", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_log_refs_event_id"), ["event_id"], unique=False)

    op.create_table(
        "proxies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("auto_named", sa.Boolean(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("host", sa.String(length=253), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=128), nullable=True),
        sa.Column("password_sealed", sa.Text(), nullable=True),
        sa.Column("password_hint", sa.String(length=8), nullable=True),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("state", sa.String(length=12), nullable=False),
        sa.Column("error_code", sa.String(length=48), nullable=True),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("reach", sa.JSON(), nullable=False),
        sa.Column("checked_at", TS, nullable=True),
        sa.Column("exit_ip", sa.String(length=64), nullable=True),
        sa.Column("exit_country", sa.String(length=2), nullable=True),
        sa.Column("exit_city", sa.String(length=80), nullable=True),
        sa.Column("exit_isp", sa.String(length=120), nullable=True),
        sa.Column("exit_timezone", sa.String(length=64), nullable=True),
        sa.Column("exit_locale", sa.String(length=16), nullable=True),
        sa.Column("exit_checked_at", TS, nullable=True),
        sa.Column("pending_exit", sa.JSON(), nullable=True),
        sa.Column("quality_source", sa.String(length=24), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("on_down", sa.String(length=8), nullable=False),
        sa.Column("backup_id", sa.Uuid(), nullable=True),
        sa.Column("hold_on_country_change", sa.Boolean(), nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["backup_id"], ["proxies.id"], name=op.f("fk_proxies_backup_id_proxies"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.id"], name=op.f("fk_proxies_device_id_devices"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_proxies_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proxies")),
    )
    with op.batch_alter_table("proxies", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_proxies_device_id"), ["device_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_proxies_exit_ip"), ["exit_ip"], unique=False)
        batch_op.create_index(batch_op.f("ix_proxies_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "toolkit_devices",
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("tools", sa.JSON(), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("problems", sa.JSON(), nullable=False),
        sa.Column("asked_at", TS, nullable=True),
        sa.Column("synced_at", TS, nullable=True),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_toolkit_devices_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_toolkit_devices_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("device_id", name=op.f("pk_toolkit_devices")),
    )
    with op.batch_alter_table("toolkit_devices", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_toolkit_devices_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "toolkit_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("origin", sa.JSON(), nullable=True),
        sa.Column("managed_by", sa.String(length=32), nullable=True),
        sa.Column("version", sa.String(length=80), nullable=True),
        sa.Column("update_to", sa.String(length=80), nullable=True),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("spec", sa.JSON(), nullable=True),
        sa.Column("complete_sealed", sa.Text(), nullable=True),
        sa.Column("files", sa.JSON(), nullable=False),
        sa.Column("script_files", sa.JSON(), nullable=False),
        sa.Column("package", sa.String(length=64), nullable=True),
        sa.Column("digest", sa.String(length=64), nullable=True),
        sa.Column("tools", sa.JSON(), nullable=False),
        sa.Column("tokens", sa.Integer(), nullable=True),
        sa.Column("public", sa.Boolean(), nullable=False),
        sa.Column("status_reason", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("checked_at", TS, nullable=True),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.id"], name=op.f("fk_toolkit_items_device_id_devices"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_toolkit_items_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_toolkit_items")),
    )
    with op.batch_alter_table("toolkit_items", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_toolkit_items_device_id"), ["device_id"], unique=False)
        batch_op.create_index(
            "ix_toolkit_items_place", ["workspace_id", "device_id", "kind", "name"], unique=False
        )

    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("identity_id", sa.Uuid(), nullable=False),
        sa.Column("draft", sa.Boolean(), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("login_method", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("plan", sa.String(length=40), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=False),
        sa.Column("projects", sa.JSON(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("status_reason", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("proxy_id", sa.Uuid(), nullable=True),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=True),
        sa.Column("locale", sa.String(length=16), nullable=True),
        sa.Column("cli_timezone", sa.Boolean(), nullable=False),
        sa.Column("share_skills", sa.Boolean(), nullable=False),
        sa.Column("share_mcp", sa.Boolean(), nullable=False),
        sa.Column("share_history", sa.Boolean(), nullable=False),
        sa.Column("environment_note", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("environment_changed_at", TS, nullable=True),
        sa.Column("identity_key", sa.String(length=64), nullable=True),
        sa.Column("identity_hint", sa.String(length=80), nullable=True),
        sa.Column("base_url", sa.String(length=2048), nullable=True),
        sa.Column("secret_sealed", sa.Text(), nullable=True),
        sa.Column("key_hint", sa.String(length=16), nullable=True),
        sa.Column("otp_sealed", sa.Text(), nullable=True),
        sa.Column("last_used_at", TS, nullable=True),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.id"], name=op.f("fk_accounts_device_id_devices"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["proxy_id"], ["proxies.id"], name=op.f("fk_accounts_proxy_id_proxies")),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_accounts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_accounts")),
        sa.UniqueConstraint("identity_id", "provider", name=op.f("uq_accounts_identity_id")),
    )
    with op.batch_alter_table("accounts", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_accounts_device_id"), ["device_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_accounts_identity_id"), ["identity_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_accounts_proxy_id"), ["proxy_id"], unique=False)
        batch_op.create_index("ix_accounts_workspace_id_provider", ["workspace_id", "provider"], unique=False)

    op.create_table(
        "proxy_checks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("proxy_id", sa.Uuid(), nullable=False),
        sa.Column("at", TS, nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["proxy_id"], ["proxies.id"], name=op.f("fk_proxy_checks_proxy_id_proxies"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_proxy_checks_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proxy_checks")),
    )
    with op.batch_alter_table("proxy_checks", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_proxy_checks_at"), ["at"], unique=False)
        batch_op.create_index("ix_proxy_checks_proxy_id_at", ["proxy_id", "at"], unique=False)
        batch_op.create_index(batch_op.f("ix_proxy_checks_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "proxy_settings",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("interval_minutes", sa.Integer(), nullable=False),
        sa.Column("quality_source", sa.String(length=24), nullable=False),
        sa.Column("warn_below", sa.Integer(), nullable=True),
        sa.Column("default_proxy_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["default_proxy_id"],
            ["proxies.id"],
            name=op.f("fk_proxy_settings_default_proxy_id_proxies"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_proxy_settings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_proxy_settings")),
    )
    op.create_table(
        "toolkit_states",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("fixed", sa.Boolean(), nullable=False),
        sa.Column("differs", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["toolkit_items.id"],
            name=op.f("fk_toolkit_states_item_id_toolkit_items"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("item_id", "provider", name=op.f("pk_toolkit_states")),
    )
    op.create_table(
        "cooldowns",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("scope", sa.String(length=120), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("streak", sa.Integer(), nullable=False),
        sa.Column("until", TS, nullable=True),
        sa.Column("reason", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("updated_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("fk_cooldowns_account_id_accounts"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_cooldowns_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("account_id", "scope", name=op.f("pk_cooldowns")),
    )
    with op.batch_alter_table("cooldowns", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_cooldowns_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "gateway_catalogs",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("models", sa.JSON(), nullable=False),
        sa.Column("fetched_at", TS, nullable=True),
        sa.Column("error_code", sa.String(length=48), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_gateway_catalogs_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_gateway_catalogs_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("account_id", name=op.f("pk_gateway_catalogs")),
    )
    with op.batch_alter_table("gateway_catalogs", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_gateway_catalogs_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "pools",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=True),
        sa.Column("use", sa.String(length=8), nullable=False),
        sa.Column("strategy", sa.String(length=8), nullable=False),
        sa.Column("limit_five_hour", sa.Integer(), nullable=False),
        sa.Column("limit_week", sa.Integer(), nullable=False),
        sa.Column("on_low", sa.String(length=8), nullable=False),
        sa.Column("when_empty", sa.String(length=8), nullable=False),
        sa.Column("sticky", sa.Boolean(), nullable=False),
        sa.Column("pinned_account_id", sa.Uuid(), nullable=True),
        sa.Column("projects", sa.JSON(), nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["pinned_account_id"],
            ["accounts.id"],
            name=op.f("fk_pools_pinned_account_id_accounts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_pools_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pools")),
    )
    with op.batch_alter_table("pools", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_pools_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "quota_states",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("observed_at", TS, nullable=True),
        sa.Column("error", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("asked_at", TS, nullable=True),
        sa.Column("next_at", TS, nullable=True),
        sa.Column("confirm", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_quota_states_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_quota_states_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("account_id", name=op.f("pk_quota_states")),
    )
    with op.batch_alter_table("quota_states", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_quota_states_next_at"), ["next_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_quota_states_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "quota_windows",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("scope", sa.String(length=80), nullable=False),
        sa.Column("remaining", sa.Integer(), nullable=True),
        sa.Column("amount", sa.String(length=40), nullable=True),
        sa.Column("resets_at", TS, nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_quota_windows_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_quota_windows_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quota_windows")),
        sa.UniqueConstraint("account_id", "kind", "scope", name=op.f("uq_quota_windows_account_id")),
    )
    with op.batch_alter_table("quota_windows", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_quota_windows_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "sign_ins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("pool_id", sa.Uuid(), nullable=True),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("url", sa.String(length=4096), nullable=True),
        sa.Column("user_code", sa.String(length=40), nullable=True),
        sa.Column("message", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("trace_id", sa.String(length=32), nullable=True),
        sa.Column("started_by", sa.Uuid(), nullable=True),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("ended_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("fk_sign_ins_account_id_accounts"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.id"], name=op.f("fk_sign_ins_device_id_devices"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["started_by"], ["users.id"], name=op.f("fk_sign_ins_started_by_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_sign_ins_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sign_ins")),
    )
    with op.batch_alter_table("sign_ins", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_sign_ins_account_id"), ["account_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_sign_ins_state"), ["state"], unique=False)
        batch_op.create_index(batch_op.f("ix_sign_ins_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "conversation_bindings",
        sa.Column("pool_id", sa.Uuid(), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("used_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_conversation_bindings_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["pools.id"], name=op.f("fk_conversation_bindings_pool_id_pools"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversation_bindings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("pool_id", "digest", name=op.f("pk_conversation_bindings")),
    )
    with op.batch_alter_table("conversation_bindings", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_conversation_bindings_used_at"), ["used_at"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_conversation_bindings_workspace_id"), ["workspace_id"], unique=False
        )

    op.create_table(
        "gateway_apps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("icon", sa.String(length=32), nullable=False),
        sa.Column("key_digest", sa.String(length=64), nullable=False),
        sa.Column("key_hint", sa.String(length=16), nullable=False),
        sa.Column("pool_id", sa.Uuid(), nullable=True),
        sa.Column("monthly_token_limit", sa.BigInteger(), nullable=True),
        sa.Column("used_month", sa.String(length=7), nullable=True),
        sa.Column("used_tokens", sa.BigInteger(), nullable=False),
        sa.Column("models", sa.JSON(), nullable=True),
        sa.Column("mcp", sa.Boolean(), nullable=False),
        sa.Column("last_used_at", TS, nullable=True),
        sa.Column("revoked_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_gateway_apps_created_by_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["pools.id"], name=op.f("fk_gateway_apps_pool_id_pools"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_gateway_apps_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gateway_apps")),
        sa.UniqueConstraint("key_digest", name=op.f("uq_gateway_apps_key_digest")),
    )
    with op.batch_alter_table("gateway_apps", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_gateway_apps_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "instances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("working_dir", sa.String(length=1024), nullable=False),
        sa.Column("open_mode", sa.String(length=8), nullable=False),
        sa.Column("space", sa.String(length=8), nullable=False),
        sa.Column("copy_from", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("pool_id", sa.Uuid(), nullable=True),
        sa.Column("active_account_id", sa.Uuid(), nullable=True),
        sa.Column("proxy_id", sa.Uuid(), nullable=True),
        sa.Column("args", sa.Text(), nullable=False),
        sa.Column("terminal", sa.String(length=32), nullable=True),
        sa.Column("share", sa.Boolean(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("state_reason", sa.JSON(), nullable=True),
        sa.Column("fix", sa.String(length=24), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("conversation_id", sa.String(length=128), nullable=True),
        sa.Column("trace_id", sa.String(length=32), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("switching", sa.JSON(), nullable=True),
        sa.Column("started_at", TS, nullable=True),
        sa.Column("last_used_at", TS, nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_instances_account_id_accounts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["active_account_id"],
            ["accounts.id"],
            name=op.f("fk_instances_active_account_id_accounts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["copy_from"],
            ["instances.id"],
            name=op.f("fk_instances_copy_from_instances"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_instances_created_by_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.id"], name=op.f("fk_instances_device_id_devices"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["pools.id"], name=op.f("fk_instances_pool_id_pools"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["proxy_id"], ["proxies.id"], name=op.f("fk_instances_proxy_id_proxies"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_instances_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_instances")),
    )
    with op.batch_alter_table("instances", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_instances_active_account_id"), ["active_account_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_instances_device_id"), ["device_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_instances_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "pool_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("pool_id", sa.Uuid(), nullable=False),
        sa.Column("at", TS, nullable=False),
        sa.Column("from_account_id", sa.Uuid(), nullable=True),
        sa.Column("from_name", sa.String(length=80), nullable=False),
        sa.Column("to_account_id", sa.Uuid(), nullable=True),
        sa.Column("to_name", sa.String(length=80), nullable=False),
        sa.Column("instance_id", sa.Uuid(), nullable=True),
        sa.Column("reason", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=False),
        sa.Column("automatic", sa.Boolean(), nullable=False),
        sa.Column("quota", sa.JSON(), nullable=False),
        sa.Column("trace_id", sa.String(length=32), nullable=True),
        sa.Column("reverted_at", TS, nullable=True),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["pools.id"], name=op.f("fk_pool_events_pool_id_pools"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_pool_events_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pool_events")),
    )
    with op.batch_alter_table("pool_events", schema=None) as batch_op:
        batch_op.create_index("ix_pool_events_pool_id_at", ["pool_id", "at"], unique=False)
        batch_op.create_index(batch_op.f("ix_pool_events_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "pool_grants",
        sa.Column("pool_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("monthly_tokens", sa.BigInteger(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["pools.id"], name=op.f("fk_pool_grants_pool_id_pools"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_pool_grants_user_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_pool_grants_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("pool_id", "user_id", name=op.f("pk_pool_grants")),
    )
    with op.batch_alter_table("pool_grants", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_pool_grants_user_id"), ["user_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_pool_grants_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "pool_members",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("pool_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("backup", sa.Boolean(), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.Column("limit_five_hour", sa.Integer(), nullable=True),
        sa.Column("last_picked_at", TS, nullable=True),
        sa.Column("left_at", TS, nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_pool_members_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["pools.id"], name=op.f("fk_pool_members_pool_id_pools"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_pool_members_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("account_id", name=op.f("pk_pool_members")),
    )
    with op.batch_alter_table("pool_members", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_pool_members_pool_id"), ["pool_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_pool_members_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "pool_suggestions",
        sa.Column("pool_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("from_account_id", sa.Uuid(), nullable=False),
        sa.Column("to_account_id", sa.Uuid(), nullable=False),
        sa.Column("instance_ids", sa.JSON(), nullable=False),
        sa.Column("reason", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=False),
        sa.Column("declined_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["from_account_id"],
            ["accounts.id"],
            name=op.f("fk_pool_suggestions_from_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["pools.id"], name=op.f("fk_pool_suggestions_pool_id_pools"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["to_account_id"],
            ["accounts.id"],
            name=op.f("fk_pool_suggestions_to_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_pool_suggestions_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("pool_id", name=op.f("pk_pool_suggestions")),
        sa.UniqueConstraint("id", name=op.f("uq_pool_suggestions_id")),
    )
    with op.batch_alter_table("pool_suggestions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_pool_suggestions_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("external_id", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("project", sa.String(length=1024), nullable=False),
        sa.Column("instance_id", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("updated_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_conversations_account_id_accounts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.id"], name=op.f("fk_conversations_device_id_devices"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["instance_id"],
            ["instances.id"],
            name=op.f("fk_conversations_instance_id_instances"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_conversations_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.UniqueConstraint("device_id", "provider", "external_id", name=op.f("uq_conversations_device_id")),
    )
    with op.batch_alter_table("conversations", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_conversations_updated_at"), ["updated_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_conversations_workspace_id"), ["workspace_id"], unique=False)

    op.create_table(
        "gateway_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("app_id", sa.Uuid(), nullable=True),
        sa.Column("app_name", sa.String(length=80), nullable=False),
        sa.Column("at", TS, nullable=False),
        sa.Column("protocol", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("route", sa.JSON(), nullable=False),
        sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("note", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True),
        sa.Column("tokens", sa.JSON(), nullable=True),
        sa.Column("streamed", sa.Boolean(), nullable=False),
        sa.Column("first_output_ms", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["app_id"],
            ["gateway_apps.id"],
            name=op.f("fk_gateway_requests_app_id_gateway_apps"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_gateway_requests_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gateway_requests")),
    )
    with op.batch_alter_table("gateway_requests", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_gateway_requests_app_id"), ["app_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_gateway_requests_at"), ["at"], unique=False)
        batch_op.create_index("ix_gateway_requests_workspace_id_at", ["workspace_id", "at"], unique=False)

    op.create_table(
        "instance_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("instance_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("pid", sa.Integer(), nullable=True),
        sa.Column("process_started_at", sa.Double(), nullable=True),
        sa.Column("conversation_id", sa.String(length=128), nullable=True),
        sa.Column("started_at", TS, nullable=False),
        sa.Column("ended_at", TS, nullable=True),
        sa.Column("end_code", sa.String(length=48), nullable=True),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("started_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_instance_runs_account_id_accounts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["instance_id"],
            ["instances.id"],
            name=op.f("fk_instance_runs_instance_id_instances"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["started_by"], ["users.id"], name=op.f("fk_instance_runs_started_by_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_instance_runs_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_instance_runs")),
    )
    with op.batch_alter_table("instance_runs", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_instance_runs_conversation_id"), ["conversation_id"], unique=False
        )
        batch_op.create_index(
            "ix_instance_runs_instance_id_started_at", ["instance_id", "started_at"], unique=False
        )

    with op.batch_alter_table("notification_events", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("title_reason", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("detail_reason", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True)
        )

    with op.batch_alter_table("notifications", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("title_reason", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("detail_reason", thingprism.core.db.ReasonColumn(none_as_null=True), nullable=True)
        )

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("language", sa.String(length=8), server_default="auto", nullable=False))


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
