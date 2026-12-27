import io
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn

from thingprism import cli
from thingprism.core.config import Settings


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


def test_the_app_knows_where_it_really_listens(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The desktop app names the port on the command line. The server read its settings again and took 8736
    for its own: the gateway gave other programs an address where nobody was."""
    seen: list[tuple[str, int]] = []

    def run(server: uvicorn.Server) -> None:
        settings = Settings()  # as ``create_app`` does
        seen.append((settings.host, settings.port))
        server.started = True

    monkeypatch.setattr(uvicorn.Server, "run", run)
    monkeypatch.setenv("THINGPRISM_DATA_DIR", str(tmp_path))
    for name, before in (("THINGPRISM_HOST", "0.0.0.0"), ("THINGPRISM_PORT", "8736")):  # noqa: S104
        monkeypatch.setenv(name, before)
    cli.main(["all", "--host", "127.0.0.1", "--port", "18736"])
    cli.main(["all"])
    assert seen == [("127.0.0.1", 18736)] * 2


def test_the_server_starts_without_a_time_zone_database() -> None:
    """Nothing imported at startup may build a ZoneInfo: with neither the system's time-zone database
    nor tzdata reachable (a broken desktop bundle), the server must still start."""
    result = subprocess.run(  # noqa: S603 - our own interpreter and script
        [sys.executable, "-c", NO_TIME_ZONES], capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]
