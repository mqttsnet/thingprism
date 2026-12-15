import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped
from thingprism.core.ids import uuid7

from .schemas import DEFAULT_PORT


class PairingCode(Timestamped, Base):
    """A one-time code that signs a phone in as the member who made it. Only its digest is stored;
    used and expired rows stay a day, for the rate limits."""

    __tablename__ = "pairing_codes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    ip: Mapped[str | None] = mapped_column(String(45))
    """Where the code was made."""


class PhoneSettings(Base):
    """允许手机连接 on a desktop or source install. A single row, ``id = 1``."""

    __tablename__ = "phone_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    port: Mapped[int] = mapped_column(default=DEFAULT_PORT)
    updated_at: Mapped[datetime]
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
