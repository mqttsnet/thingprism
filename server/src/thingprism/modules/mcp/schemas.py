import enum
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class Access(enum.StrEnum):
    READ = "read"
    WRITE = "write"
    PUBLISH = "publish"


ACCESS_LABELS = {Access.READ: "只读", Access.WRITE: "可修改", Access.PUBLISH: "可发布"}


class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    access: Access = Access.READ
    expires_in_days: int | None = Field(default=90, ge=1, le=3650)
    """Empty: never expires."""


class TokenOut(BaseModel):
    id: uuid.UUID
    name: str
    hint: str
    access: Access
    access_label: str
    user_id: uuid.UUID
    user_name: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None
    active: bool


class TokenCreated(TokenOut):
    token: str
    """Shown once."""


class McpInfo(BaseModel):
    """What a member needs to connect a client."""

    path: str
    """``/api/workspaces/{id}/mcp``; the client needs the full address."""
    protocol_versions: list[str]
    server_name: str
