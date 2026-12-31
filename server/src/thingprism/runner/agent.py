"""A runner's connection to one server: takes commands, gives answers, tells news.

Three things go on side by side, so that a long sign-in holds nothing up: asking for work, each
command on a thread of its own, and sending what is in the outbox. The connection may break at
any point. Commands are known by their id and done once; answers are repeated until they arrive.
"""

import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from typing import Any

from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason

from .host import Host
from .link import LinkError, ServerLink
from .outbox import Outbox
from .protocol import Ask, Command, CommandResult, Hello, Kind, RunState, Welcome
from .reasons import reason
from .this_computer import describe_os

log = logging.getLogger("thingprism.runner")
HELLO_EVERY_SECONDS = 300.0
LOOK_EVERY_SECONDS = 2.0
ASK_SECONDS = 20.0
REMEMBER = 1000


class Watch:
    """Looks at the windows of this computer and tells every agent what changed. One per host: a change
    is noticed once."""

    def __init__(self, host: Host, every: float = LOOK_EVERY_SECONDS) -> None:
        self._host = host
        self._every = every
        self._listeners: list[Callable[[list[RunState]], None]] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="windows", daemon=True)

    def listen(self, listener: Callable[[list[RunState]], None]) -> None:
        with self._lock:
            self._listeners.append(listener)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._host.end()

    def _run(self) -> None:
        try:
            self._host.begin()
        except Exception:
            log.exception("what the last run left open could not be ended")
        while not self._stop.wait(self._every):
            try:
                changes = self._host.look()
                self._host.stay_awake()
            except Exception:
                log.exception("looking at the windows failed")
                continue
            if changes:
                with self._lock:
                    listeners = list(self._listeners)
                for listener in listeners:
                    listener(changes)


class Agent:
    def __init__(
        self,
        link: ServerLink,
        host: Host,
        *,
        name: str,
        version: str,
        outbox: Outbox | None = None,
        addresses: Callable[[], list[dict[str, str]]] = list,
        told: Callable[[LinkError | None], None] = lambda _problem: None,
    ) -> None:
        """``told``: how the connection is, after every try; ``None`` when it works."""
        self.link = link
        self.host = host
        self.name = name
        self.version = version
        self.outbox = outbox or Outbox()
        self.session_id = uuid.uuid4()
        self._addresses = addresses
        self._told = told
        self._lock = threading.Lock()
        self._working: set[uuid.UUID] = set()
        self._done: deque[uuid.UUID] = deque(maxlen=REMEMBER)
        self.welcome: Welcome | None = None

    def run(self, stop: threading.Event) -> None:
        """Until told to stop. Trouble with the connection is waited out, never fatal."""
        sender = threading.Thread(target=self._send, args=(stop,), name=f"{self.name}-send", daemon=True)
        sender.start()
        wait, greeted = 1.0, 0.0
        while not stop.is_set():
            try:
                if self.welcome is None or time.monotonic() - greeted > HELLO_EVERY_SECONDS:
                    self.welcome = self.link.hello(self._hello())
                    greeted = time.monotonic()
                    self._told(None)
                with self._lock:
                    working = sorted(self._working)
                awake = self.host.awake
                work = self.link.ask(Ask(wait_seconds=ASK_SECONDS, working=working, awake=awake.state))
                wait = 1.0
                if work.keep_awake is not None and self.welcome is not None:
                    awake.want(str(self.welcome.device_id), work.keep_awake)
                for command in work.commands:
                    self._take(command)
                for number in work.not_understood:
                    why = reason("command_unknown")
                    self.outbox.answer(CommandResult(id=number, ok=False, reason=why))
            except LinkError as exc:
                log.log(logging.ERROR if exc.lasting else logging.INFO, "%s: %s", self.name, exc)
                self.welcome = None
                self._told(exc)
                stop.wait(300.0 if exc.lasting else wait)
                wait = min(wait * 2, 30.0)
            except Exception:
                log.exception("%s: unexpected error", self.name)
                stop.wait(wait)
                wait = min(wait * 2, 30.0)

    def _hello(self) -> Hello:
        return Hello(
            version=self.version,
            name=self.name[:80],
            os=describe_os(),
            session_id=self.session_id,
            clock=utcnow(),
            addresses=self._addresses(),
            runs=self.host.runs(),
        )

    def _take(self, command: Command) -> None:
        with self._lock:
            if command.id in self._working or command.id in self._done:
                return
            self._working.add(command.id)
        name = f"{command.kind}-{str(command.id)[-6:]}"
        threading.Thread(target=self._do, args=(command,), name=name, daemon=True).start()

    def _do(self, command: Command) -> None:
        told: list[bool] = []

        def reply(
            result: dict[str, Any], *, final: bool = True, ok: bool = True, reason: Reason | None = None
        ) -> None:
            if told:
                return  # after the last word
            if final:
                told.append(True)
            self.outbox.answer(CommandResult(id=command.id, final=final, ok=ok, result=result, reason=reason))

        if command.kind is Kind.SCREEN_OPEN:
            self._show(command, reply)
        else:
            self.host.handle(command, reply)
        if not told:
            reply({}, ok=False)

    def _show(self, command: Command, reply: Callable[..., None]) -> None:
        """The answer goes out first: the connection lasts for as long as somebody looks."""
        screen = self.host.screen(uuid.UUID(str(command.payload["run_id"])))
        if screen is None:
            why = reason("no_screen")
            reply({"ok": False}, ok=False, reason=why)
            return
        reply({"ok": True})
        number = uuid.UUID(str(command.payload["number"]))
        self.link.join(number, screen, watch=bool(command.payload.get("watch", True)))

    def _send(self, stop: threading.Event) -> None:
        wait = 0.5
        while not stop.is_set():
            self.outbox.wait(1.0)
            try:
                while (result := self.outbox.next_answer()) is not None:
                    self.link.answer(result)
                    self.outbox.answered(result)
                    if result.final:
                        with self._lock:
                            self._working.discard(result.id)
                            self._done.append(result.id)
                news = self.outbox.news()
                if news is not None:
                    self.link.happened(news)
                    self.outbox.told(news)
                wait = 0.5
            except LinkError:
                stop.wait(wait)
                wait = min(wait * 2, 30.0)
            except Exception:
                log.exception("%s: could not send", self.name)
                stop.wait(wait)
                wait = min(wait * 2, 30.0)
