"""Putting the policy's question: which account of the pool now? Everybody who needs one asks ``pick``,
so a launch, a running window, the page and the gateway get the same answer."""

import hashlib
import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core.errors import NotFound
from thingprism.integrations.providers.base import QuotaWindow
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import AccountState

from . import policy
from .models import ConversationBinding, Pool, PoolMemberRow
from .policy import Choice, Member, Rules, Window
from .ports import windows
from .schemas import ActiveUse

KEEP_BINDING = timedelta(days=7)
"""How long an idle gateway conversation keeps its account."""


class PoolNotFound(NotFound):
    code = "pool_not_found"


def get(session: Session, workspace_id: uuid.UUID, pool_id: uuid.UUID) -> Pool:
    pool = session.get(Pool, pool_id)
    if pool is None or pool.workspace_id != workspace_id:
        raise PoolNotFound("号池不存在")
    return pool


def member_rows(session: Session, pool_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, list[PoolMemberRow]]:
    """Each pool's accounts in their order, main ones first."""
    out: dict[uuid.UUID, list[PoolMemberRow]] = {p: [] for p in pool_ids}
    for row in session.scalars(
        select(PoolMemberRow)
        .where(PoolMemberRow.pool_id.in_(set(pool_ids)))
        .order_by(PoolMemberRow.backup, PoolMemberRow.position)
    ):
        out[row.pool_id].append(row)
    return out


def rules_of(pool: Pool) -> Rules:
    return Rules(
        strategy=pool.strategy,  # type: ignore[arg-type]
        limit_five_hour=pool.limit_five_hour,
        limit_week=pool.limit_week,
        pinned=pool.pinned_account_id,
        sticky=pool.sticky,
    )


def _is_balance(window: QuotaWindow) -> bool:
    """Credits beside the limits: an amount without a percentage. That is no limit whose number is missing;
    taken for one, it would make everything else that is known about the account count for nothing."""
    return window.amount is not None and window.remaining is None


def states_of(
    session: Session,
    workspace_id: uuid.UUID,
    rows: Iterable[PoolMemberRow],
    now: datetime,
    *,
    model: str = "",
) -> Mapping[uuid.UUID, AccountState]:
    """What is known of the accounts in ``rows``, by account. Whoever looks at several pools asks once for
    all of them: the same accounts are in many."""
    found = accounts.rows_of(session, workspace_id, {r.account_id for r in rows})
    return accounts.states(session, found, now, scope=model)


def members_of(
    pool: Pool,
    rows: Sequence[PoolMemberRow],
    states: Mapping[uuid.UUID, AccountState],
    active: Sequence[ActiveUse],
    now: datetime,
    *,
    model: str = "",
    busy: Mapping[uuid.UUID, int] | None = None,
) -> list[Member]:
    """The pool's accounts as the policy sees them. ``states``: from ``states_of``, for the same ``model``."""
    rules = rules_of(pool)
    out: list[Member] = []
    for row in rows:
        state = states.get(row.account_id)
        if state is None:
            continue
        in_flight = busy.get(row.account_id, 0) if busy else 0
        member = Member(
            account_id=row.account_id,
            position=row.position,
            backup=row.backup,
            paused=row.paused,
            limit_five_hour=row.limit_five_hour,
            weight=max(1, row.weight),
            max_concurrency=row.max_concurrency,
            pick_count=row.pick_count,
            disabled=state.row.paused,
            blocked=state.blocked,
            resting_until=state.resting_until,
            windows=tuple(
                Window(w.kind, w.remaining, w.resets_at)
                for w in state.quota.windows
                if w.scope in ("", model) and not _is_balance(w)
            ),
            fresh=state.fresh,
            in_use=sum(1 for a in active if a.account_id == row.account_id) + in_flight,
            last_used_at=state.row.last_used_at,
            last_picked_at=row.last_picked_at,
            left_at=row.left_at,
        )
        if member.left_at is not None and policy.recovered(rules, member, now):
            member = replace(member, left_at=None)
        out.append(member)
    return out


def pick(
    session: Session,
    workspace_id: uuid.UUID,
    pool_id: uuid.UUID,
    now: datetime,
    *,
    model: str = "",
    conversation: str = "",
    exclude: Collection[uuid.UUID] = frozenset(),
    only: Collection[uuid.UUID] | None = None,
    busy: Mapping[uuid.UUID, int] | None = None,
) -> Choice:
    """The account to use now, and why; or why there is none, and when one comes back.

    ``model``: rests that are about this model only count too. ``conversation``: the same one keeps its
    account while that works, spilling over automatically when full or resting. ``exclude``: accounts this
    request has already tried. ``only``: accounts that have what is asked for. ``busy``: in-flight counts."""
    pool = get(session, workspace_id, pool_id)
    rows = member_rows(session, [pool.id])[pool.id]
    active = windows().active(session, workspace_id)
    states = states_of(session, workspace_id, rows, now, model=model)
    members = [
        m
        for m in members_of(pool, rows, states, active, now, model=model, busy=busy)
        if m.account_id not in exclude and (only is None or m.account_id in only)
    ]
    key = (pool.id, hashlib.sha256(conversation.encode()).hexdigest())
    binding = session.get(ConversationBinding, key) if conversation and pool.sticky else None
    choice = policy.choose(rules_of(pool), members, now, bound=binding.account_id if binding else None)
    if choice.account_id is None:
        return choice
    for row in rows:
        if row.account_id == choice.account_id:
            row.last_picked_at = now
            row.pick_count += 1
    if conversation and pool.sticky:
        if binding is None:
            binding = ConversationBinding(
                pool_id=pool.id, digest=key[1], workspace_id=workspace_id, account_id=choice.account_id
            )
            session.add(binding)
        binding.account_id, binding.used_at = choice.account_id, now
    return choice


def forget_old_bindings(session: Session, now: datetime) -> None:
    session.execute(delete(ConversationBinding).where(ConversationBinding.used_at < now - KEEP_BINDING))
