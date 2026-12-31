import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from thingprism.core.schemas import Reason

PoolUse = Literal["launch", "gateway"]
Strategy = Literal["most", "reset", "order", "turn", "weighted"]
OnLow = Literal["auto", "ask", "tell"]
WhenEmpty = Literal["wait", "stop"]


class PoolMember(BaseModel):
    account_id: uuid.UUID
    position: int
    backup: bool
    paused: bool
    limit_five_hour: int | None
    weight: int = 1
    max_concurrency: int | None = None
    remaining: int | None
    """Percent left, the tightest window; ``None``: unknown."""
    state: Literal["using", "next", "idle", "skipped"]
    reason: Reason | None
    used_by: list[str]
    """Names of the windows that run with it."""


class PoolSuggestionOut(BaseModel):
    """A switch that waits for a yes (``on_low = ask``)."""

    id: uuid.UUID
    from_account_id: uuid.UUID
    to_account_id: uuid.UUID
    instance_ids: list[uuid.UUID]
    reason: Reason
    created_at: datetime


class PoolForModel(BaseModel):
    model: str
    account_id: uuid.UUID | None
    """``None``: nobody can answer for it now."""
    reason: Reason | None


class PoolOut(BaseModel):
    id: uuid.UUID
    name: str
    provider: str | None
    """``None`` for a gateway pool, which mixes providers."""
    use: PoolUse
    strategy: Strategy
    limit_five_hour: int
    limit_week: int
    on_low: OnLow
    when_empty: WhenEmpty
    sticky: bool
    pinned_account_id: uuid.UUID | None
    members: list[PoolMember]
    remaining: int | None
    next_account_id: uuid.UUID | None
    next_reason: Reason | None
    """Why that one is next; without one, why there is none."""
    for_models: list[PoolForModel] = Field(default_factory=list)
    """Models for which it is another one than ``next_account_id``, because that one rests for them."""
    earliest_return_at: datetime | None
    earliest_return_account_id: uuid.UUID | None
    suggestion: PoolSuggestionOut | None


class PoolSettings(BaseModel):
    """What the pool's owner chooses. In an update, what is given changes and the rest stays."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    strategy: Strategy | None = None
    limit_five_hour: int | None = Field(default=None, ge=0, le=100)
    limit_week: int | None = Field(default=None, ge=0, le=100)
    on_low: OnLow | None = None
    when_empty: WhenEmpty | None = None
    sticky: bool | None = None


class PoolCreate(PoolSettings):
    name: str = Field(min_length=1, max_length=80)  # type: ignore[assignment]
    use: PoolUse = "launch"
    provider: str | None = Field(default=None, max_length=40)
    """Needed for ``launch``: one pool holds accounts of one provider."""
    account_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)


class PoolMemberIn(BaseModel):
    account_id: uuid.UUID
    backup: bool = False
    paused: bool = False
    limit_five_hour: int | None = Field(default=None, ge=0, le=100)
    weight: int = Field(default=1, ge=1, le=10)
    max_concurrency: int | None = Field(default=None, ge=1, le=500)


class PinIn(BaseModel):
    account_id: uuid.UUID | None


class SuggestionAnswer(BaseModel):
    accept: bool


class PoolEventOut(BaseModel):
    id: uuid.UUID
    at: datetime
    from_account_id: uuid.UUID | None
    from_name: str
    to_account_id: uuid.UUID | None
    to_name: str
    instance_id: uuid.UUID | None
    reason: Reason
    automatic: bool
    reverted: bool
    trace_id: str | None


@dataclass(frozen=True, slots=True)
class ActiveUse:
    """A window that runs with an account of a pool right now."""

    instance_id: uuid.UUID
    name: str
    pool_id: uuid.UUID | None
    account_id: uuid.UUID
    since: datetime
    """Since when with this account."""
    conversation_id: str | None = None
