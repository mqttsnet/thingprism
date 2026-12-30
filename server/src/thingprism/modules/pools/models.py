import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason


class Pool(Timestamped, Base):
    __tablename__ = "pools"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    """A launch pool belongs to the person whose logins are in it, and only they see it. ``None``: the
    workspace's, as every gateway pool is."""
    name: Mapped[str] = mapped_column(String(80))
    provider: Mapped[str | None] = mapped_column(String(40))
    """A launch pool holds accounts of one provider; a gateway pool mixes API keys and names none."""
    use: Mapped[str] = mapped_column(String(8))
    """``launch`` or ``gateway``."""
    strategy: Mapped[str] = mapped_column(String(8), default="most")
    limit_five_hour: Mapped[int] = mapped_column(default=15)
    limit_week: Mapped[int] = mapped_column(default=5)
    on_low: Mapped[str] = mapped_column(String(8), default="ask")
    when_empty: Mapped[str] = mapped_column(String(8), default="wait")
    sticky: Mapped[bool] = mapped_column(default=True)
    pinned_account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class PoolMemberRow(Base):
    """An account in a pool. The account is the key: it belongs to one pool at most, so that its quota
    is not counted twice."""

    __tablename__ = "pool_members"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    pool_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pools.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    backup: Mapped[bool] = mapped_column(default=False)
    paused: Mapped[bool] = mapped_column(default=False)
    limit_five_hour: Mapped[int | None]
    weight: Mapped[int] = mapped_column(default=1)
    """Relative share for weighted scheduling (1–10); bigger accounts take proportionally more load."""
    max_concurrency: Mapped[int | None] = mapped_column(default=None)
    """Optional cap on simultaneous requests/windows on this member; excess spills over to another."""
    pick_count: Mapped[int] = mapped_column(default=0)
    """Running pick counter used by weighted scheduling so ratios stay smooth across requests."""
    last_picked_at: Mapped[datetime | None]
    """For taking turns: the account that has waited longest goes next."""
    left_at: Mapped[datetime | None]
    """Set when a switch left this account because it ran low: it is not gone back to before it has
    recovered."""


class PoolSuggestion(Timestamped, Base):
    """A switch waiting for a member's yes (``on_low = ask``). One per pool at a time."""

    __tablename__ = "pool_suggestions"

    pool_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pools.id", ondelete="CASCADE"), primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    id: Mapped[uuid.UUID] = mapped_column(unique=True, default=uuid7)
    from_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    to_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    instance_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    reason: Mapped[Reason]
    declined_at: Mapped[datetime | None]
    """A refused suggestion stays, so the same one is not made again until the account recovers."""


class ConversationBinding(Base):
    """Which account a gateway conversation uses. The conversation is kept only as a digest."""

    __tablename__ = "conversation_bindings"

    pool_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pools.id", ondelete="CASCADE"), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    used_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class PoolEvent(Base):
    """One switch that happened. Accounts and instances are kept by ID without foreign keys, and with
    the name they had, so the history outlives them."""

    __tablename__ = "pool_events"
    __table_args__ = (Index("ix_pool_events_pool_id_at", "pool_id", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    pool_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pools.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(default=utcnow)
    from_account_id: Mapped[uuid.UUID | None]
    from_name: Mapped[str] = mapped_column(String(80), default="")
    to_account_id: Mapped[uuid.UUID | None]
    to_name: Mapped[str] = mapped_column(String(80), default="")
    instance_id: Mapped[uuid.UUID | None]
    reason: Mapped[Reason]
    automatic: Mapped[bool]
    quota: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    """What was left of both accounts at that moment: ``{"from": 12, "to": 81}``, null for unknown."""
    trace_id: Mapped[str | None] = mapped_column(String(32))
    reverted_at: Mapped[datetime | None]
