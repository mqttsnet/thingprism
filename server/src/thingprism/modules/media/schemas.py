import enum
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AssetKind(enum.StrEnum):
    IMAGE = "image"
    VIDEO = "video"


class HolderType(enum.StrEnum):
    """What holds a reference to an asset. A referenced asset cannot be deleted (rule R7)."""

    DRAFT = "draft"
    REVISION = "revision"
    SNAPSHOT = "snapshot"
    """A publication snapshot: what a publish job sends, kept for as long as the job exists."""


class AssetOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: AssetKind
    media_type: str
    size: int
    sha256: str
    archived: bool
    reference_count: int
    """Drafts and revisions that use this asset. Only unreferenced assets can be deleted."""
    content_url: str
    created_at: datetime
    updated_at: datetime


class AssetPage(BaseModel):
    items: list[AssetOut]
    total: int


class AssetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    archived: bool | None = None


class AssetRef(BaseModel):
    """What other modules need to know about an asset they reference."""

    id: uuid.UUID
    name: str
    kind: AssetKind
    media_type: str
    sha256: str
