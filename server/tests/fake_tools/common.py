"""What the fake programs have in common. Run as plain scripts, with nothing but the standard library."""

import http.server
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

FOLDER = Path(os.environ["FAKE_TOOLS"])
SHOWN = ("CODEX_HOME", "CODEX_SQLITE_HOME", "CLAUDE_CONFIG_DIR", "GEMINI_CLI_HOME", "GROK_HOME", "HOME",
         "KIMI_CODE_HOME", "KIMI_SHARE_DIR", "XDG_DATA_HOME",
         "TZ", "LANG", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "BROWSER", "MY_AGENT_HOME",
         "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "THINGPRISM_API_KEY",
         "OPENCODE_CONFIG_CONTENT")  # fmt: skip
SECRET = "fake-secret-token"
"""Stands for a token. The same as in ``__init__``, which these scripts cannot import."""


def settings() -> dict[str, Any]:
    try:
        return json.loads((FOLDER / "settings.json").read_text())
    except (OSError, ValueError):
        return {}


def record(tool: str, **more: Any) -> None:
    entry = {
        "tool": tool,
        "argv": sys.argv[1:],
        "cwd": os.getcwd(),
        "pid": os.getpid(),
        "names": sorted(os.environ),
        "env": {name: os.environ[name] for name in SHOWN if name in os.environ},
        **more,
    }
    with (FOLDER / "calls.jsonl").open("a") as out:
        out.write(json.dumps(entry) + "\n")


def write_json(path: Path, value: Any) -> None:
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(json.dumps(value))
    part.chmod(0o600)
    part.replace(path)


def read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


class CallbackServer:
    """The port a real tool waits on after it opened the browser."""

    def __init__(self, path: str, state: str, port: int, finish: Callable[[str], None]) -> None:
        self.done = threading.Event()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                parts = urlsplit(self.path)
                query = parse_qs(parts.query)
                if parts.path == "/success":
                    self._answer(200)
                    outer.done.set()
                elif parts.path != path or query.get("state") != [state] or "code" not in query:
                    self._answer(400)
                else:
                    finish(query["code"][0])
                    self.send_response(302)
                    self.send_header("Location", "/success?ok=1")
                    self.end_headers()

            def _answer(self, status: int) -> None:
                self.send_response(status)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self._server.server_address[1]
        often = {"poll_interval": 0.02}
        threading.Thread(target=self._server.serve_forever, kwargs=often, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def load() -> None:
    """Take a while to start, computing all the time, as real tools do on a slow computer."""
    until = time.monotonic() + float(settings().get("loading") or 0)
    while time.monotonic() < until:
        sum(i * i for i in range(2000))


def stay(on_end: Callable[[], None], tick: Callable[[dict[str, Any]], None] = lambda _s: None) -> None:
    """Run like an open window: until told to end, with a helper of its own if asked for."""
    ending = threading.Event()

    def end(_number: int, _frame: Any) -> None:
        if not settings().get("ignore_sigterm"):
            ending.set()

    signal.signal(signal.SIGTERM, end)
    signal.signal(signal.SIGHUP, end) if hasattr(signal, "SIGHUP") else None
    child = None
    if settings().get("child"):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
        (FOLDER / "child.pid").write_text(str(child.pid))
    while not ending.is_set():
        now = settings()
        if now.get("exit") is not None:
            on_end()
            sys.exit(int(now["exit"]))
        tick(now)
        time.sleep(0.03)
    if child is not None:
        child.terminate()
        child.wait()
    on_end()
    sys.exit(0)
