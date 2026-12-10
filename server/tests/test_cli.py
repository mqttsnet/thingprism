import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _healthy(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as response:
            return response.status == 200
    except OSError:
        return False


def test_server_stops_when_stdin_closes(tmp_path: Path) -> None:
    """The desktop shell relies on this to stop the sidecar, even when the shell itself crashes."""
    port = _free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("THINGPRISM_")}
    env["THINGPRISM_DATA_DIR"] = str(tmp_path)
    command = [sys.executable, "-m", "thingprism.cli", "all", "--host", "127.0.0.1", "--port", str(port)]
    server = subprocess.Popen(  # noqa: S603 - our own interpreter and module
        [*command, "--exit-on-stdin-close"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        deadline = time.monotonic() + 30
        while not _healthy(port):
            assert server.poll() is None, server.stderr.read().decode() if server.stderr else ""
            assert time.monotonic() < deadline, "server did not start"
            time.sleep(0.2)
        assert (tmp_path / "setup-token").exists()

        assert server.stdin is not None
        server.stdin.close()
        assert server.wait(timeout=15) == 0
        assert not _healthy(port)
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()


def test_the_image_installs_the_browser_for_the_locked_playwright() -> None:
    """deploy/docker/Dockerfile installs Chromium for one Playwright version; the server's own
    Playwright (server/uv.lock) must be the same, or it would look for another browser build."""
    root = Path(__file__).resolve().parents[2]
    dockerfile = (root / "deploy" / "docker" / "Dockerfile").read_text()
    pinned = re.search(r"^ARG PLAYWRIGHT_VERSION=(\S+)$", dockerfile, re.MULTILINE)
    locked = re.search(r'name = "playwright"\nversion = "([^"]+)"', (root / "server" / "uv.lock").read_text())
    assert pinned and locked
    assert pinned.group(1) == locked.group(1)
