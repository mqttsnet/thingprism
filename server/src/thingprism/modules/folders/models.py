"""Which account a folder is worked in with (``folder_accounts``)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, utcnow
from thingprism.core.ids import uuid7


class FolderAccount(Base):
    """One answer per computer, folder and tool. It goes when its account, pool or computer goes."""

    __tablename__ = "folder_accounts"
    __table_args__ = (
        UniqueConstraint("device_id", "provider", "path_key"),
        CheckConstraint("(account_id IS NULL) <> (pool_id IS NULL)", name="one_target"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(64))
    path: Mapped[str] = mapped_column(String(1024))
    """As it is written on that computer."""
    path_key: Mapped[str] = mapped_column(String(64))
    """A digest of the path as that computer compares paths. The path itself is too long for an index."""
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    pool_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pools.id", ondelete="CASCADE"), index=True)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
