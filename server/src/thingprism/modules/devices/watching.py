"""Tells open pages when a computer comes, changes or goes.

Every computer reports every few seconds, which nobody has to hear of. That it was there and is not any
more is no change of a row at all: somebody has to notice (``look``).
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.live_rows import follow

from . import service
from .models import Device, DevicePackage

READ = "devices.read"
UNHEARD = frozenset({"last_seen_at", "session_id", "routes", "addresses"})

follow(Device, "devices", permission=READ, quiet=UNHEARD)
follow(DevicePackage, "devices", permission=READ, id=lambda row: row.device_id)

_there: dict[uuid.UUID, bool] = {}
"""How each computer was at the last look."""


def look(session: Session, now: datetime) -> None:
    rows = {row.id: row for row in session.scalars(select(Device))}
    for row in rows.values():
        there = service.is_online(row, now)
        if _there.get(row.id, there) != there:
            live.changed(session, row.workspace_id, "devices", row.id, permission=READ)
        _there[row.id] = there
    for gone in _there.keys() - rows.keys():
        del _there[gone]
