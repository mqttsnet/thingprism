"""What the page of sync shows, and what somebody decides there.

Whatever is decided is done to this list at once and told to the others by the next exchange, so nobody
waits for the server.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, key_hint
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.core.redact import hiding
from thingprism.core.schemas import Reason
from thingprism.core.trace import trace
from thingprism.integrations.sync import book as books
from thingprism.integrations.sync import codes
from thingprism.integrations.sync.book import GONE, OTHER, Book, Record
from thingprism.integrations.sync.stamps import moment
from thingprism.integrations.web.addresses import AddressRule
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountStatus
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.joining import encrypted, written
from thingprism.runner.link import LinkError

from . import people, places, starting
from .bringing import bring_in, decide
from .exchanging import Trouble, computer_name, context_of, say_goodbye, why_not
from .kept import SECRETS, Round
from .keys import Here, load
from .reasons import reason
from .schemas import (
    SyncChoice,
    SyncComputerOut,
    SyncConflict,
    SyncInvitation,
    SyncInvitationState,
    SyncLeft,
    SyncLook,
    SyncMeeting,
    SyncOut,
    SyncQuestion,
    SyncStarted,
)
from .syncer import Syncer

WEIGHTY = ("note", "otp", "key", "endpoint")


_box: SecretBox | None = None


def configure(*, box: SecretBox) -> None:
    """Called once by the application, for those who ask without having it in hand (``modules/todo``)."""
    global _box
    _box = box


@dataclass(frozen=True, slots=True)
class Waiting:
    """What of the synced list waits for somebody's answer."""

    computer: str = ""
    """What this one is called."""
    deleted_there: int = 0
    deleted_here: int = 0
    conflicts: int = 0
    stopped: Reason | None = None
    """It goes on only when somebody does something."""


def waiting(session: Session, ctx: WorkspaceContext) -> Waiting:
    here = load(session, _box, ctx.workspace_id) if _box is not None else None
    if here is None or here.state not in ("on", "stopped"):
        return Waiting()
    kept = here.kept
    return Waiting(
        computer=computer_name(session, ctx.workspace_id),
        deleted_there=len(kept.held),
        deleted_here=len(kept.asking),
        conflicts=len(_conflicts(kept.book)),
        stopped=here.reason if here.state == "stopped" else None,
    )


# ------------------------------------------------------------------ what is shown


def show(session: Session, ctx: WorkspaceContext, syncer: Syncer) -> SyncOut:
    here = syncer.tools.load(ctx.workspace_id)
    if here is None:
        return SyncOut(state="off")
    kept, book = here.kept, here.kept.book
    is_open = here.keys.key is not None and here.state in ("on", "stopped")
    out = SyncOut(
        state=here.state,
        server=here.server,
        person=here.person,
        reason=here.reason,
        synced_at=here.synced_at,
        waiting=is_open and kept.behind,
    )
    if here.state == "choose":
        with syncer.tools.factory() as own:
            found = starting.meeting(own, syncer.tools, here)
        out.meeting = SyncMeeting(here=found.here, there=found.there, both=found.both)
    if not is_open:
        return out
    _, settings = people.settings(book)
    out.secrets, out.recovery_saved = bool(settings.get(SECRETS)), bool(settings.get(people.SAVED))
    known = people.computers(book)
    out.computers = [
        SyncComputerOut(id=c.id, name=c.name, is_this=c.id == here.computer_id, wrote_at=_time(c.wrote_at))
        for c in sorted(known.values(), key=lambda c: (c.id != here.computer_id, c.name))
    ]
    out.questions = _questions(session, ctx, here)
    out.conflicts = _conflicts(book)
    return out


def _time(seconds: float | None) -> datetime | None:
    try:
        return datetime.fromtimestamp(seconds, UTC) if seconds else None
    except (OverflowError, OSError, ValueError):  # the clock of that computer says something impossible
        return None


def _questions(session: Session, ctx: WorkspaceContext, here: Here) -> list[SyncQuestion]:
    kept, book = here.kept, here.kept.book
    names = {id.hex[-8:]: c.name for id, c in people.computers(book).items()}
    found: list[SyncQuestion] = []
    for where, waiting in (("there", kept.held), ("here", kept.asking)):
        for id, stamp in waiting.items():
            record = book.records.get(id)
            if record is None:
                continue
            rows = _rows(session, ctx, record, kept.here[id]) if id in kept.here and where == "there" else []
            first = rows[0] if rows else None
            found.append(
                SyncQuestion(
                    id=id,
                    name=first.name if first is not None else str(record.get("name") or ""),
                    where=where,  # type: ignore[arg-type]
                    since=_time(moment(stamp)) if stamp else None,
                    computer=names.get(stamp[-8:], ""),
                    signed_in=any(row.status != AccountStatus.NEEDS_LOGIN for row in rows),
                    note=bool(first is not None and first.note),
                    otp=bool(first is not None and first.otp_sealed),
                )
            )
    return sorted(found, key=lambda q: q.name)


def _rows(
    session: Session, ctx: WorkspaceContext, record: Record, local: uuid.UUID
) -> list[accounts.Account]:
    if record.kind == "account":
        return accounts.of_identity(session, ctx.workspace_id, local)
    row = session.get(accounts.Account, local) if record.kind == "login" else None
    return [row] if row is not None else []


def _conflicts(book: Book) -> list[SyncConflict]:
    found: list[SyncConflict] = []
    for kind in ("account", "login", "proxy"):
        for id, record in book.living(kind):
            for field in WEIGHTY:
                other = record.get(OTHER + field)
                if isinstance(other, dict) and other.get("v") is not None:
                    found.append(
                        SyncConflict(
                            id=id,
                            field=field,  # type: ignore[arg-type]
                            name=_name(book, record),
                            now=_plain(field, record.get(field)),
                            other=_plain(field, other["v"]),
                        )
                    )
    return found


def _name(book: Book, record: Record) -> str:
    if record.kind == "login":
        account = books.account_of(book, record)
        record = book.records[account] if account is not None else record
    endpoint = record.get("endpoint")
    fallback = endpoint.get("host") if isinstance(endpoint, dict) else ""
    return str(record.get("name") or fallback or "")


def _plain(field: str, value: Any) -> str | None:
    """What may be seen of it."""
    if field == "note":
        return str(value) if value else None
    if field == "key" and isinstance(value, dict):
        return key_hint(str(value.get("api_key") or ""))
    if field == "endpoint" and isinstance(value, dict):
        user = f"{value['username']}@" if value.get("username") else ""
        end = f" · {key_hint(str(value['password']))}" if value.get("password") else ""
        return f"{user}{value.get('host')}:{value.get('port')}{end}"
    return None


# ------------------------------------------------------------------ joining


def look(syncer: Syncer, link: str, addresses: AddressRule) -> SyncLook:
    found, about = starting.look(syncer.tools, link, addresses)
    return SyncLook(
        address=found.server,
        person=about.person,
        encrypted=encrypted(found.server),
        holds=about.holds,
        asks_computer=about.asks_computer,
    )


def start(
    session: Session, ctx: WorkspaceContext, syncer: Syncer, link: str, addresses: AddressRule
) -> str | None:
    """Returns the recovery code of a new list."""
    with trace("sync.start", "开始同步", workspace_id=ctx.workspace_id), syncer.alone(ctx.workspace_id):
        started = starting.start(syncer.tools, ctx, link, addresses)
    audit.record(session, ctx, "settings.sync_started")
    syncer.poke(ctx.workspace_id)
    return started.recovery_code


def enter_code(ctx: WorkspaceContext, syncer: Syncer, code: str) -> None:
    with (
        trace("sync.code", "用恢复码打开同步的内容", workspace_id=ctx.workspace_id),
        hiding(code),
        syncer.alone(ctx.workspace_id),
    ):
        starting.enter_code(syncer.tools, ctx.workspace_id, code)


def begin(session: Session, ctx: WorkspaceContext, syncer: Syncer, backup: Callable[[], object]) -> None:
    """The two lists become one. A backup is made before: it cannot be taken apart again."""
    here = syncer.tools.load(ctx.workspace_id)
    if here is None or here.state != "choose":
        raise Conflict.because(reason("sync_not_on"))
    with trace("sync.begin", "把两份名单合在一起", workspace_id=ctx.workspace_id) as t:
        if accounts.every_login(session, ctx):
            session.commit()
            t.step("backup", "先做一次备份")
            backup()
        t.step("exchange", "取回、合并、放回")
        syncer.exchange(ctx.workspace_id, first=True)
        now = syncer.tools.load(ctx.workspace_id)
        if now is not None and now.state != "on":
            raise AppError.because(now.reason or reason("server_silent"))
    syncer.poke(ctx.workspace_id)


def started(session: Session, ctx: WorkspaceContext, syncer: Syncer, code: str | None) -> SyncStarted:
    return SyncStarted(recovery_code=code, sync=show(session, ctx, syncer))


# ------------------------------------------------------------------ letting another one in


def invite(ctx: WorkspaceContext, syncer: Syncer) -> SyncInvitation:
    invitation = starting.invite(syncer.tools, ctx.workspace_id)
    syncer.remember(invitation)
    link = invitation.link
    return SyncInvitation(
        id=invitation.id,
        code=written(link.code),
        link=link.page,
        app_link=link.app,
        expires_at=invitation.expires_at,
    )


def invitation(ctx: WorkspaceContext, syncer: Syncer, id: uuid.UUID) -> SyncInvitationState:
    """Asked while the link is shown. Each time this computer looks whether somebody has come."""
    found = syncer.invitations.get(id)
    if found is None or found.workspace_id != ctx.workspace_id or found.expires_at <= datetime.now(UTC):
        return SyncInvitationState(state="over")
    with syncer.alone(ctx.workspace_id):
        joined = starting.answer(syncer.tools, found)
    here = syncer.tools.load(ctx.workspace_id)
    known = people.computers(here.kept.book) if here is not None else {}
    name = known[found.came].name if found.came is not None and found.came in known else ""
    return SyncInvitationState(state="joined" if joined else "waiting", computer=name)


# ------------------------------------------------------------------ what somebody decides


def _change(ctx: WorkspaceContext, syncer: Syncer, change: Callable[[Round, Here], None]) -> None:
    with syncer.tools.changing(ctx.workspace_id) as (session, here):
        if here.state != "on":
            raise Conflict.because(reason("sync_not_on"))
        round = Round.begin(session, context_of(session, here), syncer.tools.box, here.computer_id, here.kept)
        change(round, here)
        bring_in(round)
        round.end()
        here.kept.behind = True
        proxies = list(round.new_proxies)
    if proxies:
        syncer.tools.check_proxies(proxies)
    syncer.poke(ctx.workspace_id)


def answer(ctx: WorkspaceContext, syncer: Syncer, ids: list[uuid.UUID], *, keep: bool) -> None:
    _change(ctx, syncer, lambda round, _: decide(round, ids, away=not keep))


def choose(ctx: WorkspaceContext, syncer: Syncer, data: SyncChoice) -> None:
    def change(round: Round, _: Here) -> None:
        record = round.book.records.get(data.id)
        other = record.get(OTHER + data.field) if record is not None else None
        if record is None or not isinstance(other, dict):
            return  # somebody has decided it on another computer
        if data.other:
            round.put(data.id, record, data.field, other.get("v"))
        round.put(data.id, record, OTHER + data.field, None)

    _change(ctx, syncer, change)


def set_secrets(session: Session, ctx: WorkspaceContext, syncer: Syncer, on: bool) -> None:
    def change(round: Round, _: Here) -> None:
        id, settings = people.settings(round.book)
        round.put(id, settings, SECRETS, on)

    _change(ctx, syncer, change)
    audit.record(session, ctx, "settings.sync_secrets_on" if on else "settings.sync_secrets_off")


def new_recovery_code(session: Session, ctx: WorkspaceContext, syncer: Syncer) -> str:
    """The one before is worth nothing once the next box is there."""
    code = codes.new_code()
    with hiding(code):
        public = codes.public_of(codes.read_code(code) or "")
        _change(ctx, syncer, lambda round, _: people.set_recovery(round, public))
    audit.record(session, ctx, "settings.sync_recovery")
    return code


def recovery_is_saved(ctx: WorkspaceContext, syncer: Syncer) -> None:
    def change(round: Round, _: Here) -> None:
        id, settings = people.settings(round.book)
        round.put(id, settings, people.SAVED, True)

    _change(ctx, syncer, change)


def remove_computer(session: Session, ctx: WorkspaceContext, syncer: Syncer, id: uuid.UUID) -> None:
    """It gets nothing any more, and the others another key. What it has it keeps."""
    names: list[str] = []

    def change(round: Round, here: Here) -> None:
        if id == here.computer_id:
            raise Conflict.because(reason("sync_not_this_one"))
        known = people.computers(round.book).get(id)
        if known is None:
            raise NotFound.because(reason("sync_no_computer"))
        names.append(known.name)
        round.put(id, round.book.records[id], GONE, True)
        here.kept.to_remove.append(id)

    _change(ctx, syncer, change)
    audit.record(session, ctx, "settings.sync_computer_out", target_label=names[0])


def now(ctx: WorkspaceContext, syncer: Syncer) -> None:
    syncer.exchange(ctx.workspace_id)


def stop(session: Session, ctx: WorkspaceContext, syncer: Syncer, *, erase: bool) -> SyncLeft:
    """The list here stays as it is. ``erase``: what the server has goes too, if no other computer syncs."""
    told = True
    with syncer.alone(ctx.workspace_id):
        here = syncer.tools.load(ctx.workspace_id)
        if here is None:
            return SyncLeft(server_told=True)
        try:
            say_goodbye(syncer.tools, here, erase=erase)
        except LinkError as exc:
            if erase and not why_not(exc).ends:
                raise AppError.because(exc.why or why_not(exc).reason) from None
            told = why_not(exc).ends  # it does not know us any more: then there is nothing to tell
        except Trouble:
            told = False
        with syncer.tools.factory.begin() as own:
            starting.forget(own, ctx.workspace_id)
        places.leave(syncer.tools.folder, ctx.workspace_id)
    audit.record(session, ctx, "settings.sync_stopped")
    return SyncLeft(server_told=told)
