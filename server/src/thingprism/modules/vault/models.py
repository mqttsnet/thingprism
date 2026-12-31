import uuid
from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class SyncVault(Timestamped, Base):
    """A person's box. Only the latest is kept: every computer has all that is in it."""

    __tablename__ = "sync_vaults"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(BigInteger)
    """Of the box, as the computer says that wrote it. It only grows."""
    box: Mapped[str] = mapped_column(Text)
    """In base64."""
    size: Mapped[int]
    """Bytes of the box."""
    changed_at: Mapped[datetime] = mapped_column(default=utcnow)


class SyncComputer(Timestamped, Base):
    """A computer that may fetch and replace its person's box. It has no name here: that is in the box."""

    __tablename__ = "sync_computers"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    """Chosen by the computer."""
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    channel_sealed: Mapped[str] = mapped_column(Text)
    """The key for what it says without HTTPS (``core.channel``)."""
    last_seen_at: Mapped[datetime | None]


class SyncPairing(Timestamped, Base):
    """A link for one more computer. Works once, for ten minutes."""

    __tablename__ = "sync_pairings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_digest: Mapped[str] = mapped_column(String(64), unique=True)
    """The fingerprint by which a computer names the code."""
    key_sealed: Mapped[str] = mapped_column(Text)
    """The key for the first answer, made from the code. Empty once it was used."""
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    made_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sync_computers.id", ondelete="CASCADE"))
    """The computer that made it and has the key for the box. ``None``: made on the page, by the server."""
    computer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sync_computers.id", ondelete="CASCADE"))
    """The one that came with it."""
    question: Mapped[str] = mapped_column(Text, default="")
    """From the new computer to the one that made the link, sealed with the code."""
    answer: Mapped[str] = mapped_column(Text, default="")
