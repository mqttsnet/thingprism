import enum
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class SourceKind(enum.StrEnum):
    LINK = "link"
    FILE = "file"
    NOTE = "note"


class FetchStatus(enum.StrEnum):
    NONE = "none"
    """Not a web page (file or note)."""
    OK = "ok"
    FAILED = "failed"
    """The page could not be read; ``content`` keeps the search summary or the last good copy."""


class SearchProvider(enum.StrEnum):
    NONE = "none"
    SEARXNG = "searxng"
    BRAVE = "brave"


class KeyStatus(enum.StrEnum):
    NONE = "none"
    OK = "ok"
    UNREADABLE = "unreadable"
    """Sealed with another secret key: an administrator must enter it again."""


class ExcerptOut(BaseModel):
    id: uuid.UUID
    source_id: uuid.UUID
    start: int
    end: int
    text: str
    note: str
    created_at: datetime


class SourceSummary(BaseModel):
    id: uuid.UUID
    kind: SourceKind
    title: str
    url: str | None
    site: str | None
    filename: str | None
    preview: str
    fetch_status: FetchStatus
    fetch_error: str | None
    fetched_at: datetime | None
    char_count: int
    excerpt_count: int
    created_at: datetime
    updated_at: datetime
    created_by_name: str | None


class SourceOut(SourceSummary):
    snippet: str
    content: str
    content_truncated: bool
    excerpts: list[ExcerptOut]


class SourcePage(BaseModel):
    items: list[SourceSummary]
    total: int


class LinkCreate(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    title: str = Field(default="", max_length=300)
    snippet: str = Field(default="", max_length=1000)
    """The search result summary, kept as the content if the page cannot be read."""


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=200_000)


class SourceUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=300)


class ExcerptCreate(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(ge=1)
    note: str = Field(default="", max_length=500)


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=300)


class SearchResultOut(BaseModel):
    title: str
    url: str
    snippet: str
    saved_source_id: uuid.UUID | None
    """A link source with this address already exists."""


class SearchOut(BaseModel):
    provider: SearchProvider
    results: list[SearchResultOut]


class SearchSettingsOut(BaseModel):
    provider: SearchProvider
    base_url: str | None
    key_hint: str
    key_status: KeyStatus
    updated_at: datetime | None


class SearchSettingsIn(BaseModel):
    provider: SearchProvider
    base_url: str | None = Field(default=None, max_length=2048)
    api_key: str | None = Field(default=None, max_length=500)
    """Leave unset to keep the stored key; an empty string removes it."""


class SourceContext(BaseModel):
    """What the assistant reads from a source: the chosen excerpts, else the beginning of the text."""

    id: uuid.UUID
    kind: SourceKind
    title: str
    url: str | None
    text: str
    from_excerpts: bool
