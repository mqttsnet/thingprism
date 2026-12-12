import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class Work(Timestamped, Base):
    """A piece of content: a stable identity across its master document, revisions and variants.

    ``title``, ``summary`` and ``cover_asset_id`` mirror the master draft, for listing and search.
    ``ai_generated_at`` is when an AI suggestion was last accepted in any of its documents; the work
    carries the 含 AI 生成内容 label from then on, unless an admin cleared it later
    (``ai_cleared_at``, recorded in the audit log).
    """

    __tablename__ = "works"
    __table_args__ = (Index("ix_works_workspace_id_updated_at", "workspace_id", "updated_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200), default="")
    summary: Mapped[str] = mapped_column(String(300), default="")
    cover_asset_id: Mapped[uuid.UUID | None]
    archived_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    ai_generated_at: Mapped[datetime | None]
    ai_cleared_at: Mapped[datetime | None]
    ai_cleared_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    @property
    def ai_generated(self) -> bool:
        if self.ai_generated_at is None:
            return False
        return self.ai_cleared_at is None or self.ai_cleared_at < self.ai_generated_at


class Document(Timestamped, Base):
    """One editable document of a work: the master (``kind=master``) or a platform version.

    A platform version records the master revision it was made from (or last updated from or
    compared with) and the content hash it had right then, so it can tell whether the master moved
    on and whether it was edited since.
    """

    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("work_id", "platform"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    work_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    platform: Mapped[str | None] = mapped_column(String(32))
    derived_from_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("revisions.id", ondelete="SET NULL", use_alter=True)
    )
    synced_hash: Mapped[str | None] = mapped_column(String(64))


class Revision(Timestamped, Base):
    """An immutable checkpoint of a document. Restoring an old one creates a new revision."""

    __tablename__ = "revisions"
    __table_args__ = (UniqueConstraint("document_id", "number"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    number: Mapped[int]
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("revisions.id"))
    restored_from_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("revisions.id"))
    reason: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[dict[str, Any]] = mapped_column(JSON)
    cover_asset_id: Mapped[uuid.UUID | None]
    fields: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    schema_version: Mapped[int]
    content_hash: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Draft(Base):
    """The mutable working copy of a document. ``version`` is the optimistic lock for autosave."""

    __tablename__ = "drafts"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int]
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[dict[str, Any]] = mapped_column(JSON)
    cover_asset_id: Mapped[uuid.UUID | None]
    fields: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    schema_version: Mapped[int]
    content_hash: Mapped[str] = mapped_column(String(64))
    base_revision_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("revisions.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
