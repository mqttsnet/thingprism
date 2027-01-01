"""The gateway: applications with a key each, which account answers, and what is kept of a request."""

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

from thingprism import contract
from thingprism.core.db import utcnow
from thingprism.integrations.proxies import ProxyEndpoint
from thingprism.modules.gateway import apps, catalog
from thingprism.modules.gateway.models import GatewayApp, GatewayCatalog, GatewayRequest
from thingprism.modules.gateway.worker import ModelLists
from thingprism.modules.logs.models import LogEventRow
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.usage.models import UsageRecord

from .conftest import add_member, login_as
from .hub import Hub
from .llm_fakes import CHAT_USAGE, FakeService, Script, chat_stream, messages_stream, read_stream

OPENAI, DEEPSEEK, ROUTER = "api.openai.com", "api.deepseek.com", "openrouter.ai"
KEYS = {
    "openai": "sk-canary-openai-000001",
    "deepseek": "sk-canary-deepseek-01",
    "openrouter": "sk-or-canary-0001",
}
MODELS = {
    OPENAI: ["gpt-5.5", "gpt-5.5-mini"],
    DEEPSEEK: ["deepseek-flash"],
    ROUTER: ["openai/gpt-5.5", "deepseek/deepseek-flash", "anthropic/claude-opus-5.6"],
}


class Vendors:
    """Every model service at once, told apart by its host."""

    def __init__(self) -> None:
        self.scripts: dict[str, list[Script]] = {}
        self.asked: list[tuple[str, httpx2.Request]] = []

    def script(self, host: str, *scripts: Script) -> None:
        self.scripts.setdefault(host, []).extend(scripts)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        host = request.url.host
        if request.url.path.endswith("/models"):
            return httpx2.Response(200, json={"data": [{"id": id} for id in MODELS.get(host, [])]})
        self.asked.append((host, request))
        waiting = self.scripts.get(host)
        script = (
            waiting.pop(0) if waiting else Script(chat_stream({"content": f"by {host}"}, usage=CHAT_USAGE))
        )
        return FakeService([script]).handle(request)

    @property
    def hosts(self) -> list[str]:
        return [host for host, _ in self.asked]


@pytest.fixture
def vendors(app: FastAPI) -> Iterator[Vendors]:
    found = Vendors()
    gateway = app.state.gateway
    gateway.transport = httpx2.MockTransport(found.handle)
    gateway._clients.clear()
    gateway.requests.reset()
    gateway.wrong_keys.reset()
    yield found
    gateway.transport = None


@pytest.fixture
def desk(hub: Hub, vendors: Vendors) -> "Desk":
    return Desk(hub, vendors)


class Desk:
    """A workspace with API keys and an application."""

    def __init__(self, hub: Hub, vendors: Vendors) -> None:
        self.hub = hub
        self.vendors = vendors

    def account(self, provider: str, **values: Any) -> uuid.UUID:
        account_id = self.hub.account(provider.title(), provider=provider, **values)
        if provider in KEYS:
            from thingprism.modules.accounts import service as accounts

            with self.hub.session() as session:
                row = accounts.get(session, self.hub.ws, account_id)
                accounts.keep_key(self.hub.app.state.secret_box, row, KEYS[provider])
        return account_id

    def read_lists(self) -> None:
        lists: ModelLists = self.hub.app.state.gateway_models
        lists.refresh(self.hub.ws)

    def app(self, **values: Any) -> dict[str, Any]:
        return self.hub.call("POST", "/gateway/apps", status=201, json={"name": "Cherry Studio", **values})

    def ask(self, key: str, path: str = "/v1/chat/completions", **body: Any) -> httpx2.Response:
        given = {"model": "gpt-5.5", "messages": [{"role": "user", "content": "geheime frage"}], **body}
        if path == "/v1/responses":
            given["input"] = given.pop("messages")
        client = TestClient(self.hub.app)  # no cookies: applications have only their key
        return client.post(path, json=given, headers={"authorization": f"Bearer {key}"})

    def requests(self) -> list[dict[str, Any]]:
        return self.hub.call("GET", "/gateway/requests")


# ------------------------------------------------------------------ applications


def test_a_key_is_shown_once_and_can_be_taken_back(desk: Desk) -> None:
    desk.account("openai")
    desk.read_lists()
    created = desk.app(icon="cherrystudio")
    key = created["key"]
    assert key.startswith("tpg_") and created["key_hint"].endswith(key[-4:]) and not created["connected"]
    (listed,) = desk.hub.call("GET", "/gateway/apps")
    assert "key" not in listed and listed["used_tokens"] == 0
    with desk.hub.session() as session:
        assert key not in str(vars(session.scalars(select(GatewayApp)).one()))
    assert desk.ask(key).status_code == 200
    assert desk.hub.call("GET", "/gateway/apps")[0]["connected"] is True

    rotated = desk.hub.call("POST", f"/gateway/apps/{created['id']}/rotate")["key"]
    assert desk.ask(key).status_code == 401 and desk.ask(rotated).status_code == 200
    desk.hub.call("DELETE", f"/gateway/apps/{created['id']}", status=204)
    gone = desk.ask(rotated)
    assert gone.status_code == 401 and gone.json()["error"]["code"] == "gateway_key_wrong"
    assert desk.hub.call("GET", "/gateway/apps") == []
    desk.hub.call("POST", f"/gateway/apps/{created['id']}/restore")
    assert desk.ask(rotated).status_code == 200
    desk.hub.call("DELETE", f"/gateway/apps/{created['id']}", status=204)
    with desk.hub.session() as session:
        late = utcnow() - timedelta(minutes=11)
        session.execute(update(GatewayApp).values(revoked_at=late))
    late_error = desk.hub.refused("POST", f"/gateway/apps/{created['id']}/restore")
    assert late_error["code"] == "gateway_restore_late"
    with desk.hub.session() as session:
        apps.forget_revoked(session, utcnow())
        assert session.scalars(select(GatewayApp)).all() == []


@pytest.mark.parametrize("key", ["", "tpg_wrong", "sk-something", "tpk_token"])
def test_nobody_comes_in_without_a_key(desk: Desk, key: str) -> None:
    desk.account("openai")
    for path in ("/v1/chat/completions", "/v1/responses", "/v1/messages"):
        answer = desk.ask(key, path)
        assert answer.status_code == 401 and answer.json()["error"]["message"]
    assert TestClient(desk.hub.app).get("/v1/models").status_code == 401
    assert not desk.vendors.asked


def test_guessing_keys_is_slowed_down(desk: Desk) -> None:
    answers = [desk.ask(f"tpg_{number}") for number in range(22)]
    assert answers[0].status_code == 401 and answers[-1].status_code == 429
    assert int(answers[-1].headers["retry-after"]) > 0


def test_where_a_request_may_come_from(desk: Desk) -> None:
    desk.account("openai")
    desk.read_lists()
    key = desk.app()["key"]

    def ask_from(ip: str) -> int:
        client = TestClient(desk.hub.app, client=(ip, 50000))
        body = {"model": "gpt-5.5", "messages": [{"role": "user", "content": "x"}]}
        return client.post("/v1/chat/completions", json=body, headers={"x-api-key": key}).status_code

    def allow(scope: str) -> None:
        desk.hub.call("PUT", "/gateway", json={"enabled": True, "scope": scope})

    assert [ask_from(ip) for ip in ("127.0.0.1", "192.168.1.9", "203.0.113.5")] == [200, 403, 403]
    desk.hub.app.state.gateway_listener.host = "127.0.0.1"
    allow("lan")
    assert [ask_from(ip) for ip in ("127.0.0.1", "192.168.1.9", "203.0.113.5")] == [200, 200, 403]
    allow("server")
    assert ask_from("203.0.113.5") == 200
    desk.hub.call("PUT", "/gateway", json={"enabled": False, "scope": "server"})
    assert ask_from("127.0.0.1") == 503


def test_the_network_gets_a_door_of_its_own(desk: Desk) -> None:
    desk.account("openai")
    desk.read_lists()
    key = desk.app()["key"]
    listener = desk.hub.app.state.gateway_listener
    listener.host = "127.0.0.1"
    from .proxy_fakes import free_port

    listener.port = free_port()
    shown = desk.hub.call("GET", "/gateway")
    assert shown["scope"] == "local" and shown["running"] and shown["addresses"]["lan"] is None
    try:
        shown = desk.hub.call("PUT", "/gateway", json={"enabled": True, "scope": "lan"})
        assert shown["running"] and listener.running and shown["problem"] is None
        with httpx2.Client(base_url=f"http://127.0.0.1:{listener.port}", trust_env=False) as client:
            assert client.get("/v1/models").status_code == 401
            models = client.get("/v1/models", headers={"authorization": f"Bearer {key}"})
            assert models.status_code == 200
            # The rest of the product is not there.
            for path in (
                "/",
                "/api/health",
                "/api/auth/login",
                f"/api/workspaces/{desk.hub.workspace_id}/accounts",
            ):
                assert client.get(path).status_code == 404
    finally:
        desk.hub.call("PUT", "/gateway", json={"enabled": True, "scope": "local"})
    assert not listener.running
    with pytest.raises(httpx2.ConnectError):
        httpx2.get(f"http://127.0.0.1:{listener.port}/v1/models", trust_env=False)

    import socket

    with socket.create_server(("127.0.0.1", 0)) as taken:
        listener.port = taken.getsockname()[1]
        shown = desk.hub.call("PUT", "/gateway", json={"enabled": True, "scope": "lan"})
        assert not shown["running"] and shown["problem"]["code"] == "gateway_port_busy"
    desk.hub.call("PUT", "/gateway", json={"enabled": True, "scope": "local"})
    server = desk.hub.call("PUT", "/gateway", json={"enabled": True, "scope": "server"})
    assert server["problem"]["code"] == "gateway_no_public_url"


# ------------------------------------------------------------------ answers


def test_every_protocol_is_answered_and_counted(desk: Desk) -> None:
    account = desk.account("deepseek")
    desk.read_lists()
    created = desk.app()
    ask = {"model": "deepseek-flash"}
    chat = desk.ask(created["key"], **ask, stream=True)
    assert chat.headers["content-type"].startswith("text/event-stream")
    assert read_stream(chat.content)[-1][1] == "[DONE]" and "by api.deepseek.com" in chat.text
    desk.vendors.script(DEEPSEEK, Script(messages_stream({"type": "text", "text": "hallo"})))
    claude = desk.ask(created["key"], "/v1/messages", **ask, stream=True, max_tokens=5)
    assert read_stream(claude.content)[-1][0] == "message_stop"
    body = {"id": "r1", "model": "m", "status": "completed", "output": [], "usage": None}
    body["output"] = [{"type": "message", "content": [{"type": "output_text", "text": "ok"}]}]  # type: ignore[assignment]
    desk.vendors.script(DEEPSEEK, Script(body=body))
    codex = desk.ask(created["key"], "/v1/responses", **ask)
    assert codex.json()["output"][0]["content"][0]["text"] == "ok"

    rows = desk.requests()
    assert [row["tokens"] and row["tokens"]["total"] for row in rows] == [None, 120, 120]
    assert all(row["app_name"] == "Cherry Studio" and row["status"] == 200 for row in rows)
    assert rows[2]["route"] == [
        {"provider": "deepseek", "account_id": str(account), "model": "deepseek-flash", "reason": None}
    ]
    assert rows[2]["note"] is None and rows[2]["trace_id"] is None and rows[2]["first_output_ms"] is not None
    assert desk.hub.call("GET", "/gateway/apps")[0]["used_tokens"] == 240
    with desk.hub.session() as session:
        records = session.scalars(select(UsageRecord)).all()
        assert len(records) == 3 and {r.account_id for r in records} == {account}
        # The answer without numbers is unknown, not zero.
        assert sorted(r.known for r in records) == [False, True, True]
    # Nothing of what was said is kept anywhere.
    with desk.hub.session() as session:
        for table in (GatewayRequest, UsageRecord):
            rows = session.scalars(select(table)).all()
            assert len(rows) == 3
            assert not any(word in str(vars(row)) for row in rows for word in ("geheime", "hallo"))


def test_the_next_account_answers_when_one_fails(desk: Desk) -> None:
    first, second = desk.account("openai"), desk.account("openrouter")
    desk.read_lists()
    key = desk.app()["key"]
    desk.vendors.script(
        OPENAI, Script(body={"error": {"message": "Rate limit"}}, status=429, headers={"retry-after": "60"})
    )
    answer = desk.ask(key, stream=True)
    assert "by openrouter.ai" in answer.text and desk.vendors.hosts == [OPENAI, ROUTER]
    assert json.loads(desk.vendors.asked[1][1].content)["model"] == "openai/gpt-5.5"  # its own name there
    (row,) = desk.requests()
    assert [step["account_id"] for step in row["route"]] == [str(first), str(second)]
    assert row["route"][0]["reason"]["code"] == "upstream_rate_limited" and row["route"][1]["reason"] is None
    assert row["note"]["code"] == "gateway_fell_back" and row["trace_id"]
    # It rests now, so the next request does not try it.
    desk.ask(key)
    assert desk.vendors.hosts[2:] == [ROUTER]


def test_a_begun_stream_is_never_started_again(desk: Desk) -> None:
    desk.account("openai")
    desk.account("openrouter")
    desk.read_lists()
    begun = Script([*chat_stream({"content": "half"})[:1], httpx2.ReadError("reset")])
    desk.vendors.script(OPENAI, begun)
    answer = desk.ask(desk.app()["key"], stream=True)
    assert desk.vendors.hosts == [OPENAI] and "half" in answer.text
    assert "error" in read_stream(answer.content)[-1][1]
    (row,) = desk.requests()
    assert row["status"] == 502 and row["note"]["code"] == "upstream_upstream_error" and row["tokens"] is None


def test_a_fault_of_the_request_is_not_tried_elsewhere(desk: Desk) -> None:
    desk.account("openai")
    desk.account("openrouter")
    desk.read_lists()
    key = desk.app()["key"]
    long = {"error": {"code": "context_length_exceeded", "message": "maximum context length is 1000"}}
    desk.vendors.script(OPENAI, Script(body=long, status=400))
    answer = desk.ask(key)
    assert answer.status_code == 400 and "maximum context" in answer.json()["error"]["message"]
    assert desk.vendors.hosts == [OPENAI]
    nonsense = TestClient(desk.hub.app).post(
        "/v1/messages", content=b"[1]", headers={"x-api-key": key, "content-type": "application/json"}
    )
    assert nonsense.status_code == 400 and nonsense.json()["type"] == "error"
    image = {
        "role": "user",
        "content": [{"type": "image_url", "image_url": {"url": "https://x.example/a.png"}}],
    }
    unread = desk.ask(key, "/v1/chat/completions", messages=[image, {"role": "robot", "content": "x"}])
    assert unread.status_code == 200  # passed on as it is: the vendor may understand it
    unread = desk.ask(key, "/v1/messages", messages=[{"role": "robot", "content": "x"}])
    assert unread.status_code == 400 and unread.json()["error"]["type"] == "invalid_request_error"


def test_a_wrong_upstream_key_is_not_the_applications_fault(desk: Desk) -> None:
    account = desk.account("openai")
    desk.read_lists()
    desk.vendors.script(OPENAI, Script(body={"error": {"message": f"bad {KEYS['openai']}"}}, status=401))
    answer = desk.ask(desk.app()["key"])
    assert answer.status_code == 502 and answer.json()["error"]["code"] == "upstream_unauthorized"
    assert KEYS["openai"] not in answer.text
    assert desk.hub.row(account).status == "needs_login"


def test_too_much_at_once_is_only_a_short_wait(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    from thingprism.modules.gateway import serving

    monkeypatch.setattr(serving, "AGAIN_AFTER", 0.01)
    desk.account("openai")
    desk.read_lists()
    busy = Script(body={"error": {"message": "too many concurrent requests"}}, status=429)
    desk.vendors.script(OPENAI, busy, busy)
    assert desk.ask(desk.app()["key"]).status_code == 200
    assert desk.vendors.hosts == [OPENAI] * 3
    assert desk.requests()[0]["note"] is None


def test_when_nobody_can_answer(desk: Desk) -> None:
    key = desk.app()["key"]
    nobody = desk.ask(key)
    assert nobody.status_code == 503 and nobody.json()["error"]["code"] == "gateway_no_accounts"
    account = desk.account("openai")
    desk.read_lists()
    unknown = desk.ask(key, model="gpt-99")
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "gateway_model_unknown"
    desk.vendors.script(OPENAI, Script(body={}, status=429, headers={"retry-after": "120"}))
    assert desk.ask(key).status_code == 429
    resting = desk.ask(key)
    assert resting.status_code == 429 and 60 < int(resting.headers["retry-after"]) <= 120
    desk.hub.call("PATCH", f"/accounts/{account}", json={"paused": True})
    assert desk.ask(key).json()["error"]["code"] == "gateway_no_accounts"


def test_the_accounts_proxy_is_used_or_nothing_is(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    used: list[ProxyEndpoint | None] = []
    gateway = desk.hub.app.state.gateway
    new_client = gateway.new_client
    monkeypatch.setattr(gateway, "new_client", lambda proxy: used.append(proxy) or new_client(proxy))
    with desk.hub.session() as session:
        row = Proxy(
            workspace_id=desk.hub.ws, name="P", kind="socks5", host="p.example", port=1080, state="ok"
        )
        session.add(row)
        session.flush()
        proxy_id = row.id
    desk.account("openai", proxy_id=proxy_id)
    desk.read_lists()
    used.clear()
    key = desk.app()["key"]
    assert desk.ask(key).status_code == 200
    assert [p.address if p else None for p in used] == ["socks5://p.example:1080"]
    with desk.hub.session() as session:
        session.execute(update(Proxy).values(state="down"))
    blocked = desk.ask(key)
    assert blocked.status_code == 503 and blocked.json()["error"]["code"] == "proxy_down"
    assert len(desk.vendors.asked) == 1  # not once directly


# ------------------------------------------------------------------ pools, limits, models


def test_an_application_uses_its_pool_and_keeps_to_one_account_per_conversation(desk: Desk) -> None:
    inside = [desk.account("openai"), desk.account("openrouter")]
    desk.account("deepseek")
    desk.read_lists()
    pool = desk.hub.call(
        "POST",
        "/pools",
        status=201,
        json={
            "name": "网关",
            "use": "gateway",
            "strategy": "turn",
            "sticky": True,
            "account_ids": [str(i) for i in inside],
        },
    )
    key = desk.app(pool_id=pool["id"])["key"]
    names = TestClient(desk.hub.app).get("/v1/models", headers={"x-api-key": key}).json()
    # The model that only the account outside of the pool lists is still offered through OpenRouter.
    assert [m["id"] for m in names["data"]] == [
        "claude-opus-5-6",
        "deepseek-flash",
        "gpt-5.5",
        "gpt-5.5-mini",
    ]
    for _ in range(4):
        desk.ask(key)
    assert len(set(desk.vendors.hosts)) == 1
    for number in range(4):
        desk.ask(key, messages=[{"role": "user", "content": f"another {number}"}])
    assert set(desk.vendors.hosts) == {OPENAI, ROUTER}

    launch = desk.hub.call(
        "POST", "/pools", status=201, json={"name": "本机", "use": "launch", "provider": "codex"}
    )
    wrong = desk.hub.refused("POST", "/gateway/apps", json={"name": "x", "pool_id": launch["id"]})
    assert wrong["code"] == "gateway_wrong_pool"


def test_the_monthly_limit_counts_tokens(desk: Desk) -> None:
    desk.account("openai")
    desk.read_lists()
    created = desk.app(monthly_token_limit=200)
    assert [desk.ask(created["key"]).status_code for _ in range(3)] == [200, 200, 429]
    assert desk.ask(created["key"]).json()["error"]["code"] == "gateway_limit_reached"
    path = f"/gateway/apps/{created['id']}"
    assert desk.hub.call("PATCH", path, json={"monthly_token_limit": None})["used_tokens"] == 240
    assert desk.ask(created["key"]).status_code == 200
    with desk.hub.session() as session:
        session.execute(update(GatewayApp).values(used_month="2020-01"))
    assert desk.hub.call("GET", "/gateway/apps")[0]["used_tokens"] == 0


def test_models_can_be_ordered_switched_off_and_renamed(desk: Desk) -> None:
    first, second = desk.account("openai"), desk.account("openrouter")
    desk.read_lists()
    key = desk.app()["key"]
    models = {m["name"]: m for m in desk.hub.call("GET", "/gateway/models")}
    assert [s["account_id"] for s in models["gpt-5.5"]["order"]] == [str(first), str(second)]
    turned = desk.hub.call("PATCH", "/gateway/models/gpt-5.5", json={"order": [str(second)]})
    assert [s["provider"] for s in turned["order"]] == ["openrouter", "openai"]
    desk.ask(key)
    assert desk.vendors.hosts == [ROUTER]

    alias = {"name": "快速", "alias_of": "gpt-5.5-mini"}
    assert desk.hub.call("POST", "/gateway/aliases", status=201, json=alias)["alias_of"] == "gpt-5.5-mini"
    desk.hub.call("POST", "/gateway/aliases", status=201, json={"name": "claude-*", "alias_of": "gpt-5.5"})
    desk.ask(key, model="快速")
    assert json.loads(desk.vendors.asked[-1][1].content)["model"] == "gpt-5.5-mini"
    desk.ask(key, model="claude-sonnet-9")
    assert json.loads(desk.vendors.asked[-1][1].content)["model"] == "openai/gpt-5.5"
    desk.ask(key, model="claude-opus-5-6")  # there is such a model: the alias is only for the others
    assert json.loads(desk.vendors.asked[-1][1].content)["model"] == "openai/gpt-5.5"
    listed = [m["name"] for m in desk.hub.call("GET", "/gateway/models")]
    assert listed[:2] == ["claude-*", "快速"]
    offered = TestClient(desk.hub.app).get("/v1/models", headers={"x-api-key": key}).json()["data"]
    assert "快速" in [m["id"] for m in offered] and "claude-*" not in [m["id"] for m in offered]

    desk.hub.call("PATCH", "/gateway/models/gpt-5.5-mini", json={"enabled": False})
    off = desk.ask(key, model="快速")
    assert off.status_code == 404 and off.json()["error"]["code"] == "gateway_model_off"
    for bad, code in (
        ({"name": "gpt-5.5", "alias_of": "gpt-5.5-mini"}, "gateway_same_name"),
        ({"name": "x", "alias_of": "nope"}, "gateway_model_not_found"),
        ({"name": "x", "alias_of": "快速"}, "gateway_model_not_found"),
    ):
        assert desk.hub.refused("POST", "/gateway/aliases", json=bad)["code"] == code
    desk.hub.call("DELETE", "/gateway/aliases/快速", status=204)
    assert desk.hub.refused("DELETE", "/gateway/aliases/gpt-5.5")["code"] == "gateway_alias_not_found"
    assert desk.ask(key, model="快速").status_code == 404


def test_an_application_may_be_kept_to_some_models(desk: Desk) -> None:
    desk.account("openai")
    desk.read_lists()
    key = desk.app(models=["gpt-5.5-mini"])["key"]
    refused = desk.ask(key)
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "gateway_model_not_allowed"
    assert desk.ask(key, model="gpt-5.5-mini").status_code == 200
    offered = TestClient(desk.hub.app).get("/v1/models", headers={"x-api-key": key}).json()["data"]
    assert [m["id"] for m in offered] == ["gpt-5.5-mini"]


def test_a_service_without_a_list_may_know_any_model(desk: Desk) -> None:
    desk.account("custom", base_url="https://relay.example/v1")
    key = desk.app()["key"]
    assert desk.ask(key, model="house-model").status_code == 200
    host, request = desk.vendors.asked[0]
    assert host == "relay.example" and json.loads(request.content)["model"] == "house-model"


def _custom(desk: Desk, *hosts: str) -> list[uuid.UUID]:
    return [desk.account("custom", base_url=f"https://{host}/v1") for host in hosts]


def test_an_account_without_a_list_steps_in(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """One service lists its models, the other has no list. When the first one cannot answer, the other
    may, and must not sit idle."""
    monkeypatch.setitem(MODELS, "one.example", ["house-model"])
    first, second = _custom(desk, "one.example", "two.example")
    desk.read_lists()
    key = desk.app()["key"]
    assert desk.ask(key, model="house-model").status_code == 200 and desk.vendors.hosts == ["one.example"]
    desk.vendors.script("one.example", Script(body={"error": {"message": "Rate limit"}}, status=429))
    answer = desk.ask(key, model="house-model")
    assert answer.status_code == 200 and desk.vendors.hosts[1:] == ["one.example", "two.example"]
    assert [step["account_id"] for step in desk.requests()[0]["route"]] == [str(first), str(second)]


def test_the_first_reason_is_told_when_the_others_do_not_know_the_model(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(MODELS, "one.example", ["house-model"])
    _custom(desk, "one.example", "two.example", "three.example")
    desk.read_lists()
    unknown = {"error": {"message": "The model does not exist", "code": "model_not_found"}}
    limit = Script(body={"error": {"message": "Rate limit"}}, status=429, headers={"retry-after": "60"})
    desk.vendors.script("one.example", limit)
    for host in ("two.example", "three.example"):
        desk.vendors.script(host, Script(body=unknown, status=404))
    answer = desk.ask(desk.app()["key"], model="house-model")
    assert desk.vendors.hosts == ["one.example", "two.example", "three.example"]
    assert answer.status_code == 429 and answer.json()["error"]["code"] == "upstream_rate_limited"
    # With nobody else to ask, "no such model" is the answer.
    desk.vendors.script("two.example", Script(body=unknown, status=404))
    desk.vendors.script("three.example", Script(body=unknown, status=404))
    assert desk.ask(desk.app()["key"], model="another-model").status_code == 404


def test_a_conversation_does_not_go_to_an_unrelated_vendor(desk: Desk) -> None:
    """A key of another vendor was just added and its list is not read yet: it could only refuse."""
    desk.account("openai")
    desk.read_lists()
    desk.account("deepseek")
    desk.vendors.script(OPENAI, Script(body={"error": {"message": "Rate limit"}}, status=429))
    answer = desk.ask(desk.app()["key"])
    assert answer.status_code == 429 and desk.vendors.hosts == [OPENAI]
    # A second key of the same vendor is another matter: the first one rests now, and this one answers.
    desk.account("openai")
    assert desk.ask(desk.app()["key"]).status_code == 200


def test_a_list_that_cannot_be_read_leaves_the_last_one(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    account = desk.account("openai")
    desk.read_lists()
    with desk.hub.session() as session:
        assert catalog.outdated(session, utcnow(), desk.hub.ws) == []
        assert catalog.outdated(session, utcnow() + timedelta(days=2), desk.hub.ws) == [account]
        # The server was started again later, perhaps with other rules for what a model is for.
        later = utcnow() + timedelta(hours=2)
        assert catalog.outdated(session, later, desk.hub.ws, since=later) == [account]
        assert catalog.outdated(session, later, desk.hub.ws, since=utcnow()) == []
        session.execute(update(GatewayCatalog).values(fetched_at=utcnow() - timedelta(days=2)))
    monkeypatch.setattr(desk.vendors, "handle", lambda _: httpx2.Response(500))
    desk.hub.app.state.gateway.transport = httpx2.MockTransport(lambda _: httpx2.Response(500))
    desk.read_lists()
    with desk.hub.session() as session:
        row = session.get_one(GatewayCatalog, account)
        assert row.error_code == "upstream_upstream_error" and len(row.models) == 2


# ------------------------------------------------------------------ who may, and what stays secret


def test_only_admins_manage_it(app: FastAPI, client: TestClient, desk: Desk) -> None:
    created = desk.app()
    add_member(app, desk.hub.workspace_id, "member@example.com", "member")
    login_as(client, "member@example.com")
    assert desk.hub.call("GET", "/gateway/apps") == [] == desk.requests()
    for method, path in (("POST", "/rotate"), ("DELETE", ""), ("POST", "/restore")):
        theirs = f"/gateway/apps/{created['id']}{path}"
        assert desk.hub.refused(method, theirs)["status"] == 404  # their own ones: test_gateway_team
    for method, path, body in (
        ("PUT", "/gateway", {"scope": "lan"}),
        ("POST", "/gateway/aliases", {"name": "a", "alias_of": "b"}),
    ):
        assert desk.hub.refused(method, path, json=body)["status"] == 403


def test_keys_and_words_stay_out_of_the_log(desk: Desk, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    desk.account("openai")
    desk.account("openrouter")
    desk.read_lists()
    created = desk.app()
    broken = {"error": {"message": f"Incorrect API key provided: {KEYS['openai']}"}}
    desk.vendors.script(OPENAI, Script(body=broken, status=401))
    desk.ask(created["key"])
    text = (
        caplog.text
        + json.dumps(desk.requests())
        + desk.hub.client.get(f"/api/workspaces/{desk.hub.workspace_id}/audit").text
    )
    desk.hub.app.state.log_keeper.flush()
    with desk.hub.session() as session:
        logged = [str(vars(row)) for row in session.scalars(select(LogEventRow))]
        named = set(session.scalars(select(LogEventRow.code).where(LogEventRow.area == "gateway")))
    assert any("upstream_unauthorized" in row for row in logged)  # it did write something down
    assert "gateway_account_failed" in named <= contract.codes().keys()  # and can be read in every language
    text += "".join(logged)
    for secret in (KEYS["openai"], KEYS["openrouter"], created["key"], "geheime frage"):
        assert secret not in text


def test_old_requests_are_forgotten(desk: Desk) -> None:
    from thingprism.modules.gateway import records

    desk.account("openai")
    desk.read_lists()
    key = desk.app()["key"]
    desk.ask(key)
    desk.ask(key)
    rows = desk.requests()
    assert len(desk.hub.call("GET", "/gateway/requests", params={"before": rows[0]["at"]})) == 1
    assert len(desk.hub.call("GET", "/gateway/requests", params={"limit": 1})) == 1
    with desk.hub.session() as session:
        records.forget_old(session, utcnow() + timedelta(days=31))
    assert desk.requests() == []
