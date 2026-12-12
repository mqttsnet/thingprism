import io
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from thingprism import cli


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


def test_a_shutdown_that_hangs_after_the_parent_is_gone_ends_the_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the parent nobody else would stop a server whose shutdown hangs, and it would keep
    the database open: the lifeline exits the process anyway and leaves the stacks behind."""
    read, write = os.pipe()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.FileIO(read, "r")))
    exited = threading.Event()
    codes: list[int] = []

    def fake_exit(code: int) -> None:
        codes.append(code)
        exited.set()

    monkeypatch.setattr(cli.os, "_exit", fake_exit)
    server = SimpleNamespace(should_exit=False)
    report = tmp_path / cli.LIFELINE_REPORT

    cli._stop_when_stdin_closes(server, report, grace=0.2)  # type: ignore[arg-type]
    os.close(write)
    assert exited.wait(10)
    assert server.should_exit
    assert codes == [1]
    text = report.read_text()
    assert "had not shut down" in text
    assert "stdin-lifeline" in text or "most recent call first" in text


def test_the_image_installs_the_browser_for_the_locked_playwright() -> None:
    """deploy/docker/Dockerfile installs Chromium for one Playwright version; the server's own
    Playwright (server/uv.lock) must be the same, or it would look for another browser build."""
    root = Path(__file__).resolve().parents[2]
    dockerfile = (root / "deploy" / "docker" / "Dockerfile").read_text()
    pinned = re.search(r"^ARG PLAYWRIGHT_VERSION=(\S+)$", dockerfile, re.MULTILINE)
    locked = re.search(r'name = "playwright"\nversion = "([^"]+)"', (root / "server" / "uv.lock").read_text())
    assert pinned and locked
    assert pinned.group(1) == locked.group(1)


NO_TIME_ZONES = """
import sys, zoneinfo
zoneinfo.reset_tzpath(to=[])
sys.modules["tzdata"] = None
try:
    zoneinfo.ZoneInfo("Asia/Shanghai")
except zoneinfo.ZoneInfoNotFoundError:
    pass
else:
    raise SystemExit("a time-zone database is still reachable")
import thingprism.app
"""


def test_the_server_starts_without_a_time_zone_database() -> None:
    """Nothing imported at startup may build a ZoneInfo: with neither the system's time-zone database
    nor tzdata reachable (a broken desktop bundle), the server must still start."""
    result = subprocess.run(  # noqa: S603 - our own interpreter and script
        [sys.executable, "-c", NO_TIME_ZONES], capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]


ONLY_TZDATA = """
import uuid, zoneinfo
from datetime import UTC, datetime
zoneinfo.reset_tzpath(to=[])
from thingprism.modules.agent.schemas import Repeat, ScheduleIn, TaskCreate
from thingprism.modules.agent.service import next_run
TaskCreate(goal="周报", timezone="Asia/Shanghai", request_id=uuid.uuid4())
ScheduleIn(name="早报", goal="写早报", timezone="America/New_York")
after = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
at = next_run(Repeat.DAILY, 0, "09:00", "America/New_York", after)
assert at == datetime(2026, 7, 1, 13, 0, tzinfo=UTC), at  # 09:00 EDT, not 09:00 UTC
"""


def test_time_zones_work_without_the_systems_database() -> None:
    """tzdata is a dependency of the server, so AI tasks and schedules take any time zone even where the
    system has no time-zone database (Windows, the desktop build, slim Linux), instead of refusing it
    or quietly running on UTC."""
    result = subprocess.run(  # noqa: S603 - our own interpreter and script
        [sys.executable, "-c", ONLY_TZDATA], capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]
