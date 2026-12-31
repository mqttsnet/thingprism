import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.schemas import Reason


class SyncHere(Timestamped, Base):
    """This workspace is kept the same as on the person's other computers. No row: it is not."""

    __tablename__ = "sync_here"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    """Who switched it on. Only what this person may see and change is taken along."""
    server: Mapped[str] = mapped_column(String(2048))
    person: Mapped[str] = mapped_column(String(254))
    """In whose name the box is kept there."""
    computer_id: Mapped[uuid.UUID]
    """The number this computer writes under. Never two at the same time (``places``)."""
    state: Mapped[str] = mapped_column(String(16))
    reason: Mapped[Reason | None]
    synced_at: Mapped[datetime | None]
    """When this list and the box were last the same."""
    keys_sealed: Mapped[str] = mapped_column(Text)
    """The token, this computer's private key and the key of the box."""
    kept_sealed: Mapped[str] = mapped_column(Text)
    """The book, and how the list was when it was last compared with it (``keeping.Kept``)."""
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
