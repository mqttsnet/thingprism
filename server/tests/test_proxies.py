"""The proxies API: adding, checking, what a check changes for the accounts, and taking one away."""

import json
import logging
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict
from thingprism.integrations.proxies import ProxyEndpoint, ProxyError
from thingprism.integrations.proxies.device import CheckResult
from thingprism.integrations.proxies.exit import ExitInfo
from thingprism.modules.identity import service as identity
from thingprism.modules.notifications.models import Notification
from thingprism.modules.proxies import checks, service
from thingprism.modules.proxies.models import IpQuality, Proxy, ProxyCheck
from thingprism.modules.proxies.worker import ProxyMonitor
from thingprism.modules.workspace import service as workspace

from .conftest import add_member, login_as

US = ExitInfo("203.0.113.1", "US", "Los Angeles", "Example Hosting", "America/Los_Angeles", "en-US")
JP = ExitInfo("198.51.100.7", "JP", "Tokyo", "Example Net", "Asia/Tokyo", "ja-JP")
SECRET = "canary-secret"


class World:
    """Stands in for the internet: what every proxy answers, by its host."""

    def __init__(self) -> None:
        self.exits: dict[str, ExitInfo | ProxyError | None] = {}
        self.asked: list[ProxyEndpoint] = []
        self.looked_up: list[bool] = []
        self.rated: list[str] = []
        self.rating: tuple[int, Any] = (200, 29)

    def probe(
        self, endpoint: ProxyEndpoint, hosts: list[str], *, look_up_exit: bool, check_url: str
    ) -> CheckResult:
        self.asked.append(endpoint)
        self.looked_up.append(look_up_exit)
        found = self.exits.get(endpoint.host, US)
        if isinstance(found, ProxyError):
            return CheckResult(None, found, dict.fromkeys(hosts), None)
        reach: dict[str, int | None] = {host: 100 + 10 * place for place, host in enumerate(hosts)}
        missing = None if found or not look_up_exit else "?"
        return CheckResult(100, None, reach, found if look_up_exit else None, missing)

    def quality(self, request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == "proxycheck.io"  # the only site that may be asked
        ip = request.url.path.rsplit("/", 1)[-1]
        self.rated.append(ip)
        status, risk = self.rating
        marks = {"risk": risk, "vpn": False, "proxy": False, "tor": False}
        body = {"status": "ok", ip: {"network": {"type": "Hosting"}, "detections": marks}}
        return httpx2.Response(status, json=body if status == 200 else {"status": "denied"})


@pytest.fixture
def world(app: FastAPI) -> Iterator[World]:
    world = World()
    monitor: ProxyMonitor = app.state.proxy_monitor
    before = monitor.probe, monitor.transport
    monitor.probe, monitor.transport = world.probe, httpx2.MockTransport(world.quality)
    yield world
    monitor.probe, monitor.transport = before


@pytest.fixture
def base(workspace_id: str, world: World) -> str:
    return f"/api/workspaces/{workspace_id}"


def _add(client: TestClient, base: str, address: str, **more: Any) -> dict[str, Any]:
    response = client.post(f"{base}/proxies", json={"address": address, **more})
    assert response.status_code == 201, response.text
    return response.json()


def _check(client: TestClient, base: str, proxy: dict[str, Any], times: int = 1) -> dict[str, Any]:
    for _ in range(times):
        (proxy,) = client.post(f"{base}/proxies/check", json={"ids": [proxy["id"]]}).json()
    return proxy


def _session(app: FastAPI) -> Session:
    return app.state.session_factory()


# ------------------------------------------------------------------ adding


def test_adding_a_proxy_checks_it_and_names_it_after_its_place(
    client: TestClient, base: str, world: World
) -> None:
    proxy = _add(client, base, f"socks5://u1:{SECRET}@one.example:1080")
    assert (proxy["name"], proxy["state"], proxy["kind"]) == ("Los Angeles 1", "ok", "socks5")
    assert proxy["exit"] == {
        "ip": "203.0.113.1",
        "country": "US",
        "city": "Los Angeles",
        "isp": "Example Hosting",
        "timezone": "America/Los_Angeles",
        "locale": "en-US",
    }
    assert proxy["latency_ms"] == 100 and proxy["history"] == [100] and proxy["checked_at"]
    assert proxy["error"] is None and proxy["pending_exit"] is None and proxy["accounts"] == 0
    assert {"openai", "anthropic"} <= {r["vendor_id"] for r in proxy["reach"]}
    assert world.asked[0].password == SECRET and SECRET not in json.dumps(proxy)
    assert proxy["password_hint"] and proxy["username"] == "u1"

    second = _add(client, base, "two.example:8000")
    assert second["name"] == "Los Angeles 2" and second["same_exit_as"] == proxy["id"]
    named = _add(client, base, "three.example:8000#家里")
    assert named["name"] == "家里"
    parts = client.post(
        f"{base}/proxies", json={"kind": "https", "host": "Four.Example", "port": 443, "name": "四"}
    ).json()
    assert (parts["host"], parts["name"]) == ("four.example", "四")
    assert [p["id"] for p in client.get(f"{base}/proxies").json()] == [
        p["id"] for p in (proxy, second, named, parts)
    ]
    assert client.get(f"{base}/proxies/{proxy['id']}").json()["name"] == "Los Angeles 1"


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"address": "nonsense"}, 400, "proxy_line_unreadable"),
        ({"address": "vmess://abc"}, 400, "proxy_line_kind"),
        ({}, 422, "validation_error"),
        ({"host": "a b", "port": 1}, 422, "validation_error"),
        ({"address": "a.example:80", "quality_source": "x"}, 400, "unknown_quality_source"),
        ({"address": "a.example:80", "on_down": "backup"}, 400, "proxy_no_backup"),
        ({"address": "a.example:80", "backup_id": str(uuid.uuid4())}, 404, "proxy_not_found"),
    ],
)
def test_what_cannot_be_added(
    client: TestClient, base: str, body: dict[str, Any], status: int, code: str
) -> None:
    response = client.post(f"{base}/proxies", json=body)
    assert response.status_code == status and response.json()["error"]["code"] == code
    assert client.get(f"{base}/proxies").json() == []


def test_importing_keeps_what_can_be_read(client: TestClient, base: str, world: World) -> None:
    _add(client, base, "one.example:8000:u1:x")
    text = f"one.example:8000:u1:{SECRET}\n# note\ntwo.example:1080\none.example:8000:u2:y\nbad\nvmess://x\n"
    result = client.post(f"{base}/proxies/import", json={"text": text}).json()
    assert [(p["host"], p["kind"], p["username"]) for p in result["added"]] == [
        ("two.example", "socks5", None),
        ("one.example", "http", "u2"),
    ]
    assert [(f["line"]["number"], f["reason"]["code"]) for f in result["failed"]] == [
        (1, "proxy_line_known"),
        (5, "proxy_line_unreadable"),
        (6, "proxy_line_kind"),
    ]
    assert SECRET not in json.dumps(result)
    typed = client.post(f"{base}/proxies/import", json={"text": "three.example:1080", "kind": "http"}).json()
    assert typed["added"][0]["kind"] == "http"


# ------------------------------------------------------------------ states


def test_a_proxy_is_down_after_three_failures_and_blocks_its_users(
    app: FastAPI, client: TestClient, base: str, world: World
) -> None:
    proxy = _add(client, base, "one.example:8000")
    heard: list[uuid.UUID] = []
    listener = service.on_change(lambda _s, _w, proxy_id: heard.append(proxy_id))
    world.exits["one.example"] = ProxyError("proxy_timeout", "x")
    proxy = _check(client, base, proxy, 2)
    assert proxy["state"] == "ok" and proxy["error"]["code"] == "proxy_timeout" and not heard
    proxy = _check(client, base, proxy)
    assert proxy["state"] == "down" and proxy["history"] == [100, 0, 0, 0]
    assert proxy["exit"]["country"] == "US"  # what was known stays
    proxy_id = uuid.UUID(proxy["id"])
    with _session(app) as session:
        why = service.blocked(session, proxy_id)
        assert why and why.code == "proxy_down" and "Los Angeles 1" in why.text
        with pytest.raises(Conflict) as caught:
            service.endpoint(session, app.state.secret_box, proxy_id)
        assert caught.value.code == "proxy_down"
        note = session.scalars(select(Notification)).one()
        assert note.category == "proxy_problem" and note.ref_id == proxy_id
    _check(client, base, proxy)
    with _session(app) as session:
        assert len(session.scalars(select(Notification)).all()) == 1  # not told every time
    world.exits["one.example"] = US
    assert _check(client, base, proxy)["state"] == "ok"
    with _session(app) as session:
        assert service.blocked(session, proxy_id) is None
        assert service.endpoint(session, app.state.secret_box, proxy_id).host == "one.example"
    assert heard == [proxy_id, proxy_id]
    service._listeners.remove(listener)


def test_a_proxy_that_never_worked_is_down_at_once(client: TestClient, base: str, world: World) -> None:
    world.exits["one.example"] = ProxyError("proxy_auth", "x")
    proxy = _add(client, base, "one.example:8000")
    assert proxy["state"] == "down" and proxy["error"]["code"] == "proxy_auth" and proxy["exit"] is None
    assert proxy["name"] == "one.example:8000" and proxy["latency_ms"] is None
    # A new password: tried at once, without waiting for more failures.
    world.exits["one.example"] = US
    fixed = client.patch(f"{base}/proxies/{proxy['id']}", json={"username": "u", "password": "p"}).json()
    assert fixed["state"] == "ok" and fixed["name"] == "Los Angeles 1"


def test_a_new_country_waits_until_it_is_accepted(
    app: FastAPI, client: TestClient, base: str, world: World
) -> None:
    proxy = _add(client, base, "one.example:8000")
    proxy_id = uuid.UUID(proxy["id"])
    world.exits["one.example"] = JP
    proxy = _check(client, base, proxy)
    assert proxy["state"] == "changed" and proxy["pending_exit"]["country"] == "JP"
    assert proxy["exit"]["country"] == "US"
    with _session(app) as session:
        why = service.blocked(session, proxy_id)
        assert why and why.code == "proxy_exit_moved" and why.params["after"] == "JP"
        # Time zone and language do not jump ahead of the user's consent.
        assert service.region(session, proxy_id) == ("America/Los_Angeles", "en-US")
    accepted = client.post(f"{base}/proxies/{proxy['id']}/accept-exit").json()
    assert accepted["state"] == "ok" and accepted["exit"]["country"] == "JP"
    assert accepted["pending_exit"] is None and accepted["name"] == "Tokyo 1"
    with _session(app) as session:
        assert service.blocked(session, proxy_id) is None
        assert service.region(session, proxy_id) == ("Asia/Tokyo", "ja-JP")
    actions = [e["action"] for e in client.get(f"{base}/audit").json()["items"]]
    assert "proxy.exit_accepted" in actions
    again = client.post(f"{base}/proxies/{proxy['id']}/accept-exit").json()
    assert again["exit"] == accepted["exit"]

    client.patch(f"{base}/proxies/{proxy['id']}", json={"hold_on_country_change": False})
    world.exits["one.example"] = US
    assert _check(client, base, proxy)["exit"]["country"] == "US"


def test_an_unknown_exit_says_so(client: TestClient, base: str, world: World) -> None:
    world.exits["one.example"] = None
    proxy = _add(client, base, "one.example:8000")
    assert proxy["state"] == "ok" and proxy["exit"] is None and proxy["error"]["code"] == "exit_unknown"
    assert proxy["quality"] is None
    quality = client.get(f"{base}/proxies/{proxy['id']}/quality").json()
    assert {q["reason"]["code"] for q in quality} == {"quality_no_exit"}


def test_the_backup_steps_in_only_in_the_same_country(
    app: FastAPI, client: TestClient, base: str, world: World
) -> None:
    world.exits |= {"two.example": US, "three.example": JP}
    one = _add(client, base, "one.example:8000")
    two, three = _add(client, base, "two.example:8000"), _add(client, base, "three.example:8000")
    url = f"{base}/proxies/{one['id']}"
    assert client.patch(url, json={"on_down": "backup"}).json()["error"]["code"] == "proxy_no_backup"
    own = client.patch(url, json={"on_down": "backup", "backup_id": one["id"]})
    assert own.json()["error"]["code"] == "proxy_own_backup"
    client.patch(url, json={"on_down": "backup", "backup_id": two["id"]})
    world.exits["one.example"] = ProxyError("proxy_unreachable", "x")
    assert _check(client, base, one, 3)["state"] == "down"
    one_id = uuid.UUID(one["id"])
    with _session(app) as session:
        assert service.blocked(session, one_id) is None
        assert service.endpoint(session, app.state.secret_box, one_id).host == "two.example"
    client.patch(url, json={"backup_id": three["id"]})
    with _session(app) as session:
        assert service.blocked(session, one_id) is not None
        with pytest.raises(Conflict):
            service.endpoint(session, app.state.secret_box, one_id)


# ------------------------------------------------------------------ changing and removing


def test_changing_a_proxy(app: FastAPI, client: TestClient, base: str, world: World) -> None:
    proxy = _add(client, base, f"one.example:8000:u1:{SECRET}")
    url = f"{base}/proxies/{proxy['id']}"
    checked = len(world.asked)
    renamed = client.patch(url, json={"name": "办公室", "expires_on": "2027-01-31"}).json()
    assert (renamed["name"], renamed["expires_on"]) == ("办公室", "2027-01-31")
    assert len(world.asked) == checked  # nothing to check about a name
    client.patch(url, json={"kind": "socks5"})
    assert (world.asked[-1].kind, world.asked[-1].password) == ("socks5", SECRET)
    client.patch(url, json={"port": 8001, "password": SECRET})
    assert (world.asked[-1].port, world.asked[-1].password) == (8001, SECRET)
    client.patch(url, json={"address": "other.example:1081:u2:new"})
    assert (world.asked[-1].username, world.asked[-1].password) == ("u2", "new")
    gone = client.patch(url, json={"password": ""}).json()
    assert gone["password_hint"] is None and world.asked[-1].password is None
    assert client.patch(url, json={"name": ""}).json()["name"] == "Los Angeles 1"
    assert client.patch(url, json={"expires_on": None}).json()["expires_on"] is None

    _add(client, base, "two.example:8000")
    twice = client.patch(url, json={"address": "two.example:8000"})
    assert twice.status_code == 409 and twice.json()["error"]["code"] == "proxy_line_known"


class _Users:
    """The accounts module, as far as proxies need it."""

    def __init__(self, count: dict[uuid.UUID, int]) -> None:
        self.counts = count
        self.calls: list[tuple[Any, ...]] = []

    def count(self, session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, int]:
        return self.counts

    def move(
        self, session: Session, ctx: Any, from_id: uuid.UUID, to_id: uuid.UUID | None, *, pause: bool
    ) -> int:
        self.calls.append(("move", from_id, to_id, pause))
        return 1

    def distribute(self, session: Session, ctx: Any, proxy_ids: Any) -> int:
        self.calls.append(("distribute", list(proxy_ids)))
        return 2

    def exit_changed(self, session: Session, workspace_id: uuid.UUID, proxy_id: uuid.UUID) -> None:
        self.calls.append(("exit_changed", proxy_id))


def test_a_proxy_in_use_goes_only_when_its_accounts_have_another_exit(
    client: TestClient, base: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    one, two = _add(client, base, "one.example:8000"), _add(client, base, "two.example:8000")
    one_id, two_id = uuid.UUID(one["id"]), uuid.UUID(two["id"])
    users = _Users({one_id: 3})
    monkeypatch.setattr(service, "_users", users)
    url = f"{base}/proxies/{one['id']}"
    assert client.get(url).json()["accounts"] == 3
    refused = client.delete(url)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "proxy_in_use"
    assert refused.json()["error"]["details"] == {"accounts": 3} and not users.calls
    for wrong in ("nonsense", str(uuid.uuid4())):
        assert client.delete(url, params={"move_to": wrong}).status_code == 404
    assert client.delete(url, params={"move_to": one["id"]}).status_code == 400
    assert not users.calls

    moved: list[Any] = []
    mover = service.on_move(lambda _s, _c, a, b, pause: moved.append((a, b, pause)))
    assert client.delete(url, params={"move_to": two["id"]}).status_code == 204
    assert users.calls == [("move", one_id, two_id, False)] and moved == [(one_id, two_id, False)]
    users.counts = {two_id: 1}
    assert client.delete(f"{base}/proxies/{two['id']}", params={"move_to": "pause"}).status_code == 204
    assert users.calls[-1] == ("move", two_id, None, True)
    assert client.get(f"{base}/proxies").json() == []
    service._movers.remove(mover)


def test_sharing_out_and_exit_changes_reach_the_accounts(
    client: TestClient, base: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    users = _Users({})
    monkeypatch.setattr(service, "_users", users)
    none = client.post(f"{base}/proxies/distribute")
    assert none.status_code == 409 and none.json()["error"]["code"] == "no_working_proxy"
    one = _add(client, base, "one.example:8000")
    world.exits["two.example"] = ProxyError("proxy_timeout", "x")
    _add(client, base, "two.example:8000")
    assert client.post(f"{base}/proxies/distribute").json() == {"accounts": 2}
    assert users.calls == [("distribute", [uuid.UUID(one["id"])])]  # not the one that is down
    world.exits["one.example"] = ExitInfo("203.0.113.9", "US", None, None, None, "en-US")
    _check(client, base, one)
    assert users.calls[-1] == ("exit_changed", uuid.UUID(one["id"]))


# ------------------------------------------------------------------ quality


def test_the_score_comes_from_a_site_that_answers(client: TestClient, base: str, world: World) -> None:
    first = _add(client, base, "one.example:8000")
    _add(client, base, "two.example:8000")
    assert world.rated == ["203.0.113.1"]  # the same exit: one question
    first = client.get(f"{base}/proxies/{first['id']}").json()
    quality = first["quality"]
    # The user chose Net.Coffee, which has no interface; the answer says who gave it.
    assert (quality["source"], quality["score"], quality["type"]) == ("proxycheck", 71, "datacenter")
    assert quality["native"] is None and quality["url"] == "https://proxycheck.io/threats/203.0.113.1"
    compared = client.get(f"{base}/proxies/{first['id']}/quality").json()
    assert [(q["source"], q["score"]) for q in compared] == [
        ("coffee", None),
        ("ipinfo_cv", None),
        ("proxycheck", 71),
    ]
    assert compared[0]["url"] == "https://ip.net.coffee/ip/203.0.113.1"
    assert compared[0]["reason"]["code"] == "quality_no_api" and world.rated == ["203.0.113.1"]
    sources = client.get(f"{base}/proxies/quality-sources").json()
    assert [(s["id"], s["automatic"], s["is_default"]) for s in sources] == [
        ("coffee", False, True),
        ("ipinfo_cv", False, False),
        ("proxycheck", True, False),
    ]


def test_a_refusal_keeps_the_last_score_and_stops_asking(
    app: FastAPI, client: TestClient, base: str, world: World
) -> None:
    proxy = _add(client, base, "one.example:8000")
    with app.state.session_factory.begin() as session:
        yesterday = utcnow() - timedelta(days=2)
        session.execute(update(IpQuality).values(tried_at=yesterday, checked_at=yesterday))
    world.rating = (429, None)
    proxy = _check(client, base, proxy)
    assert len(world.rated) == 2
    quality = client.get(f"{base}/proxies/{proxy['id']}").json()["quality"]
    assert quality["score"] == 71 and quality["reason"]["code"] == "quality_limit"
    assert quality["checked_at"] < (utcnow() - timedelta(days=1)).isoformat()
    # Enough for now: no question about another address either.
    world.exits["two.example"] = JP
    other = _add(client, base, "two.example:8000")
    assert len(world.rated) == 2 and other["quality"]["score"] is None
    client.get(f"{base}/proxies/{other['id']}/quality")
    assert len(world.rated) == 2


def test_an_unclean_exit_is_reported(app: FastAPI, client: TestClient, base: str, world: World) -> None:
    world.rating = (200, 80)
    _add(client, base, "one.example:8000")
    with _session(app) as session:
        note = session.scalars(select(Notification)).one()
        assert "20" in str(vars(note))  # 100 minus the risk of 80
    client.put(f"{base}/proxy-settings", json={"warn_below": None})
    world.exits["two.example"] = JP
    _add(client, base, "two.example:8000")
    with _session(app) as session:
        assert len(session.scalars(select(Notification)).all()) == 1


# ------------------------------------------------------------------ on schedule


def test_only_what_is_due_is_checked_and_the_exit_not_every_time(
    app: FastAPI, client: TestClient, base: str, world: World, workspace_id: str
) -> None:
    monitor: ProxyMonitor = app.state.proxy_monitor
    settings = client.get(f"{base}/proxy-settings").json()
    assert settings == {
        "interval_minutes": 10,
        "quality_source": "coffee",
        "warn_below": 60,
        "default_proxy_id": None,
    }
    proxy = _add(client, base, "one.example:8000")
    with _session(app) as session:
        assert checks.due(session, utcnow()) == []
        later = utcnow() + timedelta(minutes=11)
        assert checks.due(session, later) == [uuid.UUID(proxy["id"])]
    with app.state.session_factory.begin() as session:
        session.execute(update(Proxy).values(checked_at=utcnow() - timedelta(minutes=11)))
    world.looked_up.clear()
    monitor.round()
    _settle(monitor)
    assert world.looked_up == [False]  # the exit was looked up a moment ago
    with app.state.session_factory.begin() as session:
        old = utcnow() - timedelta(hours=2)
        session.execute(update(Proxy).values(checked_at=old, exit_checked_at=old))
        session.add(ProxyCheck(workspace_id=uuid.UUID(workspace_id), proxy_id=uuid.UUID(proxy["id"]),
                               at=utcnow() - timedelta(days=3), latency_ms=5))  # fmt: skip
        checks.prune(session, utcnow())
        assert 5 not in session.scalars(select(ProxyCheck.latency_ms)).all()
    monitor.round()
    _settle(monitor)
    assert world.looked_up == [False, True]

    client.put(f"{base}/proxy-settings", json={**settings, "interval_minutes": 0})
    with _session(app) as session:
        assert checks.due(session, utcnow() + timedelta(days=1)) == []
    assert client.put(f"{base}/proxy-settings", json={**settings, "interval_minutes": 7}).status_code == 422
    missing = {**settings, "default_proxy_id": str(uuid.uuid4())}
    assert client.put(f"{base}/proxy-settings", json=missing).status_code == 404


def test_a_clock_that_is_set_back_puts_off_no_check(
    app: FastAPI, client: TestClient, base: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    proxy = uuid.UUID(_add(client, base, "one.example:8000")["id"])
    yesterday = utcnow() - timedelta(days=1)
    monkeypatch.setattr(checks, "utcnow", lambda: yesterday)
    with _session(app) as session:
        assert checks.due(session, yesterday) == [proxy]
        (task,) = checks.plan(session, app.state.secret_box, [proxy])
        assert task.look_up_exit is True


def _settle(monitor: ProxyMonitor) -> None:
    for future in list(monitor._running.values()):
        future.result(10)


# ------------------------------------------------------------------ who may, and what stays secret


def test_members_see_proxies_and_only_admins_change_them(
    app: FastAPI, client: TestClient, base: str, workspace_id: str, world: World
) -> None:
    proxy = _add(client, base, f"one.example:8000:u1:{SECRET}")
    add_member(app, workspace_id, "viewer@example.com", "viewer")
    login_as(client, "viewer@example.com")
    shown = client.get(f"{base}/proxies")
    assert shown.status_code == 200 and SECRET not in shown.text
    assert client.post(f"{base}/proxies", json={"address": "a.example:1"}).status_code == 403
    assert client.delete(f"{base}/proxies/{proxy['id']}").status_code == 403
    assert client.post(f"{base}/proxies/check", json={}).status_code == 403


def test_another_workspace_does_not_exist(
    app: FastAPI, client: TestClient, base: str, owner: dict[str, str], world: World
) -> None:
    proxy = _add(client, base, "one.example:8000")
    with app.state.session_factory.begin() as session:
        user = identity.users_by_id(session, [uuid.UUID(owner["id"])])[uuid.UUID(owner["id"])]
        other = f"/api/workspaces/{workspace.create_workspace(session, user, 'Other')}"
    assert client.get(f"{other}/proxies").json() == []
    assert client.get(f"{other}/proxies/{proxy['id']}").status_code == 404
    assert client.post(f"{other}/proxies/check", json={"ids": [proxy["id"]]}).json() == []


def test_the_password_appears_nowhere(
    app: FastAPI, client: TestClient, base: str, world: World, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    proxy = _add(client, base, f"one.example:8000:u1:{SECRET}")
    world.exits["one.example"] = ProxyError("proxy_auth", "x")
    _check(client, base, proxy, 3)
    client.post(f"{base}/proxies", json={"address": f"bad line with {SECRET}"})
    client.post(f"{base}/proxies", json={"address": f"one.example:8000:u1:{SECRET}"})
    texts = [client.get(f"{base}/{path}").text for path in ("proxies", "audit")]
    assert SECRET not in "".join(texts) + caplog.text
    with _session(app) as session:
        row = session.scalars(select(Proxy)).one()
        assert row.password_sealed and SECRET not in row.password_sealed
        row.password_sealed = "damaged"
        with pytest.raises(Conflict) as caught:
            service.endpoint_of(row, app.state.secret_box)
        assert caught.value.code == "proxy_password_unreadable"
