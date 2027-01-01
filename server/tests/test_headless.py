"""A computer without a screen: staying in the background, a newer version, and leaving nothing behind. What
systemd and the shell script do is tried in containers and in ``scripts/release``."""

import re
import subprocess
import sys
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
import psutil
import pytest

from thingprism.core.reasons import reason
from thingprism.integrations.providers.common.files import write_json
from thingprism.integrations.web import releases
from thingprism.integrations.web.releases import Asset, Release, ReleaseError
from thingprism.runner import background, command_line, installed
from thingprism.runner.connections import Connection, Connections
from thingprism.runner.joining import JoinRefused

from .computer import wait_until

RUNNER = """#!{python}
import signal, subprocess, sys, time
sys.path[:0] = {path!r}
from pathlib import Path
from thingprism.runner import background
root = Path(sys.argv[sys.argv.index("--dir") + 1])
with background.working(root):
    window = subprocess.Popen(["sleep", "60"], start_new_session=True)
    (root / "window").write_text(str(window.pid))
    signal.sigwait([signal.SIGTERM])
"""
"""What ``thingprism runner`` is to the outside: it holds the lock, has a window open, and ends when asked."""


@pytest.fixture
def program(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """On a system without systemd for users."""
    monkeypatch.setattr(background, "_has_systemd", lambda: False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    file = tmp_path / "thingprism"
    file.write_text(RUNNER.format(python=sys.executable, path=sys.path))
    file.chmod(0o755)
    return file


def test_without_systemd_it_works_at_once_and_says_what_to_run_at_boot(tmp_path: Path, program: Path) -> None:
    root = tmp_path / "tp"
    assert not background.is_running(root)
    now = background.start(root, program)
    try:
        assert (now.by, now.lasting, now.log) == ("itself", False, root / "run" / "runner.log")
        wait_until(lambda: background.is_running(root) and (root / "window").exists())
        assert not background.in_a_terminal(root)
        first = (root / "run" / "runner.json").read_text()
        window = psutil.Process(int((root / "window").read_text()))

        background.start(root, program)  # as after an update
        # The new one is there when it has its window: before that the file names the one of the old.
        wait_until(
            lambda: background.is_running(root) and (root / "window").read_text() not in ("", str(window.pid))
        )
        assert (root / "run" / "runner.json").read_text() != first
        assert window.is_running(), "its windows go on"
        window.kill()
    finally:
        background.stop(root)
    wait_until(lambda: not background.is_running(root))
    assert not (root / "run" / "runner.json").exists() and not (root / "run" / "runner.log").exists()
    psutil.Process(int((root / "window").read_text())).kill()


@pytest.fixture
def at_boot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[subprocess.Popen[bytes]]:
    """The line that runs when the computer starts, for a server that is not there: nobody but that process
    itself knows that it was started."""
    monkeypatch.setenv("HOME", str(tmp_path))
    folder = tmp_path / ".thingprism" / "s" / "a1"
    (folder / "run").mkdir(parents=True)
    connection = Connection(
        id="a1",
        server="http://127.0.0.1:1",
        device_id=uuid.uuid4(),
        token="t",
        workspace="家",
        workspace_id=uuid.uuid4(),
        person="Mei",
        joined_at=datetime.now(UTC),
    )
    write_json(folder / "connection.json", connection.model_dump(mode="json"), mode=0o600)
    line = [sys.executable, "-m", "thingprism.cli", "runner", "--dir", str(tmp_path / ".thingprism")]
    running = subprocess.Popen(line, start_new_session=True, stderr=subprocess.DEVNULL)  # noqa: S603
    try:
        wait_until(lambda: Connections(tmp_path / ".thingprism").is_worked_for("a1"), 60)
        yield running
    finally:
        running.terminate()
        running.wait(30)


def test_uninstalling_ends_what_the_line_at_boot_has_started(
    at_boot: subprocess.Popen[bytes], there: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert background.is_running(there) and not background.in_a_terminal(there)
    assert command_line.uninstall(there, ask=False, forget=False) == 0
    assert at_boot.wait(5) == 0 and not there.exists()
    told = capsys.readouterr().out
    assert "已经卸载" in told and f"{there / 'app' / 'current' / 'thingprism'} runner" in told, (
        "the line itself is where only its owner can take it away"
    )


def test_uninstalling_says_that_it_has_ended_the_one_in_another_terminal(
    there: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(background, "in_a_terminal", lambda _root: True)
    monkeypatch.setattr(background, "stop", lambda _root: True)
    assert command_line.uninstall(there, ask=False, forget=False) == 0
    assert "另一个终端里运行的 thingprism runner 也结束了" in capsys.readouterr().out


def test_nothing_is_deleted_while_it_cannot_be_ended(
    at_boot: subprocess.Popen[bytes],
    there: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def not_yours(_self: psutil.Process) -> None:
        raise psutil.AccessDenied

    monkeypatch.setattr(psutil.Process, "terminate", not_yours)
    assert command_line.uninstall(there, ask=False, forget=True) == 1
    assert "什么都没有删" in capsys.readouterr().err
    assert at_boot.poll() is None and installed.program(there) is not None and Connections(there).all()
    assert (there / "run" / "runner.json").exists(), "it can be found the next time"


def test_a_service_comes_back_when_nothing_was_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    background.unit_file().parent.mkdir(parents=True)
    background.unit_file().write_text("x")
    asked: list[tuple[str, ...]] = []
    monkeypatch.setattr(background, "_systemctl", lambda *words: asked.append(words) or True)
    monkeypatch.setattr(background, "is_running", lambda _root: True)
    assert background.stop(tmp_path) is False and background.unit_file().is_file()
    assert [words[:2] for words in asked] == [("disable", "--now"), ("enable", "--now")]


def test_an_update_takes_over_from_the_line_at_boot_and_leaves_a_terminal_alone(
    at_boot: subprocess.Popen[bytes],
    program: Path,
    there: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(installed, "program", lambda _root: program)
    monkeypatch.setattr(psutil.Process, "terminal", lambda _self: "/dev/pts/7")
    assert background.in_a_terminal(there) and command_line.updated(there) == 0
    assert at_boot.poll() is None and "另一个终端" in capsys.readouterr().out

    monkeypatch.setattr(psutil.Process, "terminal", lambda _self: None)
    assert command_line.updated(there) == 0
    try:
        assert at_boot.wait(5) == 0, "it would have gone on with the old program"
        wait_until(lambda: background.is_running(there) and (there / "window").exists())
        assert "另一个终端" not in capsys.readouterr().out
    finally:
        assert background.stop(there)
        psutil.Process(int((there / "window").read_text())).kill()


def test_a_service_ends_only_the_runner_and_gives_up_without_a_server() -> None:
    text = background.UNIT.format(program="/h/app/current/thingprism", root="/h", not_connected=2)
    assert "KillMode=process" in text and "RestartPreventExitStatus=2" in text
    assert 'ExecStart="/h/app/current/thingprism" runner --dir "/h"' in text


def test_a_runner_without_a_server_says_so_with_that_status(tmp_path: Path) -> None:
    command = [sys.executable, "-m", "thingprism.cli", "runner", "--dir", str(tmp_path)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)  # noqa: S603
    assert done.returncode == background.NOT_CONNECTED and "连接电脑" in done.stderr


# ------------------------------------------------------------------ a newer version


def release(version: str, *assets: str, prerelease: bool = False) -> Release:
    files = tuple(Asset(name, "", 1) for name in assets)
    return Release(version, version, "", {}, "", datetime.now(UTC), prerelease, files)


@pytest.mark.parametrize(
    ("there", "wanted"),
    [
        ([release("9.1.0", "connect.sh"), release("9.0.0", "connect.sh")], "9.1.0"),
        ([release("9.2.0"), release("9.1.0", "connect.sh")], "9.1.0"),  # nothing for such a computer
        ([release("9.2.0-rc.1", "connect.sh", prerelease=True)], None),
        ([release("0.0.1", "connect.sh")], None),  # never an older one
        ([release(installed.__version__, "connect.sh")], None),
        ([], None),
    ],
)
def test_only_a_newer_published_version(
    there: list[Release], wanted: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(releases, "list_releases", lambda *_args, **_more: there)
    found = installed.newest()
    assert (found.version if found else None) == wanted


def test_the_script_comes_from_the_project_and_only_over_https(monkeypatch: pytest.MonkeyPatch) -> None:
    address = installed.script_address("9.9.9")
    assert address == "https://github.com/mqttsnet/thingprism/releases/download/v9.9.9/connect.sh"

    def read(answer: Callable[[httpx2.Request], httpx2.Response], longest: int = 100) -> bytes:
        return releases.read_asset(address, longest, transport=httpx2.MockTransport(answer))

    assert read(lambda _r: httpx2.Response(200, text="#!/bin/sh")) == b"#!/bin/sh"
    for wrong in (
        lambda _r: httpx2.Response(404),
        lambda _r: httpx2.Response(200, text="x" * 101),
        lambda r: (
            httpx2.Response(302, headers={"location": "http://x.test/"})
            if r.url.scheme == "https"
            else httpx2.Response(200, text="#!/bin/sh")
        ),
    ):
        with pytest.raises(ReleaseError):
            read(wrong)


def test_the_page_names_the_files_as_the_script_does() -> None:
    script = (Path(__file__).parents[2] / "deploy" / "headless" / "connect.sh").read_text()
    [name] = re.findall(r'file="(ThingPrism_[^"]+)"', script)
    for architecture in installed.ARCHITECTURES:
        assert f"ARCH={architecture} " in script
        written = name.replace("${VERSION}", "1.2.3").replace("$ARCH", architecture)
        assert written == installed.program_name("1.2.3", architecture)
        assert installed.program_address("1.2.3", architecture).endswith(f"/v1.2.3/{written}")


def test_a_program_from_elsewhere_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(installed, "newest", lambda: pytest.fail("it is not even looked for"))
    assert command_line.update(tmp_path) == command_line.uninstall(tmp_path, ask=False, forget=False) == 1
    assert capsys.readouterr().err.count("不是用那一行命令装的") == 2


# ------------------------------------------------------------------ and away


@pytest.fixture
def there(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """As ``connect.sh`` leaves it, after one update."""
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / ".thingprism"
    for version in ("1.0.0", "1.1.0"):
        folder = root / "app" / version / "thingprism"
        folder.mkdir(parents=True)
        (folder / "thingprism").write_text("#!/bin/sh\n")
    (root / "app" / "current").symlink_to("1.1.0/thingprism")
    (tmp_path / ".local" / "bin").mkdir(parents=True)
    (tmp_path / ".local" / "bin" / "thingprism").symlink_to(root / "app" / "current" / "thingprism")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(root / "app" / "1.1.0" / "thingprism" / "thingprism"))
    monkeypatch.setattr(background, "_has_systemd", lambda: False)
    return root


def test_versions_nobody_uses_are_put_away(there: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (there / "s" / "a1" / "run").mkdir(parents=True)
    (there / "s" / "a1" / "run" / "x.screen.json").write_text("{}")
    monkeypatch.setattr(installed.known, "find", lambda *_: object())
    installed.tidy(there)
    assert (there / "app" / "1.0.0").is_dir(), "a window may have been opened with it"
    monkeypatch.setattr(installed.known, "find", lambda *_: None)
    installed.tidy(there)
    assert sorted(p.name for p in (there / "app").iterdir()) == ["1.1.0", "current"]


def test_uninstalling_takes_what_was_installed_and_nothing_else(
    there: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (there / "s" / "a1" / "accounts").mkdir(parents=True)
    (there / "notes.txt").write_text("mine")
    (there.parent / ".local" / "bin" / "other").write_text("mine")
    assert command_line.uninstall(there, ask=False, forget=False) == 0
    assert sorted(p.name for p in there.iterdir()) == ["notes.txt", "s"]
    assert [p.name for p in (there.parent / ".local" / "bin").iterdir()] == ["other"]
    told = capsys.readouterr().out
    assert "已经卸载" in told and str(there / "s") in told, "it says what it has left"


def test_nothing_is_left_where_nothing_was(there: Path) -> None:
    (there / "s").mkdir()
    (there / "run").mkdir()
    (there / "run" / "0123.lock").touch()
    assert command_line.uninstall(there, ask=False, forget=True) == 0
    assert not there.exists()


def test_nothing_is_removed_while_a_window_is_open(there: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuses(*_args: Any) -> None:
        raise JoinRefused(reason("join_windows_open", count=1))

    monkeypatch.setattr(Connections, "all", lambda _self: [object()])
    monkeypatch.setattr(Connections, "check_windows", refuses)
    monkeypatch.setattr(background, "stop", lambda _root: pytest.fail("the windows need it"))
    monkeypatch.setattr("builtins.input", lambda _question: pytest.fail("there is nothing to agree to"))
    with pytest.raises(JoinRefused):
        command_line.uninstall(there, ask=True, forget=False)
    assert installed.program(there) is not None


def _nobody(_question: str) -> str:
    raise EOFError


def test_an_answer_may_come_from_a_script(tmp_path: Path) -> None:
    """``echo y | thingprism runner --join …`` has always worked."""
    ask = [sys.executable, "-c", "from thingprism.runner.command_line import _agreed; print(_agreed('? '))"]
    for given, wanted in (("y\n", "? True"), ("\n", "? False")):
        done = subprocess.run(ask, input=given, capture_output=True, text=True, timeout=60, check=True)  # noqa: S603
        assert done.stdout.strip() == wanted


def test_connecting_asks_and_needs_somebody_to_ask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class About:
        workspace, person = "家", "Mei"

    class Found:
        server = "https://tp.example"

    joined: list[str] = []
    monkeypatch.setattr(Connections, "look", lambda _self, _link: (Found, About))
    monkeypatch.setattr(Connections, "join", lambda _self, link: joined.append(link) or object())
    monkeypatch.setattr(command_line, "_work_on", lambda _root: None)
    monkeypatch.setattr("builtins.input", _nobody)
    assert command_line.connect(tmp_path, "x", ask=True) == 1 and not joined
    told = capsys.readouterr()
    assert "https://tp.example" in told.out and "Mei" in told.out and "--yes" in told.err
    for answer, done in (("n", 1), ("", 1), ("y", 0), ("是", 0)):
        monkeypatch.setattr("builtins.input", lambda _question, answer=answer: answer)
        assert command_line.connect(tmp_path, "x", ask=True) == done
    assert joined == ["x", "x"]
    assert command_line.connect(tmp_path, "x", ask=False) == 0
