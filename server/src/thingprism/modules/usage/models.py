import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, utcnow
from thingprism.core.ids import uuid7


class UsageRecord(Base):
    """The tokens of one answer, reported by the gateway or read from a tool's own files.

    Accounts, devices, instances and members are kept by ID without foreign keys: the history outlives
    them. ``None`` for the account means nobody can tell whose it was; it is never guessed.
    """

    __tablename__ = "usage_records"
    __table_args__ = (
        # The same answer reported again (a resent batch, a resumed or copied conversation) is one row.
        Index("uq_usage_records_key", "workspace_id", "source", "provider", "external_id", unique=True),
        Index("ix_usage_records_workspace_id_response_id", "workspace_id", "response_id"),
        Index("ix_usage_records_workspace_id_slot", "workspace_id", "slot"),
        # A member's month is added up before every request of theirs.
        Index("ix_usage_records_workspace_id_user_id_slot", "workspace_id", "user_id", "slot"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(8))
    """``gateway`` or ``tool``."""
    provider: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(200))
    """What the reporter calls this answer: the message ID in a tool's file, the gateway's request ID."""
    response_id: Mapped[str] = mapped_column(String(200))
    """The provider's own ID of the answer. A tool that runs through the gateway is seen twice; the two
    rows meet here."""
    superseded: Mapped[bool] = mapped_column(default=False)
    """The gateway counted this answer too, so this row is left out of every sum."""
    account_id: Mapped[uuid.UUID | None]
    user_id: Mapped[uuid.UUID | None]
    device_id: Mapped[uuid.UUID | None]
    instance_id: Mapped[uuid.UUID | None]
    model: Mapped[str] = mapped_column(String(120), default="")
    project: Mapped[str] = mapped_column(String(500), default="")
    conversation_id: Mapped[str] = mapped_column(String(200), default="")
    at: Mapped[datetime]
    slot: Mapped[int]
    """The quarter of an hour ``at`` falls in, counted from 1970. Every time zone's day starts at a
    quarter, so days can be put together in whatever zone the reader is in."""
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    """How long the answer was being made: from ``at`` on for the gateway, until ``at`` for a tool, which
    notes an answer when it is there. ``None``: nobody knows."""
    known: Mapped[bool] = mapped_column(default=True)
    """False when the provider reported no usage: the request counts, its tokens stay unknown."""
    input: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_write: Mapped[int] = mapped_column(BigInteger, default=0)
    output: Mapped[int] = mapped_column(BigInteger, default=0)
    reasoning: Mapped[int | None] = mapped_column(BigInteger)
    total: Mapped[int] = mapped_column(BigInteger, default=0)
    raw: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """The provider's own usage object, so that a wrong rule can be corrected by counting again."""
    recorded_at: Mapped[datetime] = mapped_column(default=utcnow)


class UsageSettings(Base):
    """What a workspace gives each of its members. No row: as much as they want."""

    __tablename__ = "usage_settings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    member_tokens: Mapped[int | None] = mapped_column(BigInteger)
    """Tokens per member and month; ``None``: no limit."""
    at_limit: Mapped[str] = mapped_column(String(8), default="stop")
    """``stop`` until the next month, or only ``tell``."""


class MemberLimit(Base):
    """A member's own limit, and what they were told about it this month."""

    __tablename__ = "member_limits"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    own: Mapped[bool] = mapped_column(default=False)
    """False: the workspace's limit applies, and the row only remembers what was told."""
    tokens: Mapped[int | None] = mapped_column(BigInteger)
    told_month: Mapped[str | None] = mapped_column(String(7))
    told_percent: Mapped[int] = mapped_column(default=0)
