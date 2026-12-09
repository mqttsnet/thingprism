import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, utcnow


class LegacyImport(Base):
    """One record brought in from the old app, so importing again skips it."""

    __tablename__ = "legacy_imports"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    """``assets``, ``accounts``, ``drafts`` or ``jobs``: the old app's record kinds."""
    legacy_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    target_id: Mapped[uuid.UUID]
    """What it became here: an asset, account, work or publish job."""
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
