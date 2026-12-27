import uuid
from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason


class ForwardTarget(Timestamped, Base):
    """A place where one member wants to hear about their notifications when they are away. The address
    is sealed: whoever has it can write there."""

    __tablename__ = "forward_targets"
    __table_args__ = (Index("ix_forward_targets_person", "workspace_id", "user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    place: Mapped[str] = mapped_column(String(16))
    """One of ``integrations.forwarding.PLACES``."""
    address_sealed: Mapped[str] = mapped_column(Text)
    secret_sealed: Mapped[str | None] = mapped_column(Text)
    hint: Mapped[str] = mapped_column(String(300))
    categories: Mapped[list[str]] = mapped_column(JSON)
    enabled: Mapped[bool] = mapped_column(default=True)
    error: Mapped[Reason | None]
    """Why the latest one did not arrive; ``NULL`` once one did again."""
    failures: Mapped[int] = mapped_column(default=0)
    """In a row. After ``service.GIVE_UP`` nothing is sent there until a test arrives."""
    last_sent_at: Mapped[datetime | None]


class ForwardItem(Base):
    """A notification that goes there unless it is read in time. Only its id: the text stays where it
    is."""

    __tablename__ = "forward_items"
    __table_args__ = (Index("ix_forward_items_due_at", "due_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    target_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("forward_targets.id", ondelete="CASCADE"), index=True
    )
    notification_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notifications.id", ondelete="CASCADE"), index=True
    )
    due_at: Mapped[datetime]
    """When it is looked at next. It goes out when its reader is away by then."""
    attempts: Mapped[int] = mapped_column(default=0)
