"""Earlier conversations: title, folder and when, from the tools' own lists. Never their content.

All accounts of a tool share one history, so a conversation can go on with any of them. Which window
and account it had is known from the starts of our own windows; others came from outside.
"""

import uuid
from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta
from itertools import islice
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict, NotFound
from thingprism.integrations.providers.base import Conversation as Found
from thingprism.integrations.providers.base import OpenMode
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts.service import Account
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import actions, owning, windows
from .models import Conversation, ConversationMove, Instance, InstanceRun
from .reasons import reason
from .schemas import ConversationMoveOut, ConversationOut, InstanceCreate, ResumeIn, Service

SHOWN = 200
MOST = 5000
ASK_FOR = 100
KEEP = timedelta(days=180)
TOLD_FOR = timedelta(days=1)
"""How long the page says how a move to another computer ended."""


def listing(
    session: Session,
    ctx: WorkspaceContext,
    *,
    q: str = "",
    provider: str | None = None,
    device_id: uuid.UUID | None = None,
    limit: int = SHOWN,
) -> list[ConversationOut]:
    """Newest first, those that are theirs to see (``owning``). ``q``: words that are all in the title, the
    folder or the name of the account or the window. What was said is not searched: it is not here."""
    newest = select(Conversation).where(owning.visible(session, ctx))
    if provider is not None:
        newest = newest.where(Conversation.provider == provider)
    if device_id is not None:
        newest = newest.where(Conversation.device_id == device_id)
    newest = newest.order_by(Conversation.updated_at.desc(), Conversation.id)
    moves, words = _moves(session, ctx.workspace_id, utcnow()), q.casefold().split()
    if words:
        rows = list(islice(_with_words(session, ctx, newest, words), limit))
    else:
        rows = list(session.scalars(newest.limit(limit)))
        if len(rows) == limit:  # one that is being moved is followed, however old it is
            there = {row.id for row in rows}
            rows += [
                r for r in session.scalars(newest.where(Conversation.id.in_(moves))) if r.id not in there
            ]
    found = [ConversationOut.model_validate(row, from_attributes=True) for row in rows]
    return [each.model_copy(update={"move": moves.get(each.id)}) for each in found]


def _with_words(
    session: Session, ctx: WorkspaceContext, newest: Select[Conversation], words: Sequence[str]
) -> Iterator[Conversation]:
    """Compared here and not by the database: SQLite knows only the capitals of ASCII. Of a folder only its
    own name counts, or whoever looks for 「doc」 would find everything below ``Documents``."""
    accounts = session.execute(
        select(Account.id, Account.name).where(Account.workspace_id == ctx.workspace_id)
    )
    called = {number: name for number, name in accounts}
    windows_ = session.scalars(select(Instance).where(Instance.workspace_id == ctx.workspace_id)).all()
    owners = owning.owners_of(session, windows_)
    called |= {row.id: row.name for row in windows_ if owners[row.id] in (None, ctx.user.id)}
    for row in session.scalars(newest):
        names = [called.get(number, "") for number in (row.account_id, row.instance_id) if number]
        text = "\n".join([row.title, folder_name(row.project), *names]).casefold()
        if all(word in text for word in words):
            yield row


def folder_name(path: str) -> str:
    return path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def _moves(session: Session, workspace_id: uuid.UUID, now: datetime) -> dict[uuid.UUID, ConversationMoveOut]:
    """Those that go on or ended lately: the last attempt for each conversation."""
    lately = or_(ConversationMove.state == "running", ConversationMove.ended_at > now - TOLD_FOR)
    query = select(ConversationMove).where(ConversationMove.workspace_id == workspace_id, lately)
    rows = session.scalars(query.order_by(ConversationMove.started_at))
    return {row.conversation_id: move_out(row) for row in rows if row.conversation_id is not None}


def move_out(row: ConversationMove) -> ConversationMoveOut:
    return ConversationMoveOut.model_validate(row, from_attributes=True)


def on_its_way(session: Session, conversation_id: uuid.UUID) -> ConversationMove | None:
    """The move that goes on. Meanwhile nobody goes on with it here, and nobody else takes it along."""
    return session.scalars(
        select(ConversationMove).where(
            ConversationMove.conversation_id == conversation_id, ConversationMove.state == "running"
        )
    ).first()


def ask(session: Session, device_id: uuid.UUID) -> None:
    devices.send(session, device_id, Kind.CONVERSATIONS, {"limit": ASK_FOR}, None)


@devices.on_result(Kind.CONVERSATIONS)
def _listed(session: Session, device: Device, _ref: str | None, result: dict[str, Any]) -> None:
    items = result.get("conversations")
    if not isinstance(items, list):
        return
    known = {
        (row.provider, row.external_id): row
        for row in session.scalars(select(Conversation).where(Conversation.device_id == device.id))
    }
    for item in items:
        found = Found.model_validate(item)
        provider = str(item.get("provider", ""))[:40]
        row = known.get((provider, found.id))
        if row is None:
            row = Conversation(
                workspace_id=device.workspace_id,
                device_id=device.id,
                provider=provider,
                external_id=found.id,
                updated_at=found.updated_at,
            )
            session.add(row)
            known[(provider, found.id)] = row
        row.title, row.project, row.updated_at = found.title, found.project[:1024], found.updated_at
        row.began_at = found.began_at or row.began_at
        used = last_run(session, device.id, found.id)
        if used is not None:
            row.instance_id = used.instance_id
        # Whose it is, is settled by the window it began in. Going on with it elsewhere changes nothing.
        first = first_run(session, device.id, found.id) if row.account_id is None else None
        if first is not None and not owning.was_there_before(row, first):
            row.account_id = first.account_id


def _runs_with(device_id: uuid.UUID, conversation: str) -> Select[InstanceRun]:
    return (
        select(InstanceRun)
        .join(Instance, Instance.id == InstanceRun.instance_id)
        .where(InstanceRun.conversation_id == conversation, Instance.device_id == device_id)
        .limit(1)
    )


def first_run(session: Session, device_id: uuid.UUID, conversation: str) -> InstanceRun | None:
    return session.scalars(_runs_with(device_id, conversation).order_by(InstanceRun.started_at)).first()


def last_run(session: Session, device_id: uuid.UUID, conversation: str) -> InstanceRun | None:
    return session.scalars(
        _runs_with(device_id, conversation).order_by(InstanceRun.started_at.desc())
    ).first()


def get(session: Session, ctx: WorkspaceContext, conversation_id: uuid.UUID) -> Conversation:
    row = session.scalars(
        select(Conversation).where(Conversation.id == conversation_id, owning.visible(session, ctx))
    ).first()
    if row is None:
        raise NotFound("这个对话不存在", code="conversation_not_found")
    return row


def open_window(session: Session, row: Conversation) -> Instance | None:
    return session.scalars(
        select(Instance).where(
            Instance.device_id == row.device_id,
            Instance.conversation_id == row.external_id,
            Instance.state.in_(actions.OPEN),
        )
    ).first()


def resume(session: Session, ctx: WorkspaceContext, conversation_id: uuid.UUID, data: ResumeIn) -> uuid.UUID:
    """Go on with a conversation: in the window that has it open, in the one it belonged to, or in a new
    window for its folder. Returns the window."""
    row = get(session, ctx, conversation_id)
    if on_its_way(session, row.id) is not None:
        raise Conflict.because(reason("conversation_moving"))
    open_one = open_window(session, row)
    if open_one is not None:
        actions.focus(session, ctx, open_one.id)
        return open_one.id
    window = session.get(Instance, row.instance_id) if row.instance_id is not None else None
    if window is None or window.state not in windows.AT_REST:
        window = new_window(session, ctx, row, data)
    account_id = data.account_id
    actions.start(session, ctx, window.id, resume=row.external_id, account_id=account_id)
    return window.id


def new_window(session: Session, ctx: WorkspaceContext, row: Conversation, data: ResumeIn) -> Instance:
    last = last_run(session, row.device_id, row.external_id) if data.account_id is None else None
    service = Service.model_validate(last.service) if last is not None and last.service else None
    with_it: dict[str, Any] = {}
    if last is not None and service is not None:  # as it was: the same key or pool, and the same model
        with_it = {"account_id": last.account_id, **service.model_dump(exclude={"via"})}
    if not with_it.get("account_id") and not with_it.get("pool_id"):
        account_id = (
            data.account_id
            or _signed_in(session, row)
            or usual_account(session, ctx, row.provider, row.device_id)
        )
        if account_id is None:
            raise Conflict.because(reason("window_no_account"))
        with_it = {"account_id": account_id}
    modes: tuple[OpenMode, ...] = provider.open_modes if (provider := registry.get(row.provider)) else ()
    return windows.create(
        session,
        ctx,
        InstanceCreate(
            name=(row.title or folder_name(row.project) or "?")[:80],
            provider=row.provider,
            device_id=row.device_id,
            working_dir=row.project,
            open_mode=modes[-1] if modes else OpenMode.CLI,
            start=False,
            **with_it,
        ),
    )


def _signed_in(session: Session, row: Conversation) -> uuid.UUID | None:
    """The account it began with, unless that is an API key, which would need a model as well."""
    account = session.get(Account, row.account_id) if row.account_id is not None else None
    return account.id if account is not None and account.provider == row.provider else None


def usual_account(
    session: Session, ctx: WorkspaceContext, provider: str, device_id: uuid.UUID
) -> uuid.UUID | None:
    """An account of this tool that is signed in on this computer."""
    return session.scalars(
        select(Account.id)
        .where(
            Account.workspace_id == ctx.workspace_id,
            Account.provider == provider,
            Account.device_id == device_id,
            Account.draft.is_(False),
            or_(Account.owner_id.is_(None), Account.owner_id == ctx.user.id),
        )
        .order_by(Account.is_default.desc(), Account.last_used_at.desc().nulls_last())
        .limit(1)
    ).first()


def forget_old(session: Session, now: datetime) -> None:
    for row in session.scalars(select(Conversation).where(Conversation.updated_at < now - KEEP)).all():
        session.delete(row)
