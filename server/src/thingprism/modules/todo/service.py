"""What waits for a person: a window for their approval, a pool for an answer, a proxy that is down, an
account to sign in again or about to end, a sign-in that was moved, a seat to remove at its vendor.

Nothing is stored. Every look asks the modules that know, through their lists for this member, so an
entry is only about what they may see, and it disappears by itself when the matter is settled. Only what
the member can do something about is listed: a proxy that is down is no task for somebody who may not
change it.
"""

from collections.abc import Callable, Sequence
from datetime import date, datetime
from typing import Literal

from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountOut, AccountStatus
from thingprism.modules.devices import service as devices
from thingprism.modules.instances import service as instances
from thingprism.modules.notifications.schemas import Card, CardAction
from thingprism.modules.notifications.service import lines
from thingprism.modules.pools import service as pools
from thingprism.modules.proxies import service as proxies
from thingprism.modules.sync import service as sync
from thingprism.modules.team import service as team
from thingprism.modules.transfer import service as transfer
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext

from .schemas import TodoOut, TodoRefs

EXPIRES_WITHIN = 3
"""Days before the end of a subscription or a proxy."""
NAMES_SHOWN = 3

register_reasons(
    {
        "todo_waiting": ("「{name}」等你批准", "“{name}” waits for your approval"),
        "todo_on_computer": ("在「{device}」上", "On “{device}”"),
        "todo_moving": (
            "「{name}」的登录收好了，还没有搬走",
            "The sign-in of “{name}” is packed but has not left yet",
        ),
        "todo_moving_several": (
            "{count} 个登录收好了，还没有搬走",
            "{count} sign-ins are packed but have not left yet",
        ),
        "todo_moving_ends": (
            "保存文件才算搬走。一小时内没有保存，就放回原处",
            "Nothing leaves until you save the file. Without that, everything is put back after an hour",
        ),
        "todo_moved": (
            "「{name}」的登录搬走了，那边能用了吗",
            "The sign-in of “{name}” was moved. Does it work over there?",
        ),
        "todo_moved_several": (
            "{count} 个登录搬走了，那边能用了吗",
            "{count} sign-ins were moved. Do they work over there?",
        ),
        "todo_moved_until": ("文件到 {until} 之前能用", "The file can be used until {until}"),
        "todo_moved_back": (
            "文件过期了。那边没用上就放回来，用上了就确认一下",
            "The file has expired. Put it back if it was not used over there, or confirm that it was",
        ),
        "todo_moved_works": (
            "那边已经登录好了，确认后删掉这边收起来的",
            "It is signed in over there. Confirm, and what was set aside here is deleted",
        ),
        "todo_expires_in": ("「{name}」{days} 天后到期", "“{name}” expires in {days} days"),
        "todo_expires_tomorrow": ("「{name}」明天到期", "“{name}” expires tomorrow"),
        "todo_expires_today": ("「{name}」今天到期", "“{name}” expires today"),
        "todo_sync_there": (
            "另一台电脑删掉了 {count} 个账号，这台还留着",
            "Another computer deleted accounts that are still here: {count}",
        ),
        "todo_sync_here": (
            "这台删掉了 {count} 个账号，其他电脑也删掉吗",
            "Accounts deleted here: {count}. Delete them on the other computers too?",
        ),
        "todo_sync_conflicts": (
            "有 {count} 处两台电脑都改过，请选一个",
            "Changed on two computers: {count}. Choose which one counts",
        ),
        "todo_sync_stopped": ("同步停下来了", "Sync has stopped"),
        "todo_expired": ("「{name}」已经到期", "“{name}” has expired"),
    }
)

Source = Callable[[Session, WorkspaceContext, datetime], list[TodoOut]]


def todo(session: Session, ctx: WorkspaceContext, now: datetime | None = None) -> list[TodoOut]:
    """Everything that waits for this member, the most pressing first."""
    held = workspace.permissions_of(ctx)
    now = now or utcnow()
    found: list[TodoOut] = []
    for permission, source in _SOURCES:
        if permission in held:
            found += source(session, ctx, now)
    return found


def _waiting(session: Session, ctx: WorkspaceContext, _now: datetime) -> list[TodoOut]:
    rows = [w for w in instances.windows.listing(session, ctx) if w.state == "waiting" and w.mine]
    if not rows:
        return []
    computers = {d.id: d for d in devices.listing(session, ctx)}
    found = []
    for window in sorted(rows, key=lambda w: w.state_since or w.created_at):
        computer = computers.get(window.device_id) if window.device_id else None
        elsewhere = computer.name if computer is not None and not computer.is_this else None
        found.append(
            TodoOut(
                id=f"waiting:{window.id}",
                kind="waiting",
                card=accounts.cards.of_window(
                    session,
                    ctx.workspace_id,
                    name=window.name,
                    provider=window.provider,
                    account_id=window.active_account_id,
                    reader=ctx.user.id,
                    line=instances.telling.waiting_line(elsewhere),
                    actions=[CardAction(do="approve")],
                ),
                title=reason("todo_waiting", name=window.name),
                detail=reason("todo_on_computer", device=elsewhere) if elsewhere is not None else None,
                refs=TodoRefs(
                    instance_id=window.id,
                    device_id=window.device_id,
                    account_id=window.active_account_id,
                    pool_id=window.pool_id,
                ),
                provider=window.provider,
                action="approve" if elsewhere is None or window.screen else "look",
                since=window.state_since,
            )
        )
    return found


def _switches(session: Session, ctx: WorkspaceContext, _now: datetime) -> list[TodoOut]:
    asked = [(p, p.suggestion) for p in pools.list_pools(session, ctx) if p.suggestion is not None]
    if not asked:
        return []
    rows = {row.id: row for row in accounts.every_login(session, ctx)}
    asked = [(p, q) for p, q in asked if q.from_account_id in rows and q.to_account_id in rows]
    return [
        TodoOut(
            id=f"switch:{pool.id}",
            kind="switch",
            card=pools.switching.question_card(
                session, rows[question.from_account_id], rows[question.to_account_id].name, question.reason
            ),
            title=reason(
                "note_switch_question",
                before=rows[question.from_account_id].name,
                after=rows[question.to_account_id].name,
            ),
            detail=question.reason,
            refs=TodoRefs(pool_id=pool.id, account_id=question.from_account_id),
            provider=pool.provider,
            action="accept_switch",
            since=question.created_at,
        )
        for pool, question in asked
    ]


def _proxies(session: Session, ctx: WorkspaceContext, now: datetime) -> list[TodoOut]:
    """Only those somebody uses: another one that is down keeps nobody from anything."""
    found: list[TodoOut] = []
    ending: list[tuple[int, TodoOut]] = []
    for proxy in proxies.list_proxies(session, ctx):
        if proxy.accounts == 0:
            continue
        days = _days_left(proxy.expires_on, now)
        if proxy.state not in ("down", "changed"):
            if days is not None:
                card = _ends_card("proxy", proxy.name, days)
                refs = TodoRefs(proxy_id=proxy.id)
                entry = _expires(f"proxy_expiring:{proxy.id}", proxy.name, days, refs, card)
                ending.append((days, entry))
            continue
        row = proxies.get(session, ctx.workspace_id, proxy.id)
        if proxy.state == "down":
            card = proxies.cards.down(row, proxy.accounts, proxies.stand_in(session, row))
            title = reason("note_proxy_down", name=proxy.name)
            detail = reason("note_proxy_down_detail", count=proxy.accounts)
        else:
            card = proxies.cards.moved(row, proxy.accounts, row.exit_country)
            title = reason("note_proxy_moved", name=proxy.name)
            detail = reason(
                "note_proxy_moved_detail",
                before=(proxy.exit.country if proxy.exit else None) or "?",
                after=(proxy.pending_exit.country if proxy.pending_exit else None) or "?",
                count=proxy.accounts,
            )
        found.append(
            TodoOut(
                id=f"proxy:{proxy.id}",
                kind="proxy",
                card=card,
                title=title,
                detail=detail,
                refs=TodoRefs(proxy_id=proxy.id),
                action="change_proxy",
            )
        )
    return found + [entry for _, entry in sorted(ending, key=lambda one: one[0])]


def _accounts(session: Session, ctx: WorkspaceContext, now: datetime) -> list[TodoOut]:
    rows = accounts.list_accounts(session, ctx)
    ending = _expiring(rows, now) if "accounts.manage" in workspace.permissions_of(ctx) else []
    return _sign_ins(session, ctx, rows) + ending


def _sign_ins(session: Session, ctx: WorkspaceContext, rows: Sequence[AccountOut]) -> list[TodoOut]:
    return [
        TodoOut(
            id=f"sign_in:{login.account_id}",
            kind="sign_in",
            card=accounts.cards.signed_out(accounts.get(session, ctx, login.account_id)),
            title=reason("note_sign_in_needed", name=account.name),
            detail=login.status_reason if _says_more(login.status_reason) else None,
            refs=TodoRefs(account_id=login.account_id, device_id=account.device_id),
            provider=login.provider,
            action="relogin",
        )
        for account in rows
        for login in account.logins
        if login.status == AccountStatus.NEEDS_LOGIN and not _moved_away(login.status_reason)
    ]


def _moved_away(why: Reason | None) -> bool:
    """It is signed in on another computer now or on its way there, as its owner wanted: that is told by the
    move itself (``_moves``)."""
    return why is not None and why.code in ("signed_in_elsewhere", "moving_away", "moving_back")


def _says_more(why: Reason | None) -> bool:
    return why is not None and why.code != "needs_login"


def _expiring(rows: Sequence[AccountOut], now: datetime) -> list[TodoOut]:
    found = []
    for account in rows:
        days = _days_left(account.expires_on, now)
        if days is None or account.status == AccountStatus.PAUSED:
            continue
        refs = TodoRefs(account_id=account.id)
        card = _ends_card("account", account.name, days, provider=account.provider, color=account.color)
        entry = _expires(f"expiring:{account.id}", account.name, days, refs, card, account.provider)
        found.append((days, entry))
    return [entry for _, entry in sorted(found, key=lambda one: one[0])]


def _moves(session: Session, ctx: WorkspaceContext, _now: datetime) -> list[TodoOut]:
    """Sign-ins on their way to another computer: only their owner can say whether they have arrived."""
    found = []
    for move in transfer.open_moves(session, ctx):
        going = [item for item in move.items if item.state != "failed"]  # those have stayed
        if not going:
            continue
        first, several, gone = going[0], len(going) > 1, move.state == "away"
        until = move.use_until.isoformat()
        if not gone:
            detail, line = reason("todo_moving_ends"), reason("line_moving")
        elif all(item.taken for item in going):
            detail, line = reason("todo_moved_works"), reason("line_moved_works")
        elif move.may_come_back:
            detail, line = reason("todo_moved_back"), reason("line_moved_back")
        else:
            detail, line = reason("todo_moved_until", until=until), reason("line_moved", until=until)
        names = [item.name for item in going]
        found.append(
            TodoOut(
                id=f"moved:{move.id}",
                kind="moved",
                card=Card(
                    kind="account",
                    name=" · ".join(names[:NAMES_SHOWN]) + (" …" if len(names) > NAMES_SHOWN else ""),
                    provider=None if several else first.provider,
                    line=line,
                    actions=[CardAction(do="finish_move")],
                ),
                title=_moving(gone, first.name, len(going)),
                detail=detail,
                refs=TodoRefs(move_id=move.id, account_id=None if several else first.account_id),
                provider=None if several else first.provider,
                action="finish_move",
                since=move.started_at,
            )
        )
    return found


def _moving(gone: bool, name: str, count: int) -> Reason:
    if count > 1:
        return reason("todo_moved_several" if gone else "todo_moving_several", count=count)
    return reason("todo_moved" if gone else "todo_moving", name=name)


def _seats(session: Session, ctx: WorkspaceContext, _now: datetime) -> list[TodoOut]:
    """Taken back here and still charged for over there. Nobody but a person can say that it is gone."""
    return [
        TodoOut(
            id=f"seat:{seat.id}",
            kind="seat",
            card=Card(
                kind="person",
                name=seat.person,
                provider=seat.provider,
                line=reason("line_seat_email", vendor=seat.vendor, email=seat.email)
                if seat.email
                else reason("line_seat", vendor=seat.vendor),
                actions=[*([CardAction(do="open_page")] if seat.url else []), CardAction(do="done")],
            ),
            title=reason("todo_seat", vendor=seat.vendor, person=seat.person, name=seat.name),
            detail=reason("todo_seat_email", email=seat.email) if seat.email else None,
            refs=TodoRefs(removal_id=seat.id),
            provider=seat.provider,
            action="done",
            url=seat.url,
            since=seat.since,
        )
        for seat in team.seats_to_remove(session, ctx)
    ]


def _days_left(ends: date | None, now: datetime) -> int | None:
    """``None`` while it is no matter yet; below zero when it is over."""
    days = (ends - now.date()).days if ends is not None else None
    return days if days is not None and days <= EXPIRES_WITHIN else None


def _expires(
    id: str, name: str, days: int, refs: TodoRefs, card: Card, provider: str | None = None
) -> TodoOut:
    return TodoOut(
        id=id,
        kind="expiring",
        card=card,
        title=_ends(name, days),
        refs=refs,
        provider=provider,
        action="look",
    )


def _ends_card(
    kind: Literal["account", "proxy"],
    name: str,
    days: int,
    *,
    provider: str | None = None,
    color: str | None = None,
) -> Card:
    look = CardAction(do="look")
    return Card(kind=kind, name=name, provider=provider, color=color, line=lines.ends(days), actions=[look])


def _ends(name: str, days: int) -> Reason:
    match days:
        case 0:
            return reason("todo_expires_today", name=name)
        case 1:
            return reason("todo_expires_tomorrow", name=name)
        case _ if days < 0:
            return reason("todo_expired", name=name)
        case _:
            return reason("todo_expires_in", name=name, days=days)


def _sync(session: Session, ctx: WorkspaceContext, _now: datetime) -> list[TodoOut]:
    """The list that is the same on several computers: what they do not agree on by themselves."""
    found = sync.waiting(session, ctx)
    said = [
        ("there", {"count": found.deleted_there}) if found.deleted_there else None,
        ("here", {"count": found.deleted_here}) if found.deleted_here else None,
        ("conflicts", {"count": found.conflicts}) if found.conflicts else None,
        ("stopped", {}) if found.stopped is not None else None,
    ]
    return [
        TodoOut(
            id=f"sync:{what}",
            kind="sync",
            card=Card(
                kind="computer",
                name=found.computer,
                line=reason(f"line_sync_{what}", **values),
                actions=[CardAction(do="look")],
            ),
            title=reason(f"todo_sync_{what}", **values),
            detail=found.stopped if what == "stopped" else None,
            refs=TodoRefs(),
            action="look",
        )
        for what, values in (one for one in said if one is not None)
    ]


_SOURCES: tuple[tuple[str, Source], ...] = (
    ("instances.use", _waiting),
    ("pools.manage", _switches),
    ("proxies.manage", _proxies),
    ("accounts.read", _moves),  # only their own
    ("accounts.use", _accounts),
    ("team.manage", _seats),
    ("accounts.export", _sync),
)
