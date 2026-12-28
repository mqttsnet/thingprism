"""Taking sign-ins along: moved, never copied.

``start`` writes the file's content with a private key for every sign-in and locks it with the user's
password in the same moment. Only then the computers are asked for the sign-ins, sealed for the public
halves, and forgets the private ones. On the other side the person types the password into
the server that takes the file in; it hands the keys on, sealed for the computer, and keeps none either.

A sign-in is set aside on its computer before it is sealed, and stays aside until the user says how it
went: it works over there (``arrived``: deleted here), or it was not needed (``back``). As long as the
file can be used, it cannot come back, or it would be in two places; that is what the date in the file is
for. When nobody says anything it stays aside, unusable, for as long as it takes: silence is no handover,
and nothing is deleted for it. A computer that is off is told when it is on again, however long that takes.

So nothing this server keeps or passes on can be opened by it, as long as it runs this program unchanged. It
is no protection from whoever changes it: the password and the keys go through its memory at the start and at
the import, and it could hand over a key of its own instead of the other computer's. The page says so before
a sign-in is moved over a server that is not the person's own computer.

This server takes a sign-in in once (``SignInTaken``), whoever brings the file and to whichever computer. It
cannot know what happens on another server: the same file brought to two of them would put the sign-in on
both, until the vendor ends one of the two. That is not prevented, and nothing may promise that it is.
"""

import base64
import binascii
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any

from sqlalchemy import delete, select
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

from . import collecting, watching
from .content import SealedSignIn
from .models import SignInMove, SignInMoveItem, SignInTaken
from .reasons import reason, said_plainly
from .schemas import MoveItemOut, MoveOut, TransferMove

USE_FOR = timedelta(days=6)
FETCH_WITHIN = timedelta(hours=1)
"""A file nobody fetched is given up, and the sign-ins return."""
OPEN = ("packing", "ready", "away")
FROM_HERE = ("packing", "ready")
"""Nothing has left yet."""
DECIDED = (Kind.SIGN_IN_BACK, Kind.SIGN_IN_DROP)
"""How it ends on the computer a sign-in is on."""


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
        # Nobody else begins with the same accounts until this is decided: two files would have one sign-in.
        ids = sorted(row.id for _, row in rows)
        session.execute(select(accounts.Account.id).where(accounts.Account.id.in_(ids)).with_for_update())
        _not_twice(session, [row for _, row in rows], FROM_HERE)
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
            _send(session, item, Kind.SIGN_IN_PACK, by=ctx.user.id, public=base64.b64encode(public).decode())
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
    _not_twice(session, rows, OPEN)
    for row in rows:
        assert row.device_id is not None  # noqa: S101 - can_move
        device = devices.require_use(session, row.device_id, ctx.user.id, "manage")
        if not _own(device, ctx):
            raise Forbidden.because(reason("move_not_your_computer", name=row.name))
        devices.require_online(session, row.device_id)


def _not_twice(session: Session, rows: Sequence[accounts.Account], states: Sequence[str]) -> None:
    going = select(SignInMoveItem.account_id).join(SignInMove).where(SignInMove.state.in_(states))
    away = set(session.scalars(going))
    for row in rows:
        if row.id in away:
            raise Conflict.because(reason("move_going_on", name=row.name))


def _own(device: devices.Device, ctx: WorkspaceContext) -> bool:
    """A sign-in goes only from and to a computer of the person themselves."""
    return devices.belongs_to(device, ctx.user)


def _send(
    session: Session, item: SignInMoveItem, kind: Kind, *, by: uuid.UUID | None = None, **more: Any
) -> None:
    if item.device_id is None or item.account_id is None:
        return  # the computer was disconnected or the account removed, with all it had there
    payload = {"provider": item.provider, "account_id": str(item.account_id), **more}
    devices.send(session, item.device_id, kind, payload, str(item.id), by=by)


@devices.on_result(Kind.SIGN_IN_PACK)
def _packed(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    item = session.get(SignInMoveItem, uuid.UUID(ref)) if ref else None
    if item is None or item.state != "waiting":
        return
    move = _locked(session, item.move_id)
    assert move is not None  # noqa: S101 - the item is part of it
    sealed = str(result.get("sealed") or "")
    if result.get("ok") and sealed and move.state == "packing":
        item.state, item.sealed = "packed", sealed
        row = _row(session, item)
        if row is not None:
            accounts.set_aside(session, row, reason("moving_away"))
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


def get(session: Session, ctx: WorkspaceContext, move_id: uuid.UUID, *, lock: bool = False) -> SignInMove:
    """Only who began it goes on with it, whatever role they have by now: it is their own sign-in. ``lock``:
    before deciding anything about it."""
    row = _locked(session, move_id) if lock else session.get(SignInMove, move_id)
    if row is None or row.workspace_id != ctx.workspace_id or row.started_by != ctx.user.id:
        raise NotFound("没有这次搬家", code="move_gone")
    return row


def _locked(session: Session, move_id: uuid.UUID) -> SignInMove | None:
    """As it is now, and nobody else changes it until the end of the transaction: fetching the file and
    taking the sign-ins back at once would otherwise both succeed."""
    return session.get(SignInMove, move_id, with_for_update=True, populate_existing=True)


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
    return [out(session, r) for r in rows]


def out(session: Session, move: SignInMove) -> MoveOut:
    return MoveOut(
        id=move.id,
        state=move.state,  # type: ignore[arg-type]
        started_at=move.created_at,
        use_until=move.use_until,
        may_come_back=may_come_back(move, utcnow()),
        items=[
            MoveItemOut(
                account_id=i.account_id,
                name=i.name,
                provider=i.provider,
                state=i.state,  # type: ignore[arg-type]
                reason=i.reason,
                taken=i.taken,
            )
            for i in move.items
        ],
        waiting=move.state in ("back", "arrived") and not _carried_out(session, move),
        trace_id=move.trace_id,
    )


def _carried_out(session: Session, move: SignInMove) -> bool:
    """Whether every computer has said that it did what was decided. That it is connected says nothing."""
    states = devices.last_states(session, [str(i.id) for i in move.items], DECIDED)
    return all(state == "done" for state in states.values())


def may_come_back(move: SignInMove, now: datetime) -> bool:
    if move.state != "away":
        return move.state in FROM_HERE
    return move.use_until <= now and any(not i.taken for i in _packed_ones(move))


def fetch(session: Session, ctx: WorkspaceContext, move_id: uuid.UUID) -> bytes:
    """The file. From the first time on the sign-ins count as gone from here; it can be fetched again as
    long as it can be used, in case it was lost."""
    move = get(session, ctx, move_id, lock=True)
    if move.state not in ("ready", "away") or move.use_until <= utcnow():
        raise Conflict.because(reason("move_not_ready"))
    if move.state == "ready":
        move.state = "away"
        why = reason("signed_in_elsewhere", date=utcnow().isoformat())
        for item in _packed_ones(move):
            row = _row(session, item)
            if row is not None:
                accounts.left(session, ctx, row, why, to="file")
    parts = [base64.b64decode(i.sealed) if i.state == "packed" else b"" for i in move.items]
    session.flush()
    return bundle.finish(base64.b64decode(move.locked), parts)


def arrived(session: Session, ctx: WorkspaceContext, move_id: uuid.UUID) -> MoveOut:
    """It works on the other computer: what was set aside here is deleted."""
    move = get(session, ctx, move_id, lock=True)
    if move.state != "away":
        raise Conflict.because(reason("move_not_ready"))
    for item in _packed_ones(move):
        _send(session, item, Kind.SIGN_IN_DROP)
    _end(session, move, "arrived")
    return out(session, move)


def back(session: Session, ctx: WorkspaceContext, move_id: uuid.UUID) -> MoveOut:
    """The sign-ins return to where they were: nothing has left yet, or the file is too old to be used. What
    this server has taken in from the file stays where it is now, and is deleted here."""
    move = get(session, ctx, move_id, lock=True)
    if move.state not in OPEN:
        raise Conflict.because(reason("move_not_ready"))
    if not may_come_back(move, utcnow()):
        raise Conflict.because(reason("move_still_usable", date=move.use_until.isoformat()))
    _return(session, move)
    return out(session, move)


def _return(session: Session, move: SignInMove) -> None:
    for item in move.items:
        if item.state == "failed":
            continue
        if item.taken:
            _send(session, item, Kind.SIGN_IN_DROP)
            continue
        _send(session, item, Kind.SIGN_IN_BACK)
        row = _row(session, item)
        if row is not None and row.status == AccountStatus.NEEDS_LOGIN:
            accounts.set_aside(session, row, reason("moving_back"))  # until its computer says that it is
    _end(session, move, "back")


@devices.on_result(Kind.SIGN_IN_BACK)
def _is_back(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    item = _heard(session, ref, Kind.SIGN_IN_BACK, result)
    row = _row(session, item) if item is not None else None
    if row is None or not _waits_to_return(row):
        return  # removed, or signed in anew meanwhile
    if result.get("ok"):
        accounts.set_status(session, row, AccountStatus.OK)
    elif result.get("reason"):
        row.status_reason = Reason.model_validate(result["reason"])
    session.flush()


@devices.on_result(Kind.SIGN_IN_DROP)
def _is_deleted(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    _heard(session, ref, Kind.SIGN_IN_DROP, result)


def _heard(session: Session, ref: str | None, kind: Kind, result: dict[str, Any]) -> SignInMoveItem | None:
    """What this answer is about. ``None``: nothing any more, or no computer has answered at all: a command
    is given up after some weeks, but the sign-in is still there, so it is asked once more."""
    item = session.get(SignInMoveItem, uuid.UUID(ref)) if ref else None
    if item is None:
        return None
    if (result.get("reason") or {}).get("code") == "device_silent":
        _send(session, item, kind)
        return None
    watching.answered(session, session.get_one(SignInMove, item.move_id))
    return item


def _waits_to_return(row: accounts.Account) -> bool:
    why = row.status_reason
    return row.status == AccountStatus.NEEDS_LOGIN and why is not None and why.code == "moving_back"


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
    """Take back what nobody fetched, and forget what is over. What was fetched waits for its owner's word."""
    late = select(SignInMove).where(
        SignInMove.state.in_(FROM_HERE), SignInMove.created_at < now - FETCH_WITHIN
    )
    for move in session.scalars(late.with_for_update(skip_locked=True)).all():
        _return(session, move)
    away = select(SignInMove).where(SignInMove.state == "away")
    for move in session.scalars(away.with_for_update(skip_locked=True)).all():
        if all(i.account_id is None for i in _packed_ones(move)):
            _end(session, move, "arrived")  # the accounts were removed, with all they had on their computers
    old = select(SignInMove).where(SignInMove.ended_at < now - timedelta(days=30))
    for move in session.scalars(old).all():
        if _carried_out(session, move):  # its computer may be off for long
            session.delete(move)
    # A file that is too old is refused for that.
    session.execute(delete(SignInTaken).where(SignInTaken.use_until < now))


# ---------------------------------------------------------------- on the computer it comes to


@dataclass(frozen=True, slots=True)
class Door:
    """A computer that is ready to take sign-ins in, and the keys it made for that, one for each. Only it
    has the other halves, in memory and for some minutes."""

    device_id: uuid.UUID
    keys: dict[uuid.UUID, bytes]
    by: uuid.UUID
    """Whose sign-ins they are."""


def open_door(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID | None, number: int
) -> Door | None:
    """Ask the member's own computer for keys. Commits. ``None``: it is somebody else's, or does not
    answer; then the accounts are signed in there by hand."""
    if device_id is None or not _own(devices.get(session, ctx.workspace_id, device_id), ctx):
        return None
    numbers = [str(uuid7()) for _ in range(number)]
    try:
        answer = devices.ask(session, device_id, Kind.SIGN_IN_KEY, {"numbers": numbers}, by=ctx.user.id)
        keys = {uuid.UUID(n): base64.b64decode(answer["keys"][n], validate=True) for n in numbers}
    except (AppError, KeyError, TypeError, binascii.Error):
        return None
    return Door(device_id, keys, ctx.user.id)


def _digest(sealed: bytes) -> str:
    return sha256(sealed).hexdigest()


def taken_in(session: Session, parts: Sequence[bytes]) -> set[bytes]:
    """Which of these sign-ins this server has taken in already, or is about to."""
    by_digest = {_digest(p): p for p in parts if p}
    known = select(SignInTaken.digest).where(SignInTaken.digest.in_(by_digest))
    return {by_digest[d] for d in session.scalars(known)}


def take_in(
    session: Session,
    box: SecretBox,
    door: Door,
    row: accounts.Account,
    sign_in: SealedSignIn,
    sealed: bytes,
    *,
    use_until: datetime,
) -> bool:
    """Hand a sign-in to the computer the account is on now, with the key for it sealed to that computer:
    what waits in the database meanwhile can be opened by nobody else. The official program there says
    whether it takes the sign-in; until then the account waits. Raises ``IntegrityError`` when somebody else
    is taking in the same one at this moment."""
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
    session.add(SignInTaken(digest=_digest(sealed), account_id=row.id, use_until=use_until))
    session.flush()
    devices.send(session, door.device_id, Kind.SIGN_IN_UNPACK, payload, str(row.id), by=door.by)
    row.status_reason = reason("sign_in_arriving")
    return True


@devices.on_result(Kind.SIGN_IN_UNPACK)
def _unpacked(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    if ref:
        _taken_or_not(session, uuid.UUID(ref), bool(result.get("ok")))
    row = session.get(accounts.Account, uuid.UUID(ref)) if ref else None
    if row is None or row.status != AccountStatus.NEEDS_LOGIN:
        return  # removed, or signed in by hand meanwhile
    if result.get("ok"):
        accounts.signed_in_again(session, row, result.get("identity") or {})
        return
    row.status_reason = Reason.model_validate(result["reason"]) if result.get("reason") else None
    session.flush()


def _taken_or_not(session: Session, account_id: uuid.UUID, ok: bool) -> None:
    """It is over there: the move it came from, if that began on this server, knows it from now on. Or it is
    not, whatever went wrong: then the file may be tried again."""
    notes = select(SignInTaken).where(SignInTaken.account_id == account_id, SignInTaken.arrived.is_(False))
    for note in session.scalars(notes).all():
        if not ok:
            session.delete(note)
            continue
        note.arrived = True
        going = select(SignInMoveItem).join(SignInMove).where(SignInMove.state == "away")
        for item in session.scalars(going.where(SignInMoveItem.state == "packed")):
            if _digest(base64.b64decode(item.sealed)) == note.digest:
                item.taken = True
    session.flush()
