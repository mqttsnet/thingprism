import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class MailSettings(Timestamped, Base):
    """The workspace's outgoing mail server. The password is sealed with ``SecretBox``."""

    __tablename__ = "mail_settings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(default=False)
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int]
    security: Mapped[str] = mapped_column(String(16))
    username: Mapped[str] = mapped_column(String(254), default="")
    password_sealed: Mapped[str | None] = mapped_column(Text)
    from_address: Mapped[str] = mapped_column(String(254))
    from_name: Mapped[str] = mapped_column(String(80), default="")
    site_url: Mapped[str] = mapped_column(String(255), default="")
    """Where members open ThingPrism; links in mail start here."""
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class OutboundMail(Timestamped, Base):
    """One message to send. The mailer sends queued rows and retries failures a few times."""

    __tablename__ = "outbound_mail"
    __table_args__ = (Index("ix_outbound_mail_status_next_attempt_at", "status", "next_attempt_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    to_address: Mapped[str] = mapped_column(String(254))
    kind: Mapped[str] = mapped_column(String(16))
    """``invitation`` or ``digest``."""
    ref_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    subject: Mapped[str] = mapped_column(String(200))
    body_text: Mapped[str] = mapped_column(Text)
    body_html: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    """``queued``, ``sending``, ``sent`` or ``failed``."""
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_error: Mapped[str | None] = mapped_column(String(300))
    sent_at: Mapped[datetime | None]


class NotificationEvent(Timestamped, Base):
    """Something one member should hear about. Events wait a little and go out together in one mail."""

    __tablename__ = "notification_events"
    __table_args__ = (Index("ix_notification_events_pending", "workspace_id", "user_id", "mail_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(String(500), default="")
    link: Mapped[str] = mapped_column(String(300), default="")
    """A path inside the web app, such as ``/w/<id>/publish``."""
    ref_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    mail_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("outbound_mail.id", ondelete="SET NULL"))
    """Set once the event is in a mail; ``None`` while it waits."""


class NotificationPreference(Timestamped, Base):
    """What a member turned off. Everything is on until they do."""

    __tablename__ = "notification_preferences"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    muted: Mapped[list[Any]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
