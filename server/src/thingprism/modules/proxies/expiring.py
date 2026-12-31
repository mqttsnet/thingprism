"""Proxies are rented by the month. When one is about to end, the admins hear of it while there is still
time: once for each end, and only when accounts use it."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.schemas import Reason
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Category

from . import cards, service
from .models import Proxy
from .reasons import reason

DAYS = 3


def tell(session: Session, now: datetime, proxy_id: uuid.UUID | None = None) -> None:
    """All of them, or one that was changed. Safe to call often: a matter that was told is not told again
    before it is settled."""
    users = service.users()
    query = select(Proxy) if proxy_id is None else select(Proxy).where(Proxy.id == proxy_id)
    for row in session.scalars(query).all():
        days = (row.expires_on - now.date()).days if row.expires_on is not None else None
        if days is None or days > DAYS:  # it was paid for again
            notifications.settle(session, row.workspace_id, matter(row))
        elif days >= 0 and users is not None and users.count(session, row.workspace_id).get(row.id, 0):
            notifications.notify_admins(
                session,
                row.workspace_id,
                Category.PROXY_PROBLEM,
                title=_when(row.name, days),
                link=f"/w/{row.workspace_id}/proxies?id={row.id}",
                ref_id=row.id,
                level="warning",
                matter=matter(row),
                card=cards.ends(row, now),
            )


def matter(row: Proxy) -> str:
    """The same as that of the to-do."""
    return f"proxy_expiring:{row.id}"


def _when(name: str, days: int) -> Reason:
    match days:
        case 0:
            return reason("note_proxy_expires_today", name=name)
        case 1:
            return reason("note_proxy_expires_tomorrow", name=name)
        case _:
            return reason("note_proxy_expires", name=name, days=days)
