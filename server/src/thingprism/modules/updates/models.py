import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base


class UpdateState(Base):
    """The installation's update policy and the result of the last check. A single row, ``id = 1``."""

    __tablename__ = "update_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    interval: Mapped[str] = mapped_column(String(16), default="daily")
    """``daily``, ``weekly`` or ``off`` (only the 检查更新 button)."""
    channel: Mapped[str] = mapped_column(String(16), default="stable")
    """``stable`` or ``preview`` (release candidates too)."""
    skipped_version: Mapped[str | None] = mapped_column(String(64))
    """A version the super admins chose not to be reminded of. A newer one reminds again."""

    checked_at: Mapped[datetime | None]
    """The last check, whether it worked or not."""
    next_check_at: Mapped[datetime | None]
    """When the next automatic check is due; a process sets it ahead to claim the check."""
    latest: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """The newest release on the channel at the last check that worked."""
    error_code: Mapped[str | None] = mapped_column(String(32))
    error_message: Mapped[str | None] = mapped_column(String(300))
    """Why the last check failed; cleared by one that works."""
    announced_version: Mapped[str | None] = mapped_column(String(64))
    """The newest version the super admins were told about, so each release is announced once."""

    updated_at: Mapped[datetime]
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
