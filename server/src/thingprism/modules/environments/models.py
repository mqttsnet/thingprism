import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason


class AccountEnvironment(Base):
    """What was chosen for the pages of one account, shared by all of its logins. No row: the defaults of
    ``EnvironmentSettings``, which has the meaning of every column."""

    __tablename__ = "account_environments"

    identity_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    """``accounts.identity_id``. Not a foreign key: the first login may go while others stay."""
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    timezone: Mapped[str | None] = mapped_column(String(64))
    locale: Mapped[str | None] = mapped_column(String(16))
    geolocation: Mapped[str] = mapped_column(String(8))
    webrtc_proxy_only: Mapped[bool]
    block_local: Mapped[bool]
    stop_when_proxy_down: Mapped[bool]
    on_ip_change: Mapped[str] = mapped_column(String(8))
    stop_on_country_change: Mapped[bool]
    engine: Mapped[str] = mapped_column(String(16))
    window: Mapped[dict[str, Any]] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class EnvironmentPlace(Base):
    """An environment on one computer: page data exists there, and what a check read there. Without an
    identity it is the computer itself, looked at with an empty profile."""

    __tablename__ = "environment_places"
    __table_args__ = (UniqueConstraint("device_id", "identity_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    identity_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    opened_at: Mapped[datetime | None]
    """When a page was last opened there. ``None``: never, so nothing is stored there either."""
    exit_ip: Mapped[str | None] = mapped_column(String(64))
    """The address the pages last went out with, to notice another one."""
    check_state: Mapped[str] = mapped_column(String(8), default="")
    """``running``, ``done``, ``failed``, or empty: never checked."""
    check_reason: Mapped[Reason | None]
    seen: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """``runner.environments.Seen`` of the last check that worked."""
    checked_at: Mapped[datetime | None]
