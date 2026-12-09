import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class Source(Timestamped, Base):
    """Material the assistant may use: a saved web page, an uploaded file or a note.

    ``content`` is the extracted plain text; excerpts point into it by character offsets.
    """

    __tablename__ = "sources"
    __table_args__ = (Index("ix_sources_workspace_id_updated_at", "workspace_id", "updated_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(String(2048))
    filename: Mapped[str | None] = mapped_column(String(255))
    media_type: Mapped[str | None] = mapped_column(String(100))
    snippet: Mapped[str] = mapped_column(String(1000), default="")
    """The search result summary the link was saved from, if any."""
    content: Mapped[str] = mapped_column(Text, default="")
    content_truncated: Mapped[bool] = mapped_column(default=False)
    fetch_status: Mapped[str] = mapped_column(String(16), default="none")
    fetch_error: Mapped[str | None] = mapped_column(String(300))
    fetched_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class Excerpt(Timestamped, Base):
    """A passage of a source the user chose to cite: ``content[start:end]``, copied into ``text``."""

    __tablename__ = "source_excerpts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    start: Mapped[int]
    end: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class SearchSettings(Base):
    """The web search provider of a workspace. The API key is sealed (``core.crypto``)."""

    __tablename__ = "search_settings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(String(16), default="none")
    base_url: Mapped[str | None] = mapped_column(String(2048))
    api_key_sealed: Mapped[str | None] = mapped_column(Text)
    key_hint: Mapped[str] = mapped_column(String(16), default="")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
