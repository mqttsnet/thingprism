"""What is going on in a workspace at this moment: who uses an account, and what goes back and forth.

A *source* is what uses accounts: a window of an official tool, an application at the gateway, the open
page of a chat. Its module says which there are (``service.provide``) and tells the events below as they
really happen. Nothing here is made up: what cannot be seen is not told.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from thingprism.core.live import Live
from thingprism.core.schemas import Reason, TokenCount

SourceKind = Literal["window", "app", "chat"]
SourceState = Literal["busy", "waiting", "idle", "opening", "switching", "cut", "open", "gone"]
"""``busy``: something is being worked on. ``waiting``: a person has to approve or answer. ``open``: the
page is there, and nobody can see from outside what happens in it. ``cut``: its proxy is down, so nothing
goes through. ``gone``: closed; only in events."""


# Not a model: an event has up to sixty of these, and thousands of events are kept for pages that come back.
@dataclass(frozen=True, slots=True)
class Spent:
    """Tokens of answers that ended in one second of the last minute."""

    ago: int
    """Seconds, so that the clock of whoever reads it does not matter."""
    tokens: int


class ActivitySource(BaseModel):
    id: uuid.UUID
    """The window's, the application's or the chat account's own ID."""
    kind: SourceKind
    name: str
    tool: str | None
    """The provider's ID, for the icon."""
    account_id: uuid.UUID | None
    pool_id: uuid.UUID | None
    state: SourceState
    reason: Reason | None = None
    """Why it waits, or is cut."""
    minute: list[Spent] = Field(default_factory=list)
    """What it used in the last minute, the oldest first."""


class ActivityToday(BaseModel):
    tokens: int
    requests: int


class ActivityOut(BaseModel):
    sources: list[ActivitySource]
    minute: list[Spent]
    today: ActivityToday
    """In the time zone that was asked for."""


# ---------------------------------------------------------------- as it happens


class SourceEvent(Live):
    """A source is new, different or gone."""

    kind: Literal["activity.source"] = "activity.source"
    source: ActivitySource


class RequestEvent(Live):
    """A request has left for an account."""

    kind: Literal["activity.request"] = "activity.request"
    source_id: uuid.UUID
    request_id: uuid.UUID | None = None
    """Tells two requests of one source apart."""
    account_id: uuid.UUID
    at: datetime


class FirstOutputEvent(Live):
    """The first piece of the answer has arrived."""

    kind: Literal["activity.first_output"] = "activity.first_output"
    source_id: uuid.UUID
    request_id: uuid.UUID | None = None
    account_id: uuid.UUID
    at: datetime


class ReroutedEvent(Live):
    """An account could not take the request, so the next one does."""

    kind: Literal["activity.rerouted"] = "activity.rerouted"
    source_id: uuid.UUID
    request_id: uuid.UUID | None = None
    from_account_id: uuid.UUID
    to_account_id: uuid.UUID
    reason: Reason
    at: datetime


class AnswerEvent(Live):
    """An answer has ended, or several that ended close together."""

    kind: Literal["activity.answer"] = "activity.answer"
    source_id: uuid.UUID
    request_id: uuid.UUID | None = None
    account_id: uuid.UUID | None
    tokens: TokenCount | None
    """``None``: the vendor gave no numbers."""
    answers: int = 1
    ok: bool = True
    """False: it broke off or was stopped."""
    at: datetime


class SwitchedEvent(Live):
    """A window goes on with another account."""

    kind: Literal["activity.switched"] = "activity.switched"
    source_id: uuid.UUID
    from_account_id: uuid.UUID | None
    to_account_id: uuid.UUID
    reason: Reason
    at: datetime
