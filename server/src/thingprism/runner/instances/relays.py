"""The local relay in front of an account's proxy, one per window.

Official tools and browser engines cannot all sign in to a proxy or speak SOCKS, and what they are
given shows in the process list. So each window talks to a small program on this computer, which
holds the real address and password. It is a process of its own: the window outlives ThingPrism,
and so must its way out. When the proxy fails the relay refuses; nothing ever goes out directly.
"""

import contextlib
import json
import os
import secrets
import subprocess
import sys
import threading
from pathlib import Path

from pydantic import BaseModel

from thingprism.core.child_env import child_env
from thingprism.integrations.providers.base import ToolFailed

from ..protocol import ProxySpec
from ..reasons import reason
from . import process as processes
from .process import ProcessId

READY_SECONDS = 15.0


class RelayId(BaseModel):
    """A running relay, written down with the window it serves."""

    process: ProcessId
    port: int

    @property
    def server(self) -> str:
        """For a browser engine's switch: without credentials."""
        return f"http://127.0.0.1:{self.port}"


def _command(config: Path) -> list[str]:
    if getattr(sys, "frozen", False):  # the desktop app's server is one program with subcommands
        return [sys.executable, "relay", "--config", str(config)]
    return [sys.executable, "-m", "thingprism.integrations.proxies.relay_process", "--config", str(config)]


def start(proxy: ProxySpec, folder: Path, *, secret: bool) -> tuple[RelayId, str]:
    """Start a relay and wait until it listens. Returns it and the address to give to the tool, which
    holds a one-time password when ``secret``; a browser engine cannot use one."""
    token = secrets.token_urlsafe(24) if secret else None
    config = folder / f"relay-{secrets.token_hex(6)}.json"
    content = proxy.model_dump() | {"listen_port": 0, "token": token, "watch_pid": None}
    fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as out:
        json.dump(content, out)
    flags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
    try:
        started = subprocess.Popen(  # noqa: S603 - this program itself
            _command(config),
            env=child_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=sys.platform != "win32",
            creationflags=flags,
        )
        answer = _first_line(started)
        identity = processes.identify(started.pid)
    finally:
        config.unlink(missing_ok=True)
    port = answer.get("port")
    if not isinstance(port, int) or identity is None:
        with contextlib.suppress(OSError):
            started.kill()
        raise ToolFailed(reason("relay_not_started"))
    # Collects the exit status later, so an ended relay does not stay in the process list.
    threading.Thread(target=started.wait, name=f"relay-{port}", daemon=True).start()
    credentials = f"tp:{token}@" if token else ""
    return RelayId(process=identity, port=port), f"http://{credentials}127.0.0.1:{port}"


def _first_line(process: "subprocess.Popen[bytes]") -> dict[str, object]:
    answer: list[bytes] = []

    def read() -> None:
        assert process.stdout is not None  # noqa: S101
        answer.append(process.stdout.readline())

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    thread.join(READY_SECONDS)
    try:
        value = json.loads(answer[0]) if answer else {}
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def stop(relay: RelayId | None) -> None:
    if relay is not None:
        processes.stop(relay.process, grace=2.0)
