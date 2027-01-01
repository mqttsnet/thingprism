"""Talking to ``codex app-server``: JSON-RPC, one message per line, over its input and output.

It is the interface OpenAI's own editor extensions use. It signs in, says who is signed in and what
is left of the quota, and does the token handling itself, so no token is ever read here.
"""

import json
import subprocess
import threading
import time
from collections.abc import Callable
from types import TracebackType
from typing import Any, Self

from thingprism import __version__

from ..base import ToolCall, ToolFailed
from ..common.run import Output, end_tree, spawn
from ..reasons import reason

FILE_STORE = ("-c", 'cli_auth_credentials_store="file"')
"""The sign-in stays in the account's own directory, whatever the shared settings say."""


class RpcError(Exception):
    """The server refused a request."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def unknown_method(self) -> bool:
        """An older Codex: it does not know this request or this kind of parameters."""
        return self.code in (-32601, -32602) or (
            self.code == -32600 and ("unknown variant" in self.message or "missing field" in self.message)
        )


class AppServer:
    """One run of the app server, used as a context manager."""

    def __init__(self, call: ToolCall) -> None:
        self._call = call
        self._arrived = threading.Condition()
        self._answers: dict[int, dict[str, Any]] = {}
        self._notices: list[tuple[str, dict[str, Any]]] = []
        self._next = 0
        self._process: subprocess.Popen[bytes] | None = None
        self._output: Output | None = None

    def __enter__(self) -> Self:
        call = self._call
        self._process = spawn(
            call.program, [*FILE_STORE, "app-server"], env=call.env, tool=call.tool, cwd=call.homes.used
        )
        self._output = Output(self._process, self._line)
        try:
            self.request(
                "initialize",
                {
                    "clientInfo": {"name": "thingprism", "title": "ThingPrism", "version": __version__},
                    # For the list of workspaces. An older one does not know the word and passes over it.
                    "capabilities": {"experimentalApi": True},
                },
            )
        except RpcError as exc:
            self.close()
            raise ToolFailed(reason("tool_answer", tool="Codex")) from exc
        except BaseException:
            self.close()
            raise
        self._send({"method": "initialized"})
        return self

    def __exit__(
        self, kind: type[BaseException] | None, value: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.close()

    def close(self) -> None:
        if self._process is not None:
            end_tree(self._process, grace=1.0)
        if self._output is not None:
            self._output.join()

    @property
    def output(self) -> list[str]:
        """What it printed that was not part of the conversation."""
        return [line for line in self._output.lines if not line.startswith("{")] if self._output else []

    def request(
        self, method: str, params: dict[str, Any] | None = None, *, timeout: float | None = None
    ) -> dict[str, Any]:
        """Ask and wait for the answer. Raises ``RpcError`` when refused."""
        with self._arrived:
            self._next += 1
            number = self._next
        self._send({"id": number, "method": method, "params": params or {}})
        answer = self._wait(lambda: self._answers.pop(number, None), timeout or self._call.timeout)
        if answer is None:
            raise ToolFailed(reason("tool_timeout", tool="Codex"))
        if "error" in answer:
            error = answer["error"] or {}
            raise RpcError(int(error.get("code", 0)), str(error.get("message", "")))
        result = answer.get("result")
        return result if isinstance(result, dict) else {}

    def notice(self, method: str, timeout: float) -> dict[str, Any] | None:
        """The next notification of this kind, or None when none came in time."""

        def take() -> dict[str, Any] | None:
            for index, (name, params) in enumerate(self._notices):
                if name == method:
                    del self._notices[index]
                    return params
            return None

        return self._wait(take, timeout)

    # ------------------------------------------------------------

    def _wait(self, take: Callable[[], dict[str, Any] | None], timeout: float) -> dict[str, Any] | None:
        deadline = time.monotonic() + timeout
        with self._arrived:
            while True:
                found = take()
                if found is not None:
                    return found
                if self._process is None or self._process.poll() is not None:
                    self._arrived.wait(0.2)  # its last words may still be on the way
                    found = take()
                    if found is not None:
                        return found
                    raise ToolFailed(reason("tool_ended", tool="Codex"))
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                self._arrived.wait(min(left, 0.5))

    def _send(self, message: dict[str, Any]) -> None:
        if self._process is None or self._process.stdin is None:
            return
        try:
            self._process.stdin.write((json.dumps(message) + "\n").encode())
            self._process.stdin.flush()
        except (OSError, ValueError):
            pass  # it has ended; whoever waits for the answer finds out

    def _line(self, line: str) -> None:
        try:
            message = json.loads(line)
        except ValueError:
            return
        if not isinstance(message, dict):
            return
        with self._arrived:
            if "id" in message and "method" not in message:
                self._answers[message["id"]] = message
            elif "id" in message:
                pass  # a request to us; nothing we start here makes it ask
            elif isinstance(message.get("method"), str):
                self._notices.append((message["method"], message.get("params") or {}))
                del self._notices[:-200]
            self._arrived.notify_all()
