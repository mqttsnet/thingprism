"""``thingprism runner``: another computer working for this server, over real HTTP."""

import json
import socket
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.modules.accounts.models import Account
from thingprism.runner.agent import Agent, Watch
from thingprism.runner.host import Host
from thingprism.runner.link import HttpLink, LinkError
from thingprism.runner.outbox import Outbox
from thingprism.runner.protocol import Ask, CommandResult, Happened, Hello, Welcome, Work

from .computer import Computer, wait_until
from .test_devices import add_device


@pytest.fixture
def server(app: FastAPI, client: TestClient) -> Iterator[str]:
    """The same app, listening on a port; ``client`` has started what it runs in the background."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    running = uvicorn.Server(uvicorn.Config(app, port=port, lifespan="off", log_level="warning"))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    wait_until(lambda: running.started)
    yield f"http://127.0.0.1:{port}"
    running.should_exit = True
    thread.join(5)


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    yield made
    made.close()


class Remote:
    def __init__(self, server: str, name: str, computer: Computer) -> None:
        host = Host(computer.profiles, machine=computer.machine, supervisor=computer.supervisor)
        outbox = Outbox(computer.root / "log.jsonl")
        agent = Agent(HttpLink(server, f"token-{name}"), host, name=name, version="1", outbox=outbox)
        self.watch = Watch(host, every=0.2)
        self.watch.listen(outbox.runs)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=agent.run, args=(self.stop,), daemon=True)

    def __enter__(self) -> "Remote":
        self.watch.start()
        self.thread.start()
        return self

    def __exit__(self, *_error: object) -> None:
        self.stop.set()
        self.watch.stop()


def test_a_window_on_another_computer(
    app: FastAPI, client: TestClient, workspace_id: str, server: str, computer: Computer
) -> None:
    device = add_device(app, workspace_id, "owner@example.com", "laptop")
    account = computer.account("codex")
    computer.sign_in(account, "a@example.com")
    with app.state.session_factory.begin() as session:
        session.add(
            Account(
                id=account.id, identity_id=account.id, workspace_id=uuid.UUID(workspace_id), kind="tool",
                provider="codex", name="a", email="a@example.com", device_id=uuid.UUID(device),
                login_method="link",
            )
        )  # fmt: skip
    url = f"/api/workspaces/{workspace_id}/instances"
    body = {"name": "远程", "provider": "codex", "account_id": str(account.id),
            "working_dir": str(computer.project)}  # fmt: skip
    with Remote(server, "laptop", computer):
        made = client.post(url, json=body).json()
        assert made["device_id"] == device

        def state() -> dict[str, Any]:
            return client.get(f"{url}/{made['id']}").json()

        wait_until(lambda: state()["state"] == "running" and state()["conversation_id"])
        assert len(computer.tools.started) == 1
        computer.tools.set(exit=2)
        wait_until(lambda: state()["state"] == "failed")
        assert state()["state_reason"]["params"] == {"exit_code": 2}


def test_a_withdrawn_token_is_told_and_not_tried_all_the_time(server: str) -> None:
    hello = Hello(version="1", name="x", os="Linux", session_id=uuid.uuid4())
    with pytest.raises(LinkError) as caught:
        HttpLink(server, "nobody").hello(hello)
    assert caught.value.code == "invalid_runner_token" and caught.value.lasting
    with pytest.raises(LinkError) as caught:
        HttpLink("http://127.0.0.1:9", "x").hello(hello)
    assert not caught.value.lasting


class Broken:
    """A link that fails a few times before it works."""

    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.answers: list[CommandResult] = []
        self.news: list[Happened] = []

    def answer(self, data: CommandResult) -> None:
        self._maybe_fail()
        self.answers.append(data)

    def happened(self, data: Happened) -> None:
        self._maybe_fail()
        self.news.append(data)

    def _maybe_fail(self) -> None:
        if self.failures > 0:
            self.failures -= 1
            raise LinkError("offline")


def test_nothing_is_lost_while_the_server_is_away(tmp_path: Path, computer: Computer) -> None:
    link = Broken(3)
    outbox = Outbox(tmp_path / "log.jsonl")
    host = Host(computer.profiles, machine=computer.machine)
    agent = Agent(link, host, name="x", version="1", outbox=outbox)  # type: ignore[arg-type]
    first = CommandResult(id=uuid.uuid4(), result={"n": 1})
    outbox.answer(first)
    outbox.log({"text": "one"})
    outbox.log({"text": "two"})
    stop = threading.Event()
    threading.Thread(target=agent._send, args=(stop,), daemon=True).start()
    wait_until(lambda: link.answers and link.news, 20)
    stop.set()
    assert link.answers == [first] and [line["text"] for line in link.news[0].log] == ["one", "two"]
    wait_until(lambda: not (tmp_path / "log.jsonl").exists())


class Newer(Broken):
    """A server that knows more kinds of commands than this computer."""

    def __init__(self, work: str) -> None:
        super().__init__(0)
        self.work = [work]

    def hello(self, _data: Hello) -> Welcome:
        return Welcome(device_id=uuid.uuid4(), workspace_id=uuid.uuid4(), name="here")

    def ask(self, _data: Ask) -> Work:
        return Work.model_validate_json(self.work.pop()) if self.work else Work()


def test_a_command_of_a_newer_server_does_not_hold_up_the_others(tmp_path: Path, computer: Computer) -> None:
    new, known = uuid.uuid4(), uuid.uuid4()
    commands = [{"id": str(new), "kind": "brew_coffee"}, {"id": str(known), "kind": "detect"}]
    link = Newer(json.dumps({"commands": commands}))
    host = Host(computer.profiles, machine=computer.machine)
    outbox = Outbox(tmp_path / "log.jsonl")
    agent = Agent(link, host, name="x", version="1", outbox=outbox)  # type: ignore[arg-type]
    stop = threading.Event()
    threading.Thread(target=agent.run, args=(stop,), daemon=True).start()
    wait_until(lambda: len(link.answers) == 2, 20)
    stop.set()
    answers = {one.id: one for one in link.answers}
    assert answers[known].ok and "tools" in answers[known].result
    refused = answers[new].reason
    assert not answers[new].ok and refused is not None and refused.code == "command_unknown"


def test_log_lines_survive_a_restart(tmp_path: Path) -> None:
    file = tmp_path / "log.jsonl"
    Outbox(file).log({"text": "中文"})
    assert file.stat().st_mode & 0o777 == 0o600
    file.write_text(file.read_text() + '{"half')
    news = Outbox(file).news()
    assert news is not None and news.log == [{"text": "中文"}]
    assert json.loads(file.read_text().splitlines()[0]) == {"text": "中文"}
