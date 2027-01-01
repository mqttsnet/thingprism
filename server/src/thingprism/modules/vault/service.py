"""Boxes and the computers that share them.

The server compares numbers and counts bytes; it never looks into a box and cannot. A new box takes the
place of the old one only when it was made from it (``write``), so two computers cannot undo each other's
changes unseen: the second one has to fetch, merge and try again.
"""

import base64
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core import channel
from thingprism.core.bell import Bell
from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import collided, utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound, Unauthorized
from thingprism.core.security import new_token, token_digest
from thingprism.integrations.sync.boxes import MAX_COMPUTERS
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import UserOut
from thingprism.runner import joining, keeping
from thingprism.runner.keeping import MOVED_ON, NOT_ALLOWED

from .models import SyncComputer, SyncPairing, SyncVault
from .reasons import reason
from .schemas import VaultLink, VaultLinkState, VaultOut, VaultStorage

GOOD_FOR = timedelta(minutes=10)
SEEN_EVERY = timedelta(minutes=1)
CHANNEL = "runner"
"""As ``runner.link.HttpLink`` makes it from the token."""

bell = Bell()
"""Rings for a person when their box was replaced."""


# ------------------------------------------------------------------ the page


def own(session: Session, user: UserOut) -> VaultOut:
    vault = session.get(SyncVault, user.id)
    return VaultOut(
        allowed=identity.sync_allowed(session),
        computers=_count(session, user.id),
        size=vault.size if vault else 0,
        changed_at=vault.changed_at if vault else None,
    )


def begin_link(session: Session, user: UserOut, box: SecretBox, address: str) -> VaultLink:
    """A link the server makes, for the first computer or for one that has the recovery code. Whoever has it
    can fetch the box, and still not open it."""
    link = joining.JoinLink(address, joining.new_code(), sync=True)
    row = _pairing(session, box, user.id, None, joining.name_of(link.code), joining.answer_key(link.code))
    return VaultLink(id=row.id, link=link.page, app_link=link.app, expires_at=row.expires_at)


def link_state(session: Session, user: UserOut, pairing_id: uuid.UUID) -> VaultLinkState:
    row = session.get(SyncPairing, pairing_id)
    if row is None or row.user_id != user.id:
        return VaultLinkState(state="over")
    if row.used_at is not None:
        return VaultLinkState(state="used")
    return VaultLinkState(state="waiting" if row.expires_at > utcnow() else "over")


def erase(session: Session, user: UserOut) -> None:
    """The box and every computer's way to it. Their lists stay with them."""
    _hold(session, user.id)
    count = _count(session, user.id)
    session.execute(delete(SyncPairing).where(SyncPairing.user_id == user.id))
    session.execute(delete(SyncComputer).where(SyncComputer.user_id == user.id))
    session.execute(delete(SyncVault).where(SyncVault.user_id == user.id))
    bell.ring_after_commit(session, user.id)
    _note(session, "sync.erased", user.id, computers=count)


def allow(session: Session, actor: UserOut, allowed: bool) -> None:
    identity.allow_sync(session, actor, allowed)


def storage(session: Session) -> VaultStorage:
    people, size = session.execute(select(func.count(), func.coalesce(func.sum(SyncVault.size), 0))).one()
    return VaultStorage(allowed=identity.sync_allowed(session), people=people, size=int(size))


# ------------------------------------------------------------------ a new computer


def look(session: Session, box: SecretBox, data: keeping.VaultLook) -> joining.Sealed:
    row = _open(session, data)
    person = identity.users_by_id(session, [row.user_id])[row.user_id]
    about = keeping.VaultAbout(
        person=person.display_name or person.email,
        holds=session.get(SyncVault, row.user_id) is not None,
        asks_computer=row.made_by is not None,
    )
    return _sealed(box, row, about)


def join(session: Session, box: SecretBox, data: keeping.VaultJoin) -> joining.Sealed:
    row = _open(session, data)
    _hold(session, row.user_id)
    used = session.execute(
        update(SyncPairing)
        .where(SyncPairing.id == row.id, SyncPairing.used_at.is_(None))
        .values(used_at=utcnow())
        .returning(SyncPairing.id)
    )
    if used.first() is None:  # another computer was faster, at this very moment
        raise _gone()
    token = _add(session, box, row.user_id, data.computer_id)
    answer = _sealed(box, row, keeping.VaultToken(token=token))
    row.computer_id, row.key_sealed = data.computer_id, ""
    _note(session, "sync.computer_added", row.user_id)
    return answer


def _add(session: Session, box: SecretBox, user_id: uuid.UUID, computer_id: uuid.UUID) -> str:
    if _count(session, user_id) >= MAX_COMPUTERS:
        raise Conflict.because(reason("vault_full", limit=MAX_COMPUTERS))
    token = new_token()
    key = base64.b64encode(channel.key_from(token, CHANNEL)).decode()
    try:
        with session.begin_nested():
            session.add(
                SyncComputer(
                    id=computer_id,
                    user_id=user_id,
                    token_digest=token_digest(token),
                    channel_sealed=box.seal(key, context=_channel_context(computer_id)),
                )
            )
    except IntegrityError as exc:
        if not collided(exc):
            raise
        raise Conflict.because(reason("vault_number_taken")) from None
    return token


def _open(session: Session, data: keeping.VaultLook) -> SyncPairing:
    if data.version != keeping.VERSION:
        raise AppError.because(reason("server_older" if data.version > keeping.VERSION else "computer_older"))
    row = session.scalar(
        select(SyncPairing).where(
            SyncPairing.code_digest == data.pairing,
            SyncPairing.used_at.is_(None),
            SyncPairing.expires_at > utcnow(),
        )
    )
    if row is None or not identity.is_active(session, row.user_id):
        raise _gone()
    _require_allowed(session)
    return row


def _gone() -> NotFound:
    return NotFound.because(reason("vault_link_gone"))


def _pairing(
    session: Session, box: SecretBox, user_id: uuid.UUID, made_by: uuid.UUID | None, name: str, key: bytes
) -> SyncPairing:
    """One at a time for each computer, and one for the page: the one before is over."""
    _require_allowed(session)
    mine = SyncPairing.made_by.is_(None) if made_by is None else SyncPairing.made_by == made_by
    session.execute(delete(SyncPairing).where(SyncPairing.user_id == user_id, mine))
    row = SyncPairing(user_id=user_id, made_by=made_by, code_digest=name, expires_at=utcnow() + GOOD_FOR)
    row.key_sealed = ""
    session.add(row)
    session.flush()
    row.key_sealed = box.seal(base64.b64encode(key).decode(), context=_pairing_context(row))
    return row


def _sealed(
    box: SecretBox, row: SyncPairing, answer: keeping.VaultAbout | keeping.VaultToken
) -> joining.Sealed:
    try:
        key = base64.b64decode(box.open(row.key_sealed, context=_pairing_context(row)))
    except SecretUnreadable:  # the server's own key has changed since
        raise _gone() from None
    sealed = channel.seal(key, answer.model_dump_json().encode(), about=joining.ANSWER)
    return joining.Sealed(sealed=base64.b64encode(sealed).decode())


def _pairing_context(row: SyncPairing) -> str:
    return f"sync-pairing:{row.id}"


# ------------------------------------------------------------------ a computer that is known


def by_token(session: Session, token: str) -> SyncComputer | None:
    row = session.scalar(select(SyncComputer).where(SyncComputer.token_digest == token_digest(token)))
    return row if row is not None and identity.is_active(session, row.user_id) else None


def by_number(session: Session, computer_id: uuid.UUID) -> SyncComputer | None:
    row = session.get(SyncComputer, computer_id)
    return row if row is not None and identity.is_active(session, row.user_id) else None


def channel_key(session: Session, box: SecretBox, computer_id: uuid.UUID) -> bytes | None:
    """What messages of this computer are sealed with when they come without HTTPS."""
    sealed = session.scalar(select(SyncComputer.channel_sealed).where(SyncComputer.id == computer_id))
    try:
        return base64.b64decode(box.open(sealed, context=_channel_context(computer_id))) if sealed else None
    except SecretUnreadable:
        return None


def _channel_context(computer_id: uuid.UUID) -> str:
    return f"sync-channel:{computer_id}"


def stranger() -> Unauthorized:
    return Unauthorized("这台电脑已经不在同步里了", code="vault_stranger")


def read(session: Session, computer: SyncComputer, known: int) -> keeping.VaultKept:
    _require_allowed(session)
    now = utcnow()
    if computer.last_seen_at is None or computer.last_seen_at < now - SEEN_EVERY:
        computer.last_seen_at = now
    number = session.scalar(select(SyncVault.number).where(SyncVault.user_id == computer.user_id)) or 0
    if number in (0, known):
        return keeping.VaultKept(number=number)
    vault = session.get(SyncVault, computer.user_id, populate_existing=True)
    return keeping.VaultKept(number=vault.number, box=vault.box) if vault else keeping.VaultKept(number=0)


def write(session: Session, computer: SyncComputer, data: keeping.VaultWrite) -> None:
    _require_allowed(session)
    size = len(data.box) * 3 // 4 - data.box[-2:].count("=")
    values = {"number": data.number, "box": data.box, "size": size, "changed_at": utcnow()}
    if data.number <= data.after:
        raise _moved_on()
    if data.after and data.number > data.after + keeping.JUMP:
        raise Conflict.because(reason("vault_number_too_high"))
    if data.after == 0:
        try:
            with session.begin_nested():
                session.add(SyncVault(user_id=computer.user_id, **values))
        except IntegrityError as exc:
            if not collided(exc):
                raise
            raise _moved_on() from None
    else:
        replaced = session.execute(
            update(SyncVault)
            .where(SyncVault.user_id == computer.user_id, SyncVault.number == data.after)
            .values(**values)
            .returning(SyncVault.number)
        )
        if replaced.first() is None:
            raise _moved_on()
    bell.ring_after_commit(session, computer.user_id)


def _moved_on() -> Conflict:
    return Conflict.because(reason(MOVED_ON))


def invite(
    session: Session, box: SecretBox, computer: SyncComputer, data: keeping.VaultInvite
) -> keeping.VaultInvited:
    try:
        key = base64.b64decode(data.key, validate=True)
    except ValueError:
        raise _gone() from None
    row = _pairing(session, box, computer.user_id, computer.id, data.pairing, key)
    return keeping.VaultInvited(id=row.id, expires_at=row.expires_at)


def ask(session: Session, computer: SyncComputer, text: str | None) -> str | None:
    """The new computer's side of what it says to the one that made its link."""
    row = session.scalar(select(SyncPairing).where(SyncPairing.computer_id == computer.id))
    if row is None or row.expires_at <= utcnow():
        raise _gone()
    if text is not None:
        row.question = text
    return row.answer or None


def answer(session: Session, computer: SyncComputer, data: keeping.VaultLetterTo) -> str | None:
    row = session.get(SyncPairing, data.id)
    if row is None or row.made_by != computer.id or row.expires_at <= utcnow():
        raise _gone()
    if data.text is not None:
        row.answer = data.text
    return row.question or None


def again(
    session: Session, box: SecretBox, computer: SyncComputer, data: keeping.VaultAgain
) -> keeping.VaultToken:
    """The same computer under another number. ``replaces``: the old number and its token are over. Otherwise
    they go on being good: the one it was copied from may be using them."""
    user_id = computer.user_id
    _hold(session, user_id)
    if data.replaces:
        session.delete(computer)
        session.flush()
    return keeping.VaultToken(token=_add(session, box, user_id, data.computer_id))


def remove(session: Session, computer: SyncComputer, computer_id: uuid.UUID) -> None:
    """Another of the person's computers. Its token is worth nothing from now."""
    row = session.get(SyncComputer, computer_id)
    if row is None or row.user_id != computer.user_id:
        return  # it is gone already
    session.delete(row)
    bell.ring_after_commit(session, computer.user_id)
    _note(session, "sync.computer_removed", computer.user_id)


def leave(session: Session, computer: SyncComputer, *, erase: bool) -> None:
    user_id = computer.user_id
    _hold(session, user_id)
    if erase:
        if _count(session, user_id) > 1:
            raise Conflict.because(reason("vault_not_last"))
        session.execute(delete(SyncVault).where(SyncVault.user_id == user_id))
    session.delete(computer)
    _note(session, "sync.erased" if erase else "sync.computer_removed", user_id, computers=1)


def sweep(session: Session, now: datetime) -> None:
    session.execute(delete(SyncPairing).where(SyncPairing.expires_at < now - timedelta(hours=1)))


# ------------------------------------------------------------------ shared


def _require_allowed(session: Session) -> None:
    if not identity.sync_allowed(session):
        raise Forbidden.because(reason(NOT_ALLOWED))


def _count(session: Session, user_id: uuid.UUID) -> int:
    query = select(func.count()).select_from(SyncComputer).where(SyncComputer.user_id == user_id)
    return session.scalar(query) or 0


def _hold(session: Session, user_id: uuid.UUID) -> None:
    """Before the person's computers are counted: one after the other."""
    if not identity.hold_user(session, user_id):
        raise stranger()


def _note(session: Session, action: str, user_id: uuid.UUID, **details: object) -> None:
    person = identity.users_by_id(session, [user_id]).get(user_id)
    audit.record_security(
        session,
        action,
        user_id=user_id,
        email=person.email if person else "",
        actor_id=user_id,
        actor_name=person.display_name if person else "",
        details=dict(details),
    )
