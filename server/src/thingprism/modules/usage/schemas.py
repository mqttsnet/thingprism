import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from thingprism.core.schemas import TokenCount


class UsageReport(BaseModel):
    """The tokens of one answer, as the gateway or a tool's file has them."""

    source: Literal["gateway", "tool"]
    provider: str = Field(max_length=40)
    external_id: str = Field(max_length=200)
    """What the reporter calls it. The same one again replaces what was reported before."""
    response_id: str | None = Field(default=None, max_length=200)
    """The provider's ID of the answer, when ``external_id`` is another one."""
    account_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    device_id: uuid.UUID | None = None
    instance_id: uuid.UUID | None = None
    model: str = ""
    project: str = ""
    conversation_id: str = ""
    at: datetime
    duration_ms: int | None = Field(default=None, ge=0)
    """How long the answer was being made: from ``at`` on for the gateway, until ``at`` for a tool."""
    tokens: TokenCount | None = None
    """``None``: the provider reported none. Never an estimate."""
    raw: dict[str, Any] | None = None
    by_gateway: bool = False
    """A tool has it from our gateway, which counts it itself. So this one only adds what the gateway does not
    know, such as the folder."""


class UsagePoint(BaseModel):
    at: datetime
    """The start of the bar, in UTC."""
    label: str
    """``14:00``, ``12-27``: the start in the reader's time zone."""
    total: TokenCount
    by_provider: dict[str, int]


class UsageRow(BaseModel):
    id: str | None
    """The account's, device's or project's own ID (a project's is its folder); ``None``: 未归属."""
    name: str
    provider: str | None
    total: TokenCount
    requests: int


class UsageBefore(BaseModel):
    """The same number of days before these, up to the same time of day: for today, yesterday until now."""

    total: TokenCount
    requests: int
    unknown_requests: int


class UsageOut(BaseModel):
    total: TokenCount
    requests: int
    unknown_requests: int
    """Requests whose provider reported no tokens. They are in ``requests`` but not in the sums."""
    updated_at: datetime | None
    """When the newest of these records came in; ``None``: there are none."""
    before: UsageBefore | None
    """``None``: nothing was counted back then, so there is nothing to compare with."""
    series: list[UsagePoint]
    hours: list[UsagePoint]
    """Only for one day: each hour of it that has begun."""
    by_account: list[UsageRow]
    by_project: list[UsageRow]
    by_model: list[UsageRow]
    by_device: list[UsageRow]


class UsageSettingsIO(BaseModel):
    member_tokens: int | None = Field(default=None, ge=1)
    """What each member may use in a month, unless they have a limit of their own. ``None``: no limit."""
    at_limit: Literal["stop", "tell"] = "stop"
