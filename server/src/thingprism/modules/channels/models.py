import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class OfficialApp(Timestamped, Base):
    """The developer app a workspace registered on a platform (client ID and sealed secret)."""

    __tablename__ = "official_apps"
    __table_args__ = (
        UniqueConstraint("workspace_id", "platform", name="uq_official_apps_workspace_platform"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(32))
    client_id: Mapped[str] = mapped_column(String(255))
    secret_sealed: Mapped[str] = mapped_column(Text)
    secret_hint: Mapped[str] = mapped_column(String(8))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class ChannelSettings(Base):
    """Per-workspace settings for official APIs."""

    __tablename__ = "channel_settings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    public_url: Mapped[str] = mapped_column(String(255), default="")
    """Where platforms reach this server: the OAuth callback and picture links start here."""
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class AccountConnection(Timestamped, Base):
    """An account's authorization on an official API. Tokens are sealed; only names are readable."""

    __tablename__ = "account_connections"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[str] = mapped_column(String(32))
    uid: Mapped[str] = mapped_column(String(160))
    name: Mapped[str] = mapped_column(String(160))
    tokens_sealed: Mapped[str] = mapped_column(Text)
    """JSON ``{access, refresh, secrets}``, sealed for this account."""
    expires_at: Mapped[datetime | None]
    targets: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    """Where the account can post when it covers several places: ``[{id, name}]``."""
    target_id: Mapped[str | None] = mapped_column(String(160))
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    connected_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    connected_at: Mapped[datetime] = mapped_column(default=utcnow)
    refreshed_at: Mapped[datetime | None]
    refresh_error: Mapped[str | None] = mapped_column(String(300))
