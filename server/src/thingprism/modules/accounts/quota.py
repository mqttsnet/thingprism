"""What is left of an account: keeping readings, telling old ones apart, and when to read again.

A number is only worth something with its time and source. A failed reading changes neither: the last
numbers stay, with the time they were read and the reason the new reading failed. A number that jumps
back up before its reset is read once more before it is believed, because vendors now and then report
full quotas for a moment, and a pool would act on it.
"""

import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core.db import get_or_add
from thingprism.integrations.providers.base import QuotaReading, QuotaWindow, Resets

from .models import QuotaState, QuotaWindowRow
from .schemas import QuotaOut, ResetsOut

SOON = timedelta(minutes=1)
"""For an account near its limit, a doubtful number, and just after a reset."""
USED_UP_EVERY = timedelta(minutes=10)
MAX_WAIT = timedelta(minutes=30)
"""The slowest pace after failures."""
IDLE_FACTOR = 2
"""Accounts nobody uses are read this many times less often."""
STALE_AFTER = timedelta(minutes=30)
STALE_PERIODS = 3
"""A reading is old after this many missed ones, but not before ``STALE_AFTER``."""
JUMP = 10
"""Percentage points up, before the reset, that are not believed at once."""
NEAR_LIMIT = 10


@dataclass(frozen=True, slots=True)
class Known:
    """The quota of one account as last read."""

    state: QuotaState | None
    windows: tuple[QuotaWindow, ...]

    @property
    def observed_at(self) -> datetime | None:
        return self.state.observed_at if self.state else None

    def fresh(self, now: datetime, every: timedelta) -> bool:
        """Recent enough to act on. After a computer has slept, everything it read is old by itself."""
        at = self.observed_at
        if at is None or now - at > max(STALE_AFTER, every * IDLE_FACTOR * STALE_PERIODS):
            return False
        # A window that has reset since is a new window: nobody has looked at it yet.
        return all(w.resets_at is None or w.resets_at > now for w in self.windows)

    def out(self, now: datetime, every: timedelta) -> QuotaOut | None:
        if self.state is None:
            return None
        return QuotaOut(
            windows=list(self.windows),
            resets=resets_left(self.state, now),
            source=self.state.source,
            observed_at=self.state.observed_at,
            stale=not self.fresh(now, every),
            error=self.state.error,
        )

    def tightest(self) -> int | None:
        values = [w.remaining for w in self.windows if w.remaining is not None]
        return min(values, default=None)

    def used_up(self) -> bool:
        """The last reading said that nothing is left of the account as a whole."""
        return any(w.remaining == 0 for w in self.windows if not w.scope)


NOTHING = Known(None, ())


def resets_left(state: QuotaState | None, now: datetime) -> ResetsOut | None:
    """The resets that have not lapsed since the reading."""
    if state is None or state.resets is None:
        return None
    told = Resets.model_validate(state.resets)
    ahead = [at for at in told.until if at > now]
    count = told.count - (len(told.until) - len(ahead))
    return ResetsOut(count=count, until=min(ahead, default=None)) if count > 0 else None


def known(session: Session, account_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, Known]:
    if not account_ids:
        return {}
    ids = set(account_ids)
    windows: dict[uuid.UUID, list[QuotaWindow]] = {}
    for row in session.scalars(
        select(QuotaWindowRow)
        .where(QuotaWindowRow.account_id.in_(ids))
        .order_by(QuotaWindowRow.scope, QuotaWindowRow.id)
    ):
        windows.setdefault(row.account_id, []).append(
            QuotaWindow(
                kind=row.kind,  # type: ignore[arg-type]
                scope=row.scope,
                remaining=row.remaining,
                amount=row.amount,
                resets_at=row.resets_at,
            )
        )
    return {
        s.account_id: Known(s, tuple(windows.get(s.account_id, ())))
        for s in session.scalars(select(QuotaState).where(QuotaState.account_id.in_(ids)))
    }


def record(
    session: Session,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    reading: QuotaReading,
    now: datetime,
    *,
    expected: bool = False,
) -> bool:
    """Keep a reading. False: its numbers were not taken over (it failed, or is to be confirmed).
    ``expected``: somebody has just had it filled up, so a jump is believed."""
    state = _state(session, workspace_id, account_id)
    if reading.error is not None:
        state.error = reading.error
        state.attempts += 1
        return False
    before = known(session, [account_id])[account_id]
    if not expected and not state.confirm and _jumped(before.windows, reading.windows, now):
        state.confirm = True
        return False
    state.confirm = False
    state.attempts = 0
    state.error = None
    state.source = reading.source
    state.observed_at = reading.observed_at
    state.resets = reading.resets.model_dump(mode="json") if reading.resets and reading.resets.count else None
    session.execute(delete(QuotaWindowRow).where(QuotaWindowRow.account_id == account_id))
    seen: set[tuple[str, str]] = set()
    for w in reading.windows:
        if (w.kind, w.scope) in seen:
            continue
        seen.add((w.kind, w.scope))
        session.add(
            QuotaWindowRow(
                workspace_id=workspace_id,
                account_id=account_id,
                kind=w.kind,
                scope=w.scope,
                remaining=w.remaining,
                amount=w.amount,
                resets_at=w.resets_at,
            )
        )
    session.flush()
    return True


def _jumped(before: Iterable[QuotaWindow], after: Iterable[QuotaWindow], now: datetime) -> bool:
    old = {(w.kind, w.scope): w for w in before}
    for w in after:
        was = old.get((w.kind, w.scope))
        if (
            was is not None
            and was.remaining is not None
            and w.remaining is not None
            and w.remaining >= was.remaining + JUMP
            and was.resets_at is not None
            and was.resets_at > now
        ):
            return True
    return False


def _state(session: Session, workspace_id: uuid.UUID, account_id: uuid.UUID) -> QuotaState:
    about = {"workspace_id": workspace_id, "attempts": 0, "confirm": False}
    return get_or_add(session, QuotaState, account_id, **about)


def asked(
    session: Session, workspace_id: uuid.UUID, account_id: uuid.UUID, now: datetime, again: datetime
) -> None:
    """A reading is on its way. ``again``: when to ask once more if no answer comes."""
    state = _state(session, workspace_id, account_id)
    state.asked_at, state.next_at = now, again


def forget(session: Session, account_id: uuid.UUID) -> None:
    """It has another key now: the numbers were of the one before."""
    session.execute(delete(QuotaWindowRow).where(QuotaWindowRow.account_id == account_id))
    session.execute(delete(QuotaState).where(QuotaState.account_id == account_id))


def hurry(session: Session, account_id: uuid.UUID, now: datetime) -> None:
    """Read as soon as possible, unless a reading is on its way or has just failed."""
    state = session.get(QuotaState, account_id)
    if state is None or (state.asked_at is not None and now - state.asked_at < SOON):
        return
    state.next_at = min(state.next_at or now, now)


def plan_next(
    session: Session,
    account_id: uuid.UUID,
    now: datetime,
    *,
    every: timedelta,
    in_use: bool,
    limit: int,
    least: timedelta = timedelta(0),
) -> None:
    """Set when to read again, after a reading has come in."""
    k = known(session, [account_id]).get(account_id)
    if k is not None and k.state is not None:
        k.state.next_at = next_reading(
            now,
            every=every,
            in_use=in_use,
            limit=limit,
            windows=k.windows,
            failures=k.state.attempts,
            confirm=k.state.confirm,
            least=least,
        )


def next_reading(
    now: datetime,
    *,
    every: timedelta,
    in_use: bool,
    limit: int,
    windows: Collection[QuotaWindow],
    failures: int = 0,
    confirm: bool = False,
    least: timedelta = timedelta(0),
) -> datetime:
    """When to read an account again. Only computing. ``least``: it is left alone for so long, also near its
    limit and after a reset; only a doubtful number is asked for once more."""
    if confirm:
        return now + SOON
    pace = every if in_use else every * IDLE_FACTOR
    if failures:
        return now + min(pace * 2 ** min(failures, 8), max(MAX_WAIT, pace))
    values = [w.remaining for w in windows if w.remaining is not None]
    if values and min(values) == 0:
        pace = max(pace, USED_UP_EVERY)
    elif in_use and values and min(values) <= limit + NEAR_LIMIT:
        pace = SOON
    resets = [w.resets_at + SOON for w in windows if w.resets_at is not None and w.resets_at + SOON > now]
    return max(min([now + pace, *resets]), now + least)
