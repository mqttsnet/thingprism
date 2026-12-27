import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, utcnow
from thingprism.core.ids import uuid7


class AuditEvent(Base):
    """Who did what, when, in which workspace, with which account and proxy. Append-only.

    Targets are stored by ID and label without foreign keys, so the record outlives what it names.
    """

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_workspace_id_created_at", "workspace_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor_name: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(48))
    target_type: Mapped[str | None] = mapped_column(String(24))
    target_id: Mapped[uuid.UUID | None]
    target_label: Mapped[str] = mapped_column(String(200), default="")
    account_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    proxy_id: Mapped[uuid.UUID | None]
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    via: Mapped[str | None] = mapped_column(String(64))
    """What the member acted through when it was not a page: ``mcp:<token>``
    (``thingprism.core.invocation``)."""
    via_label: Mapped[str | None] = mapped_column(String(120))
    private_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    """About something only this person may know of, such as their own account: shown to nobody else."""
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class SecurityEvent(Base):
    """Sign-ins, second factors, sessions and user administration, for the whole installation.

    Not tied to a workspace: a failed sign-in has none, and super admins act above workspaces. The
    user is kept by ID and address without a foreign key, so the record outlives what it names.
    Also the source for sign-in limits (recent failures per address, per IP, per user).
    """

    __tablename__ = "security_events"
    __table_args__ = (
        Index("ix_security_events_created_at", "created_at"),
        Index("ix_security_events_user_id_created_at", "user_id", "created_at"),
        Index("ix_security_events_email_created_at", "email", "created_at"),
        Index("ix_security_events_ip_created_at", "ip", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    action: Mapped[str] = mapped_column(String(48))
    user_id: Mapped[uuid.UUID | None]
    """Whose account the event concerns."""
    email: Mapped[str] = mapped_column(String(254), default="")
    """The account's address, or the address typed into a failed sign-in."""
    actor_id: Mapped[uuid.UUID | None]
    """Who acted: the user themself, or the super admin who changed their account."""
    actor_name: Mapped[str] = mapped_column(String(80), default="")
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str] = mapped_column(String(200), default="")
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
