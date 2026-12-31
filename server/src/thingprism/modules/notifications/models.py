import uuid
from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import JSON, Dialect, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason

from .schemas import Card


class CardColumn(TypeDecorator[Card]):
    """How a notification is shown, kept as JSON. One this version cannot read is as good as none: the
    notification still has its sentence."""

    impl = JSON(none_as_null=True)
    cache_ok = True

    def process_bind_param(self, value: Card | None, dialect: Dialect) -> dict[str, Any] | None:
        return None if value is None else value.model_dump(mode="json", exclude_defaults=True)

    def process_result_value(self, value: dict[str, Any] | None, dialect: Dialect) -> Card | None:
        try:
            return None if value is None else Card.model_validate(value)
        except ValidationError:
            return None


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
    error: Mapped[Reason | None]
    """Why the latest try failed."""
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
    title_reason: Mapped[Reason | None]
    """The same with its code and parameters, to say it in the reader's language."""
    detail: Mapped[str] = mapped_column(String(500), default="")
    detail_reason: Mapped[Reason | None]
    link: Mapped[str] = mapped_column(String(300), default="")
    """A path inside the web app, such as ``/w/<id>/accounts``."""
    ref_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    matter: Mapped[str | None] = mapped_column(String(80))
    """See ``Notification.matter``. Settled before the mail goes out, it is not mailed."""
    mail_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("outbound_mail.id", ondelete="SET NULL"))
    """Set once the event is in a mail; ``None`` while it waits."""


class NotificationPreference(Timestamped, Base):
    """How a member wants to hear of things; the inbox always has them. Only what they changed is kept, so
    that a better default reaches everybody else."""

    __tablename__ = "notification_preferences"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    muted: Mapped[list[Any]] = mapped_column(JSON, default=list)
    """Categories not sent by mail."""
    choices: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    """Category -> ``{"banner": bool, "sound": bool}``, only what differs from ``choices``' defaults."""
    quiet_in_front: Mapped[bool] = mapped_column(default=True)
    """Nothing pops up about a window they are looking at."""
    everywhere: Mapped[bool] = mapped_column(default=False)
    """On every computer, not only on the one in use."""
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class Notification(Timestamped, Base):
    """One thing one person should know about, in their inbox until they delete it or it gets old.
    Without a workspace it concerns the whole server (a new version) and shows in every workspace."""

    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_workspace_id_user_id_id", "workspace_id", "user_id", "id"),
        Index("ix_notifications_workspace_id_user_id_read_at", "workspace_id", "user_id", "read_at"),
        Index("ix_notifications_workspace_id_matter", "workspace_id", "matter"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    """UUIDv7, so newer notifications have larger IDs: the client polls with ``after``."""
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(32))
    level: Mapped[str] = mapped_column(String(16), default="info")
    """``info``, ``success``, ``warning`` or ``error``."""
    title: Mapped[str] = mapped_column(String(200))
    title_reason: Mapped[Reason | None]
    """The same with its code and parameters, to say it in the reader's language."""
    detail: Mapped[str] = mapped_column(String(500), default="")
    detail_reason: Mapped[Reason | None]
    card: Mapped[Card | None] = mapped_column(CardColumn())
    """How it is shown. ``None`` for one from before 0.2: it is shown by its sentence."""
    link: Mapped[str] = mapped_column(String(300), default="")
    """A path inside the web app, such as ``/w/<id>/accounts``."""
    ref_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    matter: Mapped[str | None] = mapped_column(String(80))
    """What it is about, under the id of its to-do (``proxy:<id>``). Until that is settled nobody is told
    of it again."""
    settled_at: Mapped[datetime | None]
    shown_at: Mapped[datetime | None]
    """When it popped up somewhere, or was seen without that: one person is disturbed once."""
    read_at: Mapped[datetime | None]
    cleared_at: Mapped[datetime | None]
    """When the person put it away: nobody sees it any more. The row stays for a while, because it says that
    they were told; without it the same thing would be told again at the next look."""


class NotificationPlace(Base):
    """A browser or desktop app of a person that has ThingPrism open, or had until lately: where they are
    now, and since when they are nowhere."""

    __tablename__ = "notification_places"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    place_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    """Made and kept by the browser or app."""
    kind: Mapped[str] = mapped_column(String(8))
    """``desktop``, ``browser`` or ``phone``."""
    able: Mapped[bool]
    """It can show something now: a system notification, or a card because the page is in front."""
    seen_at: Mapped[datetime]
    active_at: Mapped[datetime]
    """When the person last touched it."""


class Announcement(Timestamped, Base):
    """A notice with a lifetime. ``workspace_id`` is ``None`` for one from a super admin to every user."""

    __tablename__ = "announcements"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text, default="")
    """Plain text; line breaks are kept, nothing is rendered as HTML."""
    level: Mapped[str] = mapped_column(String(16), default="info")
    display: Mapped[str] = mapped_column(String(16), default="panel")
    """``panel`` (overview and inbox), ``banner`` (also atop every page) or ``popup`` (also a dialog)."""
    min_role: Mapped[str | None] = mapped_column(String(16))
    """Workspace announcements only: members with at least this role see it."""
    user_ids: Mapped[list[Any] | None] = mapped_column(JSON)
    """Workspace announcements only: when set, just these members see it."""
    link: Mapped[str] = mapped_column(String(300), default="")
    link_label: Mapped[str] = mapped_column(String(40), default="")
    pinned: Mapped[bool] = mapped_column(default=False)
    starts_at: Mapped[datetime] = mapped_column(default=utcnow)
    ends_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    author_name: Mapped[str] = mapped_column(String(80), default="")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class AnnouncementRead(Base):
    """A member has seen an announcement (closed its banner, acknowledged its dialog, opened it)."""

    __tablename__ = "announcement_reads"

    announcement_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("announcements.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(default=utcnow)
