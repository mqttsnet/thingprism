import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason


class GatewaySettings(Base):
    """Whether the gateway answers and who may connect. No row means the defaults."""

    __tablename__ = "gateway_settings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(default=True)
    scope: Mapped[str] = mapped_column(String(8), default="local")
    """``local`` (this computer), ``lan`` or ``server``."""


class GatewayApp(Timestamped, Base):
    """One application with a key of its own. Only the key's digest is stored."""

    __tablename__ = "gateway_apps"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(80))
    icon: Mapped[str] = mapped_column(String(32), default="")
    key_digest: Mapped[str] = mapped_column(String(64), unique=True)
    key_hint: Mapped[str] = mapped_column(String(16))
    pool_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pools.id", ondelete="SET NULL"))
    """The keys it may use. ``NULL`` when it has every one, and when its pool was dissolved: ``every_key``
    tells the two apart, so that nobody gets more because something was deleted."""
    every_key: Mapped[bool] = mapped_column(default=False)
    """Every API key account of the workspace."""
    enabled: Mapped[bool] = mapped_column(default=True)
    """Temporarily pause an app without revoking its key."""
    rpm_limit: Mapped[int | None] = mapped_column(default=None)
    """Optional per-app requests-per-minute limit to stop runaway loops."""
    daily_token_limit: Mapped[int | None] = mapped_column(BigInteger, default=None)
    used_day: Mapped[str | None] = mapped_column(String(10), default=None)
    """The UTC date (``2026-12-30``) that ``used_tokens_today`` counts."""
    used_tokens_today: Mapped[int] = mapped_column(BigInteger, default=0)
    monthly_token_limit: Mapped[int | None] = mapped_column(BigInteger)
    used_month: Mapped[str | None] = mapped_column(String(7))
    """The month (UTC, ``2026-12``) that ``used_tokens`` counts."""
    used_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(default=None)
    """Optional expiry timestamp after which the key stops working."""
    models: Mapped[list[str] | None] = mapped_column(JSON)
    """The only models it may use; ``NULL``: all."""
    mcp: Mapped[bool] = mapped_column(default=False)
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    """Disconnected. The row stays for a while so that it can be undone."""


class GatewayModel(Base):
    """What the user changed about a model, or an alias. Models nobody touched have no row."""

    __tablename__ = "gateway_models"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    alias_of: Mapped[str | None] = mapped_column(String(200))
    enabled: Mapped[bool] = mapped_column(default=True)
    order: Mapped[list[str] | None] = mapped_column(JSON)
    """Account ids in the order they are tried; ``NULL``: the pool decides."""
    fallback_models: Mapped[list[str] | None] = mapped_column(JSON, default=None)
    """Ordered model names tried when every account offering this model fails or is resting."""


class GatewayCatalog(Base):
    """The models an account offers, as its vendor listed them."""

    __tablename__ = "gateway_catalogs"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    models: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)
    """``{"id": the vendor's name, "name": the name without the vendor's prefix}``; with ``"for": "other"``
    when it is not for conversations."""
    fetched_at: Mapped[datetime | None]
    error_code: Mapped[str | None] = mapped_column(String(48))
    """Why the last question for the list got no answer; the list before it stays."""


class GatewayRequest(Base):
    """One request, without its content. Kept for thirty days."""

    __tablename__ = "gateway_requests"
    __table_args__ = (Index("ix_gateway_requests_workspace_id_at", "workspace_id", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("gateway_apps.id", ondelete="SET NULL"), index=True
    )
    app_name: Mapped[str] = mapped_column(String(80))
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    protocol: Mapped[str] = mapped_column(String(16))
    model: Mapped[str] = mapped_column(String(200))
    """As the application asked for it."""
    route: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    """Every upstream tried, in order: ``provider``, ``account_id`` and ``code`` (why it was left)."""
    status: Mapped[int]
    """The HTTP status the application got."""
    note: Mapped[Reason | None]
    """Why it was refused or not answered, or that another account stepped in."""
    tokens: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """A ``TokenCount``; ``NULL``: the vendor reported none."""
    streamed: Mapped[bool] = mapped_column(default=False)
    first_output_ms: Mapped[int | None]
    duration_ms: Mapped[int | None]
    trace_id: Mapped[str | None] = mapped_column(String(64))
    client_ip: Mapped[str | None] = mapped_column(String(64), default=None)
    client_scope: Mapped[str | None] = mapped_column(String(16), default=None)
    """``local``, ``lan`` or ``remote``."""


class GatewayInFlight(Base):
    """Active gateway requests mirrored across replicas for shared concurrency limits and remote stops."""

    __tablename__ = "gateway_in_flight"

    request_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    app_id: Mapped[uuid.UUID] = mapped_column(index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    account_id: Mapped[uuid.UUID | None] = mapped_column(index=True, default=None)
    replica_id: Mapped[str] = mapped_column(String(64), index=True)
    started_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    stop_reason: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
