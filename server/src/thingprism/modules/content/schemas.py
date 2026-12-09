import enum
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class DocumentKind(enum.StrEnum):
    MASTER = "master"
    VARIANT = "variant"


class RevisionReason(enum.StrEnum):
    SAVE = "save"
    """The user saved explicitly."""
    CLOSE = "close"
    """The editor was closed or left."""
    CHECKPOINT = "checkpoint"
    """Periodic checkpoint while editing."""
    RESTORE = "restore"
    """An older revision was restored."""
    CONFLICT = "conflict"
    """Content that lost an edit conflict, kept so it can be recovered."""
    AI_BEFORE = "ai_before"
    """The content just before an AI suggestion was accepted."""
    AI_ACCEPT = "ai_accept"
    """The content right after an AI suggestion was accepted."""


class ExportFormat(enum.StrEnum):
    HTML = "html"
    MARKDOWN = "markdown"
    TEXT = "text"


Body = dict[str, Any]


class WorkCreate(BaseModel):
    title: str = Field(default="", max_length=200)


class WorkUpdate(BaseModel):
    archived: bool | None = None


class RevisionSummary(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    number: int
    reason: RevisionReason
    title: str
    parent_id: uuid.UUID | None
    restored_from_id: uuid.UUID | None
    created_at: datetime
    created_by_name: str | None


class RevisionOut(RevisionSummary):
    body: Body
    cover_asset_id: uuid.UUID | None
    schema_version: int


class DocumentOut(BaseModel):
    id: uuid.UUID
    kind: DocumentKind
    platform: str | None
    draft_version: int
    draft_updated_at: datetime
    saved: bool
    """The draft equals the latest revision."""
    head_revision: RevisionSummary | None


class WorkSummary(BaseModel):
    id: uuid.UUID
    title: str
    summary: str
    cover_asset_id: uuid.UUID | None
    archived: bool
    master_document_id: uuid.UUID
    revision_count: int
    created_at: datetime
    updated_at: datetime


class WorkPage(BaseModel):
    items: list[WorkSummary]
    total: int


class WorkDetail(WorkSummary):
    documents: list[DocumentOut]


class DraftOut(BaseModel):
    document_id: uuid.UUID
    work_id: uuid.UUID
    version: int
    title: str
    body: Body
    cover_asset_id: uuid.UUID | None
    schema_version: int
    base_revision_id: uuid.UUID | None
    head_revision_id: uuid.UUID | None
    saved: bool
    """The draft equals the latest revision."""
    updated_at: datetime
    updated_by_name: str | None


class DraftIn(BaseModel):
    version: int = Field(ge=1, description="The draft version this edit is based on (optimistic lock).")
    title: str = Field(max_length=200)
    body: Body
    cover_asset_id: uuid.UUID | None = None


class RevisionCreate(BaseModel):
    title: str = Field(max_length=200)
    body: Body
    cover_asset_id: uuid.UUID | None = None
    reason: Literal["save", "close", "checkpoint", "conflict", "ai_before", "ai_accept"] = "save"
    draft_version: int | None = Field(
        default=None,
        ge=1,
        description="When set, the draft is updated to this content in the same step (with the version "
        "check). Leave unset to only record a revision, e.g. the losing side of a conflict.",
    )


class RestoreIn(BaseModel):
    draft_version: int = Field(ge=1)


class RevisionResult(BaseModel):
    revision: RevisionSummary
    created: bool
    """False when the content equals the latest revision, which is returned instead."""
    draft: DraftOut | None
