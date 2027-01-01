"""What just happened in a workspace, told to the pages that are open right now.

One channel for everything that should appear without reloading: a window that waits, an account that
was switched, a request on its way through the gateway. A module defines its events as models and tells
them; the page listens for the kinds it needs (``apps/web/src/shared/live``).

    class WindowState(Live):
        kind: Literal["window.state"] = "window.state"
        window_id: uuid.UUID
        state: str

    live.tell(session, workspace_id, WindowState(window_id=id, state="busy"), permission="instances.read")

**After the commit.** What is told in a transaction leaves when that is committed, and never when it, or
the savepoint it was told in, is rolled back. A page that asks at once therefore reads the new state.

**A hint, not a record.** Events live in memory for two minutes and are gone after a restart. A page that
may have missed one is told so (``live.again``) and asks for everything once more. Nothing may depend on
an event having been seen, and no event carries a secret or a word of a conversation.

**From the first look on.** A page reads its lists and connects at the same time, and what changes in between
would reach nobody. So every answer about a workspace says where the channel was before it was read
(``PositionHeader``), and the page's first connection begins there.

**Who hears it** is said with every event: the permission it takes, and where it applies the one person
or the computer it is about.
"""

import asyncio
import contextlib
import secrets
import threading
import time
import uuid
from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import event as db_events
from sqlalchemy.orm import Session, SessionTransaction
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

KEEP_SECONDS = 120.0
KEEP_MOST = 5000
WAITING_MOST = 500
"""A page that is this far behind is better off asking for everything."""

_kinds: dict[str, type["Live"]] = {}


class Live(BaseModel):
    """One kind of event. Every subclass has its own ``kind``, ``<area>.<what>``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        field = cls.model_fields.get("kind")
        kind = field.default if field is not None else None
        if not isinstance(kind, str) or "." not in kind:
            raise TypeError(f"{cls.__name__}.kind needs a default like 'window.state'")
        known = _kinds.setdefault(kind, cls)
        if known.__qualname__ != cls.__qualname__ or known.__module__ != cls.__module__:
            raise TypeError(f"{kind!r} is already the kind of {known.__module__}.{known.__qualname__}")
        _kinds[kind] = cls


class Changed(Live):
    """Something in a list is new, different or gone: ask for the list again. Enough for most pages;
    ``what`` is the name of the area, as in the first part of its permission."""

    kind: Literal["list.changed"] = "list.changed"
    what: str
    id: uuid.UUID | None = None


class Again(Live):
    """Something may have been missed: ask for everything the page shows once more."""

    kind: Literal["live.again"] = "live.again"


def kinds() -> dict[str, type[Live]]:
    """Every kind there is, for the contract."""
    return dict(sorted(_kinds.items()))


@dataclass(frozen=True, slots=True)
class Told:
    """An event with who may hear it."""

    workspace_id: uuid.UUID
    event: Live
    permission: str | None
    """``None``: every member."""
    user_id: uuid.UUID | None = None
    """Only this person."""
    device_id: uuid.UUID | None = None
    """Only who may see this computer."""


@dataclass(frozen=True, slots=True)
class Sent:
    number: int
    at: float
    told: Told


# ---------------------------------------------------------------- telling


def tell(
    session: Session,
    workspace_id: uuid.UUID,
    event: Live,
    *,
    permission: str | None,
    user_id: uuid.UUID | None = None,
    device_id: uuid.UUID | None = None,
) -> None:
    """Tell it when the session's transaction is committed."""
    if not session.in_transaction():
        session.begin()  # so that a rollback before the first statement takes this back as well
    pending: list[_Pending] = session.info.setdefault(_PENDING, [])
    told = Told(workspace_id, event, permission, user_id, device_id)
    pending.append(_Pending(told, session.get_nested_transaction()))


def changed(
    session: Session,
    workspace_id: uuid.UUID,
    what: str,
    id: uuid.UUID | None = None,
    *,
    permission: str | None,
    user_id: uuid.UUID | None = None,
    device_id: uuid.UUID | None = None,
) -> None:
    """The short way for ``Changed``. The same change told twice in one transaction is told once."""
    event = Changed(what=what, id=id)
    told = Told(workspace_id, event, permission, user_id, device_id)
    if all(one.told != told for one in session.info.get(_PENDING, ())):
        tell(session, workspace_id, event, permission=permission, user_id=user_id, device_id=device_id)


def tell_now(
    workspace_id: uuid.UUID,
    event: Live,
    *,
    permission: str | None,
    user_id: uuid.UUID | None = None,
    device_id: uuid.UUID | None = None,
) -> None:
    """For what no transaction is about, such as a request that begins. Can be called from any thread."""
    channel.send(Told(workspace_id, event, permission, user_id, device_id))


_PENDING = "thingprism.live"


@dataclass(slots=True)
class _Pending:
    told: Told
    within: SessionTransaction | None
    """The savepoint it was told in; ``None`` is the transaction itself."""


@db_events.listens_for(Session, "after_commit")
def _committed(session: Session) -> None:
    pending: list[_Pending] | None = session.info.get(_PENDING)
    if not pending:
        return
    savepoint = session.get_nested_transaction()
    if savepoint is not None:  # only the savepoint is done: what was told in it now belongs to the outer one
        outer = savepoint.parent
        for one in pending:
            if one.within is savepoint:
                one.within = outer if outer is not None and outer.nested else None
        return
    del session.info[_PENDING]
    for one in pending:
        channel.send(one.told)


@db_events.listens_for(Session, "after_soft_rollback")
def _rolled_back(session: Session, previous: SessionTransaction) -> None:
    pending: list[_Pending] | None = session.info.get(_PENDING)
    if pending:
        session.info[_PENDING] = [p for p in pending if previous.nested and p.within is not previous]


@db_events.listens_for(Session, "after_transaction_end")
def _ended(session: Session, transaction: SessionTransaction) -> None:
    """A session that is closed without a commit has nothing to tell, and may be used again."""
    if transaction.parent is None:
        session.info.pop(_PENDING, None)


# ---------------------------------------------------------------- listening


@dataclass(eq=False, slots=True)
class Listener:
    """One open page. It belongs to the event loop it was made in."""

    workspace_id: uuid.UUID
    loop: asyncio.AbstractEventLoop
    since: str = ""
    """Everything after this ID comes through here."""
    waiting: deque[Sent] = field(default_factory=deque)
    again: bool = False
    """It missed something."""
    news: asyncio.Event = field(default_factory=asyncio.Event)

    def put(self, sent: Sent) -> None:
        if len(self.waiting) >= WAITING_MOST:
            self.waiting.clear()
            self.again = True
        self.waiting.append(sent)
        self.news.set()


@dataclass(frozen=True, slots=True)
class News:
    again: bool
    """Something was missed."""
    sent: list[Sent]
    upto: str
    """The page has heard everything up to this ID, also when nothing of it was for its workspace."""


class Channel:
    """The events of this process, which is the only one (``core.lease``)."""

    def __init__(self) -> None:
        self._start = secrets.token_hex(4)
        self._number = 0
        self._kept: deque[Sent] = deque()
        self._forgotten = 0
        """The highest number that is no longer kept."""
        self._listeners: set[Listener] = set()
        self._lock = threading.Lock()

    def send(self, told: Told) -> None:
        with self._lock:
            self._number += 1
            sent = Sent(self._number, time.monotonic(), told)
            self._kept.append(sent)
            while len(self._kept) > KEEP_MOST or sent.at - self._kept[0].at > KEEP_SECONDS:
                self._forgotten = self._kept.popleft().number
            for listener in list(self._listeners):
                if listener.workspace_id != told.workspace_id:
                    continue
                try:
                    listener.loop.call_soon_threadsafe(listener.put, sent)
                except RuntimeError:  # its loop is closed, so nobody is there any more
                    self._listeners.discard(listener)

    @contextlib.asynccontextmanager
    async def listen(self, workspace_id: uuid.UUID, after: str | None = None) -> AsyncIterator[Listener]:
        """``after``: the ID the page heard last, when it comes back."""
        listener = Listener(workspace_id, asyncio.get_running_loop())
        with self._lock:
            last = self._read(after)
            listener.since = f"{self._start}.{self._number}"
            if last is None:
                listener.again = after is not None
            else:
                listener.since = f"{self._start}.{last}"
                listener.waiting.extend(
                    s for s in self._kept if s.number > last and s.told.workspace_id == workspace_id
                )
            if listener.again or listener.waiting:
                listener.news.set()
            self._listeners.add(listener)
        try:
            yield listener
        finally:
            with self._lock:
                self._listeners.discard(listener)

    async def next(self, listener: Listener, seconds: float) -> News:
        """What is new for the listener; nothing after ``seconds``."""
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(seconds):
                await listener.news.wait()
        with self._lock:
            upto = f"{self._start}.{self._number}"
        # What was sent until now is already on its way into this loop: let it arrive.
        await asyncio.sleep(0)
        listener.news.clear()
        news = News(listener.again, list(listener.waiting), upto)
        listener.waiting.clear()
        listener.again = False
        return news

    def position(self) -> str:
        """Where it is now: who listens ``after`` this hears everything that comes."""
        with self._lock:
            return f"{self._start}.{self._number}"

    def id_of(self, sent: Sent) -> str:
        return f"{self._start}.{sent.number}"

    def _read(self, after: str | None) -> int | None:
        """The number, when everything after it is still kept."""
        start, _, number = (after or "").partition(".")
        if start != self._start or not number.isdecimal() or len(number) > 18:
            return None
        return int(number) if self._forgotten <= int(number) <= self._number else None


channel = Channel()


# ---------------------------------------------------------------- before the page listens

POSITION_HEADER = "X-ThingPrism-Live"
_ABOUT_WORKSPACES = "/api/workspaces"


class PositionHeader:
    """What a page reads says how far the channel was when it was asked for. Only to who may read it: the
    number tells how much happens here."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "GET"
            or not scope["path"].startswith(_ABOUT_WORKSPACES)
        ):
            await self.app(scope, receive, send)
            return
        before = channel.position()

        async def send_with_position(message: Message) -> None:
            if message["type"] == "http.response.start" and message["status"] == 200:
                MutableHeaders(scope=message).append(POSITION_HEADER, before)
            await send(message)

        await self.app(scope, receive, send_with_position)
