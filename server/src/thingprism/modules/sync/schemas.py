"""What the page of sync shows and asks."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, SecretStr

from thingprism.core.schemas import Reason


class SyncLink(BaseModel):
    link: str = Field(min_length=1, max_length=2048)


class SyncLook(BaseModel):
    """What the person has to know before saying yes."""

    address: str
    person: str
    """In whose name the list is kept there."""
    encrypted: bool
    """HTTPS. Otherwise it is in one's own network, and what is said is sealed all the same."""
    holds: bool
    """There is a list already. Otherwise this is the first computer."""
    asks_computer: bool
    """Another computer made the link and lets this one in. Otherwise the recovery code is needed."""


class SyncComputerOut(BaseModel):
    id: uuid.UUID
    name: str
    is_this: bool
    wrote_at: datetime | None
    """When it last changed something, as it says itself. The server cannot make this up, so it shows when
    the server keeps something back."""


class SyncQuestion(BaseModel):
    """An account that was deleted on one computer and is still on another."""

    id: uuid.UUID
    name: str
    where: Literal["here", "there"]
    """Where it was deleted. ``here``: the others have not been told yet, because there are so many."""
    since: datetime | None
    computer: str
    """Which computer deleted it; empty when that is not known."""
    signed_in: bool
    """It is signed in on this computer, or its key is only here."""
    note: bool
    """A note would be lost with it."""
    otp: bool
    """The secret of its one-time codes would be lost with it."""


class SyncConflict(BaseModel):
    """Two computers have changed the same thing without knowing of each other. The later one counts until
    somebody says otherwise."""

    id: uuid.UUID
    field: Literal["note", "otp", "key", "endpoint"]
    name: str
    """Of the account or the proxy."""
    now: str | None
    """What counts, as far as it may be shown: a password or a key only by its end."""
    other: str | None


class SyncMeeting(BaseModel):
    """What becomes of two lists."""

    here: int
    there: int
    both: int
    """Accounts in both; they become one each."""


class SyncOut(BaseModel):
    state: Literal["off", "code", "choose", "on", "stopped"]
    """``off``: this computer does not sync. ``code``: it needs the recovery code. ``choose``: the two lists
    become one when the person says so. ``stopped``: only a new link helps."""
    server: str = ""
    person: str = ""
    reason: Reason | None = None
    """What is in the way."""
    synced_at: datetime | None = None
    waiting: bool = False
    """Something was changed here that the server does not have yet."""
    secrets: bool = False
    """API keys and secrets of one-time codes go along."""
    recovery_saved: bool = False
    """Somebody has said that the recovery code is kept somewhere."""
    computers: list[SyncComputerOut] = Field(default_factory=list)
    questions: list[SyncQuestion] = Field(default_factory=list)
    conflicts: list[SyncConflict] = Field(default_factory=list)
    meeting: SyncMeeting | None = None
    also_keeps: bool = False
    """This installation is reached by others and may keep the lists of their computers as well."""


class SyncStarted(BaseModel):
    recovery_code: str | None
    """Of a new list. Shown now and never again."""
    sync: SyncOut


class SyncCode(BaseModel):
    code: SecretStr = Field(max_length=100)


class SyncPassword(BaseModel):
    my_password: SecretStr = Field(max_length=256)


class SyncSecrets(SyncPassword):
    on: bool


class SyncRecovery(BaseModel):
    recovery_code: str


class SyncInvitation(BaseModel):
    """Shown once."""

    id: uuid.UUID
    code: str
    link: str
    app_link: str
    expires_at: datetime


class SyncInvitationState(BaseModel):
    state: Literal["waiting", "joined", "over"]
    computer: str = ""


class SyncAnswer(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=2000)
    keep: bool
    """Back on every computer. Otherwise deleted on every computer, with the sign-ins that are here."""


class SyncChoice(BaseModel):
    id: uuid.UUID
    field: Literal["note", "otp", "key", "endpoint"]
    other: bool
    """The other value from now on. Otherwise the present one stays."""


class SyncLeft(BaseModel):
    server_told: bool
    """``False``: the server could not be reached, and the other computers still list this one."""
