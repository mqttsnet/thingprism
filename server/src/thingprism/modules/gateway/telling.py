"""What open pages see of the applications while they work: who is asked, who takes over, when words begin
to come and when they end (``modules.activity``). Only what really happens is told, and nothing of what
is said.

An application may ask a hundred things a second; a page cannot show that and need not. Each one has
room for a few requests a second that are told step by step. The others only count: their tokens are part
of the next answer that is told, at the latest a second later, so the numbers are right all the same.
"""

import asyncio
import threading
import time
import uuid
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field

from thingprism.core import live
from thingprism.core.db import utcnow
from thingprism.core.schemas import TokenCount
from thingprism.modules.activity.schemas import (
    ActivitySource,
    AnswerEvent,
    FirstOutputEvent,
    RequestEvent,
    ReroutedEvent,
    SourceEvent,
    SourceState,
    Spent,
)

from .callers import Caller
from .reasons import reason

READ = "usage.read"
MANAGE = "gateway.manage"
A_SECOND = 10
"""Events of one application."""
OF_A_REQUEST = 3
"""It leaves, the first words come, it ends."""
SUMS = 3
"""Answers that are added up are told by account, for so many of them."""
FOR_REQUESTS = A_SECOND - SUMS - 1
"""What is left when room is kept for the sums, and for saying that it is busy or idle."""
SETTLES = 1.0
"""Seconds. What is added up is told after that long, and an application that has nothing to do for that
long is idle: between two questions of one task it is not."""
MINUTE = 60.0


@dataclass(slots=True)
class _Sum:
    """Answers that were not told one by one."""

    answers: int = 0
    tokens: TokenCount | None = None
    ok: bool = True

    def add(self, tokens: TokenCount | None, ok: bool) -> None:
        self.answers += 1
        self.ok = self.ok and ok
        self.tokens = _added(self.tokens, tokens)


def _added(a: TokenCount | None, b: TokenCount | None) -> TokenCount | None:
    """What is unknown stays out of the sum; only when nothing is known is the sum unknown."""
    if a is None or b is None:
        return a or b
    thought = None if a.reasoning is None and b.reasoning is None else (a.reasoning or 0) + (b.reasoning or 0)
    return TokenCount.of(
        input=a.input + b.input,
        cache_read=a.cache_read + b.cache_read,
        cache_write=a.cache_write + b.cache_write,
        output=a.output + b.output,
        reasoning=thought,
    )


def _few(waiting: dict[uuid.UUID, _Sum]) -> list[tuple[uuid.UUID | None, _Sum]]:
    """By account; when there are too many, the smaller ones together and without a name."""
    largest = sorted(waiting.items(), key=lambda item: item[1].answers, reverse=True)
    if len(largest) <= SUMS:
        return [*largest]
    rest = _Sum()
    for _, added in largest[SUMS - 1 :]:
        rest.answers += added.answers
        rest.ok = rest.ok and added.ok
        rest.tokens = _added(rest.tokens, added.tokens)
    return [*largest[: SUMS - 1], (None, rest)]


@dataclass(slots=True)
class _App:
    caller: Caller
    running: int = 0
    busy: bool = False
    """As the pages were told."""
    told: deque[float] = field(default_factory=deque)
    """When something was told in the last second."""
    waiting: dict[uuid.UUID, _Sum] = field(default_factory=lambda: defaultdict(_Sum))
    settles_at: float = 0.0
    """When ``_settle`` runs next. Long ago: the event loop that should have run it has ended (the door
    for the network was closed), so it is asked for again."""
    spent: deque[tuple[float, int]] = field(default_factory=deque)
    """Tokens of the last minute."""
    account_id: uuid.UUID | None = None
    """Where its last request went."""


class Telling:
    """One per process. Every method returns at once; they are called on the event loop."""

    def __init__(self) -> None:
        self._apps: dict[uuid.UUID, _App] = {}
        self._lock = threading.Lock()

    # -------------------------------------------------------------- what happens

    def begins(self, caller: Caller) -> bool:
        """A request has come in. Whether its steps are told."""
        with self._lock:
            app = self._apps.setdefault(caller.app_id, _App(caller))
            app.caller = caller  # its name or pool may have changed
            app.running += 1
            shown = self._has_room(app, OF_A_REQUEST)
            wakes, app.busy = not app.busy, True
        if wakes and caller.window_id is None:  # a window says itself what it does
            self._tell(caller, SourceEvent(source=self._source(caller, "busy")))
        return shown

    def asks(self, caller: Caller, request_id: uuid.UUID, account_id: uuid.UUID) -> None:
        self._uses(caller, account_id)
        self._tell(
            caller,
            RequestEvent(
                source_id=caller.source_id, request_id=request_id, account_id=account_id, at=utcnow()
            ),
        )

    def goes_on_with(
        self, caller: Caller, request_id: uuid.UUID, before: uuid.UUID, account_id: uuid.UUID, why: str
    ) -> None:
        """Rare, and what people want to see: told on top of the room that was taken for the request."""
        self._uses(caller, account_id)
        self._tell(
            caller,
            ReroutedEvent(
                source_id=caller.source_id,
                request_id=request_id,
                from_account_id=before,
                to_account_id=account_id,
                reason=reason(why),
                at=utcnow(),
            ),
        )

    def speaks(self, caller: Caller, request_id: uuid.UUID, account_id: uuid.UUID) -> None:
        self._tell(
            caller,
            FirstOutputEvent(
                source_id=caller.source_id, request_id=request_id, account_id=account_id, at=utcnow()
            ),
        )

    def ends(
        self,
        caller: Caller,
        request_id: uuid.UUID,
        account_id: uuid.UUID | None,
        tokens: TokenCount | None,
        *,
        ok: bool,
        shown: bool,
    ) -> None:
        """However it ended. ``account_id``: who was asked last; ``None``: nobody, so there is no answer."""
        with self._lock:
            app = self._apps.get(caller.app_id)
            if app is None:
                return  # disconnected meanwhile
            app.running = max(app.running - 1, 0)
            if tokens is not None:
                app.spent.append((time.monotonic(), tokens.total))
            if account_id is not None and not shown:
                app.waiting[account_id].add(tokens, ok)
            now = time.monotonic()
            if app.settles_at + SETTLES < now and (app.waiting or not app.running):
                app.settles_at = now + SETTLES
                asyncio.get_running_loop().call_later(SETTLES, self._settle, app.caller.app_id)
        if account_id is not None and shown:
            self._answer(caller, account_id, _Sum(1, tokens, ok), request_id)

    # -------------------------------------------------------------- what is so now

    def minute(self, app_id: uuid.UUID) -> list[Spent]:
        """From memory, so after a restart it takes a minute to be complete."""
        with self._lock:
            app = self._apps.get(app_id)
            if app is None:
                return []
            now = time.monotonic()
            limit = now - MINUTE
            while app.spent and app.spent[0][0] < limit:
                app.spent.popleft()
            sums = Counter[int]()
            for at, tokens in app.spent:
                sums[int(now - at)] += tokens
            return [Spent(ago=ago, tokens=sums[ago]) for ago in sorted(sums, reverse=True)]

    def account_of(self, app_id: uuid.UUID) -> uuid.UUID | None:
        """Which account it used last, also between two requests. From memory: not known after a restart."""
        with self._lock:
            app = self._apps.get(app_id)
            return app.account_id if app is not None else None

    def forget(self, app_id: uuid.UUID) -> None:
        """It is disconnected."""
        with self._lock:
            self._apps.pop(app_id, None)

    # -------------------------------------------------------------- inside

    def _uses(self, caller: Caller, account_id: uuid.UUID) -> None:
        with self._lock:
            self._apps.setdefault(caller.app_id, _App(caller)).account_id = account_id

    def _source(self, caller: Caller, state: SourceState) -> ActivitySource:
        return ActivitySource(
            id=caller.app_id,
            kind="app",
            name=caller.name,
            tool=caller.icon or None,
            account_id=self.account_of(caller.app_id),
            pool_id=caller.pool_id,
            state=state,
            minute=self.minute(caller.app_id),
        )

    def _has_room(self, app: _App, events: int) -> bool:
        """Takes the room if there is some. Call it with the lock held."""
        now = time.monotonic()
        while app.told and app.told[0] <= now - 1.0:
            app.told.popleft()
        if len(app.told) + events > FOR_REQUESTS:
            return False
        app.told.extend([now] * events)
        return True

    def _settle(self, app_id: uuid.UUID) -> None:
        """Tell what was added up, and that there is nothing to do any more if that is so."""
        with self._lock:
            app = self._apps.get(app_id)
            if app is None:
                return
            app.settles_at = 0.0
            waiting, app.waiting = dict(app.waiting), defaultdict(_Sum)
            rests = app.busy and not app.running
            if rests:
                app.busy = False
            caller = app.caller
        for account_id, added in _few(waiting):
            self._answer(caller, account_id, added, None)
        if rests and caller.window_id is None:
            self._tell(caller, SourceEvent(source=self._source(caller, "idle")))

    def _answer(
        self, caller: Caller, account_id: uuid.UUID | None, added: _Sum, request_id: uuid.UUID | None
    ) -> None:
        self._tell(
            caller,
            AnswerEvent(
                source_id=caller.source_id,
                request_id=request_id,
                account_id=account_id,
                tokens=added.tokens,
                answers=added.answers,
                ok=added.ok,
                at=utcnow(),
            ),
        )

    @staticmethod
    def _tell(caller: Caller, event: live.Live) -> None:
        hears = who_hears(caller.user_id, caller.by_admin)
        if caller.window_id is not None and caller.user_id is not None:
            hears = [(READ, caller.user_id)]  # a window with a key is for whoever has made it
        for permission, user_id in hears:
            live.tell_now(caller.workspace_id, event, permission=permission, user_id=user_id)


def who_hears(user_id: uuid.UUID | None, by_admin: bool) -> list[tuple[str, uuid.UUID | None]]:
    """The admins, and the member who has connected the application. Other members have their own."""
    return [(MANAGE, None)] if by_admin or user_id is None else [(MANAGE, None), (READ, user_id)]


TELLING = Telling()
