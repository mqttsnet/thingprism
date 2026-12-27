"""Asking Kimi Code through the server it brings along (``kimi web --json``).

It listens on this computer only, prints its address and a key that is good for this one run, and asks
Kimi's service itself: the account's own tokens are never seen here. It is ended when it has answered.
"""

import json
import subprocess
import threading
import time
from types import TracebackType
from typing import Any, Self
from urllib.parse import urlsplit

import httpx2

from ..base import ToolCall, ToolFailed
from ..common.run import Output, end_tree, spawn
from ..reasons import reason


class LocalServer:
    """One run, used as a context manager."""

    def __init__(self, call: ToolCall) -> None:
        self._call = call
        self._deadline = time.monotonic() + call.timeout
        self._ready = threading.Event()
        self._where: tuple[str, str] | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._output: Output | None = None

    def __enter__(self) -> Self:
        call = self._call
        self._process = process = spawn(
            call.program, ("web", "--json"), env=call.env, tool=call.tool, cwd=call.homes.used
        )
        self._output = Output(process, self._line)
        try:
            while not self._ready.wait(0.1):
                if process.poll() is not None:
                    self._output.join()
                    if self._where is None:
                        raise ToolFailed(self._why())
                if time.monotonic() > self._deadline:
                    raise ToolFailed(reason("tool_timeout", tool=call.tool))
        except BaseException:
            self._end()
            raise
        return self

    def __exit__(
        self, kind: type[BaseException] | None, value: BaseException | None, trace: TracebackType | None
    ) -> None:
        self._end()

    def get(self, path: str) -> dict[str, Any] | None:
        """The answer, or None when this version does not know the path. Raises ``ToolFailed``."""
        assert self._where is not None  # noqa: S101 - entered
        origin, key = self._where
        seconds = max(1.0, self._deadline - time.monotonic())
        try:
            # Straight to this computer: a proxy in the environment is for the way out.
            with httpx2.Client(trust_env=False, timeout=seconds) as client:
                answer = client.get(f"{origin}{path}", headers={"Authorization": f"Bearer {key}"})
        except httpx2.TimeoutException:
            raise ToolFailed(reason("tool_timeout", tool=self._call.tool)) from None
        except httpx2.HTTPError:
            raise ToolFailed(reason("tool_ended", tool=self._call.tool)) from None
        if answer.status_code == 404:
            return None
        try:
            whole = answer.json()
        except ValueError:
            whole = None
        if answer.status_code != 200 or not isinstance(whole, dict):
            raise ToolFailed(reason("tool_answer", tool=self._call.tool))
        return whole

    def _line(self, line: str) -> None:
        """``{"origin": "http://127.0.0.1:58627", "token": …}``, once it is ready."""
        if self._where is not None or not line.lstrip().startswith("{"):
            return
        try:
            said = json.loads(line)
        except ValueError:
            return
        origin, key = said.get("origin"), said.get("token")
        if isinstance(origin, str) and isinstance(key, str) and _is_here(origin):
            self._where = (origin.rstrip("/"), key)
            self._ready.set()

    def _why(self) -> Any:
        text = " ".join(self._output.lines if self._output else []).lower()
        old = "unknown option" in text or "unknown command" in text or "no such option" in text
        return reason("tool_too_old" if old else "tool_ended", tool=self._call.tool)

    def _end(self) -> None:
        if self._process is not None:
            end_tree(self._process)
        if self._output is not None:
            self._output.join()


def _is_here(origin: str) -> bool:
    """The key goes to nobody but the program we have just started."""
    parts = urlsplit(origin)
    return parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1") and not parts.path
