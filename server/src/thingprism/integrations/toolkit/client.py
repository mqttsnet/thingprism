"""Talking to an MCP server as a client: one that runs on this computer, or one at an address.

A server on the computer runs as its own process. It gets the environment of the user's shell and the
variables of its entry, never what this process holds for itself.
"""

import contextlib
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterator, Mapping
from typing import Any

import httpx2

from thingprism import __version__
from thingprism.core.child_env import child_env
from thingprism.integrations.web import AddressRefused, AddressRule

from .servers import Server

PROTOCOL_VERSION = "2025-06-18"
MAX_ANSWER = 8 * 1024 * 1024
"""One answer, in bytes. A page or a file fits; a server that never stops does not."""


class McpFailed(Exception):
    """``code`` is a registered reason, ``params`` its parameters."""

    def __init__(self, code: str, **params: str | int) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


class RefusedCall(McpFailed):
    """The server understood and said no. ``message`` is its own text, for whoever asked."""

    def __init__(self, status: str, message: str) -> None:
        super().__init__("mcp_refused", status=status)
        self.message = message


class Link:
    """A connection to one server."""

    def __init__(self) -> None:
        self._number = 0

    def call(self, method: str, params: dict[str, Any], seconds: float) -> dict[str, Any]:
        """Raises ``McpFailed``."""
        raise NotImplementedError

    def tell(self, method: str) -> None:
        raise NotImplementedError

    def output(self) -> tuple[str, ...]:
        """The last lines a local server wrote to its error output. Not redacted yet."""
        return ()

    @property
    def is_open(self) -> bool:
        return True

    def close(self) -> None:
        raise NotImplementedError

    def greet(self, seconds: float) -> dict[str, Any]:
        """The beginning of every conversation. Returns what the server says about itself."""
        me = {"name": "ThingPrism", "version": __version__}
        params = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": me}
        hello = self.call("initialize", params, seconds)
        self.tell("notifications/initialized")
        return hello


def connect(
    server: Server, environ: Mapping[str, str] | None = None, addresses: AddressRule | None = None
) -> Link:
    """``environ``: the environment of the user's shell; without it a server gets only what every
    program needs. Raises ``McpFailed``."""
    if problem := server.problem:
        raise McpFailed(problem)
    if server.transport == "sse":
        raise McpFailed("mcp_old_transport")
    if server.transport == "http":
        return _Remote(server, addresses or AddressRule())
    return _Process(server, _environment(server, environ))


_BASICS = (
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP",
    "SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    "PROGRAMFILES", "PROGRAMDATA",
)  # fmt: skip
"""Without these a program cannot even start. Everything else in this process's environment is ours."""


def _environment(server: Server, environ: Mapping[str, str] | None) -> dict[str, str]:
    given = environ if environ is not None else {k: v for k, v in os.environ.items() if k.upper() in _BASICS}
    # Where the shell could not be asked, the caller has only this program's own settings to offer.
    return {k: v for k, v in given.items() if not k.upper().startswith("THINGPRISM_")} | dict(server.env)


def _result(message: Mapping[str, Any]) -> dict[str, Any]:
    error = message.get("error")
    if error is not None:
        known = error if isinstance(error, dict) else {}
        raise RefusedCall(str(known.get("code", "?")), str(known.get("message") or "")[:2000])
    result = message.get("result")
    if not isinstance(result, dict):
        raise McpFailed("mcp_not_mcp")
    return result


# ------------------------------------------------------------------ a server on this computer


class _Process(Link):
    def __init__(self, server: Server, whole: Mapping[str, str]) -> None:
        super().__init__()
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._errors: list[str] = []
        self._too_long = False
        program = shutil.which(server.command, path=whole.get("PATH")) or server.command
        try:
            self._process = subprocess.Popen(  # noqa: S603 - the user's own server, which the tools start as well
                [program, *server.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=dict(whole),
                cwd=server.cwd or None,
                start_new_session=sys.platform != "win32",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, ValueError):
            raise McpFailed("mcp_not_started") from None
        threading.Thread(target=self._read, name="mcp-probe-out", daemon=True).start()
        self._reader = threading.Thread(target=self._read_errors, name="mcp-probe-err", daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self._process.stdout is not None  # noqa: S101 - opened as a pipe above
        with contextlib.suppress(OSError, ValueError):
            while line := self._process.stdout.readline(MAX_ANSWER + 1):
                if len(line) > MAX_ANSWER:
                    self._too_long = True
                    break  # what follows cannot be told apart any more
                self._lines.put(line.decode("utf-8", "replace"))
        self._lines.put(None)

    def _read_errors(self) -> None:
        assert self._process.stderr is not None  # noqa: S101 - opened as a pipe above
        with contextlib.suppress(OSError, ValueError):
            for line in self._process.stderr:
                self._errors.append(line.decode("utf-8", "replace").rstrip()[:500])
                del self._errors[:-50]

    def _send(self, message: dict[str, Any]) -> None:
        assert self._process.stdin is not None  # noqa: S101 - opened as a pipe above
        try:
            self._process.stdin.write(json.dumps(message).encode() + b"\n")
            self._process.stdin.flush()
        except (OSError, ValueError):
            raise McpFailed("mcp_ended") from None

    def tell(self, method: str) -> None:
        self._send({"jsonrpc": "2.0", "method": method})

    def call(self, method: str, params: dict[str, Any], seconds: float) -> dict[str, Any]:
        deadline = time.monotonic() + seconds
        self._number += 1
        self._send({"jsonrpc": "2.0", "id": self._number, "method": method, "params": params})
        while True:
            try:
                line = self._lines.get(timeout=max(deadline - time.monotonic(), 0.01))
            except queue.Empty:
                raise McpFailed("mcp_timeout") from None
            if line is None:
                self._lines.put(None)  # for the next question
                raise McpFailed("mcp_too_long" if self._too_long else "mcp_ended")
            try:
                message = json.loads(line)
            except ValueError:
                continue  # some servers greet on their standard output
            if isinstance(message, dict) and message.get("id") == self._number and "method" not in message:
                return _result(message)

    @property
    def is_open(self) -> bool:
        return self._process.poll() is None and not self._too_long

    def output(self) -> tuple[str, ...]:
        self._reader.join(0.5)
        return tuple(self._errors)

    def close(self) -> None:
        """End it with everything it started: ``npx`` runs the server as a child."""
        process = self._process
        with contextlib.suppress(OSError, ValueError):
            if process.stdin is not None:
                process.stdin.close()
        try:
            process.wait(1)
        except subprocess.TimeoutExpired:
            _end(process)
        for stream in (process.stdout, process.stderr):
            with contextlib.suppress(OSError, ValueError):
                if stream is not None:
                    stream.close()


def _end(process: subprocess.Popen[bytes]) -> None:
    with contextlib.suppress(OSError):
        if sys.platform == "win32":
            subprocess.run(  # noqa: S603 - a fixed command with a number
                ["taskkill", "/T", "/F", "/PID", str(process.pid)],  # noqa: S607
                env=child_env(),
                capture_output=True,
                check=False,
            )
        else:
            os.killpg(process.pid, 9)
    process.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(5)


# ------------------------------------------------------------------ a server at an address


class _Remote(Link):
    """Streamable HTTP: every message is a request, answered as JSON or as a short stream."""

    def __init__(self, server: Server, addresses: AddressRule) -> None:
        super().__init__()
        self._url = server.url
        self._client = addresses.client(headers=dict(server.headers))
        self._session: dict[str, str] = {}

    def tell(self, method: str) -> None:
        self._post({"jsonrpc": "2.0", "method": method}, 10.0)

    def call(self, method: str, params: dict[str, Any], seconds: float) -> dict[str, Any]:
        self._number += 1
        message = {"jsonrpc": "2.0", "id": self._number, "method": method, "params": params}
        for answer in _messages(*self._post(message, seconds)):
            if answer.get("id") == self._number:
                return _result(answer)
        raise McpFailed("mcp_not_mcp")

    def _post(self, message: dict[str, Any], seconds: float) -> tuple[str, str]:
        """The kind of the answer and its text."""
        headers = {"Accept": "application/json, text/event-stream", **self._session}
        deadline = time.monotonic() + seconds
        try:
            with self._client.stream(
                "POST", self._url, json=message, headers=headers, timeout=seconds
            ) as response:
                self._look(response)
                return response.headers.get("content-type", ""), _limited(response, deadline)
        except AddressRefused as exc:
            raise McpFailed(exc.code) from None
        except httpx2.TimeoutException:
            raise McpFailed("mcp_timeout") from None
        except httpx2.HTTPError:
            raise McpFailed("mcp_unreachable") from None

    def _look(self, response: httpx2.Response) -> None:
        if response.status_code in (401, 403):
            raise McpFailed("mcp_needs_login")
        if response.status_code >= 300:
            raise McpFailed("mcp_refused", status=response.status_code)
        if session := response.headers.get("mcp-session-id"):
            self._session = {"Mcp-Session-Id": session, "MCP-Protocol-Version": PROTOCOL_VERSION}

    def close(self) -> None:
        with contextlib.suppress(httpx2.HTTPError):
            if self._session:
                self._client.delete(self._url, headers=self._session, timeout=2)
        self._client.close()


def _limited(response: httpx2.Response, deadline: float) -> str:
    """The whole answer, if it is not too long and does not come in drops for ever."""
    data = bytearray()
    for chunk in response.iter_bytes():
        data += chunk
        if len(data) > MAX_ANSWER:
            raise McpFailed("mcp_too_long")
        if time.monotonic() > deadline:
            raise McpFailed("mcp_timeout")
    return data.decode("utf-8", "replace")


def _messages(kind: str, body: str) -> Iterator[dict[str, Any]]:
    if kind.startswith("text/event-stream"):
        texts = [
            "\n".join(line[5:].lstrip() for line in block.split("\n") if line.startswith("data:"))
            for block in body.replace("\r\n", "\n").split("\n\n")
        ]
    else:
        texts = [body]
    for text in texts:
        with contextlib.suppress(ValueError):
            message = json.loads(text)
            yield from (
                message if isinstance(message, list) else [message] if isinstance(message, dict) else []
            )
