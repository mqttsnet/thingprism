import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class Proxy(Timestamped, Base):
    """An outbound proxy an environment's browser goes through. The password is sealed."""

    __tablename__ = "proxies"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(8))
    host: Mapped[str] = mapped_column(String(253))
    port: Mapped[int]
    username: Mapped[str | None] = mapped_column(String(128))
    password_sealed: Mapped[str | None] = mapped_column(Text)
    password_hint: Mapped[str | None] = mapped_column(String(8))
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    check_ip: Mapped[str | None] = mapped_column(String(64))
    check_location: Mapped[str | None] = mapped_column(String(120))
    check_latency_ms: Mapped[int | None]
    check_error: Mapped[str | None] = mapped_column(String(300))
    checked_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class Runner(Timestamped, Base):
    """A process that holds environments and drives their browsers.

    ``embedded`` runs inside the server (personal mode); ``remote`` connects with a token.
    """

    __tablename__ = "runners"
    __table_args__ = (
        # One embedded runner per workspace, however many requests ask for it at once.
        Index(
            "uq_runners_embedded_workspace_id",
            "workspace_id",
            unique=True,
            sqlite_where=text("kind = 'embedded'"),
            postgresql_where=text("kind = 'embedded'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(16))
    token_digest: Mapped[str | None] = mapped_column(String(64), unique=True)
    version: Mapped[str] = mapped_column(String(32), default="")
    capabilities: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    last_seen_at: Mapped[datetime | None]


class PlatformAccount(Timestamped, Base):
    """An account on a publishing platform, used through its environment."""

    __tablename__ = "platform_accounts"
    __table_args__ = (Index("ix_platform_accounts_workspace_id_platform", "workspace_id", "platform"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(80))
    platform_uid: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(24), default="logged_out")
    status_reason: Mapped[str | None] = mapped_column(String(300))
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    notes: Mapped[str] = mapped_column(String(500), default="")
    paused_at: Mapped[datetime | None]
    paused_reason: Mapped[str | None] = mapped_column(String(300))
    failure_streak: Mapped[int] = mapped_column(default=0)
    last_login_at: Mapped[datetime | None]
    last_checked_at: Mapped[datetime | None]
    """When a login check last finished, whatever it found. Checks before a scheduled post skip
    accounts checked recently."""
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class AccountGrant(Timestamped, Base):
    """A member allowed to use an account. Removed with the membership."""

    __tablename__ = "account_grants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "user_id"],
            ["memberships.workspace_id", "memberships.user_id"],
            ondelete="CASCADE",
            name="fk_account_grants_membership",
        ),
    )

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, index=True)
    workspace_id: Mapped[uuid.UUID]


class Environment(Timestamped, Base):
    """An isolated browser profile for one account: its own data directory, locale, time zone,
    window size and proxy, held by one runner. No fingerprint changes of any kind."""

    __tablename__ = "environments"
    __table_args__ = (UniqueConstraint("account_id", name="uq_environments_account_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("platform_accounts.id", ondelete="CASCADE"))
    runner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("runners.id", ondelete="SET NULL"), index=True
    )
    proxy_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("proxies.id", ondelete="SET NULL"), index=True
    )
    locale: Mapped[str] = mapped_column(String(16), default="zh-CN")
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Shanghai")
    viewport_width: Mapped[int] = mapped_column(default=1280)
    viewport_height: Mapped[int] = mapped_column(default=800)
    block_on_exit_change: Mapped[bool] = mapped_column(default=False)
    exit_ip: Mapped[str | None] = mapped_column(String(64))
    exit_location: Mapped[str | None] = mapped_column(String(120))
    exit_checked_at: Mapped[datetime | None]
    exit_changed_at: Mapped[datetime | None]
    """Set when the exit address differs from the one seen before; cleared when a member confirms."""
    previous_exit_ip: Mapped[str | None] = mapped_column(String(64))
    last_started_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class AccountLease(Base):
    """Rule R1: one operation per account at a time (a publish job, a login or a takeover).

    A publish job whose result is unknown keeps the lease until a member confirms it.
    """

    __tablename__ = "account_leases"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    holder_kind: Mapped[str] = mapped_column(String(16))
    holder_id: Mapped[uuid.UUID]
    holder_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    runner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runners.id", ondelete="SET NULL"))
    acquired_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime | None]


class BrowserSession(Timestamped, Base):
    """A member working in an account's browser through the screen stream: logging in, passing a
    platform check or finishing a post by hand. Holds the account's lease while open."""

    __tablename__ = "browser_sessions"
    __table_args__ = (Index("ix_browser_sessions_runner_id_status", "runner_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("platform_accounts.id", ondelete="CASCADE"))
    runner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runners.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="requested")
    url: Mapped[str | None] = mapped_column(String(2048))
    job_id: Mapped[uuid.UUID | None]
    """The publish job being finished by hand, for ``kind=finish``."""
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    opened_at: Mapped[datetime | None]
    heartbeat_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    end_reason: Mapped[str | None] = mapped_column(String(300))
    logged_in: Mapped[bool | None]


class BrowserScreen(Base):
    """What an open browser session shows and the input waiting for its page, for every API process
    to see (team mode: the runner may post frames to one replica while the member polls another).
    One row per session, deleted when the session ends (``hub.DatabaseHub``)."""

    __tablename__ = "browser_screens"

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("browser_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    frame: Mapped[bytes | None] = mapped_column(LargeBinary)
    """The latest JPEG."""
    seq: Mapped[int] = mapped_column(default=0)
    """Counts the frames, so a viewer asks only for a newer one."""
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    """``FrameMeta`` of the latest frame: the page's address and title."""
    pending: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    """``InputAction``s the member sent that the runner has not collected yet."""
    closed: Mapped[bool] = mapped_column(default=False)
    """The member closed the session; the runner closes the page when it next sends a frame."""
    pushed_at: Mapped[datetime | None]
    viewed_at: Mapped[datetime]
    """When a viewer last asked for the frame (renewed at most once a second)."""
