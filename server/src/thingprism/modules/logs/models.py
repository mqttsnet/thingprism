import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason


class LogEventRow(Base):
    """One step of one action, already redacted. What the 日志 page shows; see ``core.trace``."""

    __tablename__ = "log_events"
    __table_args__ = (
        Index("ix_log_events_workspace_id_id", "workspace_id", "id"),
        Index("ix_log_events_trace_id", "trace_id"),
        Index("ix_log_events_at", "at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    """UUIDv7, so newer events have larger IDs: the page and the stream continue from one."""
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    """``None`` for what concerns the whole server; only platform admins see it."""
    at: Mapped[datetime] = mapped_column(default=utcnow)
    trace_id: Mapped[str] = mapped_column(String(32))
    level: Mapped[str] = mapped_column(String(8))
    area: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(String(300))
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    step: Mapped[str | None] = mapped_column(String(48))
    state: Mapped[str | None] = mapped_column(String(8))
    reason: Mapped[Reason | None]
    duration_ms: Mapped[int | None]
    refs: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    hint: Mapped[Reason | None]
    action: Mapped[str | None] = mapped_column(String(32))
    count: Mapped[int] = mapped_column(default=1)
    """How often it happened within the same minute."""


class LogRef(Base):
    """Which events are about which account, pool, instance…, so that each can show its own."""

    __tablename__ = "log_refs"

    ref_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("log_events.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class LogSettings(Base):
    """How long a workspace keeps its log. No row means the defaults."""

    __tablename__ = "log_settings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    keep_days: Mapped[int]
    detailed_until: Mapped[datetime | None]
    """Detailed technical logging is on until then; it turns itself off."""
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
