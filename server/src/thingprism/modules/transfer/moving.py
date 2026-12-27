"""Taking sign-ins along: moved, never copied.

``start`` writes the file's content with a private key for every sign-in and locks it with the user's
password in the same moment. Only then the computers are asked for the sign-ins, sealed for the public
halves. So this server has nothing to open them with. On the other side the person types the password into
the server that takes the file in; it hands the keys on, sealed for the computer, and keeps none either.

A sign-in is set aside on its computer before it is sealed, and stays aside until the user says how it
went: it works over there (``arrived``: deleted here), or it was not needed (``back``). As long as the
file can be used, it cannot come back, or it would be in two places; that is what the date in the file is
for. When nobody says anything, it is deleted a day after that. A computer that is off is told when it is
on again, however long that takes.
"""

import base64
import binascii
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound
from thingprism.core.ids import uuid7
from thingprism.core.redact import hiding
from thingprism.core.schemas import Reason
from thingprism.core.trace import event, trace
from thingprism.integrations import bundle
from thingprism.integrations.providers.base import LoginMethod
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountStatus
from thingprism.modules.devices import service as devices
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.moving import about
from thingprism.runner.protocol import Kind
from thingprism.runner.sealing import seal

from . import collecting
from .content import SealedSignIn
from .models import SignInMove, SignInMoveItem
from .reasons import reason, said_plainly
from .schemas import MoveItemOut, MoveOut, TransferMove

USE_FOR = timedelta(days=6)
KEEP_FOR = timedelta(days=7)
"""What was set aside is deleted then. The last day is for putting it back when the file was not used."""
FETCH_WITHIN = timedelta(hours=1)
"""A file nobody fetched is given up, and the sign-ins return."""
OPEN = ("packing", "ready", "away")
FROM_HERE = ("packing", "ready")
"""Nothing has left yet."""


# ---------------------------------------------------------------- beginning


def start(session: Session, ctx: WorkspaceContext, box: SecretBox, data: TransferMove) -> SignInMove:
    """Raises when nothing can be moved, or when somebody else's computer would be asked."""
    identity.confirm_password(session, ctx.user.id, data.my_password.get_secret_value())
    password = data.password.get_secret_value()
    with (
        trace("account.move", "把登录搬到另一台电脑", workspace_id=ctx.workspace_id, lasting=True) as t,
        hiding(password, data.my_password.get_secret_value()),
        said_plainly(),
    ):
        t.step("collect", "收集账号、代理和号池")
        found, rows = collecting.collect(session, ctx, box, data.ids)
        moving = [(login, row) for login, row in rows if can_move(row)]
        if not moving:
            raise Conflict.because(reason("move_nothing"))
        _check(session, ctx, [row for _, row in moving])
        move = SignInMove(
            workspace_id=ctx.workspace_id,
            started_by=ctx.user.id,
            state="packing",
            use_until=utcnow() + USE_FOR,
            trace_id=t.id,
        )
        publics: list[bytes] = []
        for number, (login, row) in enumerate(moving, start=1):
            private, public = bundle.new_pair()
            login.sign_in = SealedSignIn(part=number, private=base64.b64encode(private).decode())
            publics.append(public)
            move.items.append(
                SignInMoveItem(
                    workspace_id=ctx.workspace_id,
                    number=number,
                    account_id=row.id,
                    name=row.name,
                    provider=row.provider,
                    device_id=row.device_id,
                )
            )
        found.made.sign_ins_until = move.use_until
        t.step("lock", "用密码加密")
        locked = bundle.lock(bundle.create(password), found.dump(), len(moving))
        move.locked = base64.b64encode(locked).decode()
        session.add(move)
        session.flush()
        collecting.record(session, ctx, found, sign_ins=[row.name for _, row in moving])
        t.step("ask", "请电脑收起登录并加密")
        for item, public in zip(move.items, publics, strict=True):
            _send(session, item, Kind.SIGN_IN_PACK, public=base64.b64encode(public).decode())
    return move


def can_move(row: accounts.Account) -> bool:
    found = registry.get(row.provider)
    return (
        found is not None
        and found.movable is not None
        and row.device_id is not None
        and row.status != AccountStatus.NEEDS_LOGIN
        and row.login_method not in (LoginMethod.EXISTING, LoginMethod.API_KEY)
    )


def _check(session: Session, ctx: WorkspaceContext, rows: Sequence[accounts.Account]) -> None:
    going = select(SignInMoveItem.account_id).join(SignInMove).where(SignInMove.state.in_(OPEN))
    away = set(session.scalars(going))
    for row in rows:
        if row.id in away:
            raise Conflict.because(reason("move_going_on", name=row.name))
        assert row.device_id is not None  # noqa: S101 - can_move
        device = devices.require_use(session, row.device_id, ctx.user.id, "manage")
        if not _own(device, ctx):
            raise Forbidden.because(reason("move_not_your_computer", name=row.name))
        devices.require_online(session, row.device_id)


def _own(device: devices.Device, ctx: WorkspaceContext) -> bool:
    """A sign-in goes only from and to a computer of the person themselves; the server's own counts as one
    for the owners, who are the only ones to move anything."""
    return device.owner_id is None or device.owner_id == ctx.user.id


def _send(session: Session, item: SignInMoveItem, kind: Kind, **more: Any) -> None:
    if item.device_id is None or item.account_id is None:
        return  # the computer was disconnected or the account removed, with all it had there
    payload = {"provider": item.provider, "account_id": str(item.account_id), **more}
    devices.send(session, item.device_id, kind, payload, str(item.id))


@devices.on_result(Kind.SIGN_IN_PACK)
def _packed(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    item = session.get(SignInMoveItem, uuid.UUID(ref)) if ref else None
    if item is None or item.state != "waiting":
        return
    move = session.get_one(SignInMove, item.move_id)
    sealed = str(result.get("sealed") or "")
    if result.get("ok") and sealed and move.state == "packing":
        item.state, item.sealed = "packed", sealed
    else:
        # Also when the move was given up meanwhile, or nobody knows how far the computer got.
        item.state = "failed"
        item.reason = Reason.model_validate(result["reason"]) if result.get("reason") else None
        _send(session, item, Kind.SIGN_IN_BACK)
    if move.state == "packing" and all(i.state != "waiting" for i in move.items):
        if any(i.state == "packed" for i in move.items):
            move.state = "ready"
        else:
            _end(session, move, "failed")
    session.flush()


# ---------------------------------------------------------------- how it goes on


def get(session: Session, ctx: WorkspaceContext, move_id: uuid.UUID) -> SignInMove:
    """Only who began it goes on with it."""
    row = session.get(SignInMove, move_id)
    if row is None or row.workspace_id != ctx.workspace_id or row.started_by != ctx.user.id:
        raise NotFound("没有这次搬家", code="move_gone")
    return row


def open_ones(session: Session, ctx: WorkspaceContext) -> list[MoveOut]:
    rows = session.scalars(
        select(SignInMove)
        .where(
            SignInMove.workspace_id == ctx.workspace_id,
            SignInMove.started_by == ctx.user.id,
            SignInMove.state.in_(OPEN),
        )
        .order_by(SignInMove.id)
    )
    return [out(r) for r in rows]


def out(move: SignInMove) -> MoveOut:
    return MoveOut(
        id=move.id,
        state=move.state,  # type: ignore[arg-type]
        started_at=move.created_at,
        use_until=move.use_until,
        kept_until=move.use_until + (KEEP_FOR - USE_FOR),
        may_come_back=may_come_back(move, utcnow()),
        items=[
            MoveItemOut(
                account_id=i.account_id,
                name=i.name,
                provider=i.provider,
                state=i.state,  # type: ignore[arg-type]
                reason=i.reason,
            )
            for i in move.items
        ],
        trace_id=move.trace_id,
    )


def may_come_back(move: SignInMove, now: datetime) -> bool:
    return move.state in FROM_HERE or (move.state == "away" and move.use_until <= now)


def fetch(session: Session, ctx: WorkspaceContext, move_id: uuid.UUID) -> bytes:
    """The file. From the first time on the sign-ins count as gone from here; it can be fetched again as
    long as it can be used, in case it was lost."""
    move = get(session, ctx, move_id)
    if move.state not in ("ready", "away") or move.use_until <= utcnow():
        raise Conflict.because(reason("move_not_ready"))
    if move.state == "ready":
        move.state = "away"
        why = reason("signed_in_elsewhere", date=utcnow().date().isoformat())
        for item in _packed_ones(move):
            row = _row(session, item)
            if row is not None:
                accounts.left(session, ctx, row, why, to="file")
    parts = [base64.b64decode(i.sealed) if i.state == "packed" else b"" for i in move.items]
    session.flush()
    return bundle.finish(base64.b64decode(move.locked), parts)


def arrived(session: Session, ctx: WorkspaceContext, move_id: uuid.UUID) -> MoveOut:
    """It works on the other computer: what was set aside here is deleted."""
    move = get(session, ctx, move_id)
    if move.state != "away":
        raise Conflict.because(reason("move_not_ready"))
    _delete_here(session, move)
    return out(move)


def _delete_here(session: Session, move: SignInMove) -> None:
    for item in _packed_ones(move):
        _send(session, item, Kind.SIGN_IN_DROP)
    _end(session, move, "arrived")


def back(session: Session, ctx: WorkspaceContext, move_id: uuid.UUID) -> MoveOut:
    """The sign-ins return to where they were: nothing has left yet, or the file is too old to be used."""
    move = get(session, ctx, move_id)
    if move.state not in OPEN:
        raise Conflict.because(reason("move_not_ready"))
    if not may_come_back(move, utcnow()):
        raise Conflict.because(reason("move_still_usable", date=move.use_until.date().isoformat()))
    _return(session, move)
    return out(move)


def _return(session: Session, move: SignInMove) -> None:
    for item in move.items:
        if item.state == "failed":
            continue
        _send(session, item, Kind.SIGN_IN_BACK)
        row = _row(session, item)
        if row is not None and move.state == "away" and row.status == AccountStatus.NEEDS_LOGIN:
            accounts.set_status(session, row, AccountStatus.OK)
    _end(session, move, "back")


def _end(session: Session, move: SignInMove, state: str) -> None:
    move.state, move.ended_at, move.locked = state, utcnow(), ""
    for item in move.items:
        item.sealed = ""
    failed = state == "failed"
    event(
        "account.move_end",
        "搬登录结束",
        state="failed" if failed else "ok",
        level="error" if failed else "info",
        reason=next((i.reason for i in move.items if i.reason), None),
        detail={"how": state},
        workspace_id=move.workspace_id,
        trace_id=move.trace_id,
    )
    session.flush()


def _packed_ones(move: SignInMove) -> list[SignInMoveItem]:
    return [i for i in move.items if i.state == "packed"]


def _row(session: Session, item: SignInMoveItem) -> accounts.Account | None:
    return session.get(accounts.Account, item.account_id) if item.account_id else None


# ---------------------------------------------------------------- what happens around it


@accounts.on_removed
def _account_removed(session: Session, row: accounts.Account) -> None:
    """Its directory goes, with what was set aside in it. A file that was not fetched yet goes, too."""
    moves = session.scalars(
        select(SignInMove)
        .join(SignInMoveItem)
        .where(SignInMoveItem.account_id == row.id, SignInMove.state.in_(FROM_HERE))
    )
    for move in moves.all():
        _return(session, move)


def tidy(session: Session, now: datetime) -> None:
    """Give up what nobody went on with, and forget what is over."""
    late = select(SignInMove).where(
        SignInMove.state.in_(FROM_HERE), SignInMove.created_at < now - FETCH_WITHIN
    )
    for move in session.scalars(late).all():
        _return(session, move)
    handed_over = select(SignInMove).where(
        SignInMove.state == "away", SignInMove.use_until < now - (KEEP_FOR - USE_FOR)
    )
    for move in session.scalars(handed_over).all():
        _delete_here(session, move)
    old = select(SignInMove).where(SignInMove.ended_at < now - timedelta(days=30))
    for move in session.scalars(old).all():
        session.delete(move)


# ---------------------------------------------------------------- on the computer it comes to


@dataclass(frozen=True, slots=True)
class Door:
    """A computer that is ready to take sign-ins in, and the keys it made for that, one for each. Only it
    has the other halves, in memory and for some minutes."""

    device_id: uuid.UUID
    keys: dict[uuid.UUID, bytes]


def open_door(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID | None, number: int
) -> Door | None:
    """Ask the member's own computer for keys. Commits. ``None``: it is somebody else's, or does not
    answer; then the accounts are signed in there by hand."""
    if device_id is None or not _own(devices.get(session, ctx.workspace_id, device_id), ctx):
        return None
    numbers = [str(uuid7()) for _ in range(number)]
    try:
        answer = devices.ask(session, device_id, Kind.SIGN_IN_KEY, {"numbers": numbers})
        keys = {uuid.UUID(n): base64.b64decode(answer["keys"][n], validate=True) for n in numbers}
    except (AppError, KeyError, TypeError, binascii.Error):
        return None
    return Door(device_id, keys)


def take_in(
    session: Session, box: SecretBox, door: Door, row: accounts.Account, sign_in: SealedSignIn, sealed: bytes
) -> bool:
    """Hand a sign-in to the computer the account is on now, with the key for it sealed to that computer:
    what waits in the database meanwhile can be opened by nobody else. The official program there says
    whether it takes the sign-in; until then the account waits."""
    found = registry.get(row.provider)
    if found is None or found.movable is None:
        return False
    spec = accounts.tool_spec(session, box, row.id).model_dump(mode="json")
    number, public = door.keys.popitem()
    private = base64.b64decode(sign_in.private, validate=True)
    payload = {
        **spec,
        "number": str(number),
        "key": base64.b64encode(seal(public, private, about(row.provider, row.id))).decode(),
        "sealed": base64.b64encode(sealed).decode(),
    }
    devices.send(session, door.device_id, Kind.SIGN_IN_UNPACK, payload, str(row.id))
    row.status_reason = reason("sign_in_arriving")
    return True


@devices.on_result(Kind.SIGN_IN_UNPACK)
def _unpacked(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    row = session.get(accounts.Account, uuid.UUID(ref)) if ref else None
    if row is None or row.status != AccountStatus.NEEDS_LOGIN:
        return  # removed, or signed in by hand meanwhile
    if result.get("ok"):
        accounts.signed_in_again(session, row, result.get("identity") or {})
        return
    row.status_reason = Reason.model_validate(result["reason"]) if result.get("reason") else None
    session.flush()
