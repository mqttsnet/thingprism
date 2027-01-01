"""Windows of official tools: starting, switching, stopping, finding them again. With fake tools."""

import json
import os
import signal
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from thingprism.integrations.providers.base import Doing, ToolFailed
from thingprism.runner.instances import process as processes
from thingprism.runner.instances.records import Record
from thingprism.runner.protocol import AccountSpec, SwitchSpec

from .computer import Computer, wait_until
from .fake_tools import alive

TOOLS = ["codex", "claude"]


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    yield made
    made.close()


def signed_in(computer: Computer, tool: str, email: str = "a@example.com") -> AccountSpec:
    account = computer.account(tool)
    computer.sign_in(account, email)
    return account


def failure(call) -> str:
    with pytest.raises(ToolFailed) as caught:
        call()
    return caught.value.reason.code


@pytest.mark.parametrize("tool", TOOLS)
def test_a_start_uses_the_accounts_own_directory_and_a_clean_environment(
    computer: Computer, tool: str
) -> None:
    computer.environ |= {
        "OPENAI_API_KEY": "sk-mine",
        "ANTHROPIC_API_KEY": "sk-mine",
        "NODE_OPTIONS": "--require x",
    }
    account = signed_in(computer, tool)
    record = computer.supervisor.start(computer.spec(account, args="--flag 'two words'"))
    wait_until(lambda: computer.tools.started)
    call = computer.tools.started[-1]
    assert call["pid"] == record.process.pid
    assert call["cwd"] == str(computer.project)
    assert call["argv"][-2:] == ["--flag", "two words"]
    home = str(computer.homes(account).account)
    assert home in (call["env"].get("CODEX_HOME"), call["env"].get("CLAUDE_CONFIG_DIR"))
    assert call["env"]["HOME"] == str(computer.home)
    own_key = {"codex": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY"}[tool]
    assert not {own_key, "NODE_OPTIONS"} & set(call["names"])
    assert record.verified
    # What described the environment is gone, and never was readable by others.
    left = [p.name for p in computer.profiles.run.iterdir() if p.suffix == ".sh"]
    assert left == []


@pytest.mark.parametrize(
    ("version", "typed", "expected"),
    [
        ("codex-cli 0.180.0", "", True),
        ("codex-cli 0.156.0", "--flag", True),
        ("codex-cli 0.155.1", "", False),
        ("codex-cli 0.98.0", "", False),
        ("codex-cli 1.0.0-alpha.2", "", True),
        ("codex-cli", "", False),
        ("codex-cli 0.180.0", "--no-daemon", False),
        ("codex-cli 0.180.0", "--remote=ws://x", False),
    ],
)
@pytest.mark.parametrize("existing", [True, False])
def test_codex_does_its_work_in_the_window_itself(
    computer: Computer, version: str, typed: str, expected: bool, existing: bool
) -> None:
    """Else it hands the work to a program in the background, which goes out through the proxy of whoever
    started that first. Older ones refuse the argument, and every one refuses it twice."""
    account = signed_in(computer, "codex")
    if existing:
        home = computer.home / ".codex"
        home.mkdir(exist_ok=True)
        (home / "auth.json").write_bytes((computer.homes(account).used / "auth.json").read_bytes())
        account = computer.account("codex", existing=True, email="a@example.com")
    computer.tools.set(version=version)
    computer.supervisor.start(computer.spec(account, args=typed))
    wait_until(lambda: computer.tools.started)
    argv = computer.tools.started[-1]["argv"]
    assert argv.count("--no-daemon") == (1 if expected or typed == "--no-daemon" else 0)
    assert ("-c" in argv) is not existing


@pytest.mark.parametrize("tool", TOOLS)
def test_a_tool_that_takes_long_to_give_up_has_not_opened(computer: Computer, tool: str) -> None:
    """Its process is there for seconds. That it exists does not mean that a window has opened."""
    account = signed_in(computer, tool)
    computer.tools.set(refuse="a@example.com", loading=2.5)
    spec = computer.spec(account)
    assert failure(lambda: computer.supervisor.start(spec)) == "tool_ended_early"
    assert computer.supervisor.records.all() == []


@pytest.mark.parametrize("tool", TOOLS)
def test_two_accounts_run_side_by_side(computer: Computer, tool: str) -> None:
    first, second = signed_in(computer, tool, "a@example.com"), signed_in(computer, tool, "b@example.com")
    records = [computer.supervisor.start(computer.spec(account)) for account in (first, second)]
    homes = {c["env"].get("CODEX_HOME") or c["env"].get("CLAUDE_CONFIG_DIR") for c in computer.tools.started}
    assert len(homes) == 2
    assert len({r.process.pid for r in records}) == 2
    assert all(processes.state(r.process) == "running" for r in records)


def test_an_action_waits_for_the_background_look(computer: Computer, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every few seconds each window is looked at. Who clicks in that moment did nothing wrong."""
    record = computer.supervisor.start(computer.spec(signed_in(computer, "codex")))
    looking, go_on = threading.Event(), threading.Event()
    real = computer.supervisor._doing

    def slow(seen: Record) -> Doing:
        if threading.current_thread() is look:
            looking.set()
            assert go_on.wait(20)
        return real(seen)

    monkeypatch.setattr(computer.supervisor, "_doing", slow)
    look = threading.Thread(target=computer.supervisor.look)
    look.start()
    assert looking.wait(20)
    threading.Timer(0.5, go_on.set).start()
    assert computer.supervisor.stop(record.instance_id).state == "ended"
    look.join(20)
    assert computer.supervisor.look() == []


def test_clicking_twice_opens_one_window(computer: Computer) -> None:
    account = signed_in(computer, "codex")
    spec = computer.spec(account)
    outcomes: list[str] = []

    def click() -> None:
        try:
            computer.supervisor.start(spec)
            outcomes.append("opened")
        except ToolFailed as exc:
            outcomes.append(exc.reason.code)

    clicks = [threading.Thread(target=click) for _ in range(4)]
    for click_ in clicks:
        click_.start()
    for click_ in clicks:
        click_.join()
    assert sorted(outcomes) == ["opened", "window_busy", "window_busy", "window_busy"]
    assert len(computer.tools.started) == 1
    assert failure(lambda: computer.supervisor.start(spec)) == "window_already_open"


@pytest.mark.parametrize("tool", TOOLS)
def test_a_switch_goes_on_with_the_same_conversation(computer: Computer, tool: str) -> None:
    first, second = signed_in(computer, tool, "a@example.com"), signed_in(computer, tool, "b@example.com")
    spec = computer.spec(first)
    before = computer.supervisor.start(spec)
    conversation = computer.tools.started[0]["conversation"]
    wait_until(
        lambda: computer.supervisor.look() or computer.supervisor.running(spec.instance_id).conversation_id
    )
    to = spec.model_copy(update={"account": second, "run_id": uuid.uuid4()})
    done = computer.supervisor.switch(SwitchSpec(to=to, back=spec, wait_seconds=5))
    assert done.account_changed and done.record.account_id == second.id
    assert done.record.conversation_id == conversation
    assert computer.tools.started[1]["resumed"] == conversation
    assert processes.state(before.process) == "gone"


def test_a_switch_waits_for_the_step_and_gives_up_without_touching_the_window(computer: Computer) -> None:
    first, second = (
        signed_in(computer, "claude", "a@example.com"),
        signed_in(computer, "claude", "b@example.com"),
    )
    spec = computer.spec(first)
    record = computer.supervisor.start(spec)
    computer.tools.set(busy=True)
    own = Path(record.home) / "sessions" / f"{record.process.pid}.json"
    wait_until(lambda: '"busy"' in own.read_text())
    to = spec.model_copy(update={"account": second, "run_id": uuid.uuid4()})
    assert (
        failure(lambda: computer.supervisor.switch(SwitchSpec(to=to, back=spec, wait_seconds=0.6)))
        == "step_not_finished"
    )
    assert processes.state(record.process) == "running"
    threading.Timer(0.5, lambda: computer.tools.set(busy=False)).start()
    assert computer.supervisor.switch(SwitchSpec(to=to, back=spec, wait_seconds=10)).account_changed


def test_an_account_that_is_not_signed_in_leaves_the_window_alone(computer: Computer) -> None:
    first = signed_in(computer, "codex")
    spec = computer.spec(first)
    record = computer.supervisor.start(spec)
    to = spec.model_copy(update={"account": computer.account("codex"), "run_id": uuid.uuid4()})
    assert failure(lambda: computer.supervisor.switch(SwitchSpec(to=to, back=spec))) == "sign_in_missing"
    assert computer.supervisor.running(spec.instance_id).run_id == record.run_id
    assert processes.state(record.process) == "running"


def test_a_tool_that_keeps_conversations_apart_is_not_closed_for_a_switch(
    computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another account could not go on with it. Said before anything is touched."""
    first = signed_in(computer, "claude", "a@example.com")
    second = signed_in(computer, "claude", "b@example.com")
    spec = computer.spec(first)
    record = computer.supervisor.start(spec)
    wait_until(
        lambda: computer.supervisor.look() or computer.supervisor.running(spec.instance_id).conversation_id
    )
    isolation = computer.supervisor.preparer.provider("claude").isolation
    assert isolation is not None
    apart = tuple(shared for shared in isolation.shared if shared.group != "history")
    monkeypatch.setattr(type(isolation), "shared", apart)
    to = spec.model_copy(update={"account": second, "run_id": uuid.uuid4()})
    why = failure(lambda: computer.supervisor.switch(SwitchSpec(to=to, back=spec, wait_seconds=5)))
    assert why == "conversation_not_shared"
    assert processes.state(record.process) == "running"


@pytest.mark.parametrize("tool", TOOLS)
def test_a_failed_switch_opens_the_old_account_again(computer: Computer, tool: str) -> None:
    first, second = signed_in(computer, tool, "a@example.com"), signed_in(computer, tool, "b@example.com")
    spec = computer.spec(first)
    computer.supervisor.start(spec)
    conversation = computer.tools.started[0]["conversation"]
    computer.tools.set(refuse="b@example.com")
    to = spec.model_copy(update={"account": second, "run_id": uuid.uuid4()})
    done = computer.supervisor.switch(SwitchSpec(to=to, back=spec, wait_seconds=5))
    assert not done.account_changed
    assert done.reason is not None and done.reason.code == "tool_ended_early"
    assert done.record.account_id == first.id
    assert computer.tools.started[-1]["resumed"] == conversation


def test_somebody_else_signed_in_is_noticed(computer: Computer) -> None:
    account = signed_in(computer, "codex", "a@example.com")
    spec = computer.spec(account)
    computer.supervisor.start(spec)
    computer.supervisor.stop(spec.instance_id)
    computer.sign_in(account, "someone@example.com")
    assert failure(lambda: computer.supervisor.start(spec)) == "wrong_account"
    assert len(computer.tools.started) == 1


def workspace(number: int, name: str | None = None, kind: str = "workspace") -> dict[str, str | None]:
    return {"id": f"workspace-{number}", "name": name, "kind": kind}


def test_another_workspace_of_the_same_address_is_another_account(computer: Computer) -> None:
    computer.tools.set(workspace=workspace(1, "公司"))
    account = signed_in(computer, "codex")
    spec = computer.spec(account)
    computer.supervisor.start(spec)
    computer.supervisor.stop(spec.instance_id)
    # A version that does not tell is no other workspace, and neither is the one that tells again.
    for silent in (True, False):
        computer.tools.set(no_workspaces=silent)
        computer.supervisor.start(spec)
        computer.supervisor.stop(spec.instance_id)
    opened = len(computer.tools.started)
    computer.tools.set(workspace=workspace(2, "另一家"))
    computer.sign_in(account, "a@example.com")
    assert failure(lambda: computer.supervisor.start(spec)) == "wrong_workspace"
    assert len(computer.tools.started) == opened


def test_a_sign_in_from_before_the_workspace_was_told_is_completed_quietly(computer: Computer) -> None:
    computer.tools.set(workspace=workspace(1), no_workspaces=True)
    account = signed_in(computer, "codex")
    spec = computer.spec(account)
    computer.supervisor.start(spec)
    computer.supervisor.stop(spec.instance_id)
    home = computer.homes(account).used
    before = computer.profiles.known_identity(home)
    assert before is not None and before.key is not None and "." not in before.key
    computer.tools.set(no_workspaces=False)
    computer.supervisor.start(spec)
    computer.supervisor.stop(spec.instance_id)
    after = computer.profiles.known_identity(home)
    assert after is not None and after.key is not None and after.key.startswith(f"{before.key}.")
    computer.tools.set(workspace=workspace(2))
    computer.sign_in(account, "a@example.com")
    assert failure(lambda: computer.supervisor.start(spec)) == "wrong_workspace"


def test_the_sign_in_of_the_computer_itself_is_looked_at_as_well(computer: Computer) -> None:
    computer.tools.set(workspace=workspace(1))
    key = computer.sign_in(computer.account("codex"), "a@example.com").identity
    assert key is not None
    home = computer.home / ".codex"
    home.mkdir(exist_ok=True)
    for number, expected in ((1, None), (2, "wrong_workspace")):
        auth = {"email": "a@example.com", "workspace": workspace(number)}
        (home / "auth.json").write_text(json.dumps(auth))
        account = computer.account("codex", existing=True, email="a@example.com", identity=key.key)
        spec = computer.spec(account)
        if expected:
            assert failure(lambda spec=spec: computer.supervisor.start(spec)) == expected
        else:
            computer.supervisor.start(spec)
            computer.supervisor.stop(spec.instance_id)


def test_one_conversation_is_open_once(computer: Computer) -> None:
    account = signed_in(computer, "codex")
    computer.supervisor.start(computer.spec(account))
    wait_until(lambda: computer.supervisor.look() or computer.supervisor.records.all()[0].conversation_id)
    conversation = computer.supervisor.records.all()[0].conversation_id
    assert (
        failure(lambda: computer.supervisor.start(computer.spec(account, resume=conversation)))
        == "conversation_open"
    )


def test_stopping_ends_the_helpers_even_when_the_tool_does_not_listen(computer: Computer) -> None:
    account = signed_in(computer, "codex")
    computer.tools.set(child=True, ignore_sigterm=True)
    spec = computer.spec(account)
    record = computer.supervisor.start(spec)
    child = int((computer.tools.bin / "child.pid").read_text())
    state = computer.supervisor.stop(spec.instance_id, grace=0.5)
    assert state.state == "ended"
    assert not alive(record.process.pid) and not alive(child)


def test_windows_are_found_again_after_a_restart(computer: Computer) -> None:
    account = signed_in(computer, "claude")
    kept, closed = computer.spec(account), computer.spec(account)
    record = computer.supervisor.start(kept)
    gone = computer.supervisor.start(closed)
    os.kill(gone.process.pid, signal.SIGKILL)
    wait_until(lambda: processes.state(gone.process) == "gone")
    again = computer.new_supervisor()
    states = {s.instance_id: s.state for s in again.all()}
    assert states == {kept.instance_id: "running", closed.instance_id: "ended"}
    assert again.running(kept.instance_id).process == record.process
    assert again.stop(kept.instance_id).state == "ended"
    assert again.all() == []


def test_a_reused_process_number_is_not_ours(computer: Computer) -> None:
    account = signed_in(computer, "codex")
    spec = computer.spec(account)
    record = computer.supervisor.start(spec)
    # The number now belongs to a program that started at another time.
    other = record.model_copy(
        update={"process": processes.ProcessId(pid=record.process.pid, started=record.process.started - 1000)}
    )
    computer.supervisor.records.put(other)
    assert computer.supervisor.stop(spec.instance_id).state == "ended"
    assert alive(record.process.pid)
    os.kill(record.process.pid, signal.SIGKILL)


def test_a_window_the_system_says_nothing_about_is_left_alone(
    computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = signed_in(computer, "codex")
    spec = computer.spec(account)
    record = computer.supervisor.start(spec)
    with monkeypatch.context() as patch:
        patch.setattr(processes, "state", lambda _known: processes.Known.UNKNOWN)
        assert computer.supervisor.stop(spec.instance_id).state == "unknown"
        assert failure(lambda: computer.supervisor.start(spec)) == "window_unknown"
        assert [s.state for s in computer.supervisor.look()] == ["unknown"]
    assert alive(record.process.pid)
    assert computer.supervisor.running(spec.instance_id)


def test_a_closed_window_is_reported_with_its_reason(computer: Computer) -> None:
    account = signed_in(computer, "codex")
    spec = computer.spec(account)
    computer.supervisor.start(spec)
    computer.supervisor.look()
    computer.tools.set(exit=3)
    ended: list = []
    wait_until(lambda: ended.extend(s for s in computer.supervisor.look() if s.state == "ended") or ended)
    assert ended[0].exit_code == 3 and ended[0].reason.code == "window_failed"
    assert computer.supervisor.records.all() == []


def test_waiting_for_the_user_shows(computer: Computer) -> None:
    account = signed_in(computer, "claude")
    spec = computer.spec(account)
    computer.supervisor.start(spec)
    computer.tools.set(waiting=True)
    wait_until(lambda: any(s.activity == "waiting" for s in computer.supervisor.look()))


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"working_dir": "/not/there"}, "working_dir_missing"),
        ({"args": "'open"}, "args_unreadable"),
        ({"open_mode": "desktop"}, "tool_not_found"),
    ],
)
def test_what_is_missing_is_named(computer: Computer, change: dict[str, str], code: str) -> None:
    account = signed_in(computer, "codex")
    assert failure(lambda: computer.supervisor.start(computer.spec(account, **change))) == code
    assert computer.supervisor.records.all() == []


def test_scripts_of_starts_that_never_came_about_do_not_stay(computer: Computer) -> None:
    """Killed between writing and starting: the environment stands in them, with a password or a key."""
    account = signed_in(computer, "claude", "a@example.com")
    record = computer.supervisor.start(computer.spec(account, terminal="thingprism"))
    run = computer.profiles.run
    own = {path.name for path in run.iterdir() if path.name.startswith(str(record.run_id))}
    assert own, "the screen of the open window"
    dead, young = str(uuid.uuid4()), str(uuid.uuid4())
    for name in (
        f"{dead}.sh",
        f"{dead}.command",
        f"{dead}.pid",
        f"{dead}.screen.json",
        f".{dead}.sh.ab12.tp",
        f"{young}.sh",
    ):
        (run / name).write_text("export KEY=secret")
    (run / "something-else.sh").write_text("not ours")
    for path in run.iterdir():
        if not path.name.startswith(young):
            os.utime(path, (1, 1))
    computer.supervisor.tidy()
    left = {path.name for path in run.iterdir()}
    assert own <= left and {f"{young}.sh", "something-else.sh"} <= left
    assert not [name for name in left if dead in name]
