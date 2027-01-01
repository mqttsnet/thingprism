"""Desktop apps with a window data directory of their own, and the delicate first sign-in."""

import dataclasses
import json
import subprocess
import sys
import threading
import uuid
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import OpenMode, Provider, ToolFailed
from thingprism.integrations.providers.registry import Registry
from thingprism.integrations.providers.registry import registry as real
from thingprism.runner.instances import opening, process, spaces
from thingprism.runner.instances.preparing import Preparer
from thingprism.runner.instances.supervisor import Supervisor

from .computer import Computer, wait_until

APP = """#!{python}
import json, os, sys, time
data = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--user-data-dir=")), None)
if data and not os.path.exists({ignores!r}):
    lock = os.path.join(data, "SingletonLock")
    os.path.lexists(lock) and os.unlink(lock)
    os.symlink("here", lock)
with open({calls!r}, "a") as out:
    out.write(json.dumps({{"env": dict(os.environ), "data": data}}) + "\\n")
while True:
    time.sleep(0.05)
"""


def run_app(command: Sequence[str], env: Mapping[str, str] | None = None) -> "subprocess.Popen[bytes]":
    return subprocess.Popen(command, env=dict(env) if env else None, start_new_session=True)  # noqa: S603


class Vendors(Registry):
    """The real vendors, with desktop apps that this test computer has."""

    def __init__(self, changed: dict[str, Provider]) -> None:
        super().__init__()
        self._changed = changed

    def get(self, provider_id: str) -> Provider | None:
        return self._changed.get(provider_id) or real.get(provider_id)


class Desk:
    def __init__(self, computer: Computer) -> None:
        self.computer = computer
        self.calls_file = computer.root / "app-calls.jsonl"
        self.ignores = computer.root / "ignores-its-data"
        """Once it is there, the apps pass over the folder they are given."""
        changed: dict[str, Provider] = {}
        for name in ("codex", "claude"):
            app = computer.root / "apps" / name / "app"
            app.parent.mkdir(parents=True)
            text = APP.format(python=sys.executable, calls=str(self.calls_file), ignores=str(self.ignores))
            app.write_text(text)
            app.chmod(0o755)
            provider = real.get(name)
            assert provider is not None and provider.desktop is not None
            changed[name] = dataclasses.replace(
                provider,
                desktop=dataclasses.replace(
                    provider.desktop, linux=(str(app),), unproven="",
                    default_data={"linux": f"~/.config/{name}"},
                ),
            )  # fmt: skip
        self.started: list[subprocess.Popen[bytes]] = []
        preparer = Preparer(computer.profiles, Vendors(changed), computer.machine)
        self.supervisor = Supervisor(preparer, start_app=self._start)
        computer.supervisor = self.supervisor

    def _start(self, command: Sequence[str], env: Mapping[str, str] | None, folder: Path) -> int:
        self.started.append(run_app(command, env))
        return self.started[-1].pid

    @property
    def calls(self) -> list[dict[str, Any]]:
        """How the apps were started. An app is seen before it has written that down."""

        def lines() -> list[str]:
            return self.calls_file.read_text().splitlines() if self.calls_file.exists() else []

        wait_until(lambda: len(lines()) == len(self.started))
        return [json.loads(line) for line in lines()]

    def close(self) -> None:
        for each in self.started:
            each.kill()
            each.wait()


@pytest.fixture
def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Desk]:
    monkeypatch.setattr(opening, "SETTLE_SECONDS", 0.1)
    # The fake apps are scripts: their program is the second word, the first is the interpreter.
    monkeypatch.setattr(process, "_program", lambda info: next(iter((info.get("cmdline") or [""])[1:2]), ""))
    computer = Computer(tmp_path)
    made = Desk(computer)
    yield made
    made.close()
    computer.close()


def account_of(desk: Desk, tool: str, email: str = "a@example.com"):
    account = desk.computer.account(tool)
    desk.computer.sign_in(account, email)
    return account


def failure(call) -> str:
    with pytest.raises(ToolFailed) as caught:
        call()
    return caught.value.reason.code


def test_every_window_has_its_own_data_and_its_accounts_directory(desk: Desk) -> None:
    first, second = account_of(desk, "codex", "a@example.com"), account_of(desk, "codex", "b@example.com")
    specs = [desk.computer.spec(a, open_mode="desktop") for a in (first, second)]
    records = [desk.supervisor.start(spec) for spec in specs]
    assert len({c["data"] for c in desk.calls}) == 2
    assert [c["env"]["CODEX_HOME"] for c in desk.calls] == [r.home for r in records]
    assert all(r.verified for r in records)
    # Started again it finds its own data.
    desk.supervisor.stop(specs[0].instance_id)
    desk.supervisor.start(specs[0].model_copy(update={"run_id": uuid.uuid4()}))
    assert desk.calls[-1]["data"] == desk.calls[0]["data"]


def test_the_original_space_is_open_once(desk: Desk) -> None:
    account = account_of(desk, "codex")
    first = desk.computer.spec(account, open_mode="desktop", space="original")
    record = desk.supervisor.start(first)
    assert desk.calls[-1]["data"] is None and record.original_space
    assert (
        failure(lambda: desk.supervisor.start(first.model_copy(update={"instance_id": uuid.uuid4()})))
        == "original_in_use"
    )
    desk.supervisor.stop(first.instance_id)
    # And not while the user has it open outside ThingPrism.
    program = str(desk.computer.root / "apps/codex/app")
    mine = run_app([program])
    try:
        wait_until(lambda: process.find_by_program(Path(program)))
        assert failure(lambda: desk.supervisor.start(first)) == "original_open"
    finally:
        mine.kill()
        mine.wait()


def test_a_copied_space_brings_settings_and_no_sign_in(desk: Desk) -> None:
    original = desk.computer.home / ".config" / "claude"
    original.mkdir(parents=True)
    for name in ("claude_desktop_config.json", "Cookies", "config.json", "Local State"):
        (original / name).write_text("{}")
    spec = desk.computer.spec(account_of(desk, "claude"), open_mode="desktop", space="copy")
    record = desk.supervisor.start(spec)
    assert record.user_data is not None
    copied = {p.name for p in Path(record.user_data).iterdir()} - {".tp", "SingletonLock"}
    assert copied == {"claude_desktop_config.json"}


def sign_in_there(user_data: str | None, account: str) -> None:
    assert user_data is not None
    (Path(user_data) / "config.json").write_text(json.dumps({"lastKnownAccountUuid": account}))


def test_a_new_space_signs_in_alone(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The way of Claude's desktop app, which is switched off until it was tried for real."""
    first, second = account_of(desk, "claude", "a@example.com"), account_of(desk, "claude", "b@example.com")
    one, two = (
        desk.computer.spec(a, open_mode="desktop", name=n) for a, n in ((first, "一"), (second, "二"))
    )
    record = desk.supervisor.start(one)
    assert record.signing_in and not record.verified
    assert desk.calls[-1]["env"]["CLAUDE_CONFIG_DIR"] == record.home
    # While it signs in, no other may open: the link could end up there.
    assert failure(lambda: desk.supervisor.start(two)) == "sign_in_going_on"
    sign_in_there(record.user_data, "account-a")
    (state,) = desk.supervisor.look()
    assert state.verified
    # Now the second one: the user is asked to close the first, and it goes on by itself.
    asked: list[Reason] = []

    def say(why: Reason) -> None:
        asked.append(why)
        threading.Thread(target=desk.supervisor.stop, args=(one.instance_id,)).start()

    other = desk.supervisor.start(two, say)
    assert [a.code for a in asked] == ["close_for_sign_in"] and other.signing_in
    sign_in_there(other.user_data, "account-b")
    desk.supervisor.look()
    # Both are signed in once: from now on they run side by side.
    again = desk.supervisor.start(one.model_copy(update={"run_id": uuid.uuid4()}))
    assert not again.signing_in
    desk.supervisor.look()
    assert {r.verified for r in desk.supervisor.records.all()} == {True}


def test_the_wrong_account_in_the_window_closes_it(desk: Desk) -> None:
    spec = desk.computer.spec(account_of(desk, "claude"), open_mode="desktop")
    record = desk.supervisor.start(spec)
    sign_in_there(record.user_data, "account-a")
    desk.supervisor.look()
    desk.supervisor.stop(spec.instance_id)
    sign_in_there(record.user_data, "someone-else")
    desk.supervisor.start(spec.model_copy(update={"run_id": uuid.uuid4()}))
    (state,) = desk.supervisor.look()
    assert state.state == "ended" and state.reason is not None and state.reason.code == "wrong_account"
    assert desk.supervisor.records.all() == []


def test_an_app_that_passes_over_its_data_is_closed_again(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise it would show whoever is signed in in the original one as this account."""
    monkeypatch.setattr(spaces, "TAKES_SECONDS", 0.3)
    spec = desk.computer.spec(account_of(desk, "claude"), open_mode="desktop")
    record = desk.supervisor.start(spec)
    sign_in_there(record.user_data, "account-a")
    desk.supervisor.look()
    desk.supervisor.stop(spec.instance_id)
    desk.ignores.touch()  # the vendor has changed it, and this space is not new
    again = spec.model_copy(update={"run_id": uuid.uuid4()})
    assert failure(lambda: desk.supervisor.start(again)) == "desktop_data_ignored"
    assert desk.supervisor.records.all() == []
    wait_until(lambda: desk.started[-1].poll() is not None)


def test_others_that_do_not_close(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(spaces, "CLOSE_OTHERS_SECONDS", 0.1)
    account = account_of(desk, "claude")
    program = str(desk.computer.root / "apps/claude/app")
    mine = run_app([program])
    try:
        wait_until(lambda: process.find_all_of(Path(program)))
        assert (
            failure(lambda: desk.supervisor.start(desk.computer.spec(account, open_mode="desktop")))
            == "others_not_closed"
        )
    finally:
        mine.kill()
        mine.wait()


def test_what_was_not_tried_for_real_is_shown_but_not_offered() -> None:
    claude = real.get("claude")
    assert claude is not None
    shown = claude.describe()
    assert shown.open_modes == [OpenMode.CLI]
    assert shown.unproven[OpenMode.DESKTOP].code == "claude_desktop_unproven"
    assert "sign_in_per_space" not in shown.supports


def test_it_is_switched_on_for_each_system_by_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    claude = real.get("claude")
    assert claude is not None and claude.desktop is not None and not claude.desktop_on
    on_mac = dataclasses.replace(
        claude, desktop=dataclasses.replace(claude.desktop, proven_on=frozenset({"macos"}))
    )
    assert on_mac.opens_on("macos") == (OpenMode.DESKTOP, OpenMode.CLI)
    assert on_mac.opens_on("windows") == (OpenMode.CLI,)
    shown = on_mac.describe()
    assert shown.proven_on == {OpenMode.DESKTOP: ["macos"]} and OpenMode.DESKTOP in shown.unproven
    # Whoever tries it for real switches it on for themselves.
    monkeypatch.setenv("THINGPRISM_TRY_DESKTOP", "grok,claude")
    assert claude.opens_on("windows") == (OpenMode.DESKTOP, OpenMode.CLI)
    codex = real.get("codex")
    assert codex is not None and codex.describe().proven_on == {}


def test_what_was_not_tried_is_refused_on_the_computer(desk: Desk) -> None:
    claude = desk.supervisor.preparer.registry.get("claude")
    assert claude is not None and claude.desktop is not None
    spec = desk.computer.spec(account_of(desk, "claude"), open_mode="desktop")
    desktop = dataclasses.replace(
        claude.desktop, unproven="claude_desktop_unproven", proven_on=frozenset({"macos"})
    )
    desk.supervisor.preparer.registry = Vendors({"claude": dataclasses.replace(claude, desktop=desktop)})
    assert failure(lambda: desk.supervisor.start(spec)) == "claude_desktop_unproven"
