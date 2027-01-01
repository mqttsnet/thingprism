"""What the windows API takes and gives. People read 窗口 (window); in code it is an instance."""

import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import OpenMode

InstanceState = Literal[
    "stopped", "preparing", "launching", "running", "waiting", "switching", "stopping", "failed", "unknown"
]
Space = Literal["new", "copy", "original"]
Via = Literal["login", "key", "gateway"]
Model = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Fix = Literal[
    "tool_path",
    "sign_in",
    "proxy",
    "working_dir",
    "space_busy",
    "close_original",
    "new_conversation",
    "tool_update",
    "retry",
]


class Service(BaseModel):
    """What a window works with when nobody is signed in to the vendor in it."""

    via: Literal["key", "gateway"]
    pool_id: uuid.UUID | None = None
    """The gateway's pool; for a key it is the account of the window."""
    model: str | None = None
    small_model: str | None = None


class InstanceOut(BaseModel):
    id: uuid.UUID
    name: str
    provider: str
    device_id: uuid.UUID | None
    working_dir: str
    temporary: bool
    temporary_until: datetime | None
    """When its folder goes. None while it is open, and for every other window."""
    open_mode: OpenMode
    space: Space
    copy_from: uuid.UUID | None
    account_id: uuid.UUID | None
    pool_id: uuid.UUID | None
    active_account_id: uuid.UUID | None
    """The account it runs with, or ran with last."""
    via: Via
    """``key``: the account is an API key. ``gateway``: the pool is the gateway's, and there is no account."""
    model: str | None
    small_model: str | None
    proxy_id: uuid.UUID | None
    args: str
    terminal: str | None
    share: bool
    state: InstanceState
    """``waiting``: the tool waits for the user to approve something. ``unknown``: its computer cannot
    be reached; nothing is ended or deleted because of that."""
    screen: bool
    """It can be seen and used in the page (``/screen``), also when it runs on another computer."""
    state_since: datetime | None
    state_reason: Reason | None
    fix: Fix | None
    """What the button beside the reason does."""
    verified: bool
    """The account signed in in the window is the bound one."""
    conversation_id: str | None
    started_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime
    mine: bool
    """Whether the member may start, stop and change it."""
    theirs: bool
    """It runs with another member's own account: only the tool and the state are told, ``name`` is empty."""
    trace_id: str | None


class _Settings(BaseModel):
    @field_validator("name", check_fields=False)
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class InstanceCreate(_Settings):
    name: str = Field(min_length=1, max_length=80)
    provider: str = Field(max_length=40)
    device_id: uuid.UUID | None = None
    """None: the computer the account is signed in on, else the server's own."""
    account_id: uuid.UUID | None = None
    """One that is signed in to the tool, or an API key."""
    pool_id: uuid.UUID | None = None
    """One of the tool's accounts, or of the gateway."""
    model: Model | None = None
    """With an API key or the gateway. None: what the tool asks for by itself."""
    small_model: Model | None = None
    working_dir: str = Field(default="", max_length=1024)
    temporary: bool = False
    """Instead of a folder: one is made on the computer, for a while."""
    remember: bool = False
    """From now on this folder is opened with this account or pool, once it has opened."""
    open_mode: OpenMode = OpenMode.CLI
    space: Space = "new"
    copy_from: uuid.UUID | None = None
    """For ``copy``: another window; None: the original one."""
    proxy_id: uuid.UUID | None = None
    args: str = Field(default="", max_length=4000)
    terminal: str | None = Field(default=None, max_length=32)
    share: bool = True
    start: bool = True
    """Open it right away."""

    @model_validator(mode="after")
    def _one_binding(self) -> Self:
        if (self.account_id is None) == (self.pool_id is None):
            raise ValueError("choose an account or a pool")
        return self

    @model_validator(mode="after")
    def _one_place(self) -> Self:
        if self.temporary == bool(self.working_dir):
            raise ValueError("choose a folder or a temporary window")
        return self


class InstanceUpdate(_Settings):
    """What is given changes. What the window runs with changes at its next start."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    working_dir: str | None = Field(default=None, min_length=1, max_length=1024)
    open_mode: OpenMode | None = None
    account_id: uuid.UUID | None = None
    pool_id: uuid.UUID | None = None
    model: Model | None = None
    small_model: Model | None = None
    proxy_id: uuid.UUID | None = None
    args: str | None = Field(default=None, max_length=4000)
    terminal: str | None = Field(default=None, max_length=32)
    share: bool | None = None


class SwitchIn(BaseModel):
    account_id: uuid.UUID | None = None
    pool_id: uuid.UUID | None = None
    model: Model | None = None
    small_model: Model | None = None
    keep_conversation: bool = True

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        if (self.account_id is None) == (self.pool_id is None):
            raise ValueError("choose an account or a pool")
        return self


class KeepIn(BaseModel):
    path: str = Field(min_length=1, max_length=1024)
    """Where the folder goes. Nothing may be there yet."""


class StoppedAll(BaseModel):
    stopping: int


class MoveIn(BaseModel):
    device_id: uuid.UUID
    """The computer to go on with. The tool has to be signed in there."""
    working_dir: str = Field(min_length=1, max_length=1024)
    """The folder with the code there. The code itself is not taken along."""
    account_id: uuid.UUID | None = None
    """None: the usual one on that computer."""


class ConversationMoveOut(BaseModel):
    """One on its way to another computer. It goes on when nobody looks."""

    id: uuid.UUID
    target_id: uuid.UUID | None
    """The computer it goes to; ``None``: that has been disconnected since."""
    target_name: str
    state: Literal["running", "done", "failed"]
    step: Literal["expect", "pack", "place", "away"]
    """What is being done, or was when it ended."""
    reason: Reason | None
    """Why it did not work: then the conversation is where it was. When it is done, why no window opened."""
    instance_id: uuid.UUID | None
    """The window it goes on in there, once it is done."""
    trace_id: str | None
    started_at: datetime
    ended_at: datetime | None


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    provider: str
    device_id: uuid.UUID
    instance_id: uuid.UUID | None
    account_id: uuid.UUID | None
    project: str
    updated_at: datetime
    move: ConversationMoveOut | None = None
    """While it is on its way to another computer, and for a day how the last attempt ended."""


class ResumeIn(BaseModel):
    account_id: uuid.UUID | None = None
    """Go on with another account; None: with the one it had, or the usual one."""


class Switching(BaseModel):
    """What a window that is being switched will be, once the new account has really opened."""

    account_id: uuid.UUID | None
    """None: the gateway chooses one for every request."""
    pool_id: uuid.UUID | None = None
    service: Service | None = None
    rebind: bool = False
    """The user chose this binding, so it stays. A pool moving its windows changes no binding."""
    reason: Reason
    automatic: bool = False
