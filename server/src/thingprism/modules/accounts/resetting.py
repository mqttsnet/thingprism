"""Vendors now and then give an account the chance to fill up its quota at once, and it lapses. Who has one is
told before that: three days ahead and once more on the last day. It is used on the vendor's own page; nothing
here does that, because it cannot be undone."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.reasons import reason, register_reasons
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Category

from . import cards, quota
from .models import Account, QuotaState

SOON = timedelta(days=3)
LAST = timedelta(days=1)

register_reasons(
    {
        "note_reset_lapses": (
            "账号「{name}」有一次额度重置快过期了",
            "“{name}” has a quota reset that is about to lapse",
        ),
        "note_reset_last_day": (
            "账号「{name}」的额度重置一天内过期",
            "The quota reset of “{name}” lapses within a day",
        ),
    }
)


def tell(session: Session, now: datetime) -> None:
    """Look at every account that has one. Safe to call often: each of the two is said once, and both are
    settled when the reset was used or has lapsed."""
    found = select(Account, QuotaState).join(QuotaState, QuotaState.account_id == Account.id)
    for row, state in session.execute(found.where(Account.draft.is_(False))).all():
        left = quota.resets_left(state, now)
        ahead = left.until - now if left is not None and left.until is not None and not row.paused else None
        stage = None if ahead is None or ahead > SOON else "last" if ahead <= LAST else "soon"
        for other in ("soon", "last"):
            if other != stage:
                notifications.settle(session, row.workspace_id, matter(row.id, other))
        if stage is None or left is None or left.until is None:
            continue
        notifications.notify_admins(
            session,
            row.workspace_id,
            Category.SIGN_IN_NEEDED,
            title=reason("note_reset_last_day" if stage == "last" else "note_reset_lapses", name=row.name),
            link=f"/w/{row.workspace_id}/accounts?id={row.identity_id}",
            ref_id=row.id,
            level="warning",
            matter=matter(row.id, stage),
            owner_id=row.owner_id,
            card=cards.reset_lapses(row, left.until),
        )


def matter(account_id: uuid.UUID, stage: str) -> str:
    return f"quota_reset_{stage}:{account_id}"
