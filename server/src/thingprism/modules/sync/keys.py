"""What this computer needs for the box, and how it is kept: sealed in the database, as passwords of proxies
and API keys are."""

import base64
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

import httpx2
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason
from thingprism.integrations.sync.boxes import Key
from thingprism.runner.keeping import KeepingLink

from .kept import Kept
from .models import SyncHere

State = Literal["code", "choose", "on", "stopped"]
"""``code``: the server has a box, and the recovery code is needed to open it. ``choose``: it is open, and
the person has to say yes before the two lists become one. ``stopped``: only a new link helps."""


class Keys(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    token: str = Field(repr=False)
    private: str = Field(repr=False)
    public: str = Field(repr=False)
    vault: uuid.UUID | None = None
    epoch: int = 0
    secret: str = Field(default="", repr=False)

    @property
    def key(self) -> Key | None:
        return Key(self.epoch, unb64(self.secret)) if self.secret else None

    @property
    def both(self) -> tuple[uuid.UUID, Key]:
        """The vault and its key, for one that is open."""
        if self.vault is None or self.key is None:
            raise RuntimeError("the box is not open yet")
        return self.vault, self.key

    def take(self, vault: uuid.UUID, key: Key) -> None:
        self.vault, self.epoch, self.secret = vault, key.epoch, b64(key.secret)


@dataclass(slots=True)
class Here:
    """The row, opened."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID
    server: str
    person: str
    computer_id: uuid.UUID
    state: State
    reason: Reason | None
    synced_at: datetime | None
    keys: Keys = field(repr=False)
    kept: Kept = field(repr=False)

    def link(self, transport: httpx2.BaseTransport | None = None) -> KeepingLink:
        return KeepingLink(self.server, self.keys.token, self.computer_id, transport=transport)


def load(session: Session, box: SecretBox, workspace_id: uuid.UUID) -> Here | None:
    """``None``: it is off. So it is as well when the service key was changed: as with API keys, nothing that
    was sealed with the one before can be opened, and somebody has to begin again with a link."""
    row = session.get(SyncHere, workspace_id, populate_existing=True)
    if row is None:
        return None
    try:
        keys = box.open(row.keys_sealed, context=_context("keys", workspace_id))
        kept = box.open(row.kept_sealed, context=_context("kept", workspace_id))
    except SecretUnreadable:
        return None
    return Here(
        workspace_id=row.workspace_id,
        user_id=row.user_id,
        server=row.server,
        person=row.person,
        computer_id=row.computer_id,
        state=row.state,  # type: ignore[arg-type]
        reason=row.reason,
        synced_at=row.synced_at,
        keys=Keys.model_validate_json(keys),
        kept=Kept.model_validate_json(kept),
    )


def save(session: Session, box: SecretBox, here: Here) -> None:
    row = session.get(SyncHere, here.workspace_id)
    if row is None:
        row = SyncHere(workspace_id=here.workspace_id, user_id=here.user_id)
        session.add(row)
    row.server, row.person, row.computer_id = here.server, here.person[:254], here.computer_id
    row.state, row.reason, row.synced_at = here.state, here.reason, here.synced_at
    row.keys_sealed = box.seal(here.keys.model_dump_json(), context=_context("keys", here.workspace_id))
    row.kept_sealed = box.seal(here.kept.model_dump_json(), context=_context("kept", here.workspace_id))
    row.updated_at = utcnow()
    session.flush()


def _context(what: str, workspace_id: uuid.UUID) -> str:
    return f"sync-{what}:{workspace_id}"


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def unb64(text: str) -> bytes:
    return base64.b64decode(text)
