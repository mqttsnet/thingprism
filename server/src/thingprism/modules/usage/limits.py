"""How much a member, or a group of them together, may use in a month, in tokens. The gateway and the pools
ask ``reached`` before they do something for a member; ``tell`` says it in time, at 80 % and at the end, once
each per month."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from thingprism.core.db import get_or_add
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.core.trace import register_hints
from thingprism.modules.identity import service as identity
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Card, CardAction, Category
from thingprism.modules.sharing import service as sharing
from thingprism.modules.workspace import service as workspace

from .models import MemberLimit, UsageRecord, UsageSettings
from .schemas import UsageSettingsIO

STEPS = (80, 100)
"""Percent of the limit at which somebody is told."""

register_reasons(
    {
        "member_limit_reached": (
            "这个月的用量到上限了，下个月 1 日恢复",
            "This month's limit is reached. It starts again on the 1st",
        ),
        "team_group_limit_reached": (
            "所在分组「{name}」这个月的预算已用完，下个月 1 日恢复",
            "Your group “{name}” has reached its monthly token budget. It starts again on the 1st",
        ),
        "note_limit_near": (
            "你这个月用了 {percent}% 的用量",
            "You have used {percent}% of this month's limit",
        ),
        "note_limit_reached": ("你这个月的用量用完了", "You have used up this month's limit"),
        "note_member_near": (
            "{name} 这个月用了 {percent}% 的用量",
            "{name} has used {percent}% of this month's limit",
        ),
        "note_member_reached": ("{name} 这个月的用量用完了", "{name} has used up this month's limit"),
        "note_group_near": (
            "分组「{name}」这个月用了 {percent}% 的预算",
            "The group “{name}” has used {percent}% of this month's budget",
        ),
        "note_group_reached": (
            "分组「{name}」这个月的预算用完了",
            "The group “{name}” has used up this month's budget",
        ),
        "note_group_waits": (
            "组里的人要等到下个月 1 日，或者你提高预算",
            "Its members wait until the 1st, or until you raise the budget",
        ),
    }
)
register_hints(
    {
        "member_limit_reached": ("请管理员提高你的上限，或者等到下个月", None),
        "team_group_limit_reached": ("请管理员提高该分组的月度预算，或者等到下个月", None),
    }
)


def month_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def settings_of(session: Session, workspace_id: uuid.UUID) -> UsageSettingsIO:
    row = session.get(UsageSettings, workspace_id)
    if row is None:
        return UsageSettingsIO()
    return UsageSettingsIO(member_tokens=row.member_tokens, at_limit=row.at_limit)  # type: ignore[arg-type]


def save_settings(session: Session, workspace_id: uuid.UUID, data: UsageSettingsIO) -> None:
    row = get_or_add(session, UsageSettings, workspace_id)
    row.member_tokens, row.at_limit = data.member_tokens, data.at_limit
    session.flush()


def set_limit(
    session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, tokens: int | None, *, own: bool
) -> None:
    """``own=False``: what the workspace gives everybody. ``None`` with ``own``: no limit for them."""
    row = _row(session, workspace_id, user_id)
    row.own, row.tokens = own, tokens if own else None
    row.told_month, row.told_percent = None, 0  # a new limit is told about anew
    session.flush()


def limits(
    session: Session, workspace_id: uuid.UUID, user_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, int | None]:
    """What each of these members may use in a month; ``None``: as much as they want."""
    everybody = settings_of(session, workspace_id).member_tokens
    rows = session.scalars(
        select(MemberLimit).where(MemberLimit.workspace_id == workspace_id, MemberLimit.own)
    )
    own = {r.user_id: r.tokens for r in rows}
    return {u: own.get(u, everybody) for u in user_ids}


def used(
    session: Session, workspace_id: uuid.UUID, now: datetime, *user_ids: uuid.UUID
) -> dict[uuid.UUID, int]:
    """Tokens of this month per member; of these members only, which reads an index, when some are named."""
    query = (
        select(UsageRecord.user_id, func.sum(UsageRecord.total))
        .where(
            UsageRecord.workspace_id == workspace_id,
            UsageRecord.user_id.in_(user_ids) if user_ids else UsageRecord.user_id.is_not(None),
            UsageRecord.slot >= int(month_start(now).timestamp()) // 900,
            UsageRecord.superseded.is_(False),
        )
        .group_by(UsageRecord.user_id)
    )
    return {u: int(total) for u, total in session.execute(query) if u is not None}


def reached(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, now: datetime) -> Reason | None:
    """Why this member has to wait for the next month; ``None``: they may go on."""
    if settings_of(session, workspace_id).at_limit == "tell":
        return None
    limit = limits(session, workspace_id, [user_id])[user_id]
    if limit is not None and used(session, workspace_id, now, user_id).get(user_id, 0) >= limit:
        return reason("member_limit_reached")
    budgets = sharing.group_budgets_for(session, workspace_id, user_id)
    if budgets:  # asked before every request of an application, so only for those it is about
        spent = used(session, workspace_id, now, *{uid for _, _, members in budgets for uid in members})
        for name, budget, member_ids in budgets:
            if sum(spent.get(uid, 0) for uid in member_ids) >= budget:
                return reason("team_group_limit_reached", name=name)
    return None


def tell(session: Session, now: datetime) -> None:
    """Members near or at their limit, and their admins, each step once a month. A group's budget is told to
    whoever looks after the team."""
    _tell_about_groups(session, now)
    with_limits = set(
        session.scalars(select(UsageSettings.workspace_id).where(UsageSettings.member_tokens.is_not(None)))
    ) | set(session.scalars(select(MemberLimit.workspace_id).where(MemberLimit.tokens.is_not(None))))
    for workspace_id in with_limits:
        spent = used(session, workspace_id, now)
        for user_id, limit in limits(session, workspace_id, list(spent)).items():
            if limit is not None:
                _tell_one(session, workspace_id, user_id, 100 * spent[user_id] // max(limit, 1), now)


def _step(percent: int) -> int:
    return max((step for step in STEPS if percent >= step), default=0)


def _month(now: datetime) -> str:
    return f"{now.astimezone(UTC):%Y-%m}"


def _tell_about_groups(session: Session, now: datetime) -> None:
    spent: dict[uuid.UUID, dict[uuid.UUID, int]] = {}
    for budget in sharing.group_budgets(session):
        place = budget.workspace_id
        if place not in spent:
            spent[place] = used(session, place, now)
        percent = 100 * sum(spent[place].get(u, 0) for u in budget.member_ids) // max(budget.tokens, 1)
        step = _step(percent)
        if not step or not sharing.budget_told(session, budget, _month(now), step):
            continue
        goes_on = settings_of(session, place).at_limit == "tell"
        notifications.notify_admins(
            session,
            place,
            Category.MEMBER_LIMIT,
            title=reason("note_group_reached", name=budget.name)
            if step == 100
            else reason("note_group_near", name=budget.name, percent=percent),
            detail=reason("note_group_waits") if step == 100 and not goes_on else None,
            link=f"/w/{place}/settings/team?tab=groups",
            ref_id=budget.group_id,
            level="warning",
            card=Card(
                kind="group",
                name=budget.name,
                left=max(0, 100 - percent),
                line=_line(step, percent, goes_on=goes_on),
                actions=[CardAction(do="change_limit")],
            ),
        )


def _tell_one(
    session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, percent: int, now: datetime
) -> None:
    step = _step(percent)
    if not step:
        return
    row = _row(session, workspace_id, user_id)
    month = _month(now)
    if row.told_month == month and row.told_percent >= step:
        return
    row.told_month, row.told_percent = month, step
    about: dict[str, Any] = {
        "link": f"/w/{workspace_id}/settings/team",
        "ref_id": user_id,
        "level": "warning",
    }
    name = identity.display_names(session, [user_id]).get(user_id, "")
    if step == 100:
        theirs, others = reason("note_limit_reached"), reason("note_member_reached", name=name)
    else:
        theirs = reason("note_limit_near", percent=percent)
        others = reason("note_member_near", name=name, percent=percent)
    kind, left = Category.MEMBER_LIMIT, max(0, 100 - percent)
    line = _line(step, percent, goes_on=settings_of(session, workspace_id).at_limit == "tell")
    own = Card(kind="usage", left=left, line=line)
    raise_it = [CardAction(do="change_limit")]
    whose = Card(kind="person", name=name, left=left, line=line, actions=raise_it)
    notifications.notify(session, workspace_id, [user_id], kind, title=theirs, card=own, **about)
    notifications.notify_admins(
        session, workspace_id, kind, title=others, but_not=user_id, card=whose, **about
    )


def _line(step: int, percent: int, *, goes_on: bool) -> Reason:
    """Of a member or a group. ``goes_on``: the workspace only wants to be told."""
    if step == 100:
        return reason("line_month_out_only" if goes_on else "line_month_out")
    return reason("line_month_near_only" if goes_on else "line_month_near", percent=percent)


def _row(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> MemberLimit:
    return get_or_add(session, MemberLimit, (workspace_id, user_id), own=False, told_percent=0)


@workspace.on_member_removed
def _member_left(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Their limit goes; what they used stays in the sums of the workspace."""
    session.execute(
        delete(MemberLimit).where(MemberLimit.workspace_id == workspace_id, MemberLimit.user_id == user_id)
    )
