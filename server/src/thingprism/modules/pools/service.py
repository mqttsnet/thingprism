"""The pools of a workspace: reading and changing them.

- ``deciding``    puts the policy's question (``pick``)
- ``switching``   moves running windows, and the history of it
- ``access``      who may use a pool

Other modules find all they need here.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, object_session

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden
from thingprism.core.live_rows import follow
from thingprism.core.trace import register_hints
from thingprism.integrations.providers.base import ProviderKind, Use
from thingprism.integrations.providers.common import who
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import RestingModel
from thingprism.modules.audit import service as audit
from thingprism.modules.notifications import service as notifications
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext

from . import policy, switching
from .access import admin, given, open_to, require_use, visible
from .deciding import forget_old_bindings, get, member_rows, members_of, pick, rules_of, states_of
from .models import Pool, PoolEvent, PoolMemberRow, PoolSuggestion
from .policy import Choice
from .ports import Windows, connect_users, windows
from .schemas import (
    ActiveUse,
    PoolCreate,
    PoolEventOut,
    PoolForModel,
    PoolMember,
    PoolMemberIn,
    PoolOut,
    PoolSettings,
    PoolSuggestionOut,
)
from .switching import record_switch, review

__all__ = [
    "ActiveUse",
    "Choice",
    "Windows",
    "connect_users",
    "forget_old_bindings",
    "get",
    "open_to",
    "pick",
    "record_switch",
    "require_use",
    "review",
]

EVENTS_SHOWN = 200

register_hints(
    {
        "all_used_up": ("等最早的那个恢复，或者加一个账号", "add_account"),
        "none_available": ("看看每个账号被跳过的原因", "open_pool"),
        "pool_empty": ("先往号池里加账号", "open_pool"),
        "pinned_unavailable": ("取消固定，或者处理好这个账号", "open_pool"),
        "pinned_missing": ("取消固定，或者重新选一个", "open_pool"),
    }
)


# ---------------------------------------------------------------- reading


def list_pools(session: Session, ctx: WorkspaceContext) -> list[PoolOut]:
    """This member's own pools, and those of the workspace they may use."""
    rows = session.scalars(
        select(Pool)
        .where(
            Pool.workspace_id == ctx.workspace_id, or_(Pool.owner_id.is_(None), Pool.owner_id == ctx.user.id)
        )
        .order_by(Pool.created_at, Pool.id)
    ).all()
    mine = None if admin(ctx) else given(session, ctx)
    return _outs(
        session, ctx.workspace_id, [p for p in rows if mine is None or p.owner_id is not None or p.id in mine]
    )


def pool_out(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID) -> PoolOut:
    return _outs(session, ctx.workspace_id, [visible(session, ctx, pool_id)])[0]


def _outs(session: Session, workspace_id: uuid.UUID, pools: Sequence[Pool]) -> list[PoolOut]:
    if not pools:
        return []
    now = utcnow()
    active = windows().active(session, workspace_id)
    ids = [p.id for p in pools]
    rows = member_rows(session, ids)
    waiting = select(PoolSuggestion).where(
        PoolSuggestion.pool_id.in_(ids), PoolSuggestion.declined_at.is_(None)
    )
    suggestions = {s.pool_id: s for s in session.scalars(waiting)}
    known = _known(session, workspace_id, [row for each in rows.values() for row in each], active, now)
    return [_out(p, rows[p.id], known, suggestions.get(p.id)) for p in pools]


@dataclass(frozen=True, slots=True)
class _Known:
    """What all pools that are shown together need to know, asked once."""

    active: Sequence[ActiveUse]
    tired: Mapping[uuid.UUID, list[RestingModel]]
    states: Mapping[str, Mapping[uuid.UUID, accounts.AccountState]]
    """By model. ``""``: whatever model is asked for."""
    now: datetime


def _known(
    session: Session,
    workspace_id: uuid.UUID,
    rows: Sequence[PoolMemberRow],
    active: Sequence[ActiveUse],
    now: datetime,
) -> _Known:
    tired = accounts.resting_models(session, {r.account_id for r in rows}, now)
    models = {"", *(rest.model for rests in tired.values() for rest in rests)}
    states = {model: states_of(session, workspace_id, rows, now, model=model) for model in models}
    return _Known(active, tired, states, now)


def _out(
    pool: Pool, rows: Sequence[PoolMemberRow], known: _Known, suggestion: PoolSuggestion | None
) -> PoolOut:
    rules, active, now = rules_of(pool), known.active, known.now
    members = members_of(pool, rows, known.states[""], active, now)
    choice = policy.choose(rules, members, now)
    told = policy.verdicts(rules, members, now)
    for_models: list[PoolForModel] = []
    for model in sorted({rest.model for row in rows for rest in known.tired.get(row.account_id, ())}):
        other = policy.choose(
            rules, members_of(pool, rows, known.states[model], active, now, model=model), now
        )
        if other.account_id != choice.account_id:
            for_models.append(PoolForModel(model=model, account_id=other.account_id, reason=other.reason))
    return PoolOut(
        id=pool.id,
        name=pool.name,
        provider=pool.provider,
        use=pool.use,  # type: ignore[arg-type]
        strategy=pool.strategy,  # type: ignore[arg-type]
        limit_five_hour=pool.limit_five_hour,
        limit_week=pool.limit_week,
        on_low=pool.on_low,  # type: ignore[arg-type]
        when_empty=pool.when_empty,  # type: ignore[arg-type]
        sticky=pool.sticky,
        pinned_account_id=pool.pinned_account_id,
        members=[
            PoolMember(
                account_id=m.account_id,
                position=m.position,
                backup=m.backup,
                paused=m.paused,
                limit_five_hour=m.limit_five_hour,
                weight=m.weight,
                max_concurrency=m.max_concurrency,
                remaining=policy.remaining(m, now),
                state=told[m.account_id].state,
                reason=told[m.account_id].reason,
                used_by=[a.name for a in active if a.account_id == m.account_id],
            )
            for m in members
        ],
        remaining=policy.pool_remaining(members, now),
        next_account_id=choice.account_id,
        next_reason=choice.reason,
        for_models=for_models,
        earliest_return_at=choice.earliest_return_at,
        earliest_return_account_id=choice.earliest_return_account_id,
        suggestion=_suggestion_out(suggestion) if suggestion is not None else None,
    )


def _suggestion_out(row: PoolSuggestion) -> PoolSuggestionOut:
    return PoolSuggestionOut(
        id=row.id,
        from_account_id=row.from_account_id,
        to_account_id=row.to_account_id,
        instance_ids=[uuid.UUID(i) for i in row.instance_ids],
        reason=row.reason,
        created_at=row.created_at,
    )


def events(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID) -> list[PoolEventOut]:
    pool = visible(session, ctx, pool_id)
    rows = session.scalars(
        select(PoolEvent)
        .where(PoolEvent.pool_id == pool.id)
        .order_by(PoolEvent.at.desc(), PoolEvent.id.desc())
        .limit(EVENTS_SHOWN)
    )
    return [
        PoolEventOut(
            id=e.id,
            at=e.at,
            from_account_id=e.from_account_id,
            from_name=e.from_name,
            to_account_id=e.to_account_id,
            to_name=e.to_name,
            instance_id=e.instance_id,
            reason=e.reason,
            automatic=e.automatic,
            reverted=e.reverted_at is not None,
            trace_id=e.trace_id,
        )
        for e in rows
    ]


# ---------------------------------------------------------------- changing


def create(session: Session, ctx: WorkspaceContext, data: PoolCreate) -> PoolOut:
    if data.use == "launch":
        found = accounts.provider(data.provider or "")
        if found.descriptor.use != Use.WORK:
            raise Conflict("只有工作用的账号可以放进号池", code="pool_provider_unsupported")
    workspace.hold(session, ctx.workspace_id)  # an account is in one pool, whoever puts it where
    pool = Pool(
        workspace_id=ctx.workspace_id,
        owner_id=ctx.user.id if data.use == "launch" else None,
        name=data.name.strip(),
        use=data.use,
        provider=data.provider if data.use == "launch" else None,
    )
    _apply(pool, data)
    session.add(pool)
    session.flush()
    for account_id in dict.fromkeys(data.account_ids):
        _put(session, ctx, pool, account_id)
    _audit(session, ctx, "pool.created", pool, {"accounts": len(data.account_ids)})
    return pool_out(session, ctx, pool.id)


def update(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID, data: PoolSettings) -> PoolOut:
    pool = visible(session, ctx, pool_id)
    changed = _apply(pool, data)
    pool.updated_at = utcnow()
    session.flush()
    if changed:
        _audit(session, ctx, "pool.updated", pool, {"fields": changed})
    return pool_out(session, ctx, pool.id)


def _apply(pool: Pool, data: PoolSettings) -> list[str]:
    fields = data.model_dump(include=set(PoolSettings.model_fields), exclude_none=True)
    for name, value in fields.items():
        setattr(pool, name, value.strip() if isinstance(value, str) else value)
    return sorted(fields)


def delete(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID) -> None:
    """Dissolve a pool. Its accounts stay; windows that used it keep the account they run with."""
    pool = visible(session, ctx, pool_id)
    _audit(session, ctx, "pool.deleted", pool)
    notifications.settle_about(session, ctx.workspace_id, pool.id)
    session.delete(pool)
    session.flush()


def set_members(
    session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID, data: Sequence[PoolMemberIn]
) -> PoolOut:
    """The pool's accounts in their new order. An account that was in another pool moves here."""
    workspace.hold(session, ctx.workspace_id)
    pool = visible(session, ctx, pool_id)
    wanted = {m.account_id for m in data}
    if len(wanted) != len(data):
        raise AppError("同一个账号写了两次", code="pool_member_twice")
    before = {r.account_id: r for r in member_rows(session, [pool.id])[pool.id]}
    for account_id in before.keys() - wanted:
        _take_out(session, pool, before[account_id])
    for position, m in enumerate(data):
        existed = m.account_id in before
        row = before.get(m.account_id) or _put(session, ctx, pool, m.account_id)
        row.position, row.backup, row.paused = position, m.backup, m.paused
        row.limit_five_hour = m.limit_five_hour
        row.weight = m.weight
        row.max_concurrency = m.max_concurrency
        if not existed and before:
            base_ratio = min(r.pick_count / max(1, r.weight) for r in before.values())
            row.pick_count = round(base_ratio * max(1, row.weight))
    session.flush()
    _audit(session, ctx, "pool.members_changed", pool, {"accounts": len(data)})
    return pool_out(session, ctx, pool.id)


def _put(session: Session, ctx: WorkspaceContext, pool: Pool, account_id: uuid.UUID) -> PoolMemberRow:
    account = accounts.get(session, ctx, account_id)
    rows = member_rows(session, [pool.id])[pool.id]
    _check_fits(session, ctx, pool, account, [r.account_id for r in rows if r.account_id != account_id])
    row = session.get(PoolMemberRow, account_id)
    if row is not None and row.pool_id == pool.id:
        return row
    if row is not None:
        _take_out(session, get(session, ctx.workspace_id, row.pool_id), row)
    row = PoolMemberRow(
        account_id=account_id,
        pool_id=pool.id,
        workspace_id=pool.workspace_id,
        position=max((r.position for r in rows), default=-1) + 1,
        backup=False,
        paused=False,
    )
    session.add(row)
    session.flush()
    return row


def _check_kind(pool: Pool, provider: str) -> None:
    """Whether accounts of this provider belong into the pool."""
    if pool.use == "gateway":
        if accounts.provider(provider).descriptor.kind != ProviderKind.API:
            raise Conflict("网关的号池只放 API Key：订阅账号只能用官方工具运行", code="pool_needs_api_key")
    elif provider != pool.provider:
        raise Conflict("这个号池放的是另一种工具的账号", code="pool_other_provider")


def _check_fits(
    session: Session,
    ctx: WorkspaceContext,
    pool: Pool,
    account: accounts.Account,
    others: Sequence[uuid.UUID],
) -> None:
    _check_kind(pool, account.provider)
    if (why := accounts.may_use(session, ctx, account)) is not None:
        raise Forbidden.because(why)
    if account.identity_key is None:
        return
    rows = accounts.rows_of(session, pool.workspace_id, others)
    crowded = who.crowded([account.identity_key, *(other.identity_key for other in rows)])
    for other in rows:
        if not who.same(other.identity_key, account.identity_key, crowded):
            continue
        if other.identity_key == account.identity_key:
            raise Conflict(
                f"它和「{other.name}」是同一个账号，额度只有一份",
                code="pool_same_account",
                params={"name": other.name},
            )
        raise Conflict(
            f"它和「{other.name}」是同一个邮箱，还不知道是不是同一份额度。先刷新两边的额度，再放到一起",
            code="pool_maybe_same_account",
            params={"name": other.name},
        )


def _take_out(session: Session, pool: Pool, row: PoolMemberRow) -> None:
    if pool.pinned_account_id == row.account_id:
        pool.pinned_account_id = None
    session.delete(row)
    session.flush()


def pin(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID, account_id: uuid.UUID | None) -> PoolOut:
    """Always use this account; no rule moves away from it. ``None``: choose freely again."""
    pool = visible(session, ctx, pool_id)
    members = {r.account_id for r in member_rows(session, [pool.id])[pool.id]}
    if account_id is not None and account_id not in members:
        raise Conflict("这个账号不在号池里", code="pool_not_a_member")
    if pool.pinned_account_id != account_id:
        pool.pinned_account_id = account_id
        session.flush()
        action = "pool.pinned" if account_id else "pool.unpinned"
        _audit(session, ctx, action, pool, account_id=account_id)
    return pool_out(session, ctx, pool.id)


def answer(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID, accept: bool) -> PoolOut:
    switching.answer(session, ctx, pool_id, accept)
    return pool_out(session, ctx, pool_id)


def revert(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID, event_id: uuid.UUID) -> PoolOut:
    """Go back to the account a switch left, and stay with it."""
    pool = visible(session, ctx, pool_id)
    return pin(session, ctx, pool.id, switching.go_back(session, ctx, pool, event_id))


def _audit(
    session: Session,
    ctx: WorkspaceContext,
    action: str,
    pool: Pool,
    details: dict[str, Any] | None = None,
    *,
    account_id: uuid.UUID | None = None,
) -> None:
    audit.record(
        session,
        ctx,
        action,
        target_type="pool",
        target_id=pool.id,
        target_label=pool.name,
        account_id=account_id,
        details=details or {},
        private_to=pool.owner_id,
    )


# ---------------------------------------------------------------- for accounts


class _Pools:
    """What the accounts module asks about pools (``accounts.ports.Pools``)."""

    def pool_of(self, session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, uuid.UUID]:
        rows = session.execute(
            select(PoolMemberRow.account_id, PoolMemberRow.pool_id).where(
                PoolMemberRow.workspace_id == workspace_id
            )
        )
        return {account_id: pool_id for account_id, pool_id in rows}

    def check(self, session: Session, workspace_id: uuid.UUID, pool_id: uuid.UUID, provider: str) -> None:
        _check_kind(get(session, workspace_id, pool_id), provider)

    def join(
        self, session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID, account_id: uuid.UUID
    ) -> None:
        pool = visible(session, ctx, pool_id)
        _put(session, ctx, pool, account_id)
        _audit(session, ctx, "pool.members_changed", pool, account_id=account_id)

    def leave(self, session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> None:
        row = session.get(PoolMemberRow, account_id)
        if row is not None and row.workspace_id == ctx.workspace_id:
            pool = get(session, ctx.workspace_id, row.pool_id)
            _take_out(session, pool, row)
            _audit(session, ctx, "pool.members_changed", pool, account_id=account_id)

    def shared_with(self, session: Session, ctx: WorkspaceContext) -> set[uuid.UUID]:
        query = select(PoolMemberRow.account_id).where(PoolMemberRow.workspace_id == ctx.workspace_id)
        if not admin(ctx):
            query = query.where(PoolMemberRow.pool_id.in_(given(session, ctx)))
        return set(session.scalars(query))


@workspace.on_member_removed
def _member_left(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    for pool in session.scalars(
        select(Pool).where(Pool.workspace_id == workspace_id, Pool.owner_id == user_id)
    ):
        session.delete(pool)
    session.flush()


accounts.connect_pools(_Pools())


def _pool_of(row: Pool | PoolMemberRow | PoolSuggestion | PoolEvent) -> Pool | None:
    session = object_session(row)
    return row if isinstance(row, Pool) else session.get(Pool, row.pool_id) if session else None


def _owner_of(row: Pool | PoolMemberRow | PoolSuggestion | PoolEvent) -> uuid.UUID | None:
    pool = _pool_of(row)
    return pool.owner_id if pool is not None else None


for _table in (Pool, PoolMemberRow, PoolSuggestion, PoolEvent):
    follow(
        _table,
        "pools",
        permission="pools.read",
        id=lambda row: row.id if isinstance(row, Pool) else row.pool_id,
        user_id=_owner_of,  # one's own pools are in nobody else's list
        when=lambda row: _pool_of(row) is not None,  # else it goes with its pool, which is told
        quiet={"last_picked_at", "left_at"},
    )
