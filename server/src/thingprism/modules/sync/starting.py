"""How a computer comes to the list: as the first one, let in by another one, or with the recovery code.

**Let in by another computer.** That one makes the code in the link itself. The server hears only its
fingerprint, so what the two seal with the code it can neither read nor write. The new computer says which
public key is its own; the old one puts it into the book, writes a box that this key opens, and says how
that box is to be recognised. Then the new one takes it from the server and knows it for the right one. The
code proves who is who and locks nothing else: whoever finds it out later has nothing to open with it.
"""

import json
import secrets
import time
import uuid
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from thingprism.core import channel
from thingprism.core.errors import AppError, Conflict
from thingprism.core.redact import hiding
from thingprism.integrations.sync import boxes, codes
from thingprism.integrations.sync.book import GONE, Book, BookRefused
from thingprism.integrations.sync.boxes import BoxRefused, Key
from thingprism.integrations.web.addresses import AddressRule
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner import joining, keeping
from thingprism.runner.joining import JoinLink, JoinRefused
from thingprism.runner.link import STRANGER, LinkError

from . import listing, people, places
from .bringing import bring_in
from .exchanging import Tools, computer_name, context_of, exchange
from .kept import Kept, Round, hold
from .keys import Here, Keys, b64, save, unb64
from .models import SyncHere
from .noting import recognise
from .reasons import reason

ASK, ANSWER = "sync-ask", "sync-answer"
PATIENCE = 60.0
"""Seconds the new computer waits for the one that made its link."""
AGAIN = 0.7


class _Question(BaseModel):
    computer: uuid.UUID
    public: str = Field(pattern=r"^[A-Za-z0-9+/]{43}=$")
    name: str = Field(max_length=200)


class _Answer(BaseModel):
    vault: uuid.UUID
    epoch: int
    key: str
    """Its name (``boxes.Key.name``): enough to recognise the key, and not the key."""


# ------------------------------------------------------------------ where a link leads


def look(tools: Tools, text: str, addresses: AddressRule) -> tuple[JoinLink, keeping.VaultAbout]:
    """Raises ``AppError``. The link can still be used."""
    try:
        found = joining.read_link(text)
        if not found.sync:
            raise JoinRefused(reason("sync_wrong_link"))
        joining.check_way(found.server, addresses)
        return found, keeping.look(found, tools.transport)
    except JoinRefused as exc:
        raise AppError.because(exc.reason) from None


@dataclass(frozen=True, slots=True)
class Started:
    recovery_code: str | None = None
    """Of a new list. Shown now and never again."""


def start(tools: Tools, ctx: WorkspaceContext, text: str, addresses: AddressRule) -> Started:
    found, about = look(tools, text, addresses)
    before = tools.load(ctx.workspace_id)
    if before is not None and before.state not in ("stopped", "code") and not _shut_out(before):
        raise Conflict.because(reason("sync_on_already"))
    if before is not None and before.state == "code":
        _give_back(tools, before)
    number, (private, public) = uuid.uuid4(), boxes.new_pair()
    with hiding(found.code):
        try:
            token = keeping.join(found, number, tools.transport)
        except JoinRefused as exc:
            raise AppError.because(exc.reason) from None
        ours = before is not None and places.where(tools.folder, ctx.workspace_id, before.kept) != "elsewhere"
        keys = Keys(token=token, private=b64(private), public=b64(public))
        here = Here(
            workspace_id=ctx.workspace_id,
            user_id=ctx.user.id,
            server=found.server,
            person=about.person,
            computer_id=number,
            state="choose",
            reason=None,
            synced_at=None,
            keys=keys,
            kept=Kept(
                book=Book(salt=secrets.token_hex(16)),
                place=places.settle_here(tools.folder, ctx.workspace_id),
            ),
        )
        try:
            if _goes_on(tools, before, here, holds=about.holds, ours=ours):
                return Started()
            if about.asks_computer:
                _let_in(tools, here, found.code)
            elif about.holds:
                here.state = "code"
                _keep(tools, here)
            else:
                return Started(_first(tools, here))
        except (AppError, LinkError) as exc:
            _give_back(tools, here)
            if isinstance(exc, LinkError):
                raise AppError.because(exc.why or reason("sync_no_answer")) from None
            raise
    return Started()


def _shut_out(here: Here) -> bool:
    """The server does not know this computer any more, or is another one: without HTTPS nobody can prove
    which. It goes on asking, since it may be a fault that passes, but a new link counts."""
    return here.state == "on" and here.reason is not None and here.reason.code == STRANGER


def _keep(tools: Tools, here: Here) -> None:
    with tools.factory.begin() as session:
        save(session, tools.box, here)


def _give_back(tools: Tools, here: Here) -> None:
    """It came to nothing: the server should not count this computer."""
    places.leave(tools.folder, here.workspace_id)
    try:
        with closing(here.link(tools.transport)) as link:
            link.go(erase=False)
    except LinkError:
        pass


def _goes_on(tools: Tools, before: Here | None, here: Here, *, holds: bool, ours: bool) -> bool:
    """A computer the server had forgotten, or whose data was put back from a backup: it still has the key,
    and what was changed here since is not lost in a first meeting of two lists. One that was removed has a
    key that opens nothing any more, and comes in as a new one does. ``ours``: the number it had is not used
    by the computer it was copied from."""
    if before is None or before.keys.key is None or before.keys.vault is None:
        return False
    vault, key = before.keys.both
    if holds:
        with closing(here.link(tools.transport)) as link:
            _, box = link.read(0)
        try:
            label = boxes.read_label(box or b"")
            if label.vault != vault:
                return False
            if label.epoch > key.epoch:  # it was changed while this computer was away, but also for it
                key = boxes.key_for(label, before.computer_id, unb64(before.keys.private), key)
        except BoxRefused:
            return False
    here.keys.take(vault, key)
    kept = before.kept
    kept.place, kept.marks, kept.behind = here.kept.place, [], True
    here.kept, here.state = kept, "on"
    with tools.factory.begin() as session:
        round = Round.begin(session, context_of(session, here), tools.box, here.computer_id, kept)
        if ours and before.computer_id in round.book.records:
            round.put(before.computer_id, round.book.records[before.computer_id], GONE, True)
        name = computer_name(session, here.workspace_id)
        people.add_computer(round, here.computer_id, name, unb64(here.keys.public))
        round.end()
        save(session, tools.box, here)
    exchange(tools, here.workspace_id)
    return True


# ------------------------------------------------------------------ the first computer


def _first(tools: Tools, here: Here) -> str:
    """The list is there without the server: when that cannot be reached any more, it is sent later."""
    code = codes.new_code()
    with hiding(code):
        with tools.factory.begin() as session:
            round = Round.begin(session, context_of(session, here), tools.box, here.computer_id, here.kept)
            vault = people.new_vault(round, codes.public_of(codes.read_code(code) or ""))
            name = computer_name(session, here.workspace_id)
            people.add_computer(round, here.computer_id, name, unb64(here.keys.public))
            here.keys.take(vault, Key.new())
            here.kept.given, here.kept.behind, here.state = [here.computer_id], True, "on"
            bring_in(round, first=True)
            round.end()
            save(session, tools.box, here)
        exchange(tools, here.workspace_id)
    return code


# ------------------------------------------------------------------ let in by another computer


def _let_in(tools: Tools, here: Here, code: str) -> None:
    """The side of the new computer."""
    with tools.factory() as session:
        name = computer_name(session, here.workspace_id)
    question = _Question(computer=here.computer_id, public=here.keys.public, name=name)
    text: str | None = _seal(code, ASK, question)
    with closing(here.link(tools.transport)) as link:
        until = time.monotonic() + PATIENCE
        while (said := link.ask_for_key(text)) is None:
            text = None
            if time.monotonic() > until:
                raise AppError.because(reason("sync_no_answer"))
            time.sleep(AGAIN)
        _, box = link.read(0)
    answer = _unseal(code, ANSWER, said, _Answer)
    try:
        label = boxes.read_label(box or b"")
        key = boxes.key_for(label, here.computer_id, unb64(here.keys.private), None)
        if (label.vault, key.epoch, b64(key.name)) != (answer.vault, answer.epoch, answer.key):
            raise AppError.because(reason("sync_link_deceived"))
        _opened(tools, here, label, key)
    except (BoxRefused, BookRefused):
        raise AppError.because(reason("sync_link_deceived")) from None


def _opened(tools: Tools, here: Here, label: boxes.Label, key: Key) -> None:
    """It can be read. Nothing of it is in the list before the person has said yes."""
    here.kept.book = Book.load(boxes.open_box(label, key))
    here.keys.take(label.vault, key)
    here.state, here.reason = "choose", None
    _keep(tools, here)


@dataclass(slots=True)
class Invitation:
    """A link this computer has made. In memory only: it is good for ten minutes, and the code is known here
    and to whoever got the link."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    link: JoinLink
    expires_at: datetime
    came: uuid.UUID | None = None
    """The computer that was let in with it."""
    answer: str = ""


def invite(tools: Tools, workspace_id: uuid.UUID) -> Invitation:
    here = _on(tools, workspace_id)
    link = JoinLink(here.server, joining.new_code(), sync=True)
    with hiding(link.code), closing(here.link(tools.transport)) as way:
        made = _through(lambda: way.invite(link))
    return Invitation(made.id, workspace_id, link, made.expires_at)


def answer(tools: Tools, invitation: Invitation) -> bool:
    """The side of the old computer, asked again and again while the link is shown. Whether somebody has
    come."""
    here = _on(tools, invitation.workspace_id)
    code = invitation.link.code
    with hiding(code), closing(here.link(tools.transport)) as way:
        said = _through(lambda: way.hand_over(invitation.id, invitation.answer or None))
        if said is None or invitation.answer:
            return invitation.came is not None
        question = _unseal(code, ASK, said, _Question)
        if invitation.came is None:
            with tools.changing(invitation.workspace_id) as (session, now):
                round = Round.begin(session, context_of(session, now), tools.box, now.computer_id, now.kept)
                people.add_computer(round, question.computer, question.name, unb64(question.public))
                round.end()
            invitation.came = question.computer
        exchange(tools, invitation.workspace_id)
        here = _on(tools, invitation.workspace_id)
        if question.computer not in here.kept.given:  # the box is not there yet: next time
            return False
        vault, key = here.keys.both
        invitation.answer = _seal(code, ANSWER, _Answer(vault=vault, epoch=key.epoch, key=b64(key.name)))
        _through(lambda: way.hand_over(invitation.id, invitation.answer))
    return True


def _seal(code: str, purpose: str, said: BaseModel) -> str:
    return b64(channel.seal(channel.key_from(code, purpose), said.model_dump_json().encode(), about=purpose))


def _unseal[T: BaseModel](code: str, purpose: str, sealed: str, what: type[T]) -> T:
    """Only somebody who has the code can have written it."""
    try:
        said = channel.unseal(channel.key_from(code, purpose), unb64(sealed), about=purpose)
        return what.model_validate(json.loads(said))
    except (channel.NotForUs, ValueError, ValidationError):
        raise AppError.because(reason("sync_link_deceived")) from None


def _through[T](work: Callable[[], T]) -> T:
    try:
        return work()
    except LinkError as exc:
        raise AppError.because(exc.why or reason("server_silent")) from None


def _on(tools: Tools, workspace_id: uuid.UUID) -> Here:
    here = tools.load(workspace_id)
    if here is None or here.state != "on":
        raise Conflict.because(reason("sync_not_on"))
    return here


# ------------------------------------------------------------------ with the recovery code


def enter_code(tools: Tools, workspace_id: uuid.UUID, text: str) -> None:
    here = tools.load(workspace_id)
    if here is None or here.state != "code":
        raise Conflict.because(reason("sync_not_on"))
    code = codes.read_code(text)
    if code is None:
        raise AppError.because(reason("sync_code_wrong"))
    with hiding(code, text):
        with closing(here.link(tools.transport)) as link:
            _, box = _through(lambda: link.read(0))
        try:
            label = boxes.read_label(box or b"")
            _opened(tools, here, label, boxes.key_for_code(label, codes.private_of(code)))
        except (BoxRefused, BookRefused):
            raise AppError.because(reason("sync_code_wrong")) from None


# ------------------------------------------------------------------ before two lists become one


@dataclass(frozen=True, slots=True)
class Meeting:
    here: int
    """Accounts in this list."""
    there: int
    both: int


def meeting(session: Session, tools: Tools, here: Here) -> Meeting:
    """What would come of it. Changes nothing."""
    kept = here.kept.model_copy(deep=True)
    round = Round.begin(session, context_of(session, here), tools.box, here.computer_id, kept)
    things = listing.read(round)
    recognise(round, things, names=True)
    ours = [t for t in things if t.kind == "account"]
    there = {id for id, _ in round.book.living("account")}
    return Meeting(len(ours), len(there), len(there & kept.here.keys()))


def forget(session: Session, workspace_id: uuid.UUID) -> None:
    hold(session, workspace_id)
    row = session.get(SyncHere, workspace_id)
    if row is not None:
        session.delete(row)


__all__ = [
    "Invitation",
    "Meeting",
    "Started",
    "answer",
    "enter_code",
    "forget",
    "invite",
    "look",
    "meeting",
    "start",
]
