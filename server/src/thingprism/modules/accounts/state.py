"""Whether an account can be used, for everyone who wants to: a launch, a pool, the gateway.

One place decides what stands in the way, so that a pool never offers what a launch would refuse.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core.db import get_or_add, hold_row, utcnow
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.core.trace import event, register_hints
from thingprism.modules.audit import service as audit
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Category
from thingprism.modules.proxies import service as proxies

from . import quota
from .cooldown import ErrorKind, rest
from .models import Account, AccountSettings, Cooldown
from .quota import Known
from .schemas import AccountSettingsIO, AccountStatus, RestingModel

IN_USE = timedelta(minutes=10)
"""A running window reports its account about once a minute (``touch``)."""

register_reasons(
    {
        "account_paused": ("已停用", "Paused"),
        "needs_login": ("需要登录", "Needs to sign in"),
        "never_signed_in": ("还没有登录", "Never signed in"),
        "subscription_ended": ("订阅已经在 {date} 到期", "The subscription ended on {date}"),
        "cooling_down": ("过一会儿再用", "Resting"),
        "used_up": ("用完了", "Used up"),
        "account_private": (
            "它登录在别人的电脑上，只有本人能用",
            "It is signed in on someone else's computer, and only they can use it",
        ),
        "note_sign_in_needed": ("「{name}」需要重新登录", "“{name}” needs to sign in again"),
        "note_quota_low": ("「{name}」只剩 {left}%", "“{name}” has {left}% left"),
        "note_quota_back": ("「{name}」的额度恢复了", "“{name}” has quota again"),
    }
)
register_hints(
    {
        "account_paused": ("在账号里重新启用它", None),
        "needs_login": ("重新登录这个账号", "relogin"),
        "never_signed_in": ("先登录这个账号", "relogin"),
        "subscription_ended": ("续订之后，在账号里改一下到期日", None),
        "cooling_down": ("等它恢复，或者换一个账号", "switch_account"),
        "used_up": ("等额度重置，或者换一个账号", "switch_account"),
        "account_private": ("换一个账号", None),
        "key_rejected": ("换一个 API Key", "relogin"),
        "forbidden": ("检查这个账号和代理，过一会儿会再试", None),
    }
)


@dataclass(frozen=True, slots=True)
class AccountState:
    """An account with all that decides about using it."""

    row: Account
    blocked: Reason | None
    """What a person has to do something about: signed out, proxy down, subscription over."""
    resting_until: datetime | None
    resting_reason: Reason | None
    quota: Known
    fresh: bool

    def why_not(self, now: datetime) -> Reason | None:
        """Why it cannot be used now, or ``None``."""
        if self.row.paused:
            return reason("account_paused")
        if self.blocked is not None:
            return self.blocked
        if self.resting_until is not None:
            return self.resting_reason or reason("cooling_down")
        for w in self.quota.windows:
            ahead = w.resets_at is not None and w.resets_at > now
            if not w.scope and w.remaining == 0 and (ahead or (self.fresh and w.resets_at is None)):
                return reason("used_up")
        return None


def settings_of(session: Session, workspace_id: uuid.UUID) -> AccountSettingsIO:
    row = session.get(AccountSettings, workspace_id)
    if row is None:
        return AccountSettingsIO()
    return AccountSettingsIO(
        quota_refresh_minutes=row.quota_refresh_minutes, low_quota_percent=row.low_quota_percent
    )


def every(session: Session, workspace_id: uuid.UUID) -> timedelta:
    return timedelta(minutes=settings_of(session, workspace_id).quota_refresh_minutes)


def status(row: Account) -> tuple[AccountStatus, Reason | None]:
    if row.paused:
        return AccountStatus.PAUSED, reason("account_paused")
    return AccountStatus(row.status), row.status_reason


def states(
    session: Session, rows: Collection[Account], now: datetime, *, scope: str = ""
) -> dict[uuid.UUID, AccountState]:
    """``scope``: the model about to be used, for rests that are about one model only."""
    if not rows:
        return {}
    ids = [r.id for r in rows]
    refresh = every(session, next(iter(rows)).workspace_id)
    readings = quota.known(session, ids)
    rests = resting(session, ids, now, scope=scope)
    held = proxy_problems(session, rows)
    out: dict[uuid.UUID, AccountState] = {}
    for row in rows:
        reading = readings.get(row.id, quota.NOTHING)
        until, why = rests.get(row.id, (None, None))
        out[row.id] = AccountState(
            row=row,
            blocked=_blocked(row, held.get(row.id), now),
            resting_until=until,
            resting_reason=why,
            quota=reading,
            fresh=reading.fresh(now, refresh),
        )
    return out


def proxy_problems(session: Session, rows: Collection[Account]) -> dict[uuid.UUID, Reason]:
    """Login -> why its proxy keeps it from being used: it is down, or it was taken back from the person
    the login belongs to. Nothing connects directly instead. ``rows`` are of one workspace."""
    through = [r for r in rows if r.proxy_id is not None]
    if not through:
        return {}
    down = proxies.blocked_many(session, {r.proxy_id for r in through if r.proxy_id is not None})
    uses = {(r.owner_id, r.proxy_id) for r in through if r.owner_id is not None and r.proxy_id is not None}
    taken = proxies.withheld(session, through[0].workspace_id, uses)
    found: dict[uuid.UUID, Reason] = {}
    for row in through:
        why = taken.get((row.owner_id, row.proxy_id)) if row.owner_id and row.proxy_id else None
        if why is None and row.proxy_id is not None:
            why = down.get(row.proxy_id)
        if why is not None:
            found[row.id] = why
    return found


def _blocked(row: Account, held: Reason | None, now: datetime) -> Reason | None:
    if row.draft:
        return reason("never_signed_in")
    if row.status == AccountStatus.NEEDS_LOGIN:
        return row.status_reason or reason("needs_login")
    if row.expires_on is not None and row.expires_on < now.date():
        return reason("subscription_ended", date=row.expires_on.isoformat())
    return held


# ---------------------------------------------------------------- what happened to it


def set_status(session: Session, row: Account, value: AccountStatus, why: Reason | None = None) -> None:
    """Record whether the account is signed in. Losing a sign-in is told once, not at every try."""
    was_lost = row.status == AccountStatus.NEEDS_LOGIN
    lost = value == AccountStatus.NEEDS_LOGIN and not was_lost and not row.draft
    row.status, row.status_reason = value.value, why
    row.updated_at = utcnow()
    if was_lost and value == AccountStatus.OK:
        notifications.settle(session, row.workspace_id, f"sign_in:{row.id}")
    if not lost:
        return
    why = why or reason("needs_login")
    event(
        "account.login_lost",
        f"「{row.name}」的登录失效了",
        params={"name": row.name},
        reason=why,
        level="warn",
        workspace_id=row.workspace_id,
        refs={"account_id": row.id},
    )
    audit.record(
        session,
        None,
        "account.login_lost",
        workspace_id=row.workspace_id,
        target_type="account",
        target_id=row.id,
        target_label=row.name,
        account_id=row.id,
        details={"reason": why.text},
        private_to=row.owner_id,
    )
    notifications.notify_admins(
        session,
        row.workspace_id,
        Category.SIGN_IN_NEEDED,
        title=reason("note_sign_in_needed", name=row.name),
        detail=why,
        link=f"/w/{row.workspace_id}/accounts?id={row.identity_id}",
        ref_id=row.id,
        level="warning",
        owner_id=row.owner_id,
        matter=f"sign_in:{row.id}",
    )


def touch(session: Session, account_id: uuid.UUID, now: datetime | None = None) -> None:
    """The account is being used right now. Running windows say so about once a minute."""
    row = session.get(Account, account_id)
    if row is not None:
        row.last_used_at = now or utcnow()


def in_use(row: Account, now: datetime) -> bool:
    return row.last_used_at is not None and now - row.last_used_at < IN_USE


# ---------------------------------------------------------------- resting after errors


def resting(
    session: Session, account_ids: Collection[uuid.UUID], now: datetime, *, scope: str = ""
) -> dict[uuid.UUID, tuple[datetime, Reason | None]]:
    """Accounts that rest at ``now``, as a whole or for the model ``scope``, and until when."""
    rows = session.scalars(
        select(Cooldown).where(
            Cooldown.account_id.in_(set(account_ids)),
            Cooldown.scope.in_({"", scope}),
            Cooldown.until > now,
        )
    )
    out: dict[uuid.UUID, tuple[datetime, Reason | None]] = {}
    for row in rows:
        if row.until is not None and (row.account_id not in out or row.until > out[row.account_id][0]):
            out[row.account_id] = (row.until, row.reason)
    return out


def resting_models(
    session: Session, account_ids: Collection[uuid.UUID], now: datetime
) -> dict[uuid.UUID, list[RestingModel]]:
    """What ``resting`` leaves out unless it is asked for that very model: rests that are about one model."""
    rows = session.scalars(
        select(Cooldown)
        .where(Cooldown.account_id.in_(set(account_ids)), Cooldown.scope != "", Cooldown.until > now)
        .order_by(Cooldown.scope)
    )
    out: dict[uuid.UUID, list[RestingModel]] = {}
    for row in rows:
        if row.until is not None:
            rest = RestingModel(model=row.scope, until=row.until, reason=row.reason)
            out.setdefault(row.account_id, []).append(rest)
    return out


def cool_down(session: Session, account_id: uuid.UUID, scope: str, until: datetime, why: Reason) -> None:
    """Let the account (or only one of its models) rest until then."""
    row = _cooldown(session, account_id, scope)
    if row is not None:
        row.until, row.reason, row.updated_at = until, why, utcnow()


def failed(
    session: Session,
    account_id: uuid.UUID,
    scope: str,
    kind: ErrorKind | str,
    now: datetime,
    *,
    retry_after: timedelta | None = None,
    resets_at: datetime | None = None,
) -> datetime | None:
    """Something went wrong while using the account. Returns until when it rests; ``None``: go on with
    it, trying again is enough."""
    account = session.get(Account, account_id)
    row = None
    while account is not None and row is None and _cooldown(session, account_id, scope) is not None:
        # Many requests may fail at once, and every one counts. ``None``: at this moment another one has
        # worked, which begins the count anew.
        row = hold_row(session, Cooldown, (account_id, scope))
    if row is None or account is None:
        return None
    kind = ErrorKind(kind)
    row.streak = row.streak + 1 if row.kind == kind else 1
    row.kind = kind.value
    row.updated_at = now
    result = rest(kind, row.streak, now, retry_after=retry_after, resets_at=resets_at)
    if result.signed_out:
        set_status(session, account, AccountStatus.NEEDS_LOGIN, result.reason)
        return None
    if result.until is None or result.reason is None:
        return None
    # Never shorten an active longer cooldown when a concurrent request fails with a shorter retry window.
    if row.until is not None and row.until > result.until:
        return row.until
    if row.until is None or row.until <= now:
        event(
            "account.resting",
            f"「{account.name}」先休息一会儿",
            params={"name": account.name},
            reason=result.reason,
            level="warn",
            workspace_id=account.workspace_id,
            refs={"account_id": account_id},
            detail={"model": scope, "until": result.until.isoformat(), "in_a_row": row.streak},
        )
    row.until, row.reason = result.until, result.reason
    return result.until


def wake(session: Session, account_id: uuid.UUID, *, model: str | None = None) -> bool:
    """Clear active cooldown(s) immediately so the account (or one of its models) can be used again."""
    query = select(Cooldown).where(Cooldown.account_id == account_id)
    if model is not None:
        query = query.where(Cooldown.scope == model)
    rows = list(session.scalars(query))
    for row in rows:
        session.delete(row)
    if rows:
        session.flush()
    return bool(rows)


def probeable_api_cooldowns(
    session: Session,
    workspace_id: uuid.UUID,
    now: datetime,
    *,
    min_remaining: timedelta = timedelta(minutes=5),
    min_age: timedelta = timedelta(minutes=5),
    limit: int = 10,
) -> list[tuple[uuid.UUID, str]]:
    """API-key cooldowns that still have a long wait left and rested long enough to probe safely."""
    rows = session.execute(
        select(Cooldown.account_id, Cooldown.scope)
        .join(Account, Account.id == Cooldown.account_id)
        .where(
            Cooldown.workspace_id == workspace_id,
            Account.kind == "api",
            Account.draft.is_(False),
            Account.paused.is_(False),
            Account.status != AccountStatus.NEEDS_LOGIN.value,
            Cooldown.until.is_not(None),
            Cooldown.until > now + min_remaining,
            Cooldown.updated_at <= now - min_age,
        )
        .order_by(Cooldown.updated_at.asc())
        .limit(limit)
    ).all()
    return [(account_id, scope) for account_id, scope in rows]


def touch_cooldown_probe(session: Session, account_id: uuid.UUID, scope: str, now: datetime) -> None:
    """Record a failed recovery probe without shortening or extending the active cooldown deadline."""
    row = session.get(Cooldown, (account_id, scope))
    if row is not None:
        row.updated_at = now
        session.flush()


def succeeded(session: Session, account_id: uuid.UUID, scope: str) -> None:
    """It works (again): errors are counted from the beginning."""
    session.execute(
        delete(Cooldown).where(Cooldown.account_id == account_id, Cooldown.scope.in_({"", scope}))
    )


def _cooldown(session: Session, account_id: uuid.UUID, scope: str) -> Cooldown | None:
    row = session.get(Cooldown, (account_id, scope))
    if row is None:
        account = session.get(Account, account_id)
        if account is None:
            return None
        about = {"workspace_id": account.workspace_id, "streak": 0, "kind": ""}
        row = get_or_add(session, Cooldown, (account_id, scope), **about)
    return row
