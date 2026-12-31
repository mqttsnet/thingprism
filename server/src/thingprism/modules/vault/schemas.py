"""What the page of the server shows about a box, and what administrators see of all of them."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class VaultOut(BaseModel):
    """Everything this server knows of the member's own box."""

    allowed: bool
    """Sync is offered on this server."""
    computers: int
    size: int
    """Bytes. 0: there is no box."""
    changed_at: datetime | None


class VaultLink(BaseModel):
    """Shown once."""

    id: uuid.UUID
    link: str
    app_link: str
    expires_at: datetime


class VaultLinkState(BaseModel):
    state: Literal["waiting", "used", "over"]


class VaultStorage(BaseModel):
    """All boxes of this installation together. Nobody can see more of them."""

    allowed: bool
    people: int
    size: int


class VaultAllowed(BaseModel):
    allowed: bool
