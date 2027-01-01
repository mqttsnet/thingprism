"""Gateway cross-model fallback, live model probe, catalog refresh, request stats/filters,
diagnostic headers, and account cooldown hardening + instant wake-up."""

import asyncio
import csv
import io
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.integrations.llm import Kind, Model
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.cooldown import ErrorKind
from thingprism.modules.gateway import catalog, records
from thingprism.modules.gateway.models import GatewayRequest
from thingprism.modules.gateway.worker import ModelLists
from thingprism.modules.usage.models import UsageRecord

from .hub import Hub

KEY_PRIMARY = "sk-canary-resilience-0001"
KEY_BACKUP = "sk-canary-resilience-0002"


class ScriptedUpstream:
    def __init__(self) -> None:
        self.models_by_key = {
            KEY_PRIMARY: ["gpt-5-pro"],
            KEY_BACKUP: ["gpt-5-mini"],
        }
        self.fail_model: dict[str, tuple[int, str]] = {}
        self.calls: list[tuple[str, str]] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        auth = request.headers.get("authorization", "")
        key = KEY_PRIMARY if KEY_PRIMARY in auth else KEY_BACKUP
        if request.url.path.endswith("/models"):
            return httpx2.Response(200, json={"data": [{"id": m} for m in self.models_by_key[key]]})
        body = json.loads(request.content or b"{}")
        model = str(body.get("model") or "")
        self.calls.append((key, model))
        if model in self.fail_model:
            status_code, err_type = self.fail_model[model]
            headers = {"retry-after": "60"} if status_code == 429 else {}
            return httpx2.Response(
                status_code,
                json={"error": {"message": f"failed {model}", "type": err_type}},
                headers=headers,
            )
        if request.url.path.endswith("/responses"):
            said = {"type": "message", "content": [{"type": "output_text", "text": "ok"}]}
            usage = {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7}
            answer = {"id": "resp", "status": "completed", "model": model, "output": [said], "usage": usage}
            return httpx2.Response(200, json=answer)
        return httpx2.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "model": model,
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            },
        )


@pytest.fixture
def upstream(app: FastAPI) -> Iterator[ScriptedUpstream]:
    svc = ScriptedUpstream()
    gateway = app.state.gateway
    gateway.transport = httpx2.MockTransport(svc.handle)
    gateway._clients.clear()
    gateway.requests.reset()
    gateway.wrong_keys.reset()
    yield svc
    gateway.transport = None


def _add_key(hub: Hub, name: str, api_key: str) -> uuid.UUID:
    account_id = hub.account(name, provider="openai")
    with hub.session() as session:
        row = accounts.get(session, hub.ws, account_id)
        accounts.keep_key(hub.app.state.secret_box, row, api_key)
    return account_id


def _chat(hub: Hub, key: str, model: str) -> httpx2.Response:
    asked = {"model": model, "messages": [{"role": "user", "content": "hi"}]}
    return TestClient(hub.app).post(
        "/v1/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=asked
    )


def test_a_model_the_service_lists_and_does_not_have(hub: Hub, upstream: ScriptedUpstream) -> None:
    """A relay lists what it has anywhere, and then has no channel for this key."""
    upstream.models_by_key[KEY_BACKUP] = ["gpt-5-pro", "gpt-5-mini"]
    _add_key(hub, "Primary Key", KEY_PRIMARY)
    _add_key(hub, "Backup Key", KEY_BACKUP)
    hub.app.state.gateway_models.refresh(hub.ws)
    key = hub.call("POST", "/gateway/apps", status=201, json={"name": "Coder"})["key"]
    upstream.fail_model["gpt-5-pro"] = (404, "model_not_found")
    refused = _chat(hub, key, "gpt-5-pro")
    assert (refused.status_code, refused.json()["error"]["code"]) == (404, "upstream_model_not_found")
    assert len(upstream.calls) == 2, "the other account lists it as well, and may have it"
    hub.call("PATCH", "/gateway/models/gpt-5-pro", json={"fallbacks": ["gpt-5-mini"]})
    answer = _chat(hub, key, "gpt-5-pro")
    assert (answer.status_code, answer.headers["X-ThingPrism-Model"]) == (200, "gpt-5-mini")


def test_a_name_that_is_nearly_right_is_told(hub: Hub, upstream: ScriptedUpstream) -> None:
    _add_key(hub, "Primary Key", KEY_PRIMARY)
    hub.app.state.gateway_models.refresh(hub.ws)
    key = hub.call("POST", "/gateway/apps", status=201, json={"name": "Coder"})["key"]
    error = _chat(hub, key, "gpt-5.pro").json()["error"]
    assert error["code"] == "gateway_model_near" and "gpt-5-pro" in error["message"]
    assert _chat(hub, key, "something-else").json()["error"]["code"] == "gateway_model_unknown"
    few = {"name": "Few", "models": ["gpt-5-mini", "gpt-5.pro"]}
    its_own = hub.call("POST", "/gateway/apps", status=201, json=few)["key"]
    told = _chat(hub, its_own, "gpt-5.pro").json()["error"]
    assert "gpt-5-pro" not in told["message"], "what it may not use is not told"
    assert upstream.calls == []


def test_a_near_name_that_cannot_answer_is_not_told(hub: Hub, upstream: ScriptedUpstream) -> None:
    """An alias for a model of another pool, and a model that is switched off."""
    upstream.models_by_key = {KEY_PRIMARY: ["gpt-5-pro"], KEY_BACKUP: ["gpt-5-mini"]}
    _add_key(hub, "Primary Key", KEY_PRIMARY)
    backup = _add_key(hub, "Backup Key", KEY_BACKUP)
    hub.app.state.gateway_models.refresh(hub.ws)
    hub.call("POST", "/gateway/aliases", status=201, json={"name": "everyday", "alias_of": "gpt-5-pro"})
    everybody = hub.call("POST", "/gateway/apps", status=201, json={"name": "Coder"})["key"]
    few = _pool(hub, {"account_id": str(backup)})
    assert "everyday" in _chat(hub, everybody, "every-day").json()["error"]["message"]
    assert _chat(hub, few, "every-day").json()["error"]["code"] == "gateway_model_unknown"
    hub.call("PATCH", "/gateway/models/gpt-5-mini", json={"enabled": False})
    assert _chat(hub, few, "gpt-5.mini").json()["error"]["code"] == "gateway_model_unknown"


def test_a_picture_model_that_is_asked_for_in_a_conversation_is_asked(
    hub: Hub, upstream: ScriptedUpstream
) -> None:
    """It is not offered for that, since its name says otherwise; but some services draw in an answer."""
    account = _add_key(hub, "Primary Key", KEY_PRIMARY)
    made: dict[str, Kind | None] = {
        "nano-banana-3": "image",
        "veo-3.1": None,
        "text-embedding-3-small": "embeddings",
    }
    with hub.session() as session:
        found = [Model(name, name, False, makes) for name, makes in made.items()]
        catalog.store_list(session, hub.ws, account, found)
    key = hub.call("POST", "/gateway/apps", status=201, json={"name": "Painter"})["key"]
    assert [_chat(hub, key, name).status_code for name in made] == [200, 200, 404]
    assert [model for _, model in upstream.calls] == ["nano-banana-3", "veo-3.1"]


def test_cross_model_fallback_headers_and_client_error_stop(hub: Hub, upstream: ScriptedUpstream) -> None:
    _add_key(hub, "Primary Key", KEY_PRIMARY)
    _add_key(hub, "Backup Key", KEY_BACKUP)
    lists: ModelLists = hub.app.state.gateway_models
    lists.refresh(hub.ws)

    # Self-fallback is rejected.
    hub.call("PATCH", "/gateway/models/gpt-5-pro", status=409, json={"fallbacks": ["gpt-5-pro"]})

    # Configure gpt-5-pro -> gpt-5-mini fallback chain.
    updated = hub.call("PATCH", "/gateway/models/gpt-5-pro", json={"fallbacks": ["gpt-5-mini"]})
    assert updated["fallbacks"] == ["gpt-5-mini"]

    app_key = hub.call("POST", "/gateway/apps", status=201, json={"name": "Coder"})["key"]
    client = TestClient(hub.app)

    # Primary model returns 429 -> seamlessly falls back to gpt-5-mini with diagnostic headers.
    upstream.fail_model["gpt-5-pro"] = (429, "rate_limit_error")
    res = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {app_key}"},
        json={"model": "gpt-5-pro", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert res.status_code == 200
    assert res.headers["X-ThingPrism-Model"] == "gpt-5-mini"
    assert res.headers["X-ThingPrism-Provider"] == "openai"
    assert res.headers["X-ThingPrism-Fallback"] == "true"

    # Request log records cross-model fallback note and step models.
    reqs = hub.call("GET", "/gateway/requests?status=fallback")
    assert len(reqs) == 1
    assert reqs[0]["note"]["code"] == "gateway_fell_back_model"
    assert [s["model"] for s in reqs[0]["route"]] == ["gpt-5-pro", "gpt-5-mini"]

    # Client-side 400 (bad_request) must NOT trigger fallback to another model!
    upstream.calls.clear()
    # Clear cooldown on primary first so primary is actually called.
    accounts_list = hub.call("GET", "/accounts")
    primary_id = next(a["id"] for a in accounts_list if a["name"] == "Primary Key")
    hub.call("POST", f"/accounts/{primary_id}/wake")
    upstream.fail_model["gpt-5-pro"] = (400, "invalid_request_error")
    res_bad = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {app_key}"},
        json={"model": "gpt-5-pro", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert res_bad.status_code == 400
    assert upstream.calls == [(KEY_PRIMARY, "gpt-5-pro")]


def test_live_model_probe_and_on_demand_catalog_refresh(hub: Hub, upstream: ScriptedUpstream) -> None:
    acc_id = _add_key(hub, "Probe Key", KEY_PRIMARY)
    refreshed = hub.call("POST", "/gateway/models/refresh")
    assert refreshed["accounts"] == 1
    assert refreshed["models"] >= 1

    # Probe healthy model.
    ok_res = hub.call("POST", "/gateway/models/test", json={"model": "gpt-5-pro"})
    assert ok_res["works"] is True
    assert ok_res["problem"]["code"] == "try_no_tools", "the stand-in never calls one"
    assert ok_res["provider"] == "openai"
    assert ok_res["account_id"] == str(acc_id)
    assert ok_res["latency_ms"] >= 0
    with hub.session() as session:
        [record] = session.scalars(select(UsageRecord)).all()
        assert (record.account_id, record.total, record.model) == (acc_id, 7, "gpt-5-pro"), (
            "it costs, so it counts"
        )

    # Probe failing model returns diagnostic payload cleanly (HTTP 200 with ok=False).
    upstream.fail_model["gpt-5-pro"] = (500, "server_error")
    fail_res = hub.call("POST", "/gateway/models/test", json={"model": "gpt-5-pro"})
    assert fail_res["works"] is False
    assert fail_res["problem"]["code"] == "try_down" and fail_res["help"]["code"] == "hint/try_down"
    assert fail_res["fix"] is None

    # Adding a new model upstream appears immediately after on-demand refresh.
    upstream.models_by_key[KEY_PRIMARY].append("gpt-5-turbo")
    refreshed2 = hub.call("POST", "/gateway/models/refresh")
    assert refreshed2["models"] >= 2
    model_names = [m["name"] for m in hub.call("GET", "/gateway/models")]
    assert "gpt-5-turbo" in model_names


def test_gateway_request_stats_exclude_499_from_errors(hub: Hub) -> None:
    created = hub.call("POST", "/gateway/apps", status=201, json={"name": "Stats App"})
    app_id = uuid.UUID(created["id"])
    now = utcnow()
    with hub.session() as session:
        session.add_all(
            [
                GatewayRequest(
                    workspace_id=hub.ws,
                    app_id=app_id,
                    app_name="Stats App",
                    at=now,
                    protocol="chat",
                    model="gpt-5",
                    route=[{"provider": "openai", "account_id": None, "code": None}],
                    status=200,
                    duration_ms=400,
                    first_output_ms=120,
                    streamed=True,
                ),
                GatewayRequest(
                    workspace_id=hub.ws,
                    app_id=app_id,
                    app_name="Stats App",
                    at=now,
                    protocol="chat",
                    model="gpt-5",
                    route=[
                        {"provider": "openai", "account_id": None, "code": "rate_limited"},
                        {"provider": "openai", "account_id": None, "code": None},
                    ],
                    status=200,
                    duration_ms=1000,
                    first_output_ms=280,
                    streamed=True,
                ),
                GatewayRequest(
                    workspace_id=hub.ws,
                    app_id=app_id,
                    app_name="Stats App",
                    at=now,
                    protocol="chat",
                    model="gpt-5",
                    route=[{"provider": "openai", "account_id": None, "code": None}],
                    status=499,
                    duration_ms=50,
                    streamed=True,
                ),
                GatewayRequest(
                    workspace_id=hub.ws,
                    app_id=app_id,
                    app_name="Stats App",
                    at=now,
                    protocol="chat",
                    model="claude-sonnet",
                    route=[{"provider": "anthropic", "account_id": None, "code": "upstream_failing"}],
                    status=502,
                    duration_ms=300,
                    streamed=False,
                ),
            ]
        )
        session.commit()

    stats = hub.call("GET", "/gateway/requests/stats?hours=24")
    assert stats["total"] == 4
    assert stats["succeeded"] == 2
    assert stats["failed"] == 1  # 499 client cancel is NOT counted as a gateway failure!
    assert stats["cancelled"] == 1
    assert stats["fell_back"] == 1
    assert stats["avg_ttft_ms"] == 200
    assert stats["avg_duration_ms"] == 700
    assert stats["p95_duration_ms"] == 1000

    # Filters: error excludes 499, model filters by substring.
    errors = hub.call("GET", "/gateway/requests?status=error")
    assert len(errors) == 1 and errors[0]["model"] == "claude-sonnet"
    by_model = hub.call("GET", "/gateway/requests?model=sonnet")
    assert len(by_model) == 1 and by_model[0]["model"] == "claude-sonnet"


def test_requests_by_the_hour_of_the_readers_day(hub: Hub) -> None:
    def came(at: datetime) -> GatewayRequest:
        return GatewayRequest(
            workspace_id=hub.ws,
            app_name="App",
            at=at,
            protocol="chat",
            model="gpt-5",
            route=[],
            status=200,
            duration_ms=1,
            streamed=False,
        )

    # 01:30 on 2 March in Shanghai is still the evening before in UTC.
    now = datetime(2026, 3, 1, 17, 30, tzinfo=UTC)
    midnight = datetime(2026, 3, 1, 16, 0, tzinfo=UTC)
    with hub.session() as session:
        moments = (midnight - timedelta(seconds=1), midnight, midnight + timedelta(minutes=59), now)
        session.add_all([came(at) for at in moments])
        session.flush()
        here = [GatewayRequest.workspace_id == hub.ws]
        assert records.today_by_hour(session, here, now, "Asia/Shanghai") == [2, 1]
        assert records.today_by_hour(session, here, now, "UTC") == [0] * 15 + [1, 2, 1]
        # The night on which the clocks go forward has no third hour.
        spring = datetime(2026, 3, 29, 1, 30, tzinfo=UTC)
        assert records.today_by_hour(session, here, spring, "Europe/Berlin") == [0, 0, 0]

    assert hub.call("GET", "/gateway/requests/stats")["today"] is None
    assert sum(hub.call("GET", "/gateway/requests/stats?tz=UTC")["today"]) == 0
    assert hub.refused("GET", "/gateway/requests/stats?tz=Nowhere")["code"] == "time_zone_unknown"


def test_cooldown_never_shrinks_and_instant_wake(hub: Hub) -> None:
    acc_id = _add_key(hub, "Cooling Key", KEY_PRIMARY)
    now = utcnow()

    with hub.session() as session:
        # First failure sets a 30-minute cooldown.
        first_until = accounts.failed(
            session, acc_id, "", ErrorKind.RATE_LIMITED, now, retry_after=timedelta(minutes=30)
        )
        assert first_until is not None
        # A concurrent failure with a shorter 10s Retry-After must NOT shrink the active 30m deadline!
        second_until = accounts.failed(
            session, acc_id, "", ErrorKind.RATE_LIMITED, now, retry_after=timedelta(seconds=10)
        )
        assert second_until == first_until
        # Also add a per-model cooldown.
        accounts.failed(
            session, acc_id, "gpt-5-pro", ErrorKind.RATE_LIMITED, now, retry_after=timedelta(minutes=10)
        )
        session.commit()

    before = hub.call("GET", f"/accounts/{acc_id}")
    assert before["cooldown_until"] is not None
    assert len(before["resting_models"]) == 1

    # Wake only the per-model cooldown first -> whole-account cooldown remains.
    after_model = hub.call("POST", f"/accounts/{acc_id}/wake?model=gpt-5-pro")
    assert after_model["resting_models"] == []
    assert after_model["cooldown_until"] is not None

    # Batch wake clears whole-account cooldown immediately.
    batch_res = hub.call("POST", "/accounts/batch", json={"ids": [str(acc_id)], "action": "wake"})
    assert batch_res["done"] == [str(acc_id)]
    after_all = hub.call("GET", f"/accounts/{acc_id}")
    assert after_all["cooldown_until"] is None


def test_gateway_app_guardrails_pause_rpm_daily_expiry_and_csv_export(
    hub: Hub, upstream: ScriptedUpstream
) -> None:
    _add_key(hub, "Guardrail Key", KEY_PRIMARY)
    lists: ModelLists = hub.app.state.gateway_models
    lists.refresh(hub.ws)

    created = hub.call(
        "POST",
        "/gateway/apps",
        status=201,
        json={"name": "CI Bot", "rpm_limit": 2, "daily_token_limit": 100},
    )
    app_id, app_key = created["id"], created["key"]
    assert created["enabled"] is True
    assert created["rpm_limit"] == 2
    assert created["daily_token_limit"] == 100

    client = TestClient(hub.app)
    req_headers = {"Authorization": f"Bearer {app_key}"}
    payload = {"model": "gpt-5-pro", "messages": [{"role": "user", "content": "hi"}]}

    # 1. Pause toggle blocks immediately without revoking key; resuming restores it.
    paused = hub.call("PATCH", f"/gateway/apps/{app_id}", json={"enabled": False})
    assert paused["enabled"] is False
    res_paused = client.post("/v1/chat/completions", headers=req_headers, json=payload)
    assert res_paused.status_code == 403
    assert res_paused.json()["error"]["code"] == "gateway_app_paused"
    hub.call("PATCH", f"/gateway/apps/{app_id}", json={"enabled": True})

    # 2. Per-app RPM limit: 2 succeed (with X-RateLimit-Limit-Requests: 2), 3rd gets 429 + Retry-After.
    r1 = client.post("/v1/chat/completions", headers=req_headers, json=payload)
    r2 = client.post("/v1/chat/completions", headers=req_headers, json=payload)
    r3 = client.post("/v1/chat/completions", headers=req_headers, json=payload)
    assert r1.status_code == 200 and r1.headers["X-RateLimit-Limit-Requests"] == "2"
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert r3.json()["error"]["code"] == "gateway_rpm_limit_reached"
    assert int(r3.headers["Retry-After"]) >= 1

    # 3. Daily token limit: each test response uses 7 tokens -> 14 used today; lowering cap to 10 blocks!
    hub.app.state.gateway.requests.reset()
    updated = hub.call("PATCH", f"/gateway/apps/{app_id}", json={"daily_token_limit": 10, "rpm_limit": None})
    assert updated["used_tokens_today"] == 14
    r_daily = client.post("/v1/chat/completions", headers=req_headers, json=payload)
    assert r_daily.status_code == 429
    assert r_daily.json()["error"]["code"] == "gateway_daily_limit_reached"

    # 4. Key expiration blocks with 401 gateway_key_expired and surfaces expired=True.
    past = (utcnow() - timedelta(hours=1)).isoformat()
    exp = hub.call("PATCH", f"/gateway/apps/{app_id}", json={"daily_token_limit": None, "expires_at": past})
    assert exp["expired"] is True
    r_exp = client.post("/v1/chat/completions", headers=req_headers, json=payload)
    assert r_exp.status_code == 401
    assert r_exp.json()["error"]["code"] == "gateway_key_expired"

    # Clearing expiry restores access.
    hub.call("PATCH", f"/gateway/apps/{app_id}", json={"expires_at": None})
    assert client.post("/v1/chat/completions", headers=req_headers, json=payload).status_code == 200

    # 5. CSV export returns clean metadata lines matching filters.
    csv_res = hub.client.get(f"/api/workspaces/{hub.workspace_id}/gateway/requests/export?status=ok")
    assert csv_res.status_code == 200
    assert csv_res.headers["content-type"].startswith("text/csv")
    lines = csv_res.text.strip().splitlines()
    assert lines[0].startswith("at,app_name,model,status,provider,account_id,fallback,")
    assert len(lines) >= 4


# ------------------------------------------------------------------ as many at once as an account may answer


def _pool(hub: Hub, *members: dict) -> str:
    pool = hub.call("POST", "/pools", status=201, json={"name": "P", "use": "gateway", "strategy": "order"})
    hub.call("PUT", f"/pools/{pool['id']}/members", json=list(members))
    app = {"name": "Coder", "pool_id": pool["id"]}
    return hub.call("POST", "/gateway/apps", status=201, json=app)["key"]


def test_requests_that_come_together_do_not_all_get_the_last_place(
    hub: Hub, upstream: ScriptedUpstream
) -> None:
    upstream.models_by_key = {key: ["gpt-5-pro"] for key in (KEY_PRIMARY, KEY_BACKUP)}
    first, second = _add_key(hub, "First", KEY_PRIMARY), _add_key(hub, "Second", KEY_BACKUP)
    hub.app.state.gateway_models.refresh(hub.ws)
    key = _pool(hub, {"account_id": str(first), "max_concurrency": 1}, {"account_id": str(second)})
    at_first: list[int] = []
    now = 0

    async def slowly(request: httpx2.Request) -> httpx2.Response:
        nonlocal now
        if KEY_PRIMARY not in request.headers["authorization"]:
            return upstream.handle(request)
        now += 1
        at_first.append(now)
        await asyncio.sleep(0.3)
        now -= 1
        return upstream.handle(request)

    gateway = hub.app.state.gateway
    gateway.transport = httpx2.MockTransport(slowly)
    gateway._clients.clear()

    async def scenario() -> list[int]:
        caller = await gateway.caller(key, "127.0.0.1")

        async def one(number: int) -> int:
            said = [{"role": "user", "content": f"Question {number}"}]
            reply = await gateway.answer(caller, "chat", {"model": "gpt-5-pro", "messages": said}, {})
            return reply.status

        return await asyncio.gather(*(one(n) for n in range(8)))

    assert asyncio.run(scenario()) == [200] * 8
    assert at_first and max(at_first) == 1


def test_a_request_is_not_in_its_own_way(hub: Hub, upstream: ScriptedUpstream) -> None:
    """One place, and the account has the model that stands in: the request that has left it may come back."""
    upstream.models_by_key[KEY_PRIMARY] = ["gpt-5-pro", "gpt-5-mini"]
    only = _add_key(hub, "Only", KEY_PRIMARY)
    hub.app.state.gateway_models.refresh(hub.ws)
    hub.call("PATCH", "/gateway/models/gpt-5-pro", json={"fallbacks": ["gpt-5-mini"]})
    key = _pool(hub, {"account_id": str(only), "max_concurrency": 1})
    upstream.fail_model["gpt-5-pro"] = (429, "rate_limit_error")
    body = {"model": "gpt-5-pro", "messages": [{"role": "user", "content": "hi"}]}
    answer = TestClient(hub.app).post(
        "/v1/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=body
    )
    assert answer.status_code == 200 and answer.headers["X-ThingPrism-Model"] == "gpt-5-mini"


def test_a_table_starts_no_formula(hub: Hub, upstream: ScriptedUpstream) -> None:
    _add_key(hub, "Primary Key", KEY_PRIMARY)
    app = {"name": '=HYPERLINK("http://x.test")'}
    key = hub.call("POST", "/gateway/apps", status=201, json=app)["key"]
    asked = {"model": "=cmd|' /C calc'!A0", "messages": [{"role": "user", "content": "hi"}]}
    TestClient(hub.app).post("/v1/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=asked)
    table = hub.call("GET", "/gateway/requests/export").text
    [_, row] = list(csv.reader(io.StringIO(table)))
    assert row[1].startswith("'=HYPERLINK") and row[2].startswith("'=cmd")
