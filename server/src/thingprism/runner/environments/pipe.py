"""Asking a browser of our own something over its control pipe. For checks on a page of ours only.

A browser with a control pipe tells every page that it is automated, rightly. So no page of an account is
ever opened in one: that is what ``windows`` is for.
"""

import contextlib
import json
import os
import select
import signal
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import TracebackType
from typing import Any

READ, WRITE = 3, 4
"""The numbers the browser expects."""


class PipeClosed(Exception):
    """The browser ended or did not answer in time."""


class PipedBrowser:
    """Runs until the end of the ``with`` block. Not on Windows, which passes pipes on in another way."""

    def __init__(self, program: Path, args: Sequence[str], env: Mapping[str, str], seconds: float) -> None:
        if sys.platform == "win32":
            raise NotImplementedError
        import fcntl

        self._until = time.monotonic() + seconds
        self._number, self._rest = 0, b""
        ends = [*os.pipe(), *os.pipe()]
        # Out of the way of 3 and 4, and closed in every other program by itself.
        hear, self._to, self._from, tell = (fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 10) for fd in ends)
        for fd in ends:
            os.close(fd)
        actions = [(os.POSIX_SPAWN_OPEN, fd, os.devnull, os.O_RDWR, 0) for fd in (0, 1, 2)]
        actions += [(os.POSIX_SPAWN_DUP2, hear, READ), (os.POSIX_SPAWN_DUP2, tell, WRITE)]
        try:
            self.pid = os.posix_spawn(
                program,
                [str(program), "--headless=new", "--remote-debugging-pipe", *args],
                dict(env),
                file_actions=actions,
                setpgroup=0,
            )
        except BaseException:
            os.close(self._to)
            os.close(self._from)
            raise
        finally:
            os.close(hear)
            os.close(tell)

    def __enter__(self) -> "PipedBrowser":
        return self

    def __exit__(
        self, _kind: type[BaseException] | None, _error: BaseException | None, _where: TracebackType | None
    ) -> None:
        with contextlib.suppress(PipeClosed):
            self._until = time.monotonic() + 5
            self.call("Browser.close")
        os.close(self._to)
        os.close(self._from)
        for number in (
            0,
            signal.SIGKILL,
        ):  # it ends when its pipe closes; the second round is for one that hangs
            if number:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(self.pid, number)
            if self._is_over(5.0):
                return

    def _is_over(self, seconds: float) -> bool:
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            with contextlib.suppress(ChildProcessError):
                if os.waitpid(self.pid, os.WNOHANG)[0] == 0:
                    time.sleep(0.05)
                    continue
            return True
        return False

    def call(self, method: str, session: str | None = None, **params: Any) -> dict[str, Any]:
        self._number += 1
        message = {"id": self._number, "method": method, "params": params}
        if session is not None:
            message["sessionId"] = session
        try:
            os.write(self._to, json.dumps(message).encode() + b"\0")
        except OSError as exc:
            raise PipeClosed from exc
        while True:
            answer = self._next()
            if answer.get("id") == self._number:
                if "error" in answer:
                    raise PipeClosed(str(answer["error"].get("message")))
                return answer["result"]

    def _next(self) -> dict[str, Any]:
        while b"\0" not in self._rest:
            left = self._until - time.monotonic()
            if left <= 0 or not select.select([self._from], [], [], left)[0]:
                raise PipeClosed
            data = os.read(self._from, 1 << 16)
            if not data:
                raise PipeClosed
            self._rest += data
        message, _, self._rest = self._rest.partition(b"\0")
        return json.loads(message)

    def page(self) -> str:
        """The session of the page it opened with, as soon as there is one."""
        while True:
            for target in self.call("Target.getTargets")["targetInfos"]:
                if target["type"] == "page":
                    found = self.call("Target.attachToTarget", targetId=target["targetId"], flatten=True)
                    return found["sessionId"]
            time.sleep(0.05)

    def evaluate(self, session: str, script: str, seconds: float | None = None) -> Any:
        """``seconds``: how long this one may take. An answer that comes later is passed over."""
        until = self._until
        if seconds is not None:
            self._until = min(until, time.monotonic() + seconds)
        try:
            answer = self.call(
                "Runtime.evaluate", session, expression=script, awaitPromise=True, returnByValue=True
            )
        finally:
            self._until = until
        if "exceptionDetails" in answer:
            raise PipeClosed("the script failed")
        return answer["result"].get("value")
