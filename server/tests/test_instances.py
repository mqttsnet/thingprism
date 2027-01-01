"""Windows through the API, down to the (fake) official tools: server, computer and tools together."""

import json
import os
import signal
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.integrations.providers.base import QuotaReading, QuotaWindow
from thingprism.modules.accounts import service as account_service
from thingprism.modules.accounts.models import Account
from thingprism.modules.devices.embedded import EmbeddedRunners
from thingprism.modules.devices.models import Device
from thingprism.modules.identity.models import User
from thingprism.modules.instances import results
from thingprism.modules.instances.keeper import InstanceKeeper
from thingprism.modules.instances.models import Instance
from thingprism.modules.notifications.models import Notification
from thingprism.modules.pools.models import Pool
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.usage.models import UsageRecord
from thingprism.modules.workspace.models import Workspace
from thingprism.runner.host import Host

from .computer import Computer, wait_until
from .conftest import add_member, login_as, login_owner, runs_the_server
from .fake_tools import SECRET, alive


class World:
    """A server with its own computer, an owner who is signed in, and accounts that really exist there."""

    def __init__(self, app: FastAPI, client: TestClient, workspace_id: str, computer: Computer) -> None:
        self.app, self.client, self.computer = app, client, computer
        self.workspace_id = workspace_id
        self.url = f"/api/workspaces/{workspace_id}"
        self.server = "http://127.0.0.1:8930"
        """Where its computer reaches it, for windows that work with the gateway."""
        host = Host(computer.profiles, machine=computer.machine, supervisor=computer.supervisor,
                    open_url=computer.opened.append, server=self.server)  # fmt: skip
        self.runners = EmbeddedRunners(app.state.session_factory, settings=app.state.settings, host=host)
        self.keeper = InstanceKeeper(app.state.session_factory, box=app.state.secret_box)
        self.runners.start()
        wait_until(lambda: self.devices() and self.devices()[0]["tools"])

    def close(self) -> None:
        self.runners.stop()
        time.sleep(0.3)

    def devices(self) -> list[dict[str, Any]]:
        return self.client.get(f"{self.url}/devices").json()

    def account(self, provider: str, email: str, **more: Any) -> str:
        """An account that is signed in on this computer."""
        with self.app.state.session_factory.begin() as session:
            device = session.scalars(select(Device).where(Device.kind == "embedded")).one()
            row = Account(
                workspace_id=uuid.UUID(self.workspace_id), provider=provider, kind="tool",
                name=email.split("@")[0], share_history=True, email=email, device_id=device.id,
                login_method="link", **more,
            )  # fmt: skip
            row.identity_id = row.id = uuid.uuid4()
            session.add(row)
            account_id = row.id
        self.computer.sign_in(self.computer.account(provider).model_copy(update={"id": account_id}), email)
        return str(account_id)

    def quota(self, account_id: str, remaining: int) -> None:
        reading = QuotaReading(
            windows=[
                QuotaWindow(kind="five_hour", remaining=remaining, resets_at=utcnow() + timedelta(hours=3))
            ],
            source="test",
            observed_at=utcnow(),
        )
        with self.app.state.session_factory.begin() as session:
            account_service.record_quota(session, uuid.UUID(account_id), reading)

    def create(self, provider: str, account_id: str | None = None, **more: Any) -> dict[str, Any]:
        body = {"name": "商城后端", "provider": provider, "account_id": account_id,
                "working_dir": str(self.computer.project), **more}  # fmt: skip
        response = self.client.post(f"{self.url}/instances", json=body)
        assert response.status_code == 201, response.text
        return response.json()

    def get(self, instance_id: str) -> dict[str, Any]:
        return self.client.get(f"{self.url}/instances/{instance_id}").json()

    def until(self, instance_id: str, check: Callable[[dict[str, Any]], object]) -> dict[str, Any]:
        found: dict[str, Any] = {}

        def look() -> object:
            found.update(self.get(instance_id))
            return check(found)

        try:
            wait_until(look, 25)
        except AssertionError:
            raise AssertionError(found) from None
        return found

    def post(self, instance_id: str, action: str, **body: Any):
        return self.client.post(f"{self.url}/instances/{instance_id}/{action}", json=body)


@pytest.fixture
def world(app: FastAPI, client: TestClient, workspace_id: str, tmp_path: Path) -> Iterator[World]:
    computer = Computer(tmp_path)
    made = World(app, client, workspace_id, computer)
    yield made
    computer.close()
    made.close()


def running(row: dict[str, Any]) -> bool:
    return row["state"] in ("running", "waiting")


def test_the_computer_and_its_tools_are_listed(world: World) -> None:
    (device,) = world.devices()
    assert device["is_this"] and device["online"] and device["route"] == "self" and device["mine"]
    assert {(t["provider"], t["mode"]) for t in device["tools"]} == {("codex", "cli"), ("claude", "cli")}
    assert [t["id"] for t in device["terminals"]] == ["xterm", "thingprism"]


@pytest.mark.parametrize("tool", ["codex", "claude"])
def test_open_use_and_close(world: World, tool: str) -> None:
    account = world.account(tool, "a@example.com")
    made = world.create(tool, account)
    assert made["state"] in ("launching", "running")
    row = world.until(made["id"], lambda r: running(r) and r["conversation_id"])
    assert row["verified"] and row["active_account_id"] == account and row["started_at"]
    assert row["conversation_id"] == world.computer.tools.started[0]["conversation"]
    assert world.post(made["id"], "start").json()["error"]["code"] == "window_already_open"
    assert world.post(made["id"], "stop").json()["state"] == "stopping"
    row = world.until(made["id"], lambda r: r["state"] == "stopped")
    assert row["state_reason"] is None and row["fix"] is None
    assert world.client.delete(f"{world.url}/instances/{made['id']}").status_code == 204


@pytest.mark.parametrize("loading", [0, 2.5], ids=["at once", "after loading for long"])
def test_a_window_moves_to_another_account_and_back_when_that_fails(world: World, loading: float) -> None:
    first, second = world.account("codex", "a@example.com"), world.account("codex", "b@example.com")
    made = world.create("codex", first)
    conversation = world.until(made["id"], lambda r: running(r) and r["conversation_id"])["conversation_id"]
    assert world.post(made["id"], "switch", account_id=second).json()["state"] == "switching"
    row = world.until(made["id"], running)
    assert (row["account_id"], row["active_account_id"]) == (second, second)
    assert row["conversation_id"] == conversation and row["verified"]
    # Back to the first one, which now does not open.
    world.computer.tools.set(refuse="a@example.com", loading=loading)
    world.post(made["id"], "switch", account_id=first)
    row = world.until(made["id"], lambda r: running(r) and r["state_reason"])
    assert row["state_reason"]["code"] == "switch_undone" and row["fix"] == "retry"
    assert (row["account_id"], row["active_account_id"]) == (second, second)
    assert world.computer.tools.started[-1]["resumed"] == conversation


def test_an_account_that_is_signed_out_says_so_and_offers_to_sign_in(world: World) -> None:
    account = world.account("claude", "a@example.com")
    home = world.computer.profiles.find("account", account)
    assert home is not None
    (home / ".credentials.json").unlink()
    made = world.create("claude", account)
    row = world.until(made["id"], lambda r: r["state"] == "failed")
    assert (row["state_reason"]["code"], row["fix"]) == ("sign_in_missing", "sign_in")
    shown = world.client.get(f"{world.url}/accounts/{account}").json()
    assert shown["status"] == "needs_login"
    trace = world.client.get(f"{world.url}/logs/traces/{row['trace_id']}").json()
    assert "sign_in_missing" in json.dumps(trace)


OWNED = {"account_id": Account, "pool_id": Pool, "proxy_id": Proxy}


def owned(workspace_id: uuid.UUID, field: str) -> Account | Pool | Proxy:
    """Something a window can be bound to, in that workspace."""
    number = uuid.uuid4()
    if field == "account_id":
        return Account(id=number, identity_id=number, workspace_id=workspace_id, name="x", provider="codex",
                       kind="tool", login_method="link")  # fmt: skip
    if field == "pool_id":
        return Pool(id=number, workspace_id=workspace_id, name="x", provider="codex", use="launch")
    return Proxy(id=number, workspace_id=workspace_id, name="x", kind="http", host="proxy.example", port=8080)


@pytest.mark.parametrize("field", OWNED)
def test_only_what_the_workspace_owns_can_be_used(world: World, field: str) -> None:
    """An account, a pool or a proxy of another workspace is as unknown as one that does not exist."""
    with world.app.state.session_factory.begin() as session:
        other = Workspace(name="别人的")
        session.add(other)
        session.flush()
        here = uuid.UUID(world.workspace_id)
        usual, own, foreign = owned(here, "account_id"), owned(here, field), owned(other.id, field)
        session.add_all([usual, own, foreign])
        session.flush()
        usual_id, own_id, foreign_id = str(usual.id), str(own.id), str(foreign.id)
    windows = f"{world.url}/instances"
    settings = {"name": "x", "provider": "codex", "working_dir": str(world.computer.project), "start": False}
    bound = {"account_id": usual_id, "pool_id": None, "proxy_id": None}

    def attempts(value: str) -> list[Any]:
        """Every way to bind a window: making one, changing one, and switching a closed one."""
        with_it = {field: value} if field != "proxy_id" else {"account_id": usual_id, field: value}
        answers = [world.client.post(windows, json=settings | with_it)]
        changes = [lambda made: world.client.patch(f"{windows}/{made}", json={field: value})]
        if field != "proxy_id":
            changes.append(lambda made: world.post(made, "switch", **{field: value}))
        for change in changes:
            made = world.client.post(windows, json=settings | {"account_id": usual_id}).json()["id"]
            answers.append(change(made))
            now = world.get(made)
            if answers[-1].is_success:
                assert now[field] == value
            else:
                assert {name: now[name] for name in bound} == bound
        return answers

    assert all(answer.is_success for answer in attempts(own_id))
    code = f"{field.removesuffix('_id')}_not_found"
    for wrong in (str(uuid.uuid4()), foreign_id):
        assert [(a.status_code, a.json()["error"]["code"]) for a in attempts(wrong)] == [(404, code)] * (
            2 if field == "proxy_id" else 3
        )


@contextmanager
def lent_by(world: World, user_id: uuid.UUID, device_id: uuid.UUID) -> Iterator[None]:
    """As if the server's own computer were this person's, opened to the team."""
    with world.app.state.session_factory.begin() as session:
        device = session.get_one(Device, device_id)
        before = {name: getattr(device, name) for name in ("kind", "owner_id", "access", "allow_run")}
        device.kind, device.owner_id, device.access, device.allow_run = "runner", user_id, "workspace", True
    try:
        yield
    finally:
        with world.app.state.session_factory.begin() as session:
            device = session.get_one(Device, device_id)
            for name, value in before.items():
                setattr(device, name, value)


def test_a_window_with_somebodys_own_account_is_theirs(world: World) -> None:
    """On the server's own computer, which everybody in the workspace sees."""
    add_member(world.app, world.workspace_id, "ann@example.com", "member")
    add_member(world.app, world.workspace_id, "bob@example.com", "member")
    runs_the_server(world.app, "ann@example.com")
    login_as(world.client, "ann@example.com")
    ann = uuid.UUID(world.client.get("/api/auth/me").json()["id"])
    account = world.account("codex", "ann@private.example", owner_id=ann)
    made = world.create("codex", account, name="我的窗口")
    row = world.until(made["id"], lambda r: running(r) and r["conversation_id"])
    assert row["mine"] and not row["theirs"]
    world.keeper._done.clear()
    world.keeper.tick(utcnow())
    wait_until(lambda: [c for c in world.client.get(f"{world.url}/conversations").json() if c["instance_id"]])
    (talked,) = world.client.get(f"{world.url}/conversations").json()

    login_as(world.client, "bob@example.com")
    (seen,) = world.client.get(f"{world.url}/instances").json()
    assert (seen["id"], seen["state"], seen["theirs"], seen["mine"]) == (made["id"], "running", True, False)
    told = json.dumps(seen, ensure_ascii=False) + json.dumps(world.get(made["id"]), ensure_ascii=False)
    for secret in (account, row["conversation_id"], world.computer.project.name, "ann@private", "我的窗口"):
        assert secret not in told
    url = f"{world.url}/instances/{made['id']}"

    def attempts() -> list[str]:
        answers = [world.post(made["id"], what) for what in ("start", "stop", "focus", "duplicate", "verify")]
        answers += [world.client.patch(url, json={"name": "x"}), world.client.delete(url)]
        answers += [world.post(made["id"], "switch", account_id=str(uuid.uuid4()))]
        return [answer.json()["error"]["code"] for answer in answers]

    # Whose window it is comes first, there and on a computer of hers that she has opened to the team.
    on_the_server = attempts()
    with lent_by(world, ann, uuid.UUID(row["device_id"])):
        on_hers = attempts()
    for refused in (on_the_server, on_hers):
        assert set(refused) == {"window_private", "permission_denied"}
        assert refused[1] == "permission_denied", "closing is for who looks after it"
    assert world.client.get(f"{world.url}/conversations").json() == []
    resumed = world.client.post(f"{world.url}/conversations/{talked['id']}/resume", json={})
    assert resumed.status_code == 404
    activity = world.client.get(f"{world.url}/activity", params={"tz": "UTC"}).json()
    assert activity["sources"] == []
    assert world.client.post(f"{world.url}/instances/stop-all").json() == {"stopping": 0}
    login_owner(world.client)
    records = json.dumps(world.client.get(f"{world.url}/audit").json(), ensure_ascii=False)
    assert made["id"] in records and account not in records and "我的窗口" not in records
    login_as(world.client, "bob@example.com")
    # Bob cannot use her account in a window of his own either; to him it does not exist.
    body = {"name": "x", "provider": "codex", "account_id": account, "working_dir": "/srv", "start": False}
    assert world.client.post(f"{world.url}/instances", json=body).status_code == 404
    login_owner(world.client)
    assert world.get(made["id"])["theirs"] and world.post(made["id"], "stop").status_code == 200
    login_as(world.client, "ann@example.com")
    world.until(made["id"], lambda r: r["state"] == "stopped")


def test_a_window_whose_account_is_gone_says_so_when_it_is_copied(world: World) -> None:
    account = world.account("codex", "a@example.com")
    made = world.create("codex", account, start=False)
    with world.app.state.session_factory.begin() as session:
        session.delete(session.get_one(Account, uuid.UUID(account)))
    copied = world.post(made["id"], "duplicate")
    assert (copied.status_code, copied.json()["error"]["code"]) == (409, "window_no_account")


def test_what_a_viewer_had_open_is_closed_and_stays_theirs(world: World) -> None:
    add_member(world.app, world.workspace_id, "ann@example.com", "member")
    runs_the_server(world.app, "ann@example.com")
    login_as(world.client, "ann@example.com")
    ann = world.client.get("/api/auth/me").json()["id"]
    account = world.account("codex", "ann@private.example", owner_id=uuid.UUID(ann))
    made = world.create("codex", account)
    world.until(made["id"], running)
    login_owner(world.client)
    url = f"{world.url}/members/{ann}"
    assert world.client.patch(url, json={"role": "admin"}).status_code == 200
    assert world.get(made["id"])["state"] == "running", "who may do more keeps what is open"
    assert world.client.patch(url, json={"role": "viewer"}).status_code == 200
    world.until(made["id"], lambda r: r["state"] == "stopped")
    assert world.computer.profiles.find("account", account) is not None


def test_who_leaves_takes_their_windows_and_sign_ins_along(world: World) -> None:
    add_member(world.app, world.workspace_id, "ann@example.com", "member")
    runs_the_server(world.app, "ann@example.com")
    login_as(world.client, "ann@example.com")
    ann = world.client.get("/api/auth/me").json()["id"]
    account = world.account("codex", "ann@private.example", owner_id=uuid.UUID(ann))
    made = world.create("codex", account)
    world.until(made["id"], running)
    pid, home = world.computer.tools.started[-1]["pid"], world.computer.profiles.find("account", account)
    assert home is not None and home.is_dir()
    login_owner(world.client)
    gone = world.client.delete(f"{world.url}/members/{ann}")
    assert gone.status_code == 200 and gone.json()["left_to_do"] == []
    assert world.client.get(f"{world.url}/instances").json() == []
    # On the workspace's computer the window is closed and the sign-in deleted, in whatever order the
    # computer gets to it.
    wait_until(lambda: not home.exists(), 40)
    wait_until(lambda: not alive(pid))


def test_a_member_uses_only_proxies_that_were_given_to_them(world: World) -> None:
    with world.app.state.session_factory.begin() as session:
        proxy = Proxy(
            workspace_id=uuid.UUID(world.workspace_id), name="台湾", kind="http", host="127.0.0.1", port=1
        )
        session.add(proxy)
        session.flush()
        proxy_id = str(proxy.id)
    add_member(world.app, world.workspace_id, "bob@example.com", "member")
    runs_the_server(world.app, "bob@example.com")
    login_as(world.client, "bob@example.com")
    account = world.account("codex", "bob@private.example", owner_id=member_id(world, "bob@example.com"))
    window = {"name": "x", "provider": "codex", "working_dir": "/srv", "start": False, "account_id": account}
    refused = world.client.post(f"{world.url}/instances", json=window | {"proxy_id": proxy_id})
    assert refused.status_code == 404 and "台湾" not in refused.text
    # One that was theirs and was taken back stays in the window, and the window does not start.
    account = world.account("codex", "bob@private.example", owner_id=member_id(world, "bob@example.com"))
    login_as(world.client, "bob@example.com")
    made = world.client.post(
        f"{world.url}/instances", json=window | {"proxy_id": None, "account_id": account}
    )
    url = f"{world.url}/instances/{made.json()['id']}"
    with world.app.state.session_factory.begin() as session:
        session.get_one(Instance, uuid.UUID(made.json()["id"])).proxy_id = uuid.UUID(proxy_id)
    assert world.client.patch(url, json={"name": "y"}).status_code == 200
    started = world.client.post(f"{url}/start")
    assert (started.status_code, started.json()["error"]["code"]) == (409, "proxy_not_shared")


def member_id(world: World, email: str) -> uuid.UUID:
    with world.app.state.session_factory() as session:
        return session.scalars(select(User.id).where(User.email == email)).one()


def test_a_window_whose_own_proxy_is_deleted_never_goes_another_way(world: World) -> None:
    """No account uses the proxy, so nobody is asked where to go instead; the window must not guess."""
    account = world.account("codex", "a@example.com")
    with world.app.state.session_factory.begin() as session:
        both = [
            Proxy(workspace_id=uuid.UUID(world.workspace_id), name=n, kind="http", host="127.0.0.1", port=1)
            for n in ("first", "second")
        ]
        session.add_all(both)
        session.flush()
        first, second = (str(proxy.id) for proxy in both)
    made = world.create("codex", account, start=False, proxy_id=first)
    url = f"{world.url}/instances/{made['id']}"
    assert world.client.delete(f"{world.url}/proxies/{first}?move_to={second}").status_code == 204
    assert world.get(made["id"])["proxy_id"] == second
    assert world.client.delete(f"{world.url}/proxies/{second}").status_code == 204
    started = world.post(made["id"], "start")
    assert (started.status_code, started.json()["error"]["code"]) == (409, "window_proxy_gone")
    assert world.post(made["id"], "duplicate").json()["error"]["code"] == "window_proxy_gone"
    assert world.computer.tools.started == []
    world.client.patch(url, json={"name": "y"})
    assert world.post(made["id"], "start").status_code == 409, "another change says nothing about the way"
    assert world.client.patch(url, json={"proxy_id": None}).status_code == 200
    assert world.post(made["id"], "start").status_code == 200
    world.until(made["id"], running)


def test_news_from_before_the_end_does_not_open_a_window_again(world: World) -> None:
    """The computer looked at it just before it was closed, and that arrives after the answer to closing."""
    made = world.create("codex", world.account("codex", "a@example.com"))
    world.until(made["id"], lambda r: running(r) and r["conversation_id"])
    seen = world.computer.supervisor.running(uuid.UUID(made["id"])).state()
    assert seen.state == "running"
    world.post(made["id"], "stop")
    world.until(made["id"], lambda r: r["state"] == "stopped")
    with world.app.state.session_factory.begin() as session:
        device = session.scalars(select(Device).where(Device.kind == "embedded")).one()
        results.noticed(session, device, [seen])
    assert world.get(made["id"])["state"] == "stopped"
    assert world.post(made["id"], "start").status_code == 200, "and it can be opened again at once"
    world.until(made["id"], running)


def test_closing_the_window_by_hand_is_noticed(world: World) -> None:
    account = world.account("codex", "a@example.com")
    made = world.create("codex", account)
    world.until(made["id"], running)
    os.kill(world.computer.tools.started[0]["pid"], signal.SIGTERM)
    assert world.until(made["id"], lambda r: r["state"] == "stopped")["state_reason"] is None


def test_a_tool_that_waits_for_the_user_shows(world: World) -> None:
    account = world.account("claude", "a@example.com")
    made = world.create("claude", account)
    world.until(made["id"], running)
    world.computer.tools.set(waiting=True)
    world.until(made["id"], lambda r: r["state"] == "waiting")
    assert world.client.post(f"{world.url}/instances/stop-all").json() == {"stopping": 1}
    world.until(made["id"], lambda r: r["state"] == "stopped")


def test_a_pool_chooses_the_account_and_its_switch_is_recorded_once(world: World) -> None:
    accounts = [world.account("codex", f"{n}@example.com") for n in ("a", "b")]
    body = {"name": "工作", "use": "launch", "provider": "codex", "account_ids": accounts, "on_low": "auto"}
    pool = world.client.post(f"{world.url}/pools", json=body).json()
    world.quota(accounts[0], 80)
    world.quota(accounts[1], 60)
    made = world.create("codex", pool_id=pool["id"])
    row = world.until(made["id"], lambda r: running(r) and r["conversation_id"])
    assert (row["pool_id"], row["account_id"], row["active_account_id"]) == (pool["id"], None, accounts[0])
    # Used up: the pool moves the window by itself, once, and stays bound.
    world.quota(accounts[0], 0)
    world.keeper.tick(utcnow() + timedelta(minutes=2))
    after = world.until(made["id"], lambda r: running(r) and r["active_account_id"] == accounts[1])
    assert after["pool_id"] == pool["id"] and after["conversation_id"] == row["conversation_id"]
    world.keeper.tick(utcnow() + timedelta(minutes=4))
    (event,) = world.client.get(f"{world.url}/pools/{pool['id']}/events").json()
    assert (event["from_account_id"], event["to_account_id"]) == (accounts[0], accounts[1])
    assert event["automatic"] and event["instance_id"] == made["id"]
    # By hand to one account: that is the binding now, and no event of the pool.
    for _ in range(2):  # a sudden recovery is believed only when it is read twice
        world.quota(accounts[0], 90)
    response = world.post(made["id"], "switch", account_id=accounts[0])
    assert response.status_code == 200, response.text
    row = world.until(made["id"], lambda r: running(r) and r["active_account_id"] == accounts[0])
    assert (row["account_id"], row["pool_id"]) == (accounts[0], None)
    assert len(world.client.get(f"{world.url}/pools/{pool['id']}/events").json()) == 1


def test_tokens_are_counted_for_the_window_that_used_them(world: World) -> None:
    first, second = world.account("claude", "a@example.com"), world.account("claude", "b@example.com")
    made = world.create("claude", first)
    row = world.until(made["id"], lambda r: running(r) and r["conversation_id"])
    conversation = row["conversation_id"]
    file = next((world.computer.home / ".claude" / "projects").glob(f"*/{conversation}.jsonl"))

    def said(number: str, at: str) -> None:
        usage = {
            "input_tokens": 1,
            "output_tokens": 2,
            "cache_read_input_tokens": 3,
            "cache_creation_input_tokens": 4,
        }
        line = {"type": "assistant", "sessionId": conversation, "cwd": "/x", "timestamp": at,
                "message": {"id": number, "model": "claude-opus-5", "usage": usage}}  # fmt: skip
        with file.open("a") as out:
            out.write(json.dumps(line) + "\n")

    said("m1", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    said("old", "2026-01-01T00:00:00Z")
    world.keeper.tick(utcnow())

    def records() -> dict[str, UsageRecord]:
        with world.app.state.session_factory() as session:
            return {r.external_id: r for r in session.scalars(select(UsageRecord))}

    wait_until(lambda: len(records()) == 2)
    found = records()
    assert str(found["m1"].account_id) == first and str(found["m1"].instance_id) == made["id"]
    assert found["old"].account_id is None and found["old"].instance_id is None
    assert second


def test_earlier_conversations_and_going_on_with_one(world: World) -> None:
    account = world.account("codex", "a@example.com")
    made = world.create("codex", account)
    conversation = world.until(made["id"], lambda r: running(r) and r["conversation_id"])["conversation_id"]
    world.post(made["id"], "stop")
    world.until(made["id"], lambda r: r["state"] == "stopped")
    world.keeper.tick(utcnow())
    # It may have been listed already before the window told which one it has; the next list puts that right.
    wait_until(lambda: [c for c in world.client.get(f"{world.url}/conversations").json() if c["instance_id"]])
    (item,) = world.client.get(f"{world.url}/conversations").json()
    assert (item["title"], item["project"]) == ("fix the totals", str(world.computer.project))
    assert (item["instance_id"], item["account_id"]) == (made["id"], account)
    resumed = world.client.post(f"{world.url}/conversations/{item['id']}/resume").json()
    assert resumed["id"] == made["id"]
    world.until(made["id"], running)
    assert world.computer.tools.started[-1]["resumed"] == conversation


def test_a_restart_of_thingprism_leaves_the_windows_open(world: World) -> None:
    """An update of the app restarts the server. The official tools must not notice."""
    account = world.account("codex", "a@example.com")
    made = world.create("codex", account)
    before = world.until(made["id"], lambda r: running(r) and r["conversation_id"])
    world.runners.stop()
    time.sleep(0.5)
    pid = world.computer.tools.started[0]["pid"]
    host = Host(world.computer.profiles, machine=world.computer.machine,
                supervisor=world.computer.new_supervisor())  # fmt: skip
    world.computer.supervisor = host.supervisor
    world.runners = EmbeddedRunners(
        world.app.state.session_factory, settings=world.app.state.settings, host=host
    )
    world.runners.start()
    time.sleep(1)
    after = world.get(made["id"])
    assert running(after) and after["conversation_id"] == before["conversation_id"]
    assert host.supervisor.running(uuid.UUID(made["id"])).process.pid == pid
    assert len(world.computer.tools.started) == 1
    world.post(made["id"], "stop")
    world.until(made["id"], lambda r: r["state"] == "stopped")


def test_no_secret_reaches_the_server(world: World) -> None:
    account = world.account("codex", "a@example.com")
    made = world.create("codex", account)
    world.until(made["id"], running)
    path = Path(world.app.state.settings.data_dir) / "test.db"
    for file in (path, path.with_name(path.name + "-wal")):
        if file.exists():
            assert SECRET.encode() not in file.read_bytes()


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"provider": "nothing"}, "mode_not_supported"),
        ({"provider": "claude", "open_mode": "desktop"}, "mode_not_supported"),
        ({"provider": "claude"}, "window_wrong_tool"),
    ],
)
def test_what_does_not_fit_is_refused(world: World, body: dict[str, str], code: str) -> None:
    account = world.account("codex", "a@example.com")
    whole = {"name": "x", "provider": "codex", "account_id": account, "working_dir": "/x"} | body
    response = world.client.post(f"{world.url}/instances", json=whole)
    assert response.json()["error"]["code"] == code


# ------------------------------------------------------------------ temporary windows


def temporary(world: World, account: str, **more: Any) -> dict[str, Any]:
    body = {"name": "临时窗口", "provider": "codex", "account_id": account, "temporary": True, **more}
    response = world.client.post(f"{world.url}/instances", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def told(world: World) -> list[Notification]:
    with world.app.state.session_factory() as session:
        return list(session.scalars(select(Notification).where(Notification.category == "temporary_window")))


def test_a_temporary_window_works_in_a_folder_of_its_own(world: World) -> None:
    account = world.account("codex", "a@example.com")
    made = temporary(world, account)
    row = world.until(made["id"], lambda r: running(r) and r["working_dir"])
    folder = Path(row["working_dir"])
    assert folder.is_dir() and folder.is_relative_to(world.computer.profiles.root / "t")
    assert row["temporary"] and row["temporary_until"] is None, "it does not go while it is open"
    assert world.computer.tools.started[-1]["cwd"] == str(folder)
    (folder / "notes.md").write_text("x")
    world.post(made["id"], "stop")
    row = world.until(made["id"], lambda r: r["state"] == "stopped")
    left = datetime.fromisoformat(row["temporary_until"]) - utcnow()
    assert timedelta(days=6, hours=23) < left <= timedelta(days=7)
    world.post(made["id"], "start")
    world.until(made["id"], running)
    assert (folder / "notes.md").exists(), "the same folder again"


def test_its_folder_can_be_kept_while_it_is_open(world: World) -> None:
    account = world.account("codex", "a@example.com")
    made = temporary(world, account)
    row = world.until(made["id"], lambda r: running(r) and r["working_dir"])
    (Path(row["working_dir"]) / "notes.md").write_text("x")
    url = f"{world.url}/instances/{made['id']}"
    assert (
        world.client.patch(url, json={"working_dir": "/srv"}).json()["error"]["code"] == "window_is_temporary"
    )
    taken = world.client.post(f"{url}/keep", json={"path": str(world.computer.project)})
    assert taken.json()["error"]["code"] == "keep_exists"
    goal = world.computer.home / "保留 & 下来"
    kept = world.client.post(f"{url}/keep", json={"path": "~/保留 & 下来"})
    assert kept.status_code == 200, kept.text
    assert (kept.json()["temporary"], kept.json()["working_dir"]) == (False, str(goal))
    assert (goal / "notes.md").exists() and running(world.get(made["id"]))
    again = world.client.post(f"{url}/keep", json={"path": "~/x"})
    assert again.json()["error"]["code"] == "window_not_temporary"
    # A window like others now: it opens there, and nothing announces or removes it.
    world.post(made["id"], "stop")
    world.until(made["id"], lambda r: r["state"] == "stopped")
    world.keeper.tick(utcnow() + timedelta(days=30))
    assert told(world) == [] and goal.is_dir()
    world.post(made["id"], "start")
    world.until(made["id"], running)
    assert world.computer.tools.started[-1]["cwd"] == str(goal)


def test_it_goes_after_a_week_and_not_without_a_word(world: World) -> None:
    account = world.account("codex", "a@example.com")
    made = temporary(world, account)
    folder = Path(world.until(made["id"], lambda r: running(r) and r["working_dir"])["working_dir"])
    start = utcnow()
    world.keeper.tick(start + timedelta(days=9))
    assert told(world) == [] and folder.is_dir(), "never while it is open"
    world.post(made["id"], "stop")
    world.until(made["id"], lambda r: r["state"] == "stopped")
    # The server was off for a month: it says so first, and waits the day it promised.
    late = start + timedelta(days=30)
    world.keeper.tick(late)
    world.keeper.tick(late + timedelta(hours=2))
    assert len(told(world)) == 1 and folder.is_dir()
    assert datetime.fromisoformat(world.get(made["id"])["temporary_until"]) == late + timedelta(days=1)
    world.keeper.tick(late + timedelta(days=1, hours=1))
    wait_until(lambda: not folder.exists())
    wait_until(lambda: world.client.get(f"{world.url}/instances/{made['id']}").status_code == 404)


def test_a_window_has_a_folder_or_is_temporary(world: World) -> None:
    account = world.account("codex", "a@example.com")
    body = {"name": "x", "provider": "codex", "account_id": account, "start": False}
    for wrong in ({}, {"temporary": True, "working_dir": "/srv"}):
        assert world.client.post(f"{world.url}/instances", json=body | wrong).status_code == 422
    made = temporary(world, account, start=False)
    empty = world.client.post(f"{world.url}/instances/{made['id']}/keep", json={"path": "~/x"})
    assert empty.json()["error"]["code"] == "temporary_empty"
    copy = world.client.post(f"{world.url}/instances/{made['id']}/duplicate").json()
    assert copy["temporary"] and copy["working_dir"] == ""
    # Deleting it takes the folder along; the interface asks first.
    world.post(made["id"], "start")
    folder = Path(world.until(made["id"], lambda r: running(r) and r["working_dir"])["working_dir"])
    world.post(made["id"], "stop")
    world.until(made["id"], lambda r: r["state"] == "stopped")
    assert world.client.delete(f"{world.url}/instances/{made['id']}").status_code == 204
    wait_until(lambda: not folder.exists())


# ------------------------------------------------------------------ tools added by a command


def own_tool(world: World, **more: Any):
    (device,) = world.devices()
    body = {
        "name": "公司助手",
        "command": "my-agent chat --model 'big one'",
        "home_variable": "MY_AGENT_HOME",
    }
    return world.client.post(f"{world.url}/devices/{device['id']}/custom-tools", json=body | more)


def test_a_tool_added_by_a_command_runs_like_the_others(world: World) -> None:
    assert own_tool(world).json()["error"]["code"] == "tool_not_found", (
        "the computer looks before it is saved"
    )
    world.computer.tools.install("my-agent")
    tool = own_tool(world).json()
    assert tool["path"].endswith("/my-agent") and tool["provider"] == f"custom:{uuid.UUID(tool['id']).hex}"
    first, second = (custom_account(world, tool["provider"], name) for name in ("甲", "乙"))
    rows = [world.create(tool["provider"], account, args="--fast") for account in (first, second)]
    for row in rows:
        now = world.until(row["id"], running)
        assert not now["verified"], "nobody can tell who is signed in there, so it is not claimed"
    wait_until(lambda: len(world.computer.tools.calls) == 2)
    calls = world.computer.tools.calls
    assert [c["argv"] for c in calls] == [["chat", "--model", "big one", "--fast"]] * 2
    homes = {c["env"]["MY_AGENT_HOME"] for c in calls}
    assert len(homes) == 2 and all(Path(home).is_relative_to(world.computer.profiles.root) for home in homes)
    (device,) = world.devices()
    url = f"{world.url}/devices/{device['id']}/custom-tools/{tool['id']}"
    assert world.client.delete(url).json()["error"]["code"] == "custom_in_use"
    # Its name and command may change, but not where the accounts keep their things.
    same = {"name": "新名字", "command": "my-agent", "home_variable": "MY_AGENT_HOME"}
    assert world.client.put(url, json=same).json()["name"] == "新名字"
    moved = world.client.put(url, json=same | {"home_variable": "OTHER_HOME"})
    assert moved.json()["error"]["code"] == "custom_in_use"


@pytest.mark.parametrize(
    ("wrong", "code"),
    [
        ({"command": "my-agent 'open"}, "custom_command_unclear"),
        ({"command": "./my-agent"}, "custom_not_absolute"),
        ({"home_variable": "PATH"}, "custom_variable_taken"),
        ({"home_variable": "1X"}, "custom_bad_variable"),
    ],
)
def test_what_is_refused_as_a_tool(world: World, wrong: dict[str, str], code: str) -> None:
    world.computer.tools.install("my-agent")
    assert own_tool(world, **wrong).json()["error"]["code"] == code


def test_only_the_owner_of_a_computer_adds_programs(world: World) -> None:
    """A workspace administrator is not the owner of the server it runs on."""
    world.computer.tools.install("my-agent")
    assert own_tool(world).status_code == 201
    add_member(world.app, world.workspace_id, "admin@example.com", "admin")
    login_as(world.client, "admin@example.com")
    assert own_tool(world).json()["error"]["code"] == "device_is_servers_own"


def custom_account(world: World, provider: str, name: str) -> str:
    with world.app.state.session_factory.begin() as session:
        device = session.scalars(select(Device)).first()
        number = uuid.uuid4()
        session.add(
            Account(id=number, identity_id=number, workspace_id=uuid.UUID(world.workspace_id), name=name,
                    provider=provider, kind="tool", login_method="app", device_id=device.id)
        )  # fmt: skip
        return str(number)
