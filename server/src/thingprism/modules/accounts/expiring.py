"""Accounts can carry a subscription or key expiry date. When one approaches or passes, the owner (or
workspace admins for shared API keys) hears of it once until renewed, paused or removed."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Category

from . import cards
from .models import Account

DAYS = 7

register_reasons(
    {
        "note_account_expires": ("账号「{name}」{days} 天后到期", "Account “{name}” expires in {days} days"),
        "note_account_expires_tomorrow": ("账号「{name}」明天到期", "Account “{name}” expires tomorrow"),
        "note_account_expires_today": ("账号「{name}」今天到期", "Account “{name}” expires today"),
        "note_account_expired": ("账号「{name}」已过期", "Account “{name}” has expired"),
    }
)


def tell(session: Session, now: datetime, account_id: uuid.UUID | None = None) -> None:
    """Check all accounts with an expiry date, or one that just changed. Safe to call often: each matter
    is reported once until settled."""
    query = (
        select(Account).where(Account.draft.is_(False), Account.expires_on.is_not(None))
        if account_id is None
        else select(Account).where(Account.id == account_id)
    )
    for row in session.scalars(query).all():
        if row.draft or row.paused or row.expires_on is None:
            clear(session, row.workspace_id, row.id)
            continue
        days = (row.expires_on - now.date()).days
        if days > DAYS:
            clear(session, row.workspace_id, row.id)
        elif days >= 0:
            notifications.settle(session, row.workspace_id, expired_matter(row.id))
            notifications.notify_admins(
                session,
                row.workspace_id,
                Category.SIGN_IN_NEEDED,
                title=_when(row.name, days),
                link=f"/w/{row.workspace_id}/accounts?id={row.identity_id}",
                ref_id=row.id,
                level="warning",
                matter=soon_matter(row.id),
                owner_id=row.owner_id,
                card=cards.ends(row, days),
            )
        else:
            notifications.settle(session, row.workspace_id, soon_matter(row.id))
            notifications.notify_admins(
                session,
                row.workspace_id,
                Category.SIGN_IN_NEEDED,
                title=reason("note_account_expired", name=row.name),
                link=f"/w/{row.workspace_id}/accounts?id={row.identity_id}",
                ref_id=row.id,
                level="error",
                matter=expired_matter(row.id),
                owner_id=row.owner_id,
                card=cards.ends(row, days),
            )


def clear(session: Session, workspace_id: uuid.UUID, account_id: uuid.UUID) -> None:
    """Settle both upcoming and expired alerts for this login."""
    notifications.settle(session, workspace_id, soon_matter(account_id))
    notifications.settle(session, workspace_id, expired_matter(account_id))


def soon_matter(account_id: uuid.UUID) -> str:
    return f"account_expiring:{account_id}"


def expired_matter(account_id: uuid.UUID) -> str:
    return f"account_expired:{account_id}"


def _when(name: str, days: int) -> Reason:
    match days:
        case 0:
            return reason("note_account_expires_today", name=name)
        case 1:
            return reason("note_account_expires_tomorrow", name=name)
        case _:
            return reason("note_account_expires", name=name, days=days)
