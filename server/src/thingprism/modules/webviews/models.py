import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason


class WebView(Timestamped, Base):
    """The official page of one login on a website: one row each, open or closed. What the page itself
    keeps (its sign-in, its conversations) is on the computer it was opened on and never comes here."""

    __tablename__ = "web_views"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), unique=True)
    device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    engine: Mapped[str] = mapped_column(String(16))
    """``browser`` or ``embedded``, see ``integrations.environment``."""
    state: Mapped[str] = mapped_column(String(8), default="closed")
    """``opening``, ``open``, ``cut`` (open, but its proxy cannot be used) or ``closed``."""
    reason: Mapped[Reason | None]
    """Why it is cut, or why it closed or did not open. ``None``: somebody closed it."""
    in_app: Mapped[bool] = mapped_column(default=False)
    """It was open inside the desktop app at some time, which then has a data store for it."""
    zoom: Mapped[int] = mapped_column(default=100)
    signed_in: Mapped[bool | None]
    """What the page showed last, or what the user said. ``None``: not known."""
    opened_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    """Who signed in there. In a workspace with several members the page is theirs alone."""
    shown_at: Mapped[datetime] = mapped_column(default=utcnow)
    quota_read_at: Mapped[datetime | None]


class WebViewCleared(Timestamped, Base):
    """The data store of a removed account in the desktop app, until the shell says that it is gone."""

    __tablename__ = "web_views_cleared"

    identity_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
