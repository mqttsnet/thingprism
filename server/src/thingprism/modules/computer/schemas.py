"""The servers this computer works for, as the desktop app shows them."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from thingprism.core.schemas import Reason


class ServerLink(BaseModel):
    link: str = Field(min_length=1, max_length=2048)


class ServerLook(BaseModel):
    """What the person has to know before saying yes."""

    address: str
    workspace: str
    person: str
    version: str
    encrypted: bool
    """HTTPS. Otherwise it is in one's own network, and what is said is sealed all the same."""


class ServerOut(BaseModel):
    id: str
    address: str
    workspace: str
    workspace_id: uuid.UUID
    person: str
    state: Literal["connecting", "connected", "unreachable", "refused", "ended"]
    reason: Reason | None
    since: datetime
    accounts: int
    """Signed in for it, on this computer."""
    folder: str


class ServerLeft(BaseModel):
    folder: str
    accounts: int
    kept: bool
    """The sign-ins are still in ``folder``."""
    server_told: bool
    """False: it could not be reached and still lists this computer."""
