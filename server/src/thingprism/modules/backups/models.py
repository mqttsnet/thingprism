import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, utcnow
from thingprism.core.schemas import Reason


class BackupState(Base):
    """What the super admins chose and how the last try went. A single row, ``id = 1``. The backups
    themselves are files; the folder is the list."""

    __tablename__ = "backup_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    automatic: Mapped[bool] = mapped_column(default=True)
    tried_at: Mapped[datetime | None]
    """The last automatic try, whether it worked or not."""
    problem: Mapped[Reason | None]
    """Why the last one did not work; gone with the next one that does."""


class EarlierVersionTold(Base):
    """An administrator has read what became of 0.0.x here. ``backup`` is the copy they were told of: after
    going back and upgrading again there is another one, and they are told once more."""

    __tablename__ = "earlier_version_told"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    backup: Mapped[str] = mapped_column(String(80))
    at: Mapped[datetime] = mapped_column(default=utcnow)
