"""A relay as its own small process, next to the tool that uses it.

A command line tool keeps running when ThingPrism restarts, so its relay must as well. The caller
writes the settings into a file that only the user can read, because process arguments and the
environment are visible to other programs; the file is deleted as soon as it has been read:

    {"kind", "host", "port", "username", "password",      the proxy
     "listen_port": 0, "token": null | "…",               as in ``Relay`` (null: no password needed)
     "watch_pid": null | 1234,                            stop when this process has ended
     "family_file": null | "…"}                           only for one program and its helpers

A browser needs the relay's address before it starts, so it cannot be named in the settings. The caller
writes ``{"pid": 1234, "started": 1700000000.5}`` to ``family_file`` afterwards (complete at once: write
another file and rename it). It is read once and deleted; until then every connection waits, and after
``ADOPT_SECONDS`` it is refused.

Once it listens, it prints one line, ``{"port": 41234}``. The token is never printed.
"""

import argparse
import contextlib
import json
import os
import signal
import sys
import threading
from pathlib import Path
from typing import Any

from .endpoint import ProxyEndpoint
from .family import Family
from .relay import Relay

WATCH_SECONDS = 2.0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="relay", description="Local HTTP proxy in front of a real one")
    parser.add_argument("--config", type=Path, required=True, help="settings file, deleted after reading")
    path: Path = parser.parse_args(argv).config
    try:
        config = _read(path)
        family = Family() if config.get("family_file") else None
        relay = Relay(
            ProxyEndpoint(
                config["kind"],
                config["host"],
                int(config["port"]),
                config.get("username") or None,
                config.get("password") or None,
            ),
            secret=bool(config.get("token")),
            family=family,
            token=config.get("token"),
            port=int(config.get("listen_port") or 0),
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        # The type only: the text of a parsing error may quote the file.
        print(json.dumps({"error": type(exc).__name__}), flush=True)
        return 1
    stop = threading.Event()
    for name in ("SIGTERM", "SIGINT"):
        signal.signal(getattr(signal, name), lambda *_: stop.set())
    print(json.dumps({"port": relay.port}), flush=True)
    if family is not None:
        waiting = (family, Path(config["family_file"]), stop)
        threading.Thread(target=_adopt, args=waiting, daemon=True).start()
    pid = config.get("watch_pid")
    while not stop.wait(WATCH_SECONDS):
        if isinstance(pid, int) and not is_running(pid):
            break
    relay.close()
    return 0


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    finally:
        path.unlink(missing_ok=True)
    if not isinstance(data, dict):
        raise ValueError("the settings must be an object")
    return data


def _adopt(family: Family, path: Path, stop: threading.Event) -> None:
    """Wait for the name of the program this relay is for."""
    while not stop.wait(0.05):
        if not path.exists():
            continue
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError, LookupError):
            told = _read(path)
            family.adopt(int(told["pid"]), float(told["started"]))
        return  # a wrong name lets nobody in


def is_running(pid: int) -> bool:
    """Whether a process with this number exists."""
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        synchronize, timed_out = 0x00100000, 0x00000102
        handle = kernel.OpenProcess(synchronize, False, pid)
        if not handle:
            return False
        try:
            return kernel.WaitForSingleObject(handle, 0) == timed_out
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


if __name__ == "__main__":
    raise SystemExit(main())
