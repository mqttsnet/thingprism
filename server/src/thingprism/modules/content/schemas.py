import enum
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from thingprism.modules.media.schemas import AssetRef
from thingprism.modules.platforms.schemas import Issue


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
    PUBLISH = "publish"
    """A platform version as it was sent to publishing."""
    DERIVE = "derive"
    """A platform version was created from the master."""
    SYNC = "sync"
    """A platform version was updated from a newer master."""
    IMPORT = "import"
    """Brought in from another system (``thingprism import-legacy``)."""


class ExportFormat(enum.StrEnum):
    HTML = "html"
    MARKDOWN = "markdown"
    TEXT = "text"
    PACKAGE = "package"
    """Platform versions: the post text and its pictures, numbered in order, ready to publish by hand."""


Body = dict[str, Any]
Fields = dict[str, Any]
"""A platform version's platform fields (format, tags, price, options…); empty for the master."""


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
    fields: Fields
    schema_version: int


class Upstream(BaseModel):
    """Where a platform version stands against its master."""

    master_document_id: uuid.UUID
    derived_from_revision_id: uuid.UUID | None
    derived_from_number: int | None
    master_head_revision_id: uuid.UUID | None
    master_head_number: int | None
    behind: bool
    """The master has a newer revision than the one this version was made from or last compared with."""
    edited: bool
    """This version was changed after it was made from (or last updated from) the master."""


class DocumentOut(BaseModel):
    id: uuid.UUID
    kind: DocumentKind
    platform: str | None
    title: str
    """The draft's title."""
    format: str | None
    """Platform versions: the content format (gallery, video, goods)."""
    cover_asset_id: uuid.UUID | None
    draft_version: int
    draft_updated_at: datetime
    saved: bool
    """The draft equals the latest revision."""
    head_revision: RevisionSummary | None
    errors: int
    warnings: int
    upstream: Upstream | None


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
    ai_generated: bool
    """The work contains AI-generated content: an AI suggestion was accepted in it (含 AI 生成内容)."""


class WorkPage(BaseModel):
    items: list[WorkSummary]
    total: int


class WorkDetail(WorkSummary):
    documents: list[DocumentOut]


class DraftOut(BaseModel):
    document_id: uuid.UUID
    work_id: uuid.UUID
    kind: DocumentKind
    platform: str | None
    version: int
    title: str
    body: Body
    cover_asset_id: uuid.UUID | None
    fields: Fields
    schema_version: int
    base_revision_id: uuid.UUID | None
    head_revision_id: uuid.UUID | None
    saved: bool
    """The draft equals the latest revision."""
    updated_at: datetime
    updated_by_name: str | None
    issues: list[Issue]
    """Platform versions: what the platform would refuse or what is worth a look."""
    upstream: Upstream | None
    ai_generated: bool
    """The work contains AI-generated content: an AI suggestion was accepted in it (含 AI 生成内容)."""


class DraftIn(BaseModel):
    version: int = Field(ge=1, description="The draft version this edit is based on (optimistic lock).")
    title: str = Field(max_length=200)
    body: Body
    cover_asset_id: uuid.UUID | None = None
    fields: Fields = Field(default_factory=dict)
    """Platform versions only; ignored for the master."""


class RevisionCreate(BaseModel):
    title: str = Field(max_length=200)
    body: Body
    cover_asset_id: uuid.UUID | None = None
    fields: Fields = Field(default_factory=dict)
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


class VariantCreate(BaseModel):
    platforms: list[str] = Field(min_length=1, max_length=20)
    """Platforms to make a version for. Platforms the work already has a version for are skipped."""


class SyncAction(enum.StrEnum):
    UPDATE = "update"
    """Take the master's new text and pictures. A title or cover changed in this version, and its
    platform fields, are kept."""
    KEEP = "keep"
    """Keep this version as it is and stop reporting the master's update."""


class VariantSync(BaseModel):
    draft_version: int = Field(ge=1)
    action: SyncAction


class PostContent(BaseModel):
    title: str
    text: str
    images: list[uuid.UUID]
    cover_asset_id: uuid.UUID | None


class UpstreamCompare(BaseModel):
    upstream: Upstream
    master_before: PostContent | None
    """The master as this version was made from it (None if that revision is gone)."""
    master_now: PostContent
    current: PostContent
    """This version's draft."""
    proposed: PostContent
    """This version after ``update``."""


class VariantSummary(BaseModel):
    document_id: uuid.UUID
    work_id: uuid.UUID
    work_title: str
    platform: str
    format: str
    title: str
    excerpt: str
    cover_asset_id: uuid.UUID | None
    images: int
    errors: int
    warnings: int
    behind: bool
    saved: bool
    updated_at: datetime


class VariantPage(BaseModel):
    items: list[VariantSummary]
    total: int


class VariantReview(BaseModel):
    """A platform version's draft as it is now, with what the platform would refuse or warn about.
    Reading it changes nothing (unlike ``Publication``, which records a revision)."""

    document_id: uuid.UUID
    work_id: uuid.UUID
    work_title: str
    platform: str
    format: str
    title: str
    text: str
    tags: list[str]
    images: int
    issues: list[Issue]
    behind: bool
    """The master changed after this version was made from it."""
    saved: bool
    ai_generated: bool
    """The work contains AI-generated content: an AI suggestion was accepted in it (含 AI 生成内容)."""


class Publication(BaseModel):
    """A platform version as it goes out, read from the revision recorded for it."""

    document_id: uuid.UUID
    work_id: uuid.UUID
    work_title: str
    platform: str
    revision_id: uuid.UUID
    revision_number: int
    title: str
    text: str
    tags: list[str]
    format: str
    cover: AssetRef | None
    images: list[AssetRef]
    video: AssetRef | None
    fields: Fields
    issues: list[Issue]
    ai_generated: bool
    """The work contains AI-generated content: an AI suggestion was accepted in it (含 AI 生成内容)."""
