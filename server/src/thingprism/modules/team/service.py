"""The team: who may use what of the workspace, how much, and what they used.

What is given to members is kept in ``modules.sharing``; here is what may be given at all, and what it
takes to get it back. **A subscription of a person cannot be given to anybody**: vendors sell it to one
person. What a company buys for several people has seats, and each of them signs in with their own.

What a team sees of a member is what it gave them and what came of it: tokens, time and the last use of
shared accounts. Their own accounts, computers and conversations are in none of these answers.
"""

import logging
import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.core.live_rows import follow
from thingprism.core.reasons import reason, register_reasons
from thingprism.integrations.providers.vendors import VENDORS, Vendor
from thingprism.modules.accounts import service as accounts
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.notifications import service as notifications
from thingprism.modules.pools import service as pools
from thingprism.modules.proxies import service as proxies
from thingprism.modules.sharing import service as sharing
from thingprism.modules.sharing.schemas import SeatPlanIn, SeatPlanOut, SeatPlanUpdate, ShareRef
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageSettingsIO
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import LeftToDo, MemberOut
from thingprism.modules.workspace.service import WorkspaceContext

from .schemas import (
    LimitIn,
    MyShare,
    MyTeam,
    Removal,
    SeatToRemove,
    ShareChange,
    SharedThing,
    TeamGroupIn,
    TeamGroupOut,
    TeamGroupShareChange,
    TeamGroupUpdate,
    TeamMember,
    TeamSeat,
)
from .worked import MONTH, last_uses

log = logging.getLogger("thingprism.team")

register_reasons(
    {
        "seat_left_at_vendor": "到 {vendor} 的管理后台移除「{name}」里的这个席位，我们不能代你操作",
        "todo_seat": (
            "在 {vendor} 里移除「{person}」的席位「{name}」",
            "Remove the seat “{name}” of {person} at {vendor}",
        ),
        "todo_seat_email": ("在那边的邮箱是 {email}", "Over there the e-mail address is {email}"),
    }
)
# Whoever ticks one off ends it for every administrator.
follow(sharing.SeatRemoval, "team", permission="team.manage")


# ---------------------------------------------------------------- reading


def members(session: Session, ctx: WorkspaceContext) -> list[TeamMember]:
    people = workspace.list_members(session, ctx)
    ids = [m.user_id for m in people]
    now = utcnow()
    tokens = usage.used(session, ctx.workspace_id, now)
    limits = usage.limits(session, ctx.workspace_id, ids)
    everybody = usage.settings_of(session, ctx.workspace_id).member_tokens
    private = accounts.private_counts(session, ctx.workspace_id)
    seats, given = _seats(session, ctx.workspace_id), _shares(session, ctx.workspace_id)
    for seat_holder, held in seats.items():  # a seat is the team's, not one of their own
        private[seat_holder] = private.get(seat_holder, 0) - sum(s.signed_in for s in held)
    last = last_uses(session, ctx.workspace_id, now - MONTH)
    boss = pools.admin(ctx)
    return [
        TeamMember(
            user_id=m.user_id,
            display_name=m.display_name,
            email=m.email,
            role=m.role,
            custom_role_id=m.custom_role_id,
            custom_role_name=m.custom_role_name,
            joined_at=m.joined_at,
            tokens=tokens.get(m.user_id, 0),
            limit=limits[m.user_id],
            own_limit=limits[m.user_id] != everybody,
            seats=seats.get(m.user_id, []),
            shares=given.get(m.user_id, []),
            private_accounts=max(0, private.get(m.user_id, 0)) if boss or m.user_id == ctx.user.id else None,
            last_at=last.get(m.user_id),
        )
        for m in people
    ]


def _shares(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, list[ShareRef]]:
    out: dict[uuid.UUID, list[ShareRef]] = {}
    for row in sharing.shares(session, workspace_id):
        out.setdefault(row.user_id, []).append(sharing.ref_of(row))
    return out


def _seats(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, list[TeamSeat]]:
    plans = {p.id: p for p in sharing.seat_plans(session, workspace_id)}
    left = accounts.remaining(session, workspace_id)
    out: dict[uuid.UUID, list[TeamSeat]] = {}
    for row in sharing.seats(session, workspace_id):
        plan = plans.get(row.seat_plan_id) if row.seat_plan_id else None
        if plan is not None:
            seat = TeamSeat(
                seat_id=plan.id,
                name=plan.name,
                provider=plan.provider,
                signed_in=row.account_id is not None,
                remaining=left.get(row.account_id) if row.account_id else None,
            )
            out.setdefault(row.user_id, []).append(seat)
    return out


def shared_things(session: Session, ctx: WorkspaceContext) -> list[SharedThing]:
    """Everything that can be given, with who has it. A member is told only what they have themselves."""
    if not pools.admin(ctx):
        return [
            SharedThing(
                kind=s.kind, target_id=s.target_id, name=s.name, provider=s.provider, user_ids=[ctx.user.id]
            )
            for s in mine(session, ctx).shares
        ]
    holders: dict[tuple[str, uuid.UUID | None], list[uuid.UUID]] = {}
    for row in sharing.shares(session, ctx.workspace_id):
        ref = sharing.ref_of(row)
        holders.setdefault((ref.kind, ref.target_id), []).append(row.user_id)
    things = [SharedThing(kind="toolkit", name="", user_ids=[])]
    things += [
        SharedThing(kind="pool", target_id=p.id, name=p.name, user_ids=[])
        for p in pools.list_pools(session, ctx)
        if p.use == "gateway"
    ]
    things += [
        SharedThing(
            kind="seat", target_id=p.id, name=p.name, provider=p.provider, places=p.places, user_ids=[]
        )
        for p in sharing.seat_plans(session, ctx.workspace_id)
    ]
    things += [
        SharedThing(kind="proxy", target_id=proxy_id, name=name, user_ids=[])
        for proxy_id, name in _proxies(session, ctx.workspace_id).items()
    ]
    return [t.model_copy(update={"user_ids": holders.get((t.kind, t.target_id), [])}) for t in things]


def mine(session: Session, ctx: WorkspaceContext) -> MyTeam:
    names = {p.id: (p.name, None) for p in pools.list_pools(session, ctx) if p.use == "gateway"}
    names |= {p: (name, None) for p, name in _proxies(session, ctx.workspace_id).items()}
    names |= {p.id: (p.name, p.provider) for p in sharing.seat_plans(session, ctx.workspace_id)}
    out: list[MyShare] = []
    seen: set[tuple[str, uuid.UUID | None]] = set()
    for row in sharing.shares(session, ctx.workspace_id, ctx.user.id):
        ref = sharing.ref_of(row)
        seen.add((ref.kind, ref.target_id))
        name, provider = names.get(ref.target_id, ("", None)) if ref.target_id else ("", None)
        out.append(
            MyShare(
                kind=ref.kind,
                target_id=ref.target_id,
                name=name,
                provider=provider,
                account_id=row.account_id,
            )
        )
    for ref in sharing.group_shares_for_user(session, ctx.workspace_id, ctx.user.id):
        if (ref.kind, ref.target_id) in seen:
            continue
        seen.add((ref.kind, ref.target_id))
        name, provider = names.get(ref.target_id, ("", None)) if ref.target_id else ("", None)
        out.append(MyShare(kind=ref.kind, target_id=ref.target_id, name=name, provider=provider))
    now, me = utcnow(), ctx.user.id
    return MyTeam(
        shares=out,
        tokens=usage.used(session, ctx.workspace_id, now, me).get(me, 0),
        limit=usage.limits(session, ctx.workspace_id, [me])[me],
        stopped=usage.limit_reached(session, ctx.workspace_id, me, now),
    )


# ---------------------------------------------------------------- giving and taking back


def change(session: Session, ctx: WorkspaceContext, data: ShareChange) -> None:
    workspace.hold(session, ctx.workspace_id)  # one after the other: places are counted before one is given
    person = _member(session, ctx, data.user_id)
    ref = ShareRef(kind=data.kind, target_id=data.target_id)
    if data.shared:
        name = _check(session, ctx.workspace_id, _works(session, ctx.workspace_id, person.user_id), ref)
        done = sharing.give(session, ctx.workspace_id, person.user_id, ref, by=ctx.user.id)
        _needed_again(session, person.user_id, ref)
    else:
        name = ""
        done = _take_back(session, ctx.workspace_id, person.user_id, ref)
    if done:
        details = {"kind": data.kind, "name": name, "member": person.display_name}
        _audit(session, ctx, "team.shared" if data.shared else "team.unshared", person, details)


def _works(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Whether what is given to them would be of any use: a viewer opens and connects nothing."""
    return bool(workspace.held_by(session, workspace_id, user_id) & {"instances.use", "gateway.connect"})


def _check(session: Session, workspace_id: uuid.UUID, works: bool, ref: ShareRef) -> str:
    """The name of the thing. Raises when it is not there or cannot be given to this person."""
    if not works:
        raise Conflict("只读成员不能使用账号，先把角色改成「成员」", code="share_viewer")
    if ref.kind == "toolkit":
        return ""
    if ref.target_id is None:
        raise NotFound("要共享的东西不存在", code="share_target_gone")
    if ref.kind == "seat":
        return sharing.seat_plan(session, workspace_id, ref.target_id).name
    if ref.kind == "proxy":
        name = _proxies(session, workspace_id).get(ref.target_id)
        if name is None:
            raise NotFound("要共享的东西不存在", code="share_target_gone")
        return name
    pool = pools.get(session, workspace_id, ref.target_id)
    if pool.owner_id is not None or pool.use != "gateway":
        raise Conflict("个人的订阅账号只能自己用，不能共享；放 API Key 的号池可以", code="share_personal")
    return pool.name


def _take_back(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, ref: ShareRef) -> bool:
    row = sharing.find(session, workspace_id, user_id, ref)
    if row is None:
        return False
    account_id = row.account_id
    if ref.kind == "seat" and ref.target_id is not None:
        _note_removal(session, workspace_id, user_id, ref.target_id)
    session.delete(row)
    session.flush()
    if ref.kind == "proxy" and ref.target_id is not None:
        # Whatever goes out through it for them stops now, not when it is opened the next time.
        proxies.tell(session, proxies.get(session, workspace_id, ref.target_id))
    if account_id is not None:
        # The seat is the company's: its sign-in goes from the computer it is on.
        accounts.remove(session, accounts.get(session, workspace_id, account_id))
    return True


def _note_removal(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, plan_id: uuid.UUID) -> None:
    plan = sharing.seat_plan(session, workspace_id, plan_id)
    person = identity.users_by_id(session, [user_id]).get(user_id)
    email = person.email if person is not None and identity.gets_mail(person.email) else None
    session.add(
        sharing.SeatRemoval(
            workspace_id=workspace_id,
            seat_plan_id=plan_id,
            user_id=user_id,
            provider=plan.provider,
            name=plan.name,
            person=person.display_name or person.email if person is not None else "?",
            email=email,
        )
    )


def _needed_again(session: Session, user_id: uuid.UUID, ref: ShareRef) -> None:
    """The same person has the same seat once more, so it must not be removed over there."""
    if ref.kind == "seat":
        session.execute(
            delete(sharing.SeatRemoval).where(
                sharing.SeatRemoval.user_id == user_id, sharing.SeatRemoval.seat_plan_id == ref.target_id
            )
        )


def seats_to_remove(session: Session, ctx: WorkspaceContext) -> list[SeatToRemove]:
    """What an administrator still has to do at the vendors; nothing for anybody else."""
    if "team.manage" not in workspace.permissions_of(ctx):
        return []
    out = []
    for row in sharing.removals(session, ctx.workspace_id):
        vendor = _vendor(row.provider)
        out.append(
            SeatToRemove(
                id=row.id,
                name=row.name,
                provider=row.provider,
                vendor=vendor.name if vendor is not None else row.provider,
                person=row.person,
                email=row.email,
                url=vendor.admin_url if vendor is not None else None,
                since=row.created_at,
            )
        )
    return out


def seat_was_removed(session: Session, ctx: WorkspaceContext, removal_id: uuid.UUID) -> None:
    """Somebody has done it over there. Said twice, it stays said."""
    row = session.get(sharing.SeatRemoval, removal_id)
    if row is None or row.workspace_id != ctx.workspace_id:
        return
    details = {"provider": row.provider, "member": row.person}
    audit.record(
        session, ctx, "team.seat_removed", target_type="seat", target_id=row.id, target_label=row.name,
        details=details,
    )  # fmt: skip
    session.delete(row)


def _vendor(provider: str) -> Vendor | None:
    return VENDORS.get(accounts.vendor_of(provider))


@workspace.on_member_joined
def _joined(
    session: Session,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    promised: Sequence[ShareRef],
    inviter_id: uuid.UUID | None,
) -> None:
    """Give what the invitation promised. What is gone meanwhile, or all taken, is left out: whoever
    invited them sees in the list what they have."""
    works = _works(session, workspace_id, user_id)
    for ref in promised:
        try:
            with session.begin_nested():
                _check(session, workspace_id, works, ref)
                sharing.give(session, workspace_id, user_id, ref, by=inviter_id)
        except AppError as exc:
            log.info("a promised share was not given: %s", exc.code)


# ---------------------------------------------------------------- limits


def set_limit(session: Session, ctx: WorkspaceContext, user_id: uuid.UUID, data: LimitIn) -> None:
    person = _member(session, ctx, user_id)
    usage.set_limit(session, ctx.workspace_id, user_id, data.tokens, own=data.own)
    _audit(session, ctx, "team.limit_changed", person, data.model_dump())


def save_settings(session: Session, ctx: WorkspaceContext, data: UsageSettingsIO) -> UsageSettingsIO:
    usage.save_settings(session, ctx.workspace_id, data)
    audit.record(session, ctx, "team.limit_changed", target_type="workspace", details=data.model_dump())
    return data


# ---------------------------------------------------------------- seats


def add_seats(session: Session, ctx: WorkspaceContext, data: SeatPlanIn) -> SeatPlanOut:
    found = accounts.provider(data.provider)
    if found.descriptor.kind == "api":
        raise Conflict("API Key 不分席位，放进号池再共享就行", code="seat_needs_subscription")
    row = sharing.add_seat_plan(session, ctx.workspace_id, data)
    return _seats_changed(session, ctx, row.id)


def change_seats(
    session: Session, ctx: WorkspaceContext, plan_id: uuid.UUID, data: SeatPlanUpdate
) -> SeatPlanOut:
    workspace.hold(session, ctx.workspace_id)
    sharing.change_seat_plan(session, ctx.workspace_id, plan_id, data)
    return _seats_changed(session, ctx, plan_id)


def delete_seats(session: Session, ctx: WorkspaceContext, plan_id: uuid.UUID) -> None:
    """Only when nobody has one: whoever has one is asked about first."""
    plan = sharing.seat_plan(session, ctx.workspace_id, plan_id)
    out = _seats_changed(session, ctx, plan_id)
    if out.taken:
        raise Conflict(
            f"已经给出去 {out.taken} 个，先收回这些", code="seats_in_use", params={"count": out.taken}
        )
    session.delete(plan)
    session.flush()


def _seats_changed(session: Session, ctx: WorkspaceContext, plan_id: uuid.UUID) -> SeatPlanOut:
    out = next(p for p in sharing.seat_plans(session, ctx.workspace_id) if p.id == plan_id)
    audit.record(
        session, ctx, "team.seats_changed", target_type="seat", target_id=plan_id, target_label=out.name,
        details={"places": out.places, "provider": out.provider},
    )  # fmt: skip
    return out


# ---------------------------------------------------------------- when somebody goes


def removal(session: Session, ctx: WorkspaceContext, user_id: uuid.UUID) -> Removal:
    _member(session, ctx, user_id)
    held = _seats(session, ctx.workspace_id).get(user_id, [])
    given = sharing.shares(session, ctx.workspace_id, user_id)
    private = accounts.private_counts(session, ctx.workspace_id).get(user_id, 0)
    return Removal(
        left_to_do=_left_to_do(held),
        private_accounts=max(0, private - sum(s.signed_in for s in held)),
        seats=len(held),
        shares=len(given) - len(held),
    )


def _left_to_do(held: Sequence[TeamSeat]) -> list[LeftToDo]:
    out: list[LeftToDo] = []
    for seat in held:
        vendor = _vendor(seat.provider)
        name = vendor.name if vendor is not None else seat.provider
        what = reason("seat_left_at_vendor", vendor=name, name=seat.name)
        out.append(LeftToDo(what=what, url=vendor.admin_url if vendor is not None else None))
    return out


@workspace.on_member_removed
def _member_left(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> list[LeftToDo]:
    held = _seats(session, workspace_id).get(user_id, [])
    group_proxies = {
        ref.target_id
        for ref in sharing.group_shares_for_user(session, workspace_id, user_id)
        if ref.kind == "proxy" and ref.target_id is not None
    }
    for row in sharing.shares(session, workspace_id, user_id):
        _take_back(session, workspace_id, user_id, sharing.ref_of(row))
    sharing.take_all(session, workspace_id, user_id)
    for proxy_id in group_proxies:
        proxies.tell(session, proxies.get(session, workspace_id, proxy_id))
    return _left_to_do(held)


# ---------------------------------------------------------------- department groups


def list_groups(session: Session, ctx: WorkspaceContext) -> list[TeamGroupOut]:
    rows = sharing.list_groups(session, ctx.workspace_id)
    members_map = sharing.group_members(session, ctx.workspace_id)
    shares_map = sharing.group_shares(session, ctx.workspace_id)
    spent = usage.used(session, ctx.workspace_id, utcnow())
    boss = pools.admin(ctx)
    out: list[TeamGroupOut] = []
    for row in rows:
        m_ids = members_map.get(row.id, [])
        if not boss and ctx.user.id not in m_ids:
            continue
        out.append(
            TeamGroupOut(
                id=row.id,
                name=row.name,
                monthly_tokens=row.monthly_tokens,
                used_tokens=sum(spent.get(uid, 0) for uid in m_ids),
                member_ids=m_ids,
                shares=shares_map.get(row.id, []),
            )
        )
    return out


def create_group(session: Session, ctx: WorkspaceContext, data: TeamGroupIn) -> TeamGroupOut:
    valid_ids = {m.user_id for m in workspace.list_members(session, ctx)}
    chosen = {uid for uid in data.member_ids if uid in valid_ids}
    row = sharing.create_group(session, ctx.workspace_id, name=data.name, monthly_tokens=data.monthly_tokens)
    if chosen:
        sharing.set_group_members(session, ctx.workspace_id, row.id, chosen)
    audit.record(
        session,
        ctx,
        "team.group_created",
        target_type="team_group",
        target_id=row.id,
        target_label=row.name,
        details={"members": len(chosen), "monthly_tokens": row.monthly_tokens},
    )
    return _group_out(session, ctx, row.id)


def update_group(
    session: Session, ctx: WorkspaceContext, group_id: uuid.UUID, data: TeamGroupUpdate
) -> TeamGroupOut:
    row = sharing.get_group(session, ctx.workspace_id, group_id)
    if "name" in data.model_fields_set and data.name is not None:
        cleaned = data.name.strip()
        if cleaned != row.name:
            for other in sharing.list_groups(session, ctx.workspace_id):
                if other.id != row.id and other.name == cleaned:
                    raise Conflict("已经有同名的分组了", code="team_group_exists")
            row.name = cleaned
    if "monthly_tokens" in data.model_fields_set:
        sharing.set_group_budget(row, data.monthly_tokens)
    if "member_ids" in data.model_fields_set and data.member_ids is not None:
        valid_ids = {m.user_id for m in workspace.list_members(session, ctx)}
        before = set(sharing.group_members(session, ctx.workspace_id).get(row.id, []))
        after = {uid for uid in data.member_ids if uid in valid_ids}
        sharing.set_group_members(session, ctx.workspace_id, row.id, after)
        if before - after:
            for ref in sharing.group_shares(session, ctx.workspace_id).get(row.id, []):
                if ref.kind == "proxy" and ref.target_id is not None:
                    proxies.tell(session, proxies.get(session, ctx.workspace_id, ref.target_id))
    session.flush()
    audit.record(
        session,
        ctx,
        "team.group_updated",
        target_type="team_group",
        target_id=row.id,
        target_label=row.name,
        details={"monthly_tokens": row.monthly_tokens},
    )
    return _group_out(session, ctx, row.id)


def delete_group(session: Session, ctx: WorkspaceContext, group_id: uuid.UUID) -> None:
    row = sharing.get_group(session, ctx.workspace_id, group_id)
    proxy_ids = [
        ref.target_id
        for ref in sharing.group_shares(session, ctx.workspace_id).get(row.id, [])
        if ref.kind == "proxy" and ref.target_id is not None
    ]
    name = row.name
    notifications.settle_about(session, ctx.workspace_id, row.id)
    session.delete(row)
    session.flush()
    for proxy_id in proxy_ids:
        proxies.tell(session, proxies.get(session, ctx.workspace_id, proxy_id))
    audit.record(
        session,
        ctx,
        "team.group_deleted",
        target_type="team_group",
        target_id=group_id,
        target_label=name,
        details={},
    )


def change_group_share(
    session: Session, ctx: WorkspaceContext, group_id: uuid.UUID, data: TeamGroupShareChange
) -> None:
    row = sharing.get_group(session, ctx.workspace_id, group_id)
    ref = ShareRef(kind=data.kind, target_id=data.target_id)
    name = _check(session, ctx.workspace_id, True, ref) if data.shared else ""
    changed = sharing.set_group_share(
        session, ctx.workspace_id, row.id, ref, shared=data.shared, by=ctx.user.id
    )
    if changed and not data.shared and ref.kind == "proxy" and ref.target_id is not None:
        proxies.tell(session, proxies.get(session, ctx.workspace_id, ref.target_id))
    if changed:
        audit.record(
            session,
            ctx,
            "team.group_shared" if data.shared else "team.group_unshared",
            target_type="team_group",
            target_id=row.id,
            target_label=row.name,
            details={"kind": data.kind, "name": name},
        )


def _group_out(session: Session, ctx: WorkspaceContext, group_id: uuid.UUID) -> TeamGroupOut:
    row = sharing.get_group(session, ctx.workspace_id, group_id)
    m_ids = sharing.group_members(session, ctx.workspace_id).get(row.id, [])
    shares = sharing.group_shares(session, ctx.workspace_id).get(row.id, [])
    spent = usage.used(session, ctx.workspace_id, utcnow())
    return TeamGroupOut(
        id=row.id,
        name=row.name,
        monthly_tokens=row.monthly_tokens,
        used_tokens=sum(spent.get(uid, 0) for uid in m_ids),
        member_ids=m_ids,
        shares=shares,
    )


# ---------------------------------------------------------------- small things


def _member(session: Session, ctx: WorkspaceContext, user_id: uuid.UUID) -> MemberOut:
    found = next((m for m in workspace.list_members(session, ctx) if m.user_id == user_id), None)
    if found is None:
        raise NotFound("成员不存在", code="member_not_found")
    return found


def _audit(
    session: Session, ctx: WorkspaceContext, action: str, person: MemberOut, details: dict[str, Any]
) -> None:
    audit.record(
        session,
        ctx,
        action,
        target_type="member",
        target_id=person.user_id,
        target_label=person.display_name,
        details=details,
    )


def _proxies(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, str]:
    """Only their names: neither where a proxy is nor how to sign in there concerns who may use it."""
    rows = session.execute(
        select(proxies.Proxy.id, proxies.Proxy.name).where(proxies.Proxy.workspace_id == workspace_id)
    )
    return {proxy_id: name for proxy_id, name in rows}
