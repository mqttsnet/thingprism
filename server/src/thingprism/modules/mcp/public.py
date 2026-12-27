"""The MCP servers a workspace offers to other applications, joined into one.

Their tools appear as ``<server>__<tool>``. A server is connected when somebody first asks for its tools
and stays connected for a while, because starting one can take many seconds. One that does not work is
left out, so that the others stay usable; the log says why.
"""

import contextlib
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Self

from thingprism.core.redact import hiding
from thingprism.core.trace import event
from thingprism.integrations.toolkit.client import Link, McpFailed, RefusedCall, connect
from thingprism.integrations.toolkit.probe import list_tools
from thingprism.integrations.web import AddressRule
from thingprism.modules.toolkit.service import PublicServer
from thingprism.runner.this_computer import ThisMachine

from .reasons import reason

GREET_SECONDS = 30.0
CALL_SECONDS = 120.0
IDLE_SECONDS = 600.0
RETRY_SECONDS = 60.0
"""A server that failed is not started again for every question."""
MAX_NAME = 64
"""Longer names are refused by the models."""

Environ = Callable[[], Mapping[str, str] | None]


class ToolGone(Exception):
    """No server offers a tool of this name (any more)."""


class ServerFailed(Exception):
    def __init__(self, server: str) -> None:
        super().__init__(server)
        self.server = server


@dataclass(slots=True)
class _Open:
    """One server and what it can do."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    """One question at a time: the answers of a program come back over a single pipe."""
    link: Link | None = None
    tools: list[dict[str, Any]] = field(default_factory=list)
    used_at: float = 0.0
    failed_at: float | None = None


class PublicServers:
    """One per process, kept in ``app.state.public_mcp``."""

    def __init__(self, environ: Environ = lambda: None, addresses: AddressRule | None = None) -> None:
        """``environ``: the environment of the user's shell, asked when a program is started.
        ``addresses``: what this installation may reach."""
        self._environ = environ
        self._addresses = addresses
        self._open: dict[tuple[uuid.UUID, bytes], _Open] = {}
        self._mark = secrets.token_bytes(32)
        """For telling entries apart without keeping their secrets as keys of a dictionary."""
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._closed = False

    @classmethod
    def on_this_computer(cls, addresses: AddressRule | None = None) -> Self:
        """Programs find what they need as in the user's own terminal."""
        machine = ThisMachine()
        return cls(lambda: machine().environ, addresses)

    def tools(self, workspace_id: uuid.UUID, servers: Sequence[PublicServer]) -> list[dict[str, Any]]:
        return [{**tool, "name": name} for name, (_, tool) in self._names(workspace_id, servers).items()]

    def find(
        self, workspace_id: uuid.UUID, servers: Sequence[PublicServer], name: str
    ) -> tuple[PublicServer, dict[str, Any]]:
        """Raises ``ToolGone``."""
        # Only the server whose turn it is has to be asked; the others may be slow.
        likely = [s for s in servers if name.startswith(f"{_plain(s.name)}__")] or servers
        found = self._names(workspace_id, likely, all_names=servers).get(name)
        if found is None:
            raise ToolGone(name)
        return found

    def call(
        self, workspace_id: uuid.UUID, server: PublicServer, tool: str, arguments: Mapping[str, Any]
    ) -> dict[str, Any]:
        """The server's own answer. Raises ``ServerFailed``, or ``RefusedCall`` with its own words."""
        held = self._held(server)
        with held.lock, hiding(*server.server.secrets.values()):
            try:
                link = self._connected(server, held)
                return link.call("tools/call", {"name": tool, "arguments": dict(arguments)}, CALL_SECONDS)
            except RefusedCall:
                raise
            except McpFailed as exc:
                self._failed(workspace_id, server, held, exc)
                raise ServerFailed(server.name) from None
            finally:
                self._used(held)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            held, self._open = list(self._open.values()), {}
            timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()
        for one in held:
            _let_go(one)

    # -------------------------------------------------------------- inside

    def _names(
        self,
        workspace_id: uuid.UUID,
        servers: Sequence[PublicServer],
        *,
        all_names: Sequence[PublicServer] | None = None,
    ) -> dict[str, tuple[PublicServer, dict[str, Any]]]:
        prefixes = _prefixes(all_names or servers)
        found: dict[str, tuple[PublicServer, dict[str, Any]]] = {}
        for server in servers:
            for tool in self._listed(workspace_id, server):
                if tool["name"] not in server.off:
                    found[_joined(prefixes[server.item_id], str(tool["name"]))] = (server, tool)
        return found

    def _listed(self, workspace_id: uuid.UUID, server: PublicServer) -> list[dict[str, Any]]:
        held = self._held(server)
        with held.lock, hiding(*server.server.secrets.values()):
            if held.failed_at is not None and time.monotonic() - held.failed_at < RETRY_SECONDS:
                return []
            try:
                self._connected(server, held)
            except McpFailed as exc:
                self._failed(workspace_id, server, held, exc)
                return []
            self._used(held)
            return held.tools

    def _held(self, server: PublicServer) -> _Open:
        # The whole entry with its secrets is the key: with another password it is another server, and
        # what was opened with the old one must not go on. (``Server.digest`` leaves secrets out.)
        entry = json.dumps(server.server.as_dict(), sort_keys=True).encode()
        key = (server.item_id, hmac.digest(self._mark, entry, "sha256"))
        with self._lock:
            old = [k for k in self._open if k[0] == server.item_id and k != key]
            dropped = [self._open.pop(k) for k in old]
            held = self._open.setdefault(key, _Open())
        for one in dropped:
            # An answer that is on its way may end; nobody waits for that here.
            threading.Thread(target=_let_go, args=(one,), name="mcp-replaced", daemon=True).start()
        return held

    def _connected(self, server: PublicServer, held: _Open) -> Link:
        """Call it with the lock held. Raises ``McpFailed``."""
        if held.link is not None and held.link.is_open:
            return held.link
        _drop(held)
        environ = self._environ() if server.server.transport == "stdio" else None
        link = connect(server.server, environ, self._addresses)
        try:
            held.tools = list_tools(link, link.greet(GREET_SECONDS), GREET_SECONDS)
        except McpFailed:
            link.close()
            raise
        held.link, held.failed_at = link, None
        return link

    def _failed(self, workspace_id: uuid.UUID, server: PublicServer, held: _Open, why: McpFailed) -> None:
        _drop(held)
        held.failed_at = time.monotonic()
        event(
            "toolkit.public_failed",
            f"「{server.name}」没有正常工作",
            level="warn",
            workspace_id=workspace_id,
            refs={"toolkit_item_id": server.item_id},
            params={"name": server.name},
            reason=reason("mcp_server_failed", name=server.name),
            detail={"code": why.code, **why.params},
        )

    def _used(self, held: _Open) -> None:
        held.used_at = time.monotonic()
        with self._lock:
            self._watch()

    def _watch(self) -> None:
        """Look again later. Call it with the lock held."""
        if self._timer is None and self._open and not self._closed:
            self._timer = threading.Timer(IDLE_SECONDS, self.sweep)
            self._timer.daemon = True
            self._timer.start()

    def sweep(self, now: float | None = None) -> None:
        """Let go of what nobody has used for a while."""
        now = time.monotonic() if now is None else now
        with self._lock:
            # One that is answering right now is in use, however long that takes.
            idle = [
                key
                for key, one in self._open.items()
                if now - one.used_at >= IDLE_SECONDS and not one.lock.locked()
            ]
            dropped = [self._open.pop(key) for key in idle]
            self._timer = None
            self._watch()
        for one in dropped:
            _let_go(one)


def _drop(held: _Open) -> None:
    link, held.link = held.link, None
    if link is not None:
        with contextlib.suppress(McpFailed, OSError):
            link.close()


def _let_go(held: _Open) -> None:
    with held.lock:
        _drop(held)


def _plain(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)


def _prefixes(servers: Sequence[PublicServer]) -> dict[uuid.UUID, str]:
    """A prefix for each server; two that would look the same are told apart by their id."""
    plain = {server.item_id: _plain(server.name) for server in servers}
    twice = {name for name in plain.values() if list(plain.values()).count(name) > 1}
    return {id: f"{name}_{_short(str(id))}" if name in twice else name for id, name in plain.items()}


def _joined(prefix: str, tool: str) -> str:
    name = f"{prefix}__{_plain(tool)}"
    return name if len(name) <= MAX_NAME else f"{name[: MAX_NAME - 7]}_{_short(name)}"


def _short(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:6]
