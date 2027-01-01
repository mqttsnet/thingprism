"""Vendors now and then give an account the chance to fill up its quota at once, and it lapses. Who has one is
told before that: three days ahead and once more on the last day. Nothing here uses one: that cannot be
undone, and is done by a person only (``using_resets``)."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.reasons import reason, register_reasons
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Category

from . import cards, quota
from .models import Account, QuotaState, ResetUse
from .schemas import ResetUseOut

SOON = timedelta(days=3)
LAST = timedelta(days=1)
ANSWER_WITHIN = timedelta(minutes=5)
"""A command ends by itself after three. Later than that its computer is gone, and the answer with it."""
SHOWN_FOR = timedelta(hours=1)
"""How long the page says how the latest use has ended."""
BY_HAND = timedelta(minutes=10)
"""A quota that fills up this soon after somebody has used a reset was filled up by that."""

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


def state_of(use: ResetUse | None, now: datetime) -> str | None:
    if use is not None and use.state == "running" and now - use.asked_at > ANSWER_WITHIN:
        return "unsure"
    return use.state if use is not None else None


def shown(use: ResetUse | None, now: datetime) -> ResetUseOut | None:
    """What the page says about the latest use: as long as it is going on or nobody knows, and for a while
    after it has ended."""
    state = state_of(use, now)
    if use is None or state is None or (use.ended_at is not None and now - use.ended_at > SHOWN_FOR):
        return None
    message = use.message if state != "unsure" else use.message or reason("reset_unsure")
    return ResetUseOut(state=state, message=message, asked_at=use.asked_at)  # type: ignore[arg-type]


def filled_by_hand(session: Session, account_id: uuid.UUID, now: datetime) -> bool:
    """Whether somebody has just filled it up. A number that jumps up is then no surprise, and no news."""
    use = session.get(ResetUse, account_id)
    return (
        use is not None and use.state == "done" and use.ended_at is not None and now - use.ended_at < BY_HAND
    )


def matter(account_id: uuid.UUID, stage: str) -> str:
    return f"quota_reset_{stage}:{account_id}"
