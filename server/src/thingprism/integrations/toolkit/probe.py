"""Trying an MCP server once: does it answer, and which tools does it have?

It is started or called like any client would do it, asked for its list of tools and let go. No tool
is run. A server on the computer runs as its own process with a time limit; what it needs from the
environment comes from the caller, never from this process.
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
from dataclasses import dataclass, field
from typing import Any

import httpx2

from thingprism import __version__

from .servers import Server

SECONDS = 20.0
PROTOCOL_VERSION = "2025-06-18"
MAX_TOOLS = 500
CHARACTERS_PER_TOKEN = 4
"""A rough figure for English and JSON; the page says "about"."""


@dataclass(frozen=True, slots=True)
class McpTool:
    name: str
    title: str = ""
    description: str = ""


@dataclass(frozen=True, slots=True)
class Probed:
    """``problem`` is a registered reason with its parameters; ``None``: it works."""

    tools: tuple[McpTool, ...] = ()
    tokens: int | None = None
    """Roughly what its tools add to every conversation."""
    title: str = ""
    problem: str | None = None
    params: Mapping[str, str | int] = field(default_factory=dict)
    output: tuple[str, ...] = ()
    """The last lines a local server wrote to its error output. Not redacted yet."""


class _Failed(Exception):
    def __init__(self, code: str, **params: str | int) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


def probe(server: Server, *, env: Mapping[str, str] | None = None, seconds: float = SECONDS) -> Probed:
    """Never raises for a server that does not work."""
    if problem := server.problem:
        return Probed(problem=problem)
    link: _Process | _Remote | None = None
    try:
        link = (
            _Process(server, env or {}, seconds) if server.transport == "stdio" else _Remote(server, seconds)
        )
        return _ask(link)
    except _Failed as exc:
        lines = link.output() if isinstance(link, _Process) else ()
        return Probed(problem=exc.code, params=exc.params, output=lines)
    finally:
        if link is not None:
            link.close()


def _ask(link: "_Process | _Remote") -> Probed:
    hello = link.call(
        "initialize",
        {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "ThingPrism", "version": __version__},
        },
    )
    link.tell("notifications/initialized")
    info = hello.get("serverInfo")
    title = str(info.get("title") or info.get("name") or "") if isinstance(info, dict) else ""
    listed: list[dict[str, Any]] = []
    capabilities = hello.get("capabilities")
    if isinstance(capabilities, dict) and "tools" in capabilities:
        cursor: Any = None
        while len(listed) < MAX_TOOLS:
            page = link.call("tools/list", {"cursor": cursor} if cursor else {})
            found = page.get("tools")
            listed += [tool for tool in found if isinstance(tool, dict)] if isinstance(found, list) else []
            cursor = page.get("nextCursor")
            if not cursor:
                break
    tools = tuple(
        McpTool(str(t.get("name", "")), str(t.get("title") or ""), str(t.get("description") or "")[:500])
        for t in listed
        if t.get("name")
    )
    size = sum(len(json.dumps(tool, ensure_ascii=False)) for tool in listed)
    return Probed(tools=tools, tokens=size // CHARACTERS_PER_TOKEN, title=title[:120])


def _result(message: Mapping[str, Any]) -> dict[str, Any]:
    error = message.get("error")
    if error is not None:
        raise _Failed("mcp_refused", status=str(error.get("code", "?")) if isinstance(error, dict) else "?")
    result = message.get("result")
    if not isinstance(result, dict):
        raise _Failed("mcp_not_mcp")
    return result


# ------------------------------------------------------------------ a server on this computer


class _Process:
    def __init__(self, server: Server, env: Mapping[str, str], seconds: float) -> None:
        self._deadline = time.monotonic() + seconds
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._errors: list[str] = []
        self._number = 0
        whole = {**env, **server.env}
        program = shutil.which(server.command, path=whole.get("PATH")) or server.command
        try:
            self._process = subprocess.Popen(  # noqa: S603 - the user's own server, which the tools start as well
                [program, *server.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=whole,
                cwd=server.cwd or None,
                start_new_session=sys.platform != "win32",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, ValueError):
            raise _Failed("mcp_not_started") from None
        threading.Thread(target=self._read, name="mcp-probe-out", daemon=True).start()
        self._reader = threading.Thread(target=self._read_errors, name="mcp-probe-err", daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self._process.stdout is not None  # noqa: S101 - opened as a pipe above
        with contextlib.suppress(OSError, ValueError):
            for line in self._process.stdout:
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
            raise _Failed("mcp_ended") from None

    def tell(self, method: str) -> None:
        self._send({"jsonrpc": "2.0", "method": method})

    def call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._number += 1
        self._send({"jsonrpc": "2.0", "id": self._number, "method": method, "params": params})
        while True:
            try:
                line = self._lines.get(timeout=max(self._deadline - time.monotonic(), 0.01))
            except queue.Empty:
                raise _Failed("mcp_timeout") from None
            if line is None:
                raise _Failed("mcp_ended")
            try:
                message = json.loads(line)
            except ValueError:
                continue  # some servers greet on their standard output
            if isinstance(message, dict) and message.get("id") == self._number and "method" not in message:
                return _result(message)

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
                capture_output=True,
                check=False,
            )
        else:
            os.killpg(process.pid, 9)
    process.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(5)


# ------------------------------------------------------------------ a server at an address


class _Remote:
    """Streamable HTTP: every message is a request, answered as JSON or as a short stream."""

    def __init__(self, server: Server, seconds: float) -> None:
        if server.transport == "sse":
            raise _Failed("mcp_old_transport")
        self._url = server.url
        self._client = httpx2.Client(timeout=seconds, follow_redirects=False, headers=dict(server.headers))
        self._session: dict[str, str] = {}
        self._number = 0

    def tell(self, method: str) -> None:
        self._post({"jsonrpc": "2.0", "method": method})

    def call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._number += 1
        response = self._post({"jsonrpc": "2.0", "id": self._number, "method": method, "params": params})
        for message in _messages(response):
            if message.get("id") == self._number:
                return _result(message)
        raise _Failed("mcp_not_mcp")

    def _post(self, message: dict[str, Any]) -> httpx2.Response:
        headers = {"Accept": "application/json, text/event-stream", **self._session}
        try:
            response = self._client.post(self._url, json=message, headers=headers)
        except httpx2.TimeoutException:
            raise _Failed("mcp_timeout") from None
        except httpx2.HTTPError:
            raise _Failed("mcp_unreachable") from None
        if response.status_code in (401, 403):
            raise _Failed("mcp_needs_login")
        if response.status_code >= 300:
            raise _Failed("mcp_refused", status=response.status_code)
        if session := response.headers.get("mcp-session-id"):
            self._session = {"Mcp-Session-Id": session, "MCP-Protocol-Version": PROTOCOL_VERSION}
        return response

    def close(self) -> None:
        with contextlib.suppress(httpx2.HTTPError):
            if self._session:
                self._client.delete(self._url, headers=self._session, timeout=2)
        self._client.close()


def _messages(response: httpx2.Response) -> Iterator[dict[str, Any]]:
    if response.headers.get("content-type", "").startswith("text/event-stream"):
        texts = [
            "\n".join(line[5:].lstrip() for line in block.split("\n") if line.startswith("data:"))
            for block in response.text.replace("\r\n", "\n").split("\n\n")
        ]
    else:
        texts = [response.text]
    for text in texts:
        with contextlib.suppress(ValueError):
            message = json.loads(text)
            yield from (
                message if isinstance(message, list) else [message] if isinstance(message, dict) else []
            )


def as_dict(found: Probed) -> dict[str, Any]:
    return {
        "tools": [{"name": t.name, "title": t.title, "description": t.description} for t in found.tools],
        "tokens": found.tokens,
        "title": found.title,
        "problem": found.problem,
        "params": dict(found.params),
        "output": list(found.output),
    }
