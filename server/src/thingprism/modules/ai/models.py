import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class Provider(Timestamped, Base):
    """A model service of a workspace: protocol, address and key, a default model and the other models
    members may pick in a conversation (chosen ones, or every model the service lists). The API key is
    sealed (``core.crypto``)."""

    __tablename__ = "ai_providers"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    protocol: Mapped[str] = mapped_column(String(16), default="openai")
    base_url: Mapped[str] = mapped_column(String(2048))
    model: Mapped[str] = mapped_column(String(200))
    models: Mapped[list[str]] = mapped_column(JSON, default=list)
    """Models offered in conversations besides ``model`` (the default one), when ``all_models`` is off."""
    all_models: Mapped[bool] = mapped_column(default=False)
    """Offer every model of ``catalog`` instead of the chosen ``models``."""
    catalog: Mapped[list[str]] = mapped_column(JSON, default=list)
    """The models the service listed when last asked (``catalog_at``)."""
    catalog_at: Mapped[datetime | None]
    catalog_error: Mapped[str | None] = mapped_column(String(500))
    """Why the last refresh of ``catalog`` failed; the previous list is kept."""
    api_key_sealed: Mapped[str | None] = mapped_column(Text)
    key_hint: Mapped[str] = mapped_column(String(16), default="")
    is_default: Mapped[bool] = mapped_column(default=False)
    enabled: Mapped[bool] = mapped_column(default=True)
    checked_at: Mapped[datetime | None]
    check_ok: Mapped[bool | None]
    check_message: Mapped[str | None] = mapped_column(String(500))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Conversation(Timestamped, Base):
    """A member's conversation with the assistant, optionally about one work. Private to its creator."""

    __tablename__ = "ai_conversations"
    __table_args__ = (Index("ix_ai_conversations_owner", "workspace_id", "created_by", "updated_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    work_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class Message(Timestamped, Base):
    """One turn. A user message records what was asked (``context``); the assistant reply that
    answers it is generated in the background (``status``), and may carry a suggestion.

    ``request_id`` (client-chosen, on user messages) makes sending idempotent.
    """

    __tablename__ = "ai_messages"
    __table_args__ = (
        UniqueConstraint("workspace_id", "request_id"),
        Index("ix_ai_messages_conversation_id_created_at", "conversation_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16))
    error_code: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(500))
    request_id: Mapped[uuid.UUID | None]
    reply_to_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_messages.id", ondelete="CASCADE"))
    context: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    provider_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_providers.id", ondelete="SET NULL"))
    provider_name: Mapped[str | None] = mapped_column(String(80))
    model: Mapped[str | None] = mapped_column(String(200))
    heartbeat_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Suggestion(Timestamped, Base):
    """A proposed change to a document, produced by an assistant reply.

    It records the draft version and revision it was based on and the selection it replaces.
    Nothing changes until the user accepts it in the editor; accepting records the revisions
    before and after, so it can be traced and reverted.
    """

    __tablename__ = "ai_suggestions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_messages.id", ondelete="CASCADE"), unique=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    base_draft_version: Mapped[int]
    base_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("revisions.id", ondelete="SET NULL")
    )
    selection: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    original: Mapped[str] = mapped_column(Text, default="")
    replacement: Mapped[str] = mapped_column(Text)
    fragment: Mapped[list[Any]] = mapped_column(JSON)
    fields: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    """``adapt`` suggestions: the proposed ``title`` and ``tags``."""
    inline: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(16))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None]
    before_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("revisions.id", ondelete="SET NULL")
    )
    after_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("revisions.id", ondelete="SET NULL")
    )
    reverted_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("revisions.id", ondelete="SET NULL")
    )
