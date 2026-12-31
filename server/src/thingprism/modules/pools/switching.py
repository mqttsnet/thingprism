"""Moving running windows to another account: looking after them, asking first where the pool says so,
and writing down what really happened.

``review`` is called about once a minute. It only ever acts on numbers that were just read; for an
account in use whose numbers are old it has them read again and decides next time.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core.db import hold_row, utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.reasons import reason as say
from thingprism.core.schemas import Reason
from thingprism.core.trace import current_trace_id, event, trace
from thingprism.modules.accounts import service as accounts
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Card, CardAction, Category
from thingprism.modules.workspace.service import WorkspaceContext

from . import policy
from .access import visible
from .deciding import member_rows, members_of, rules_of, states_of
from .models import Pool, PoolEvent, PoolSuggestion
from .policy import Change, Stuck
from .ports import windows
from .schemas import ActiveUse

TELL_AGAIN = timedelta(hours=6)

register_reasons(
    {
        "switched_by_hand": "手动换的",
        "switched_back": "换回来了，已固定",
        "note_switch_question": ("「{before}」要不要换成「{after}」", "Switch from “{before}” to “{after}”?"),
        "note_account_low": ("「{name}」快用完了", "“{name}” is running low"),
        "note_pool_stuck": ("号池「{pool}」没有能用的账号了", "The pool “{pool}” has no usable account left"),
        "note_back_at": ("最早 {at} 恢复", "The first one is back at {at}"),
        "note_switched": ("号池「{pool}」换到了「{after}」", "The pool “{pool}” switched to “{after}”"),
    }
)


def review(session: Session, workspace_id: uuid.UUID, now: datetime) -> None:
    """Look at every pool with running windows and do, ask or tell what its owner chose."""
    active = windows().active(session, workspace_id)
    pool_ids = {a.pool_id for a in active if a.pool_id is not None}
    if not pool_ids:
        return
    rows = member_rows(session, pool_ids)
    states = states_of(session, workspace_id, [row for each in rows.values() for row in each], now)
    for pool in session.scalars(select(Pool).where(Pool.id.in_(pool_ids), Pool.workspace_id == workspace_id)):
        members = members_of(pool, rows[pool.id], states, active, now)
        back = {m.account_id for m in members if m.left_at is None}
        for row in rows[pool.id]:
            if row.left_at is not None and row.account_id in back:
                row.left_at = None  # it has recovered
        uses = [a for a in active if a.pool_id == pool.id]
        for account_id in dict.fromkeys(a.account_id for a in uses):
            _look_after(session, pool, members, [a for a in uses if a.account_id == account_id], now)


def _look_after(
    session: Session, pool: Pool, members: Sequence[policy.Member], uses: Sequence[ActiveUse], now: datetime
) -> None:
    """All windows that run with one account, together: one shortage is one decision."""
    account_id = uses[0].account_id
    member = next((m for m in members if m.account_id == account_id), None)
    if member is not None and policy.needs_reading(member, now):
        accounts.read_soon(session, account_id)
        return
    since = max(a.since for a in uses)
    found = policy.should_switch(rules_of(pool), members, account_id, since, now)
    if found is None:
        _withdraw(session, pool, account_id)
    elif isinstance(found, Stuck):
        _stuck(session, pool, uses, found)
    elif pool.on_low == "auto":
        _move(session, pool, uses, found.to, found.reason, automatic=True)
    elif pool.on_low == "ask":
        _suggest(session, pool, uses, found)
    else:
        _tell(session, pool, account_id, found.reason)


def _move(
    session: Session, pool: Pool, uses: Sequence[ActiveUse], to: uuid.UUID, why: Reason, *, automatic: bool
) -> None:
    for use in uses:
        refs = {"pool_id": pool.id, "instance_id": use.instance_id, "account_id": to}
        try:
            with trace(
                "pool.switch",
                f"给「{use.name}」换号",
                params={"name": use.name},
                workspace_id=pool.workspace_id,
                refs=refs,
                lasting=True,
            ):
                windows().switch(session, pool.workspace_id, use.instance_id, to, why, automatic)
        except AppError:
            continue  # the trace says why; the window stays as it is and is looked at again


def _names(session: Session, pool: Pool) -> dict[uuid.UUID, tuple[str, str]]:
    return accounts.names(session, pool.workspace_id)


def _suggest(session: Session, pool: Pool, uses: Sequence[ActiveUse], found: Change) -> None:
    account_id = uses[0].account_id
    row = session.get(PoolSuggestion, pool.id)
    if row is not None and row.from_account_id == account_id:
        # A no stands until the account cannot go on at all.
        if row.declined_at is not None and not found.urgent:
            return
        if row.declined_at is None and row.to_account_id == found.to:
            row.instance_ids = [str(a.instance_id) for a in uses]
            return
    if row is not None:
        session.delete(row)
        session.flush()
    session.add(
        PoolSuggestion(
            pool_id=pool.id,
            workspace_id=pool.workspace_id,
            from_account_id=account_id,
            to_account_id=found.to,
            instance_ids=[str(a.instance_id) for a in uses],
            reason=found.reason,
        )
    )
    session.flush()
    names = _names(session, pool)
    before, after = names.get(account_id, ("", ""))[0], names.get(found.to, ("", ""))[0]
    account = accounts.get(session, pool.workspace_id, account_id)
    notifications.notify_admins(
        session,
        pool.workspace_id,
        Category.WAITING,
        title=reason("note_switch_question", before=before, after=after),
        detail=found.reason,
        link=f"/w/{pool.workspace_id}/pools?id={pool.id}",
        ref_id=pool.id,
        level="warning",
        owner_id=pool.owner_id,
        matter=f"switch:{pool.id}",
        card=question_card(session, account, after, found.reason),
    )


def question_card(session: Session, account: accounts.Account, after: str, why: Reason) -> Card:
    """「公司」 · 还剩 12% · 换成「个人」 or not. The to-do shows the same."""
    yes, no = CardAction(do="accept_switch", name=after), CardAction(do="decline_switch")
    return accounts.cards.low(session, account, why, yes, no)


def _withdraw(session: Session, pool: Pool, account_id: uuid.UUID) -> None:
    """The account is fine again: nobody has to answer the question any more."""
    row = session.get(PoolSuggestion, pool.id)
    if row is not None and row.from_account_id == account_id:
        session.delete(row)
        session.flush()
        _answered(session, pool)


def _answered(session: Session, pool: Pool) -> None:
    notifications.settle(session, pool.workspace_id, f"switch:{pool.id}")


def _tell(session: Session, pool: Pool, account_id: uuid.UUID, why: Reason) -> None:
    account = accounts.get(session, pool.workspace_id, account_id)
    notifications.notify_admins(
        session,
        pool.workspace_id,
        Category.QUOTA_LOW,
        title=reason("note_account_low", name=account.name),
        detail=why,
        link=f"/w/{pool.workspace_id}/pools?id={pool.id}",
        ref_id=account_id,
        level="warning",
        quiet_for=TELL_AGAIN,
        owner_id=pool.owner_id,
        card=accounts.cards.low(session, account, why, CardAction(do="choose_account")),
    )


def _stuck(session: Session, pool: Pool, uses: Sequence[ActiveUse], found: Stuck) -> None:
    back = found.choice.earliest_return_at
    stops = pool.when_empty == "stop" and pool.pinned_account_id is None
    told = notifications.notify_admins(
        session,
        pool.workspace_id,
        Category.ALL_USED_UP,
        title=reason("note_pool_stuck", pool=pool.name),
        detail=reason("note_back_at", at=back.isoformat()) if back else found.choice.reason,
        link=f"/w/{pool.workspace_id}/pools?id={pool.id}",
        ref_id=pool.id,
        level="error",
        quiet_for=TELL_AGAIN,
        owner_id=pool.owner_id,
        card=Card(
            kind="pool",
            name=pool.name,
            line=_empty_line(stops, back),
            actions=[CardAction(do="look")],
        ),
    )
    if told:
        event(
            "pool.stuck",
            f"号池「{pool.name}」没有能用的账号了",
            params={"pool": pool.name},
            reason=found.choice.reason,
            level="warn",
            workspace_id=pool.workspace_id,
            refs={"pool_id": pool.id},
            detail={"earliest_return_at": back.isoformat() if back else None},
        )
    if stops:
        for use in uses:
            windows().stop(session, pool.workspace_id, use.instance_id, found.choice.reason)


def _empty_line(stops: bool, back: datetime | None) -> Reason:
    code = "line_pool_stops" if stops else "line_pool_empty"
    return reason(f"{code}_until", at=back.isoformat()) if back is not None else reason(code)


def answer(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID, accept: bool) -> None:
    pool = visible(session, ctx, pool_id)
    row = hold_row(session, PoolSuggestion, pool.id)  # answered by two at once: the first counts
    if row is None or row.declined_at is not None:
        raise NotFound("这个建议已经过去了", code="pool_suggestion_gone")
    if not accept:
        row.declined_at = utcnow()
        session.flush()
        _answered(session, pool)
        return
    if (why := accounts.usable(session, ctx.workspace_id, row.to_account_id)) is not None:
        raise Conflict.because(why)
    wanted = set(row.instance_ids)
    uses = [
        a
        for a in windows().active(session, ctx.workspace_id)
        if str(a.instance_id) in wanted and a.account_id == row.from_account_id
    ]
    to, reason_given = row.to_account_id, row.reason
    session.delete(row)
    session.flush()
    _answered(session, pool)
    _move(session, pool, uses, to, reason_given, automatic=False)


# ---------------------------------------------------------------- history


def record_switch(
    session: Session,
    workspace_id: uuid.UUID,
    *,
    pool_id: uuid.UUID,
    instance_id: uuid.UUID | None,
    from_account_id: uuid.UUID | None,
    to_account_id: uuid.UUID,
    reason: Reason,
    automatic: bool,
) -> None:
    """A window has changed its account. Called once for each change that really happened."""
    pool = session.get(Pool, pool_id)
    if pool is None or pool.workspace_id != workspace_id:
        return
    now = utcnow()
    rows = {r.account_id: r for r in member_rows(session, [pool.id])[pool.id]}
    states = states_of(session, workspace_id, rows.values(), now)
    members = members_of(pool, list(rows.values()), states, [], now)
    left = {m.account_id: policy.remaining(m, now) for m in members}
    names = _names(session, pool)
    before = names.get(from_account_id, ("", ""))[0] if from_account_id else ""
    after = names.get(to_account_id, ("", ""))[0]
    ran_low = reason.code == "used_up" or reason.code.startswith("low_")
    if from_account_id is not None and from_account_id in rows and ran_low:
        rows[from_account_id].left_at = now
    if to_account_id in rows:
        rows[to_account_id].last_picked_at = now
    session.add(
        PoolEvent(
            workspace_id=workspace_id,
            pool_id=pool.id,
            at=now,
            from_account_id=from_account_id,
            from_name=before,
            to_account_id=to_account_id,
            to_name=after,
            instance_id=instance_id,
            reason=reason,
            automatic=automatic,
            quota={
                "from": left.get(from_account_id) if from_account_id else None,
                "to": left.get(to_account_id),
            },
            trace_id=current_trace_id(),
        )
    )
    session.execute(delete(PoolSuggestion).where(PoolSuggestion.pool_id == pool.id))
    session.flush()
    _answered(session, pool)
    event(
        "pool.switched",
        f"号池「{pool.name}」换到了「{after}」",
        params={"pool": pool.name, "after": after},
        reason=reason,
        workspace_id=workspace_id,
        state="ok",
        refs={"pool_id": pool.id, "instance_id": instance_id, "account_id": to_account_id},
        detail={"from": before, "automatic": automatic},
    )
    if automatic:
        notifications.notify_admins(
            session,
            workspace_id,
            Category.ACCOUNT_SWITCHED,
            title=say("note_switched", pool=pool.name, after=after),
            detail=reason,
            link=f"/w/{workspace_id}/pools?id={pool.id}",
            ref_id=pool.id,
            owner_id=pool.owner_id,
            card=Card(kind="switch", name=pool.name, line=_switched_line(before, after, reason)),
        )


def _switched_line(before: str, after: str, why: Reason) -> Reason:
    if not before:
        return reason("line_switched", after=after)
    if why.code == "used_up":
        return reason("line_switched_used_up", before=before, after=after)
    code = "line_switched_low" if why.code.startswith("low_") else "line_switched_away"
    return reason(code, before=before, after=after)


def go_back(session: Session, ctx: WorkspaceContext, pool: Pool, event_id: uuid.UUID) -> uuid.UUID:
    """Undo a switch: its window returns to the account it had. Returns that account, which the caller
    pins, or the rules would leave it again a minute later."""
    past = session.get(PoolEvent, event_id)
    if past is None or past.pool_id != pool.id:
        raise NotFound("这条记录不存在", code="pool_event_not_found")
    if past.from_account_id is None or past.reverted_at is not None:
        raise Conflict("这次换号不能再换回去", code="pool_event_not_revertible")
    if (why := accounts.usable(session, ctx.workspace_id, past.from_account_id)) is not None:
        raise Conflict.because(why)
    uses = [
        a
        for a in windows().active(session, ctx.workspace_id)
        if a.instance_id == past.instance_id and a.account_id == past.to_account_id
    ]
    _move(session, pool, uses, past.from_account_id, reason("switched_back"), automatic=False)
    past.reverted_at = utcnow()
    return past.from_account_id
