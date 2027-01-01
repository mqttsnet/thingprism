"""How a notification or a to-do shows an account: its name, vendor and colour, and what it has left."""

import uuid
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import LoginMethod, QuotaWindow
from thingprism.modules.notifications.schemas import Card, CardAction
from thingprism.modules.notifications.service import lines

from . import quota
from .models import Account


def card(row: Account, line: Reason, *actions: CardAction, left: int | None = None) -> Card:
    return Card(
        kind="account",
        name=row.name,
        provider=row.provider,
        color=row.color,
        left=left,
        line=line,
        actions=list(actions),
    )


def low(session: Session, row: Account, why: Reason | None, *actions: CardAction) -> Card:
    """What it has left and when that comes back. ``why`` is what a pool said about it: which limit it
    meant, or something that has nothing to do with a quota, which is then the line itself."""
    if why is not None and why.code != "used_up" and not why.code.startswith("low_"):
        return card(row, why, *actions)
    now = utcnow()
    windows = quota.known(session, [row.id]).get(row.id, quota.NOTHING).windows
    meant = _meant(windows, why)
    if meant is None or meant.remaining is None:
        return card(row, why or reason("line_used_up"), *actions)
    left = meant.remaining
    back = _back(windows, now) if left == 0 else meant.resets_at
    if back is not None and back > now:
        at = back.isoformat()
        line = reason("line_left_until", left=left, at=at) if left else reason("line_used_up_until", at=at)
    else:
        line = reason("line_left", left=left) if left else reason("line_used_up")
    return card(row, line, *actions, left=left)


def _meant(windows: Iterable[QuotaWindow], why: Reason | None) -> QuotaWindow | None:
    """The limit a pool has named, else the tightest one."""
    known = sorted((w for w in windows if w.remaining is not None), key=lambda w: w.remaining or 0)
    if why is not None and why.code.startswith("low_"):
        named = [w for w in known if why.code == f"low_{w.kind}"]
        return named[0] if named else next(iter(known), None)
    return next(iter(known), None)


def _back(windows: Iterable[QuotaWindow], now: datetime) -> datetime | None:
    """When it can be used again: with several limits at zero, after the last of them. Not known of one of
    them is not known at all."""
    empty = [w.resets_at for w in windows if w.remaining == 0]
    moments = [at for at in empty if at is not None and at > now]
    return max(moments) if moments and len(moments) == len(empty) else None


def back(session: Session, row: Account) -> Card:
    left = quota.known(session, [row.id]).get(row.id, quota.NOTHING).tightest()
    return card(row, reason("line_quota_back"), left=left)


def low_balance(row: Account, amount: str) -> Card:
    return card(row, reason("line_balance_low", amount=amount), CardAction(do="look"))


def signed_out(row: Account) -> Card:
    if row.login_method == LoginMethod.API_KEY:
        return card(row, reason("line_key"), CardAction(do="replace_key"))
    return card(row, reason("line_sign_in"), CardAction(do="relogin"))


def ends(row: Account, days: int) -> Card:
    return card(row, lines.ends(days), CardAction(do="look"))


def reset_lapses(row: Account, until: datetime) -> Card:
    return card(row, reason("line_reset_lapses", at=until.isoformat()), CardAction(do="look"))


def of_window(
    session: Session,
    workspace_id: uuid.UUID,
    *,
    name: str,
    provider: str,
    account_id: uuid.UUID | None,
    reader: uuid.UUID | None,
    line: Reason,
    actions: Iterable[CardAction] = (),
) -> Card:
    """A window, with the account it works with, unless that is somebody else's than the reader's."""
    row = session.get(Account, account_id) if account_id is not None else None
    if row is not None and (row.workspace_id != workspace_id or row.owner_id not in (None, reader)):
        row = None
    return Card(
        kind="window",
        name=name,
        account=row.name if row is not None else None,
        provider=provider,
        color=row.color if row is not None else None,
        line=line,
        actions=list(actions),
    )
