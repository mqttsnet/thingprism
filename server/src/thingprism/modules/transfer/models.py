import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from thingprism.core.db import Base, Timestamped
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason


class SignInMove(Timestamped, Base):
    """Sign-ins on their way to another computer, in a file. What is kept here cannot be read by
    this program: the content is locked with the user's password, each sign-in for a key inside that content.
    That holds as long as the server runs it unchanged (see ``moving``)."""

    __tablename__ = "sign_in_moves"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    state: Mapped[str] = mapped_column(String(16), index=True)
    """``packing``: the computers are at it. ``ready``: the file can be fetched. ``away``: it was fetched.
    Over: ``arrived``, ``back`` or ``failed``."""
    use_until: Mapped[datetime]
    """The sign-ins in the file are taken in until then. Afterwards they may return to where they were."""
    locked: Mapped[str] = mapped_column(Text, default="")
    """The file up to its parts, in base64. Emptied when the move is over."""
    trace_id: Mapped[str | None] = mapped_column(String(32))
    ended_at: Mapped[datetime | None]
    items: Mapped[list["SignInMoveItem"]] = relationship(
        order_by="SignInMoveItem.number", cascade="all, delete-orphan"
    )


class SignInMoveItem(Base):
    """One sign-in of a move, and part ``number`` of its file."""

    __tablename__ = "sign_in_move_items"
    __table_args__ = (Index("ix_sign_in_move_items_move_id_number", "move_id", "number", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    move_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sign_in_moves.id", ondelete="CASCADE"))
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int]
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    provider: Mapped[str] = mapped_column(String(40))
    device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    state: Mapped[str] = mapped_column(String(16), default="waiting")
    """``waiting`` for its computer, ``packed`` or ``failed``."""
    reason: Mapped[Reason | None]
    sealed: Mapped[str] = mapped_column(Text, default="")
    """In base64."""
    taken: Mapped[bool] = mapped_column(default=False, server_default=false())
    """It works on another computer of this same server: it must not come back."""


class SignInTaken(Base):
    """A sign-in from a file that was taken in here, so that it is not taken in twice. It is the server's
    and not a workspace's: a file can be brought to any of them. Goes when its computer did not take it, and
    when the file is too old."""

    __tablename__ = "sign_ins_taken"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    """SHA-256 of the sealed sign-in, which is different in every file."""
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL"), index=True
    )
    use_until: Mapped[datetime] = mapped_column(index=True)
    arrived: Mapped[bool] = mapped_column(default=False, server_default=false())
    """The official program over there has taken it. Until then it is on its way."""
