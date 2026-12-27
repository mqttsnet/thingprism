import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class Proxy(Timestamped, Base):
    """An outbound proxy that accounts and instances go through, with what the last checks found.

    The password is sealed. Whatever could not be found out is ``NULL``, never zero.
    """

    __tablename__ = "proxies"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    auto_named: Mapped[bool] = mapped_column(default=False)
    """The user gave no name: it follows the place of the exit, such as 洛杉矶 2."""
    kind: Mapped[str] = mapped_column(String(8))
    host: Mapped[str] = mapped_column(String(253))
    port: Mapped[int]
    username: Mapped[str | None] = mapped_column(String(128))
    password_sealed: Mapped[str | None] = mapped_column(Text)
    password_hint: Mapped[str | None] = mapped_column(String(8))
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), index=True
    )
    """The computer that reaches it, for a proxy program running there. ``NULL``: the server checks it."""

    # How it was at the last check.
    state: Mapped[str] = mapped_column(String(12), default="unknown")
    """``ok``, ``down``, ``changed`` (the exit moved to another country) or ``unknown``."""
    error_code: Mapped[str | None] = mapped_column(String(48))
    """Why the last check failed, although the proxy may still count as working."""
    failures: Mapped[int] = mapped_column(default=0)
    """Failed checks in a row; ``down`` begins with the third."""
    latency_ms: Mapped[int | None]
    reach: Mapped[dict[str, int | None]] = mapped_column(JSON, default=dict)
    """Milliseconds to each vendor's official host, by provider; ``None``: not reached."""
    checked_at: Mapped[datetime | None]

    # Where it comes out. The exit that accounts rely on changes only when the user accepts it.
    exit_ip: Mapped[str | None] = mapped_column(String(64), index=True)
    exit_country: Mapped[str | None] = mapped_column(String(2))
    exit_city: Mapped[str | None] = mapped_column(String(80))
    exit_isp: Mapped[str | None] = mapped_column(String(120))
    exit_timezone: Mapped[str | None] = mapped_column(String(64))
    exit_locale: Mapped[str | None] = mapped_column(String(16))
    exit_checked_at: Mapped[datetime | None]
    pending_exit: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """The new exit while ``state`` is ``changed``."""

    # What the user chose.
    quality_source: Mapped[str | None] = mapped_column(String(24))
    """``NULL``: the workspace's choice."""
    expires_on: Mapped[date | None]
    on_down: Mapped[str] = mapped_column(String(8), default="pause")
    """``pause`` the accounts, or use the ``backup``. Never a direct connection."""
    backup_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("proxies.id", ondelete="SET NULL"))
    hold_on_country_change: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class ProxyCheck(Base):
    """One check, for the latency chart. Kept for two days."""

    __tablename__ = "proxy_checks"
    __table_args__ = (Index("ix_proxy_checks_proxy_id_at", "proxy_id", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    proxy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proxies.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    latency_ms: Mapped[int | None]
    """``NULL``: the check failed."""


class ProxySettings(Base):
    """A workspace's choices for all of its proxies. No row means the defaults."""

    __tablename__ = "proxy_settings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    interval_minutes: Mapped[int] = mapped_column(default=10)
    """0: no scheduled checks."""
    quality_source: Mapped[str] = mapped_column(String(24), default="coffee")
    warn_below: Mapped[int | None]
    """Warn when an exit is less clean than this; ``NULL``: never. Without a default: SQLAlchemy would
    use it for an explicit "never", too."""
    default_proxy_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("proxies.id", ondelete="SET NULL"))


class IpQuality(Base):
    """What one website says about one address: a cache for the whole installation, because the
    sites answer only so many questions a day and several proxies may share an exit."""

    __tablename__ = "ip_quality"

    ip: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(24), primary_key=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """The last useful answer; kept when later questions are refused."""
    checked_at: Mapped[datetime | None]
    """When ``result`` was given."""
    tried_at: Mapped[datetime] = mapped_column(default=utcnow)
    error_code: Mapped[str | None] = mapped_column(String(48))
    """Why the latest question got no answer."""
