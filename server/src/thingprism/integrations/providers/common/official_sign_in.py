"""Signing in by running the vendor's own command and passing messages back and forth.

The official program opens the page, exchanges the code and stores the result in the account's
directory. This class only starts it there, notices the link and the code it prints, hands over
what the user pastes, and ends it when time is up. It never sees a token, and what the program
prints is kept for the log only (redacted by the caller).
"""

import contextlib
import re
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta

from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason

from ..base import (
    Identity,
    LoginMethod,
    SignInProgress,
    SignInRequest,
    SignInState,
    ToolCall,
    ToolFailed,
)
from ..reasons import reason
from . import callback as callbacks
from .run import Output, end_tree, spawn

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
URL = re.compile(r"https?://[^\s\"'<>]+")
CHECK_EVERY_SECONDS = 0.1


def plain(line: str) -> str:
    """A line without terminal colours and links."""
    return ANSI.sub("", line).strip()


class Progress:
    """The state of one sign-in, reported on every change and never changed again once it is over."""

    def __init__(self, request: SignInRequest) -> None:
        self._report = request.report
        self._lock = threading.Lock()
        self._now = SignInProgress(expires_at=utcnow() + timedelta(seconds=request.timeout))

    @property
    def now(self) -> SignInProgress:
        return self._now

    def change(self, **changes: object) -> SignInProgress:
        with self._lock:
            if self._now.over:
                return self._now
            self._now = self._now.model_copy(update=changes)
            now = self._now
        self._report(now)
        return now

    def failed(self, why: Reason) -> SignInProgress:
        return self.change(state=SignInState.FAILED, reason=why)

    def cancelled(self) -> SignInProgress:
        return self.change(state=SignInState.CANCELLED, reason=reason("sign_in_cancelled"))

    def finish(self, call: ToolCall, identity: Callable[[ToolCall], Identity | None]) -> SignInProgress:
        """The program says it is done: see who is signed in before believing it."""
        self.change(state=SignInState.CHECKING, reason=None)
        found = identity(call)
        if found is None:
            return self.failed(reason("sign_in_not_found", tool=call.tool))
        return self.change(state=SignInState.DONE, identity=found, reason=None)


def timed_out() -> Reason:
    return reason("sign_in_timeout")


@dataclass(frozen=True, slots=True, kw_only=True)
class Script:
    """How one vendor's command behaves for one method."""

    args: tuple[str, ...]
    is_link: Callable[[str], bool]
    """Whether an address it printed is the sign-in page (and not, say, a help page)."""
    user_code: re.Pattern[str] | None = None
    """For a device code: matches the code in a line of its own; group 1 is the code."""
    takes_code: Callable[[str], bool] | None = None
    """What a code shown on the page looks like, when the command reads one from its input."""
    secret_input: Callable[[ToolCall], str] | None = None
    """What to write to its input at once (an API key), so it never shows in the process list."""
    failure: Callable[[Sequence[str]], Reason | None] | None = None
    """Recognises known failures in what it printed."""
    settle_seconds: float = 0.0
    """How long to wait for a better link after a printed one that does not lead back here."""


class CommandSignIn:
    """One run of an official sign-in command. ``run`` blocks; ``paste`` and ``cancel`` may come from
    other threads at any time."""

    def __init__(
        self,
        request: SignInRequest,
        script: Script,
        identity: Callable[[ToolCall], Identity | None],
        *,
        open_link: bool,
        poll: Callable[["CommandSignIn"], None] | None = None,
    ) -> None:
        self._request = request
        self._script = script
        self._identity = identity
        self._open_link = open_link
        self._poll = poll
        """Called while waiting, for a link that arrives another way than printed."""
        self._cancelled = threading.Event()
        self._process: subprocess.Popen[bytes] | None = None
        self._output: Output | None = None
        self._callback: callbacks.Callback | None = None
        self._held: tuple[str, float] | None = None
        self._progress = Progress(request)

    @property
    def output(self) -> list[str]:
        return [plain(line) for line in self._output.lines] if self._output else []

    def run(self) -> SignInProgress:
        try:
            return self._run()
        except ToolFailed as exc:
            return self._progress.failed(exc.reason)
        finally:
            if self._process is not None:
                end_tree(self._process)
            if self._output is not None:
                self._output.join()

    def _run(self) -> SignInProgress:
        call, script = self._request.call, self._script
        self._progress.change()
        self._process = process = spawn(
            call.program, script.args, env=call.env, tool=call.tool, cwd=call.homes.used
        )
        self._output = Output(process, self._line)
        if script.secret_input is not None:
            self._write(script.secret_input(call) + "\n", close=True)
        deadline = time.monotonic() + self._request.timeout
        while process.poll() is None:
            if self._cancelled.is_set():
                return self._progress.cancelled()
            if time.monotonic() > deadline:
                return self._progress.failed(timed_out())
            if self._poll is not None:
                self._poll(self)
            if self._held is not None and time.monotonic() > self._held[1]:
                self.found_link(self._held[0])
            time.sleep(CHECK_EVERY_SECONDS)
        self._output.join()
        if self._cancelled.is_set():
            return self._progress.cancelled()
        if process.returncode != 0:
            return self._progress.failed(self._why(process.returncode))
        return self._progress.finish(call, self._identity)

    def _why(self, code: int) -> Reason:
        lines = self.output
        known = self._script.failure(lines) if self._script.failure is not None else None
        if known is not None:
            return known
        if any("address already in use" in line.lower() or "eaddrinuse" in line.lower() for line in lines):
            return reason("port_busy")
        return reason("sign_in_failed", tool=self._request.call.tool)

    # ------------------------------------------------------------ what the program says

    def _line(self, line: str) -> None:
        text, script = plain(line), self._script
        if script.user_code is not None and self._progress.now.user_code is None:
            match = script.user_code.search(text)
            if match is not None:
                self._progress.change(user_code=match.group(1), state=SignInState.WAITING_CODE)
        found = URL.search(text)
        if found is None or not script.is_link(found.group()):
            return
        if script.settle_seconds and callbacks.Callback.from_link(found.group()) is None:
            self._held = self._held or (found.group(), time.monotonic() + script.settle_seconds)
        else:
            self.found_link(found.group())

    def found_link(self, link: str) -> None:
        """The sign-in page's address; the first one counts."""
        self._held = None
        if self._progress.now.url is not None:
            return
        self._callback = callbacks.Callback.from_link(link)
        state = {
            LoginMethod.LINK: SignInState.WAITING_PASTE,
            LoginMethod.DEVICE_CODE: self._progress.now.state,
        }.get(self._request.method, SignInState.WAITING_BROWSER)
        self._progress.change(url=link, state=state)
        if self._open_link:
            self._request.open_url(link)

    # ------------------------------------------------------------ what the user says

    def paste(self, text: str) -> Reason | None:
        text = text.strip()
        if self._process is None or self._process.poll() is not None or self._progress.now.over:
            return reason("sign_in_not_waiting")
        takes_code = self._script.takes_code
        if takes_code is not None and "://" not in text:
            if not text:
                return reason("paste_empty")
            if not takes_code(text):
                return reason("paste_not_code")
            self._progress.change(state=SignInState.CHECKING, reason=None)
            self._write(text + "\n")
            return None
        wrong = callbacks.check(text, self._callback)
        if wrong is not None or self._callback is None:
            return wrong
        self._progress.change(state=SignInState.CHECKING, reason=None)
        return callbacks.deliver(text, self._callback)

    def cancel(self) -> None:
        self._cancelled.set()

    def _write(self, text: str, *, close: bool = False) -> None:
        if self._process is None or self._process.stdin is None:
            return
        with contextlib.suppress(OSError, ValueError):  # it has just ended; its exit code tells
            self._process.stdin.write(text.encode())
            self._process.stdin.flush()
            if close:
                self._process.stdin.close()
