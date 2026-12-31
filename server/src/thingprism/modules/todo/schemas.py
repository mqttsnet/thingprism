"""What is still to be done, as the panel shows it."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from thingprism.core.schemas import Reason
from thingprism.modules.notifications.schemas import Card

TodoKind = Literal["waiting", "switch", "proxy", "sign_in", "moved", "seat", "sync", "expiring"]
TodoAction = Literal["approve", "accept_switch", "change_proxy", "relogin", "finish_move", "done", "look"]


class TodoRefs(BaseModel):
    """What it is about, under the same names as in the log."""

    account_id: uuid.UUID | None = None
    pool_id: uuid.UUID | None = None
    instance_id: uuid.UUID | None = None
    proxy_id: uuid.UUID | None = None
    device_id: uuid.UUID | None = None
    move_id: uuid.UUID | None = None
    removal_id: uuid.UUID | None = None
    """A seat that is still to be removed at its vendor."""


class TodoOut(BaseModel):
    """One matter that waits for this person. It is gone as soon as it is settled, wherever that was."""

    id: str
    """The same matter has the same id at every look: ``waiting:<window>``, ``proxy:<proxy>``."""
    kind: TodoKind
    card: Card
    """How it is shown, as the notification about it. Its first button is ``action``."""
    title: Reason
    """The whole sentence, where there is one line for everything (the tray's menu)."""
    detail: Reason | None = None
    refs: TodoRefs
    provider: str | None = None
    """The tool or site it is about, for its icon and name."""
    action: TodoAction
    """What the one button does. ``approve`` shows the window, in the page or on its computer: the yes is
    given there."""
    url: str | None = None
    """The page of somebody else where it is done. ``done`` then says that it was."""
    since: datetime | None = None
