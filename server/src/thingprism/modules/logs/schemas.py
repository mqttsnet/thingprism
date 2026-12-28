import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from thingprism.core.schemas import Reason
from thingprism.core.trace import LogArea, LogLevel, LogState


class LogEventOut(BaseModel):
    """One step of one action. The client translates ``code`` (with ``step``) and ``params``; ``text`` is
    the Chinese fallback."""

    id: uuid.UUID
    at: datetime
    trace_id: str
    level: LogLevel
    area: LogArea
    code: str
    text: str
    params: dict[str, str | int]
    step: str | None
    state: LogState | None
    reason: Reason | None
    """Why it failed, or why it happened."""
    duration_ms: int | None
    refs: dict[str, str]
    detail: dict[str, Any]
    hint: Reason | None
    """What helps."""
    action: str | None
    """The button for it: ``relogin``, ``change_proxy``, ``locate_tool``, ``open_settings`` …"""
    count: int
    """How often it happened within the same minute."""


class LogPage(BaseModel):
    items: list[LogEventOut]
    """Newest first."""
    before: uuid.UUID | None
    """Pass it on to get the next page; ``None``: that was all."""


class TechnicalLine(BaseModel):
    at: datetime | None
    level: str
    process: str
    logger: str
    text: str
    trace_id: str | None


class TechnicalPage(BaseModel):
    lines: list[TechnicalLine]
    """Newest first."""
    before: str | None


class LogSettingsIO(BaseModel):
    keep_days: int = Field(default=30, ge=1, le=365)
    """Errors are kept three times as long."""
    technical: Literal["normal", "detailed"] = "normal"
    """``detailed`` turns itself off after a day."""
