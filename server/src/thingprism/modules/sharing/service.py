"""Who was given what. The modules whose things these are ask here (``targets``, ``has_toolkit``); they
come after this one. Giving and taking away, with the checks that need to know the things themselves, is
``modules.team``."""

import uuid
from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, delete, func, or_, select, update
from sqlalchemy.orm import Session

from thingprism.core.errors import Conflict, NotFound

from .models import SeatPlan, Share, TeamGroup, TeamGroupMember, TeamGroupShare
from .models import SeatRemoval as SeatRemoval
from .schemas import SeatPlanIn, SeatPlanOut, SeatPlanUpdate, ShareKind, ShareRef

_TARGET = {"pool": Share.pool_id, "proxy": Share.proxy_id, "seat": Share.seat_plan_id}
_GROUP_TARGET = {"pool": TeamGroupShare.pool_id, "proxy": TeamGroupShare.proxy_id}
"""``toolkit`` has none: there is one toolkit, and a share of it names nothing."""


def _is(ref: ShareRef) -> list[ColumnElement[bool]]:
    column = _TARGET.get(ref.kind)
    return [Share.kind == ref.kind, *([column == ref.target_id] if column is not None else [])]


def ref_of(row: Share) -> ShareRef:
    return ShareRef(kind=row.kind, target_id=row.pool_id or row.proxy_id or row.seat_plan_id)  # type: ignore[arg-type]


def group_ref_of(row: TeamGroupShare) -> ShareRef:
    return ShareRef(kind=row.kind, target_id=row.pool_id or row.proxy_id)  # type: ignore[arg-type]


# ---------------------------------------------------------------- what others ask


def targets(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, kind: ShareKind) -> set[uuid.UUID]:
    """The pools, seats or proxies this member was given directly or through a department group."""
    column = _TARGET[kind]
    direct = session.scalars(
        select(column).where(Share.workspace_id == workspace_id, Share.user_id == user_id, Share.kind == kind)
    )
    found = {target for target in direct if target is not None}
    group_col = _GROUP_TARGET.get(kind)
    if group_col is not None:
        inherited = session.scalars(
            select(group_col)
            .join(TeamGroupMember, TeamGroupMember.group_id == TeamGroupShare.group_id)
            .where(
                TeamGroupShare.workspace_id == workspace_id,
                TeamGroupMember.user_id == user_id,
                TeamGroupShare.kind == kind,
            )
        )
        found.update(target for target in inherited if target is not None)
    return found


def has_toolkit(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    if find(session, workspace_id, user_id, ShareRef(kind="toolkit")) is not None:
        return True
    inherited = session.scalar(
        select(TeamGroupShare.id)
        .join(TeamGroupMember, TeamGroupMember.group_id == TeamGroupShare.group_id)
        .where(
            TeamGroupShare.workspace_id == workspace_id,
            TeamGroupMember.user_id == user_id,
            TeamGroupShare.kind == "toolkit",
        )
        .limit(1)
    )
    return inherited is not None


# ---------------------------------------------------------------- giving and taking away


def shares(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID | None = None) -> list[Share]:
    query = select(Share).where(Share.workspace_id == workspace_id).order_by(Share.created_at, Share.id)
    return list(session.scalars(query if user_id is None else query.where(Share.user_id == user_id)))


def find(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, ref: ShareRef) -> Share | None:
    return session.scalar(
        select(Share).where(Share.workspace_id == workspace_id, Share.user_id == user_id, *_is(ref))
    )


def give(
    session: Session,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    ref: ShareRef,
    *,
    by: uuid.UUID | None,
) -> bool:
    """False: they had it already. Whether it may be given at all is the caller's business."""
    if find(session, workspace_id, user_id, ref) is not None:
        return False
    if ref.kind == "seat" and ref.target_id is not None:
        plan = seat_plan(session, workspace_id, ref.target_id)
        if _taken(session, [plan.id]).get(plan.id, 0) >= plan.places:
            raise Conflict(
                f"「{plan.name}」的 {plan.places} 个席位都给出去了",
                code="seats_taken",
                params={"name": plan.name, "places": plan.places},
            )
    row = Share(workspace_id=workspace_id, user_id=user_id, kind=ref.kind, created_by=by)
    column = _TARGET.get(ref.kind)
    if column is not None:
        setattr(row, column.key, ref.target_id)
    session.add(row)
    session.flush()
    return True


def take_all(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    session.execute(delete(Share).where(Share.workspace_id == workspace_id, Share.user_id == user_id))
    session.execute(
        delete(TeamGroupMember).where(
            TeamGroupMember.workspace_id == workspace_id, TeamGroupMember.user_id == user_id
        )
    )


# ---------------------------------------------------------------- seats


def seat_plan(session: Session, workspace_id: uuid.UUID, plan_id: uuid.UUID) -> SeatPlan:
    row = session.get(SeatPlan, plan_id)
    if row is None or row.workspace_id != workspace_id:
        raise NotFound("这个席位不存在", code="seat_plan_gone")
    return row


def seat_plans(session: Session, workspace_id: uuid.UUID) -> list[SeatPlanOut]:
    rows = session.scalars(
        select(SeatPlan).where(SeatPlan.workspace_id == workspace_id).order_by(SeatPlan.created_at)
    ).all()
    counts = _taken(session, [r.id for r in rows])
    return [
        SeatPlanOut(id=r.id, provider=r.provider, name=r.name, places=r.places, taken=counts.get(r.id, 0))
        for r in rows
    ]


def _taken(session: Session, plan_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    rows = session.execute(
        select(Share.seat_plan_id, func.count())
        .where(Share.seat_plan_id.in_(plan_ids))
        .group_by(Share.seat_plan_id)
    )
    return {plan_id: count for plan_id, count in rows if plan_id is not None}


def add_seat_plan(session: Session, workspace_id: uuid.UUID, data: SeatPlanIn) -> SeatPlan:
    row = SeatPlan(
        workspace_id=workspace_id, provider=data.provider, name=data.name.strip(), places=data.places
    )
    session.add(row)
    session.flush()
    return row


def change_seat_plan(
    session: Session, workspace_id: uuid.UUID, plan_id: uuid.UUID, data: SeatPlanUpdate
) -> SeatPlan:
    row = seat_plan(session, workspace_id, plan_id)
    if data.places is not None:
        given = _taken(session, [row.id]).get(row.id, 0)
        if data.places < given:
            raise Conflict(f"已经给出去 {given} 个，先收回这些", code="seats_in_use", params={"count": given})
        row.places = data.places
    if data.name is not None:
        row.name = data.name.strip()
    session.flush()
    return row


def seats(session: Session, workspace_id: uuid.UUID) -> list[Share]:
    """Every seat that was given to somebody, signed in or not."""
    return [r for r in shares(session, workspace_id) if r.kind == "seat"]


def removals(session: Session, workspace_id: uuid.UUID) -> list[SeatRemoval]:
    """Seats that are still to be removed at their vendor, the oldest first."""
    query = select(SeatRemoval).where(SeatRemoval.workspace_id == workspace_id)
    return list(session.scalars(query.order_by(SeatRemoval.created_at, SeatRemoval.id)))


def is_seat(session: Session, account_id: uuid.UUID) -> bool:
    """Whether this login is a seat the team pays for. Whoever holds it works with it; it is not theirs."""
    found = select(Share.id).where(Share.kind == "seat", Share.account_id == account_id)
    return session.scalar(found) is not None


# ---------------------------------------------------------------- department groups


def list_groups(session: Session, workspace_id: uuid.UUID) -> list[TeamGroup]:
    return list(
        session.scalars(
            select(TeamGroup)
            .where(TeamGroup.workspace_id == workspace_id)
            .order_by(TeamGroup.created_at, TeamGroup.id)
        )
    )


def get_group(session: Session, workspace_id: uuid.UUID, group_id: uuid.UUID) -> TeamGroup:
    row = session.get(TeamGroup, group_id)
    if row is None or row.workspace_id != workspace_id:
        raise NotFound("这个分组不存在", code="team_group_gone")
    return row


def create_group(
    session: Session, workspace_id: uuid.UUID, *, name: str, monthly_tokens: int | None
) -> TeamGroup:
    cleaned = name.strip()
    exists = session.scalar(
        select(TeamGroup.id).where(TeamGroup.workspace_id == workspace_id, TeamGroup.name == cleaned)
    )
    if exists is not None:
        raise Conflict("已经有同名的分组了", code="team_group_exists")
    row = TeamGroup(workspace_id=workspace_id, name=cleaned, monthly_tokens=monthly_tokens)
    session.add(row)
    session.flush()
    return row


def set_group_members(
    session: Session, workspace_id: uuid.UUID, group_id: uuid.UUID, user_ids: set[uuid.UUID]
) -> None:
    session.execute(
        delete(TeamGroupMember).where(
            TeamGroupMember.workspace_id == workspace_id, TeamGroupMember.group_id == group_id
        )
    )
    for uid in sorted(user_ids):
        session.add(TeamGroupMember(group_id=group_id, user_id=uid, workspace_id=workspace_id))
    session.flush()


def group_members(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, list[uuid.UUID]]:
    out: dict[uuid.UUID, list[uuid.UUID]] = {}
    rows = session.scalars(
        select(TeamGroupMember)
        .where(TeamGroupMember.workspace_id == workspace_id)
        .order_by(TeamGroupMember.created_at)
    )
    for row in rows:
        out.setdefault(row.group_id, []).append(row.user_id)
    return out


def group_shares(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, list[ShareRef]]:
    out: dict[uuid.UUID, list[ShareRef]] = {}
    rows = session.scalars(
        select(TeamGroupShare)
        .where(TeamGroupShare.workspace_id == workspace_id)
        .order_by(TeamGroupShare.created_at, TeamGroupShare.id)
    )
    for row in rows:
        out.setdefault(row.group_id, []).append(group_ref_of(row))
    return out


def group_shares_for_user(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> list[ShareRef]:
    rows = session.scalars(
        select(TeamGroupShare)
        .join(TeamGroupMember, TeamGroupMember.group_id == TeamGroupShare.group_id)
        .where(TeamGroupShare.workspace_id == workspace_id, TeamGroupMember.user_id == user_id)
        .order_by(TeamGroupShare.created_at, TeamGroupShare.id)
    )
    return [group_ref_of(r) for r in rows]


def set_group_share(
    session: Session,
    workspace_id: uuid.UUID,
    group_id: uuid.UUID,
    ref: ShareRef,
    *,
    shared: bool,
    by: uuid.UUID | None,
) -> bool:
    if ref.kind == "seat":
        raise Conflict("公司席位按个人分配，不能按分组共享", code="seat_not_for_group")
    col = _GROUP_TARGET.get(ref.kind)
    conds: list[ColumnElement[bool]] = [
        TeamGroupShare.workspace_id == workspace_id,
        TeamGroupShare.group_id == group_id,
        TeamGroupShare.kind == ref.kind,
        *([col == ref.target_id] if col is not None else []),
    ]
    existing = session.scalar(select(TeamGroupShare).where(*conds))
    if shared:
        if existing is not None:
            return False
        row = TeamGroupShare(workspace_id=workspace_id, group_id=group_id, kind=ref.kind, created_by=by)
        if col is not None:
            setattr(row, col.key, ref.target_id)
        session.add(row)
        session.flush()
        return True
    if existing is None:
        return False
    session.delete(existing)
    session.flush()
    return True


def group_budgets_for(
    session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> list[tuple[str, int, list[uuid.UUID]]]:
    """Groups ``user_id`` belongs to that have a monthly token budget: ``(name, budget, member_ids)``."""
    groups = list(
        session.scalars(
            select(TeamGroup)
            .join(TeamGroupMember, TeamGroupMember.group_id == TeamGroup.id)
            .where(
                TeamGroup.workspace_id == workspace_id,
                TeamGroupMember.user_id == user_id,
                TeamGroup.monthly_tokens.is_not(None),
            )
        )
    )
    if not groups:
        return []
    members_map = group_members(session, workspace_id)
    return [
        (g.name, g.monthly_tokens, members_map.get(g.id, [])) for g in groups if g.monthly_tokens is not None
    ]


@dataclass(frozen=True, slots=True)
class GroupBudget:
    group_id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    tokens: int
    member_ids: list[uuid.UUID]


def group_budgets(session: Session) -> list[GroupBudget]:
    """Every group with a monthly budget, of all workspaces."""
    groups = session.scalars(select(TeamGroup).where(TeamGroup.monthly_tokens.is_not(None))).all()
    members = {place: group_members(session, place) for place in {group.workspace_id for group in groups}}
    return [
        GroupBudget(g.id, g.workspace_id, g.name, g.monthly_tokens, members[g.workspace_id].get(g.id, []))
        for g in groups
        if g.monthly_tokens is not None
    ]


def budget_told(session: Session, budget: GroupBudget, month: str, percent: int) -> bool:
    """Remember that somebody is told that this much is used. ``False``: they were already, or the budget
    is another one by now."""
    news = or_(TeamGroup.told_month.is_distinct_from(month), TeamGroup.told_percent < percent)
    done = session.execute(
        update(TeamGroup)
        .where(TeamGroup.id == budget.group_id, TeamGroup.monthly_tokens == budget.tokens, news)
        .values(told_month=month, told_percent=percent)
        .execution_options(synchronize_session=False)
    )
    return cast("CursorResult[Any]", done).rowcount == 1


def set_group_budget(row: TeamGroup, tokens: int | None) -> None:
    if row.monthly_tokens != tokens:
        row.monthly_tokens = tokens
        row.told_month, row.told_percent = None, 0  # another budget is told about anew


def seat_of(
    session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, plan_id: uuid.UUID
) -> Share | None:
    return find(session, workspace_id, user_id, ShareRef(kind="seat", target_id=plan_id))
