"""One exchange with the server: fetch the box, bring it in, put back what is new.

The server is believed in nothing. What it can do is refuse, be silent, or give an old box, and each of
these is met here: everything else fails to open. A box is written only when the one before was read, with
the number of that one, so of two computers that write at once the second reads again first.

What leaves is written down before it leaves, so that nothing is lost and nobody writes twice under one
mark, wherever the power goes off. Another key counts only once the box with it has arrived.
"""

import platform
import secrets
import uuid
from collections.abc import Callable, Collection, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx2
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict
from thingprism.core.schemas import Reason
from thingprism.core.trace import event
from thingprism.integrations.sync import boxes
from thingprism.integrations.sync.book import GONE, Book, BookRefused
from thingprism.integrations.sync.boxes import BoxRefused, Key
from thingprism.integrations.sync.stamps import Clock
from thingprism.modules.devices import service as devices
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.keeping import JUMP, MOVED_ON, NOT_ALLOWED, KeepingLink
from thingprism.runner.link import CERTIFICATE, STRANGER, LinkError

from . import people, places
from .bringing import bring_in
from .kept import Round, hold
from .keys import Here, b64, load, save, unb64
from .reasons import reason

TRIES = 5
"""Other computers may be faster this often in a row."""
MARKS = 20
BEGIN = 2**40
BUSY = "vault_busy"
OLD_BOXES = 3
"""After as many old boxes in a row it is no accident, and the page says so."""
PERMISSION = "accounts.export"
"""Who may hand out the list with its passwords."""


class Trouble(Conflict):
    """``ends``: it goes on only with a new link. Whoever pressed something reads the reason; in an exchange
    nobody waits, and it is written down."""

    def __init__(self, why: Reason, *, ends: bool = False) -> None:
        super().__init__(why.text, code=why.code, params=why.params)
        self.reason = why
        self.ends = ends


@dataclass(frozen=True, slots=True)
class Tools:
    """What an exchange needs from the application."""

    factory: sessionmaker[Session]
    box: SecretBox
    folder: Path
    """Where the database is."""
    check_proxies: Callable[[Collection[uuid.UUID]], None]
    transport: httpx2.BaseTransport | None = None

    def load(self, workspace_id: uuid.UUID) -> Here | None:
        with self.factory() as session:
            return load(session, self.box, workspace_id)

    @contextmanager
    def changing(self, workspace_id: uuid.UUID) -> Iterator[tuple[Session, Here]]:
        """What is kept, to be changed. Always as it is now: while an exchange waits for the server, somebody
        may have decided something. Raises ``Gone`` when it was switched off."""
        with self.factory.begin() as session:
            hold(session, workspace_id)
            here = load(session, self.box, workspace_id)
            if here is None:
                raise Gone
            yield session, here
            save(session, self.box, here)


class Gone(Conflict):
    """Somebody has switched it off meanwhile, here or in another window."""

    def __init__(self) -> None:
        why = reason("sync_not_on")
        super().__init__(why.text, code=why.code)


@dataclass(slots=True)
class _Fetched:
    number: int
    """Of the server's box, as it says. The next one is made from that; nothing else is believed of it."""
    labelled: int = 0
    """The number that is locked into the box."""
    book: Book | None = None
    """``None``: nothing new, or nothing that counts."""
    key: Key | None = None
    """The one the box was opened with."""
    given: Collection[uuid.UUID] = ()
    ours_goes_there: bool = False
    """What the server has is missing, old or broken, and this computer has all of it."""
    old: bool = False
    """It is one from before."""


# ------------------------------------------------------------------ all of it


def exchange(tools: Tools, workspace_id: uuid.UUID, *, first: bool = False) -> bool:
    """One at a time (``Syncer``). ``first``: the two lists have never met. Returns whether the box and the
    list are the same now; what is in the way is written down."""
    try:
        return _exchange(tools, workspace_id, first=first)
    except Gone:
        return False
    except LinkError as exc:
        _at_home(tools, workspace_id)
        if exc.code != BUSY:  # there were many changes; it goes on in a moment
            _in_the_way(tools, workspace_id, why_not(exc))
    except Trouble as exc:
        _in_the_way(tools, workspace_id, exc)
    return False


def _exchange(tools: Tools, workspace_id: uuid.UUID, *, first: bool) -> bool:
    _under_our_number(tools, workspace_id)
    for _ in range(TRIES):
        here = tools.load(workspace_id)
        if here is None or here.state != ("choose" if first else "on"):
            return False
        with closing(here.link(tools.transport)) as link:
            _tell_who_is_out(tools, here, link)
            fetched = _open(here, *link.read(here.kept.number))
            if fetched.book is not None and not _is_from_us(here, fetched.book):
                # Somebody writes under our number: a copy of this computer. One of the two takes another.
                _another_number(tools, here, replaces=False)
                continue
            outgoing = _bring_in(tools, workspace_id, fetched, first=first)
            first = False
            if outgoing is None:
                return True
            try:
                link.write(fetched.number, outgoing.number, outgoing.box)
            except LinkError as exc:
                if exc.code != MOVED_ON:
                    raise
                continue
            _arrived(tools, workspace_id, outgoing)
            return True
    here = tools.load(workspace_id)
    if here is not None and here.kept.old_boxes >= OLD_BOXES:
        raise Trouble(reason("sync_server_old"))
    return False  # the others are always faster; it is tried again after a while


def _at_home(tools: Tools, workspace_id: uuid.UUID) -> None:
    """Without the server. What was changed is written down now, with the time it has now: a change made on
    the way must not look later than one that somebody makes elsewhere before we are back."""
    try:
        with tools.changing(workspace_id) as (session, here):
            if here.state == "on":
                round = Round.begin(
                    session, context_of(session, here), tools.box, here.computer_id, here.kept
                )
                bring_in(round)
                round.end()
                here.kept.behind = here.kept.behind or bool(here.kept.unsent)
    except (Gone, Trouble):
        return


def why_not(exc: LinkError) -> Trouble:
    if exc.code == "vault_stranger":
        return Trouble(reason("sync_stranger"), ends=True)
    if exc.code == STRANGER:
        return Trouble(reason("join_stranger"))
    if exc.code == CERTIFICATE:
        return Trouble(reason("server_certificate"))
    if exc.code == NOT_ALLOWED and exc.why is not None:
        return Trouble(exc.why)
    return Trouble(reason("server_wrong" if exc.answered else "server_silent"))


def _in_the_way(tools: Tools, workspace_id: uuid.UUID, trouble: Trouble) -> None:
    try:
        with tools.changing(workspace_id) as (_, here):
            if here.reason == trouble.reason and not trouble.ends:
                return
            here.reason = trouble.reason
            if trouble.ends:
                here.state = "stopped"
                if trouble.reason.code == "sync_removed":
                    here.keys.secret = ""  # it is not ours to open any more
    except Gone:
        return
    event(
        "sync.trouble",
        "同步停了下来",
        level="warn",
        workspace_id=workspace_id,
        reason=trouble.reason,
        state="failed",
    )


# ------------------------------------------------------------------ one number, one computer


def _under_our_number(tools: Tools, workspace_id: uuid.UUID) -> None:
    here = tools.load(workspace_id)
    if here is None or here.state not in ("on", "choose"):
        return
    spot = places.where(tools.folder, workspace_id, here.kept)
    if spot != "here":
        _another_number(tools, here, replaces=spot == "restored")


def _another_number(tools: Tools, before: Here, *, replaces: bool) -> None:
    """``replaces``: the one before was this computer too, before a backup was put back."""
    number = uuid.uuid4()
    with closing(before.link(tools.transport)) as link:
        try:
            token = link.again(number, replaces=replaces)
        except LinkError as exc:
            if exc.code == "vault_stranger":
                raise Trouble(reason("sync_copied"), ends=True) from None
            if exc.why is not None and exc.code == "vault_full":
                raise Trouble(exc.why) from None
            raise
    private, public = boxes.new_pair()
    with tools.changing(before.workspace_id) as (session, here):
        here.computer_id = number
        here.keys.token, here.keys.private, here.keys.public = token, b64(private), b64(public)
        here.kept.marks, here.kept.behind = [], True
        here.kept.place = places.settle_here(tools.folder, here.workspace_id)
        round = Round.begin(session, context_of(session, here), tools.box, number, here.kept)
        if replaces and before.computer_id in round.book.records:
            round.put(before.computer_id, round.book.records[before.computer_id], GONE, True)
        people.add_computer(round, number, computer_name(session, here.workspace_id), public)
        round.end()
    event("sync.another_number", "这台电脑换了一个新的编号", workspace_id=before.workspace_id, state="ok")


def computer_name(session: Session, workspace_id: uuid.UUID) -> str:
    own = devices.local(session, workspace_id)
    name = own.name if own is not None else ""
    return name or platform.node().removesuffix(".local") or "computer"


def _is_from_us(here: Here, theirs: Book) -> bool:
    return people.is_from_us(theirs, here.kept.book, here.computer_id, here.kept.marks)


# ------------------------------------------------------------------ what the server gives


def _open(here: Here, number: int, box: bytes | None) -> _Fetched:
    """Changes nothing. Raises ``Trouble`` for what somebody has to know."""
    known_number = here.kept.number
    if box is None and number not in (0, known_number):
        raise Trouble(reason("server_wrong"))
    if box is None:
        return _Fetched(number, ours_goes_there=number == 0)
    broken = _Fetched(number, ours_goes_there=True)
    try:
        label = boxes.read_label(box)
        if label.vault != here.keys.vault:
            raise Trouble(reason("sync_other_vault"), ends=True)
        if known_number and number > known_number + JUMP:  # no honest server; it would use up the numbers
            raise Trouble(reason("server_wrong"))
        known, old = here.keys.key, label.number < known_number
        if known is not None and label.epoch < known.epoch:
            # From before somebody was removed, who has that key: it is not even looked at.
            return _Fetched(number, ours_goes_there=True, old=True)
        key = boxes.key_for(label, here.computer_id, unb64(here.keys.private), known)
        book = Book.load(boxes.open_box(label, key))
    except BoxRefused as exc:
        if exc.why == "not_for_us":
            raise Trouble(reason("sync_removed"), ends=True) from None
        if exc.why == "unproven":
            raise Trouble(reason("sync_key_unproven")) from None
        if exc.why == "newer":
            raise Trouble(reason("sync_newer")) from None
        _tell_it_is_broken(here)
        return broken
    except BookRefused as exc:
        if exc.why == "newer":
            raise Trouble(reason("sync_newer")) from None
        _tell_it_is_broken(here)
        return broken
    own = book.records.get(here.computer_id)
    if own is not None and own.gone:
        raise Trouble(reason("sync_removed"), ends=True)
    return _Fetched(number, label.number, book, key, list(label.given), ours_goes_there=old, old=old)


def _tell_it_is_broken(here: Here) -> None:
    """Somebody has damaged it, on the server or on the way. Every computer has all of it, and whatever
    another one had written there it writes again once it sees that it is missing."""
    event("sync.box_broken", "服务器上的内容坏了，会换成这台的", workspace_id=here.workspace_id, level="warn")


# ------------------------------------------------------------------ into the list, and out again


@dataclass(slots=True)
class _Outgoing:
    number: int
    box: bytes
    key: Key
    given: list[uuid.UUID]
    last: str
    """The latest stamp in it."""


def context_of(session: Session, here: Here) -> WorkspaceContext:
    ctx = workspace.member_context(session, here.workspace_id, here.user_id)
    if ctx is None or PERMISSION not in workspace.permissions_of(ctx):
        raise Trouble(reason("sync_not_owner"))
    return ctx


def _bring_in(tools: Tools, workspace_id: uuid.UUID, fetched: _Fetched, *, first: bool) -> _Outgoing | None:
    """In one transaction. Returns what has to be sent, if anything has."""
    trouble: Trouble | None = None
    outgoing: _Outgoing | None = None
    theirs = fetched.book
    with tools.changing(workspace_id) as (session, here):
        kept = here.kept
        if here.state != ("choose" if first else "on"):
            raise Gone
        if first and theirs is not None:
            kept.book = Book(salt=theirs.salt)
        if theirs is not None and fetched.key is not None and here.keys.vault is not None:
            here.keys.take(here.keys.vault, fetched.key)
            kept.given = list(fetched.given)
        kept.old_boxes = kept.old_boxes + 1 if fetched.old else 0
        round = Round.begin(session, context_of(session, here), tools.box, here.computer_id, kept)
        bring_in(round, theirs, first=first)
        name = computer_name(session, workspace_id)
        if here.computer_id in round.book.records:
            people.call_it(round, here.computer_id, name)
        else:
            people.add_computer(round, here.computer_id, name, unb64(here.keys.public))
        there = people.computers(round.book)
        kept.behind = (
            kept.behind
            or fetched.ours_goes_there
            or bool(round.unsent)
            or (theirs is not None and round.book != theirs)
            or set(kept.given) != set(there)
        )
        here.state = "on"
        if kept.behind:
            try:
                outgoing = _pack(here, round, fetched.number, there)
            except (BoxRefused, BookRefused):
                trouble = Trouble(reason("sync_too_large"))
        else:
            kept.number = max(kept.number, fetched.labelled)
            _all_is_well(here)
        round.end()
        checks = list(round.new_proxies)
    if checks:
        tools.check_proxies(checks)
    if trouble is not None:
        raise trouble
    if outgoing is not None:
        # The database knows of the mark by now; from here on the box may be on its way.
        places.remember(tools.folder, workspace_id, kept)
    return outgoing


def _pack(here: Here, round: Round, after: int, there: dict[uuid.UUID, people.Computer]) -> _Outgoing:
    kept = here.kept
    vault, key = here.keys.both
    if set(kept.given) - set(there):  # somebody has the key who is out
        round.book.earlier[key.epoch] = b64(key.successor)
        key = Key.new(key.epoch + 1)
    mark = secrets.token_hex(8)
    round.put(here.computer_id, round.book.records[here.computer_id], people.WROTE, mark)
    # A new list begins anywhere: two lists that both began with 1 could be taken for each other.
    number = max(kept.number, after) + 1 if kept.number or after else secrets.randbelow(BEGIN) + 1
    if after:
        number = min(number, after + JUMP)
    box = boxes.pack(
        round.book.checked(),
        vault=vault,
        number=number,
        key=key,
        computers={id: computer.public for id, computer in there.items()},
        recovery=people.recovery_of(round.book),
        earlier=people.earlier_of(round.book),
    )
    kept.marks = [*kept.marks, mark][-MARKS:]
    return _Outgoing(number, box, key, list(there), round.clock.last)


def _arrived(tools: Tools, workspace_id: uuid.UUID, sent: _Outgoing) -> None:
    with tools.changing(workspace_id) as (_, here):
        kept, records = here.kept, here.kept.book.records
        here.keys.take(here.keys.both[0], sent.key)
        kept.number, kept.given, kept.marks = sent.number, sent.given, kept.marks[-1:]
        # What somebody decided while it was on its way is not in it.
        late = ((r, name, before, records[r].fields.get(name)) for r, name, before in kept.unsent)
        kept.unsent = [(r, name, b) for r, name, b, now in late if now is not None and now.at > sent.last]
        kept.behind = bool(kept.unsent)
        _all_is_well(here)


def _all_is_well(here: Here) -> None:
    old = here.kept.old_boxes >= OLD_BOXES
    here.reason = reason("sync_server_old") if old else None
    here.synced_at = utcnow()


def _tell_who_is_out(tools: Tools, here: Here, link: KeepingLink) -> None:
    """First of all, so that they cannot write any more while the key is changed."""
    told = list(here.kept.to_remove)
    for id in told:
        link.remove(id)
    if told:
        with tools.changing(here.workspace_id) as (_, now):
            now.kept.to_remove = [id for id in now.kept.to_remove if id not in told]


# ------------------------------------------------------------------ going


def say_goodbye(tools: Tools, here: Here, *, erase: bool) -> None:
    """The others should see that this computer is out, and get another key for it. As far as the server can
    be reached: this computer goes in any case."""
    with closing(here.link(tools.transport)) as link:
        if not erase and here.keys.key is not None and here.state in ("on", "choose"):
            _write_ourselves_out(here, link)
        link.go(erase=erase)


def _write_ourselves_out(here: Here, link: KeepingLink) -> None:
    for _ in range(TRIES):
        number, box = link.read(0)
        book = _open(here, number, box).book
        if book is None or here.computer_id not in book.records:
            return
        vault, key = here.keys.both
        there = people.computers(book)
        book.records[here.computer_id].put(GONE, True, Clock(here.computer_id, book.last()).now())
        out = boxes.pack(
            book.checked(),
            vault=vault,
            number=number + 1,
            key=key,
            # Still for us as well: that is how the next one who writes sees that another key is needed.
            computers={id: computer.public for id, computer in there.items()},
            recovery=people.recovery_of(book),
            earlier=people.earlier_of(book),
        )
        try:
            link.write(number, number + 1, out)
            return
        except LinkError as exc:
            if exc.code != MOVED_ON:
                raise
