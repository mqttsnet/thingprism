"""Staying awake while a window works: when, when not, and that it ends with us."""

import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.integrations.providers.base import Activity
from thingprism.modules.devices.models import Device
from thingprism.runner import awake
from thingprism.runner.awake import ASKED_SECONDS, LINGER_SECONDS, Awake, ExecutionState
from thingprism.runner.host import Host
from thingprism.runner.protocol import Ask

from .computer import Computer, wait_until
from .conftest import login_as
from .fake_tools import alive
from .test_devices import code, devices, two

__all__ = ["two"]
BUSY, IDLE, WAITING, UNKNOWN = Activity.BUSY, Activity.IDLE, Activity.WAITING, Activity.UNKNOWN


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    yield made
    made.close()


class FakeHold:
    def __init__(self) -> None:
        self.begun = self.ended = 0
        self.works = self.holds = True

    def begin(self) -> bool:
        self.begun += 1
        self.holds = True
        return self.works

    def lasts(self) -> bool:
        return self.holds

    def end(self) -> None:
        self.ended += 1


class Desk:
    def __init__(self, computer: Computer) -> None:
        self.now, self.mains, self.hold = 1000.0, True, FakeHold()
        self.awake = Awake(
            computer.machine, hold=self.hold, on_mains=lambda: self.mains, clock=lambda: self.now
        )
        self.awake.want("server", True)

    def after(self, seconds: float, activity: Activity) -> str:
        self.now += seconds
        self.awake.look(activity)
        return self.awake.state

    @property
    def held(self) -> bool:
        return self.hold.begun > self.hold.ended


@pytest.fixture
def desk(computer: Computer) -> Desk:
    return Desk(computer)


# ------------------------------------------------------------------ when


def test_it_is_held_while_a_window_works_and_a_little_longer(desk: Desk) -> None:
    assert [desk.after(2, a) for a in (IDLE, UNKNOWN, WAITING)] == ["idle"] * 3 and desk.hold.begun == 0
    assert desk.after(2, BUSY) == "holding" and desk.held
    assert desk.after(LINGER_SECONDS - 1, IDLE) == "holding", "a pause between two steps"
    assert desk.after(1, BUSY) == "holding" and desk.hold.begun == 1, "and not begun again for each step"
    assert desk.after(LINGER_SECONDS + 1, IDLE) == "idle" and not desk.held


def test_an_open_question_holds_it_for_a_while_and_not_all_night(desk: Desk) -> None:
    desk.after(2, BUSY)
    assert desk.after(ASKED_SECONDS - 1, WAITING) == "holding", "the answer may come from elsewhere"
    assert desk.after(2, WAITING) == "idle" and not desk.held
    assert desk.after(2, WAITING) == "idle", "and the same question does not bring it back"


def test_never_on_battery(desk: Desk) -> None:
    desk.mains = False
    assert desk.after(2, BUSY) == "battery" and desk.hold.begun == 0
    desk.mains = True
    assert desk.after(20, BUSY) == "holding"
    desk.mains = False
    assert desk.after(20, BUSY) == "battery" and not desk.held


def test_only_where_it_is_wanted(desk: Desk) -> None:
    desk.after(2, BUSY)
    desk.awake.want("another server", False)
    assert desk.after(2, BUSY) == "off" and not desk.held
    desk.awake.want("another server", True)
    assert desk.after(2, BUSY) == "holding"
    desk.awake.stop()
    assert not desk.held


def test_before_any_server_has_said_so_nothing_is_held(computer: Computer) -> None:
    awake = Awake(computer.machine, hold=FakeHold(), on_mains=lambda: True)
    awake.look(BUSY)
    assert awake.state == "off"


def test_what_ends_by_itself_is_not_begun_again_and_again(desk: Desk) -> None:
    desk.after(2, BUSY)
    desk.hold.holds = False
    assert [desk.after(2, BUSY) for _ in range(5)] == ["unavailable"] * 5 and desk.hold.begun == 1
    assert desk.after(awake.AGAIN_AFTER_SECONDS, BUSY) == "holding"


# ------------------------------------------------------------------ how


@pytest.mark.skipif(sys.platform != "linux", reason="the program of Linux")
def test_on_linux_by_its_own_program(computer: Computer) -> None:
    computer.tools.install("systemd-inhibit")
    desk = Awake(computer.machine, on_mains=lambda: True)
    desk.want("server", True)
    desk.look(BUSY)
    call = computer.tools.wait_for_call("systemd-inhibit")
    assert "--what=idle" in call["argv"] and "sleep" not in " ".join(call["argv"])
    assert desk.state == "holding" and alive(call["child"])
    desk.stop()
    wait_until(lambda: not alive(call["child"]))


@pytest.mark.skipif(sys.platform != "linux", reason="the program of Linux")
def test_it_ends_with_us_however_we_end(computer: Computer) -> None:
    computer.tools.install("systemd-inhibit")
    ours = (
        "import sys, time; from pathlib import Path\n"
        "from thingprism.integrations.providers.base import Machine\n"
        "from thingprism.runner.awake import hold_for\n"
        "find = lambda name: Path(sys.argv[1]) / name\n"
        "m = Machine(system='linux', home=Path('/'), environ={}, find_command=find)\n"
        "assert hold_for(m).begin(); time.sleep(60)"
    )
    us = subprocess.Popen([sys.executable, "-c", ours, str(computer.tools.bin)])  # noqa: S603 - ourselves
    try:
        child = computer.tools.wait_for_call("systemd-inhibit")["child"]
        assert alive(child)
    finally:
        us.send_signal(signal.SIGKILL)
        us.wait()
    wait_until(lambda: not alive(child))


@pytest.mark.skipif(sys.platform != "linux", reason="the program of Linux")
@pytest.mark.parametrize("there", [True, False])
def test_a_linux_that_cannot_says_so(computer: Computer, there: bool) -> None:
    if there:
        computer.tools.install("systemd-inhibit")
        computer.tools.set(no_logind=True)
    desk = Awake(computer.machine, on_mains=lambda: True)
    desk.want("server", True)
    wait_until(lambda: desk.look(BUSY) or desk.state == "unavailable")


def test_on_windows_one_thread_holds_it() -> None:
    told: list[tuple[int, int]] = []

    def tell(state: int) -> int:
        told.append((state, threading.get_ident()))
        return 1

    hold = ExecutionState(tell)
    assert hold.begin() and hold.lasts()
    hold.end()
    assert not hold.lasts()
    assert [state for state, _ in told] == [0x80000001, 0x80000000] and told[0][1] == told[1][1]
    assert told[0][1] != threading.get_ident()
    refused = ExecutionState(lambda _state: 0)
    assert not refused.begin()


# ------------------------------------------------------------------ what the windows do


def test_the_busiest_window_counts(computer: Computer) -> None:
    host = Host(computer.profiles, machine=computer.machine, supervisor=computer.supervisor)
    held = FakeHold()
    host.awake = Awake(computer.machine, hold=held, on_mains=lambda: True)
    host.awake.want("server", True)
    account = computer.account("claude")
    computer.sign_in(account, "a@example.com")
    computer.supervisor.start(computer.spec(account))

    def then(activity: Activity) -> bool:
        host.look()
        host.stay_awake()
        return computer.supervisor.busiest() is activity

    wait_until(lambda: then(IDLE))
    assert held.begun == 0, "an open window alone holds nothing"
    computer.tools.set(busy=True)
    wait_until(lambda: then(BUSY))
    assert host.awake.state == "holding" and held.begun == 1
    host.end()
    assert held.ended == 1


# ------------------------------------------------------------------ the setting


def ask(client: TestClient, token: str, **values: object) -> dict[str, object]:
    data = Ask(wait_seconds=0, **values)  # type: ignore[arg-type]
    response = client.post(
        "/api/runner/ask", json=data.model_dump(mode="json"), headers={"authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_its_owner_decides_and_the_computer_says_what_it_does(
    app: FastAPI, client: TestClient, workspace_id: str, two: dict[str, str]
) -> None:
    runner = TestClient(app)
    assert ask(runner, "token-bob", awake="holding")["keep_awake"] is True
    login_as(client, "bob@example.com")
    shown = devices(client, workspace_id)["Bob 的 Mac"]
    assert (shown["keep_awake"], shown["awake"]) == (True, "holding")
    base = f"/api/workspaces/{workspace_id}/devices/{two['bob']}"
    assert client.patch(base, json={"keep_awake": False}).json()["keep_awake"] is False
    assert ask(runner, "token-bob", awake="off")["keep_awake"] is False
    login_as(client, "ann@example.com")
    assert code(client.patch(base, json={"keep_awake": True})) == "device_private"
    other = devices(client, workspace_id)["Bob 的 Mac"]
    assert (other["keep_awake"], other["awake"]) == (False, None)


def test_a_change_reaches_a_computer_that_is_waiting(
    app: FastAPI, client: TestClient, workspace_id: str, two: dict[str, str]
) -> None:
    from thingprism.modules.devices import service

    answers: list[dict[str, object]] = []

    def wait() -> None:
        data = Ask(wait_seconds=20)
        key, body = {"authorization": "Bearer token-bob"}, data.model_dump(mode="json")
        answers.append(TestClient(app).post("/api/runner/ask", json=body, headers=key).json())

    login_as(client, "bob@example.com")
    waiting = threading.Thread(target=wait, daemon=True)
    waiting.start()
    time.sleep(0.5)
    began = time.monotonic()
    client.patch(f"/api/workspaces/{workspace_id}/devices/{two['bob']}", json={"keep_awake": False})
    waiting.join(10)
    assert answers and answers[0]["keep_awake"] is False and time.monotonic() - began < 5
    assert service.bell.count(uuid.UUID(two["bob"])) > 0


def test_the_servers_own_computer_is_one_in_every_workspace(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    from thingprism.modules.identity.schemas import UserOut
    from thingprism.modules.workspace import service as workspace

    me = UserOut.model_validate(client.get("/api/auth/me").json())
    with app.state.session_factory.begin() as session:
        second = workspace.create_workspace(session, me, "Second")
        rows = [
            Device(workspace_id=id, name="Here", kind="embedded", access="workspace")
            for id in (uuid.UUID(workspace_id), second)
        ]
        session.add_all(rows)
        session.flush()
        here, there = (row.id for row in rows)
    client.patch(f"/api/workspaces/{workspace_id}/devices/{here}", json={"keep_awake": False})
    with app.state.session_factory() as session:
        assert not session.get_one(Device, there).keep_awake
