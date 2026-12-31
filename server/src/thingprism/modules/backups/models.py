from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base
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
