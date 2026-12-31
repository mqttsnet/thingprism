"""Which account of a pool is used, and when to change to another one.

Only computing: no database, no clock, no vendor. What is known about the accounts and the time come
in, the answer and its reason come out. ``service`` feeds it and carries out what it says.

**Choosing.** Accounts that cannot work are left out first. Of the rest the first group that is not
empty is used: main accounts above their limit, then backups above their limit, then accounts whose
quota is unknown or too old to trust, then, when everything is low, whatever has most left. Inside a
group the pool's strategy decides. A pinned account is used alone: when it cannot work, nothing is.

**Changing.** A running window is moved only for a good reason: the account cannot go on (used up,
signed out), or it is below its limit *and* it has been used for a while *and* another one is clearly
better. Nobody goes back to the account that was just left until it has recovered. So with numbers
that stand still, no window ever goes back and forth.

**Unknown is not a number.** It is neither 0 nor 100: an account with unknown quota is not used up,
does not win against one that is known to have enough, and is no reason to change.
"""

import enum
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason

MIN_STAY = timedelta(minutes=5)
"""After a change the window stays at least this long, unless the account cannot go on."""
CLEARLY_BETTER = 10
"""Percentage points another account must have more, for a change that is not urgent."""

Strategy = Literal["most", "reset", "order", "turn", "weighted"]
WindowKind = Literal["five_hour", "day", "week", "month", "credits"]
LONG: frozenset[str] = frozenset({"week", "month"})
"""Windows measured against the pool's weekly limit; the shorter ones and balances against the other."""

register_reasons(
    {
        # Why an account cannot be used.
        "account_paused": ("已停用", "Paused"),
        "member_paused": ("这个号池暂停使用它", "Paused in this pool"),
        "cooling_down": ("过一会儿再用", "Resting"),
        "concurrency_full": ("并发已满（{limit}）", "At concurrency limit ({limit})"),
        "used_up": ("用完了", "Used up"),
        "low_five_hour": (
            "5 小时额度剩 {left}%，低于 {limit}%",
            "{left}% of the 5-hour limit left, below {limit}%",
        ),
        "low_day": (
            "今日额度剩 {left}%，低于 {limit}%",
            "{left}% of today's limit left, below {limit}%",
        ),
        "low_week": (
            "本周额度剩 {left}%，低于 {limit}%",
            "{left}% of this week's limit left, below {limit}%",
        ),
        "low_month": (
            "本月额度剩 {left}%，低于 {limit}%",
            "{left}% of this month's limit left, below {limit}%",
        ),
        "low_credits": (
            "余额剩 {left}%，低于 {limit}%",
            "{left}% of the credits left, below {limit}%",
        ),
        # Why it is used.
        "pinned": ("已固定", "Pinned"),
        "same_conversation": ("同一个对话接着用", "The conversation goes on with it"),
        "most_left": ("剩余最多", "It has the most left"),
        "resets_first": ("本周额度最先重置", "Its week resets first"),
        "first_in_order": ("排在最前", "First in the list"),
        "its_turn": ("轮到它了", "Its turn"),
        "weighted_share": ("按权重分配", "Weighted share"),
        "backup_used": ("主力都不够了，用备用的", "The main accounts are not enough, so a backup is used"),
        "quota_unknown_used": ("额度还没读到，先用它", "Its quota is not known yet; it is used for now"),
        "least_low": ("都快用完了，它剩得最多", "All are running low; it has the most left"),
        # Why none is.
        "pool_empty": ("号池里还没有账号", "There is no account in the pool"),
        "pinned_missing": ("固定的账号不在号池里了", "The pinned account is no longer in the pool"),
        "pinned_unavailable": ("固定的账号现在用不了", "The pinned account cannot be used now"),
        "all_used_up": ("都用完了", "All accounts are used up"),
        "none_available": ("没有能用的账号", "No account can be used"),
        # What a member is doing.
        "in_use": ("正在用", "In use"),
        "other_pinned": ("已固定用别的账号", "Another account is pinned"),
        "quota_unknown": ("额度还没读到", "Its quota is not known yet"),
        "waiting_backup": ("备用", "Backup"),
        "waiting": ("待命", "Ready"),
    }
)


@dataclass(frozen=True, slots=True)
class Window:
    """One limit of an account. ``remaining`` in percent; ``None`` is unknown."""

    kind: WindowKind
    remaining: int | None
    resets_at: datetime | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Member:
    """An account of the pool, with everything the rules look at."""

    account_id: uuid.UUID
    position: int = 0
    backup: bool = False
    paused: bool = False
    """Set aside in this pool; the account itself is fine."""
    limit_five_hour: int | None = None
    """This member's own limit instead of the pool's."""
    weight: int = 1
    """Relative share for weighted scheduling (1–10)."""
    max_concurrency: int | None = None
    """Cap on simultaneous active uses; excess spills over to another member."""
    pick_count: int = 0
    disabled: bool = False
    """The account is switched off everywhere."""
    blocked: Reason | None = None
    """Why the account cannot work now: signed out, its proxy is down, the subscription ended."""
    resting_until: datetime | None = None
    """Cooling down after an error."""
    windows: tuple[Window, ...] = ()
    fresh: bool = False
    """The numbers were read recently enough to act on."""
    in_use: int = 0
    """Windows that run with it now."""
    last_used_at: datetime | None = None
    last_picked_at: datetime | None = None
    left_at: datetime | None = None
    """A change left it because it ran low; ``None`` once it has recovered."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Rules:
    """What the pool's owner chose."""

    strategy: Strategy = "most"
    limit_five_hour: int = 15
    limit_week: int = 5
    pinned: uuid.UUID | None = None
    sticky: bool = True


class Tier(enum.IntEnum):
    PINNED = 0
    MAIN = 1
    BACKUP = 2
    UNKNOWN = 3
    LOW = 4


@dataclass(frozen=True, slots=True)
class Choice:
    account_id: uuid.UUID | None
    reason: Reason
    """Why this one, or why none."""
    tier: Tier | None = None
    earliest_return_at: datetime | None = None
    """When nothing can be used: the first moment something comes back, if anybody knows."""
    earliest_return_account_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class Verdict:
    state: Literal["using", "next", "idle", "skipped"]
    reason: Reason


@dataclass(frozen=True, slots=True)
class Change:
    """Move the window to ``to``. ``urgent``: the account it runs with cannot go on."""

    to: uuid.UUID
    reason: Reason
    urgent: bool


@dataclass(frozen=True, slots=True)
class Stuck:
    """The account cannot go on, and there is nothing to change to (or it is pinned)."""

    reason: Reason
    choice: Choice


# ---------------------------------------------------------------- one account


def _left(window: Window, now: datetime) -> int | None:
    """What is left of a window. Once its reset has passed, the old number means nothing any more."""
    if window.resets_at is not None and window.resets_at <= now:
        return None
    return window.remaining


def remaining(member: Member, now: datetime) -> int | None:
    """The tightest of the account's windows, or ``None`` while one of them is unknown (it could be the
    tightest) or there is none."""
    values = [_left(w, now) for w in member.windows]
    known = [v for v in values if v is not None]
    return min(known) if known and len(known) == len(values) else None


def _limit(rules: Rules, member: Member, window: Window) -> int:
    if window.kind in LONG:
        return rules.limit_week
    return rules.limit_five_hour if member.limit_five_hour is None else member.limit_five_hour


def low(rules: Rules, member: Member, now: datetime) -> Reason | None:
    """The first limit the account is below, among the windows whose number is known."""
    for window in member.windows:
        value = _left(window, now)
        limit = _limit(rules, member, window)
        if value is not None and value < limit:
            return reason(f"low_{window.kind}", left=value, limit=limit)
    return None


def _empty(member: Member, now: datetime) -> list[Window]:
    """The windows with nothing left. An old zero still counts while its reset is ahead: quota does not
    come back before; without a known reset an old zero is only an old number."""
    return [w for w in member.windows if _left(w, now) == 0 and (member.fresh or w.resets_at is not None)]


def why_not(member: Member, now: datetime) -> Reason | None:
    """Why the account cannot be used at all, or ``None``. What a person chose comes first, then what
    a person has to do something about, then what passes by itself."""
    if member.disabled:
        return reason("account_paused")
    if member.paused:
        return reason("member_paused")
    if member.blocked is not None:
        return member.blocked
    if member.resting_until is not None and member.resting_until > now:
        return reason("cooling_down")
    if _empty(member, now):
        return reason("used_up")
    if member.max_concurrency is not None and member.in_use >= member.max_concurrency:
        return reason("concurrency_full", limit=member.max_concurrency)
    return None


SET_ASIDE = frozenset({"account_paused", "member_paused"})
"""Reasons a person chose. A window that already runs is left alone for them."""


def recovered(rules: Rules, member: Member, now: datetime) -> bool:
    """Whether an account that was left for running low may be gone back to: its number is new and
    clearly above the limit, not just at it."""
    if not member.fresh or remaining(member, now) is None:
        return False
    return all(
        (_left(w, now) or 0) >= min(_limit(rules, member, w) + CLEARLY_BETTER, 100) for w in member.windows
    )


# ---------------------------------------------------------------- choosing

_NEVER = datetime.min.replace(tzinfo=UTC)
_FAR = datetime.max.replace(tzinfo=UTC)
_CHOSEN = {
    "most": "most_left",
    "reset": "resets_first",
    "order": "first_in_order",
    "turn": "its_turn",
    "weighted": "weighted_share",
}
_BY_TIER = {
    Tier.BACKUP: "backup_used",
    Tier.UNKNOWN: "quota_unknown_used",
    Tier.LOW: "least_low",
}


def _tier(rules: Rules, member: Member, now: datetime) -> Tier:
    if member.fresh and low(rules, member, now) is not None:
        return Tier.LOW  # one known number is enough for that, whatever the others are
    if not member.fresh or remaining(member, now) is None:
        return Tier.UNKNOWN
    return Tier.BACKUP if member.backup else Tier.MAIN


def _order(rules: Rules, tier: Tier, member: Member, now: datetime) -> tuple[object, ...]:
    """Sorts a group: the strategy first, then who is least busy, has rested longest, stands first."""
    least_busy = (member.in_use, member.last_used_at or _NEVER, member.position, str(member.account_id))
    weight = max(1, member.weight)
    if tier == Tier.LOW:
        known = [v for w in member.windows if (v := _left(w, now)) is not None]
        return (-min(known), *least_busy)
    if tier == Tier.UNKNOWN:  # no quota to compare by; main accounts still come before backups
        if rules.strategy == "weighted":
            return (
                member.backup,
                member.in_use / weight,
                member.pick_count / weight,
                -weight,
                member.last_picked_at or _NEVER,
                member.position,
                str(member.account_id),
            )
        place = member.position if rules.strategy == "order" else 0
        waited = member.last_picked_at or _NEVER if rules.strategy == "turn" else _NEVER
        return (member.backup, place, waited, *least_busy)
    match rules.strategy:
        case "most":
            return (-(remaining(member, now) or 0), *least_busy)
        case "reset":
            resets = [w.resets_at for w in member.windows if w.kind in LONG and w.resets_at]
            return (min(resets, default=_FAR), *least_busy)
        case "order":
            return (member.position, *least_busy)
        case "turn":
            return (member.last_picked_at or _NEVER, *least_busy)
        case "weighted":
            return (
                member.in_use / weight,
                member.pick_count / weight,
                -weight,
                -(remaining(member, now) or 0),
                member.last_picked_at or _NEVER,
                member.position,
                str(member.account_id),
            )


def choose(
    rules: Rules,
    members: Sequence[Member],
    now: datetime,
    *,
    bound: uuid.UUID | None = None,
) -> Choice:
    """The account to use now. ``bound``: the one this conversation has used so far; it is kept while
    it can work, because changing loses the vendor's cache."""
    if not members:
        return Choice(None, reason("pool_empty"))
    if rules.pinned is not None:
        return _choose_pinned(rules.pinned, members, now)
    usable = [m for m in members if why_not(m, now) is None]
    if rules.sticky and bound is not None and any(m.account_id == bound for m in usable):
        return Choice(bound, reason("same_conversation"))
    for tier in (Tier.MAIN, Tier.BACKUP, Tier.UNKNOWN, Tier.LOW):
        group = [m for m in usable if _tier(rules, m, now) == tier]
        if group:
            best = min(group, key=lambda m: _order(rules, tier, m, now))
            return Choice(best.account_id, reason(_BY_TIER.get(tier, _CHOSEN[rules.strategy])), tier)
    return _nothing(members, now)


def _choose_pinned(pinned: uuid.UUID, members: Sequence[Member], now: datetime) -> Choice:
    member = next((m for m in members if m.account_id == pinned), None)
    if member is None:
        return Choice(None, reason("pinned_missing"))
    if why_not(member, now) is None:
        return Choice(pinned, reason("pinned"), Tier.PINNED)
    back = _returns_at(member, now)
    return Choice(None, reason("pinned_unavailable"), None, back, pinned if back else None)


def _nothing(members: Sequence[Member], now: datetime) -> Choice:
    codes = {r.code for m in members if (r := why_not(m, now)) is not None} - SET_ASIDE
    passes = bool(codes) and codes <= {"used_up", "cooling_down"}
    at, account_id = earliest_return(members, now) or (None, None)
    return Choice(None, reason("all_used_up" if passes else "none_available"), None, at, account_id)


def _returns_at(member: Member, now: datetime) -> datetime | None:
    """When an account that is only waiting works again; ``None`` when it needs a person or nobody
    knows."""
    if member.disabled or member.paused or member.blocked is not None:
        return None
    moments = [w.resets_at for w in _empty(member, now)]
    if member.resting_until is not None and member.resting_until > now:
        moments.append(member.resting_until)
    if None in moments:
        return None
    return max((m for m in moments if m is not None), default=None)


def earliest_return(members: Sequence[Member], now: datetime) -> tuple[datetime, uuid.UUID] | None:
    known = [(at, m.position, m.account_id) for m in members if (at := _returns_at(m, now)) is not None]
    if not known:
        return None
    at, _, account_id = min(known)
    return at, account_id


# ---------------------------------------------------------------- explaining


def verdicts(rules: Rules, members: Sequence[Member], now: datetime) -> dict[uuid.UUID, Verdict]:
    """What the pool's page says about each member. Says the same as ``choose``, because it asks it."""
    choice = choose(rules, members, now)
    return {m.account_id: _verdict(rules, m, choice, now) for m in members}


def _verdict(rules: Rules, m: Member, choice: Choice, now: datetime) -> Verdict:
    problem = why_not(m, now)
    is_low = low(rules, m, now) if m.fresh else None
    if m.in_use:
        return Verdict("using", problem or is_low or reason("in_use"))
    if problem is not None:
        return Verdict("skipped", problem)
    if m.account_id == choice.account_id:
        return Verdict("next", choice.reason)
    if rules.pinned is not None:
        return Verdict("idle", reason("other_pinned"))
    if is_low is not None:
        return Verdict("skipped", is_low)
    if _tier(rules, m, now) == Tier.UNKNOWN:
        return Verdict("idle", reason("quota_unknown"))
    return Verdict("idle", reason("waiting_backup" if m.backup else "waiting"))


def pool_remaining(members: Sequence[Member], now: datetime) -> int | None:
    """What is left of the pool as a whole: the average of its accounts that are switched on and whose
    quota is known. Used-up accounts count as the 0 they are; unknown ones are left out."""
    values = [v for m in members if not m.disabled and (v := remaining(m, now)) is not None]
    return round(sum(values) / len(values)) if values else None


# ---------------------------------------------------------------- changing


def should_switch(
    rules: Rules,
    members: Sequence[Member],
    current: uuid.UUID,
    since: datetime,
    now: datetime,
) -> Change | Stuck | None:
    """Whether a window that has run with ``current`` since ``since`` should move, and where to.

    ``None``: stay. With numbers that are old or missing the answer is always to stay: read them again
    first (``needs_reading``)."""
    member = next((m for m in members if m.account_id == current), None)
    if member is None:
        return None
    problem = why_not(member, now)
    if problem is not None and (problem.code in SET_ASIDE or problem.code == "concurrency_full"):
        return None
    if rules.pinned is not None:
        if problem is None or rules.pinned != current:
            return None  # a pinned pool is moved by hand only
        return Stuck(problem, choose(rules, members, now))
    others = [m for m in members if m.account_id != current]
    if problem is not None:
        return _leave(rules, members, others, problem, now)
    is_low = low(rules, member, now) if member.fresh else None
    left = remaining(member, now)
    if is_low is None or left is None or now - since < MIN_STAY:
        return None
    better = [
        m
        for m in others
        if m.left_at is None
        and why_not(m, now) is None
        and _tier(rules, m, now) in (Tier.MAIN, Tier.BACKUP)
        and (remaining(m, now) or 0) >= left + CLEARLY_BETTER
    ]
    choice = choose(rules, better, now)
    return Change(choice.account_id, is_low, urgent=False) if choice.account_id else None


def _leave(
    rules: Rules, members: Sequence[Member], others: Sequence[Member], problem: Reason, now: datetime
) -> Change | Stuck:
    """The account cannot go on. Anyone who was not just left comes first; those still beat nothing."""
    for candidates in ([m for m in others if m.left_at is None], others):
        choice = choose(rules, candidates, now)
        if choice.account_id is not None:
            return Change(choice.account_id, problem, urgent=True)
    return Stuck(problem, choose(rules, members, now))


def needs_reading(member: Member, now: datetime) -> bool:
    """Whether the account should be read again before anything is decided about it."""
    return why_not(member, now) is None and (not member.fresh or remaining(member, now) is None)
