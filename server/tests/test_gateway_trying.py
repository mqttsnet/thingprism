"""测试 on the pages: one answer for a key, a model or a member of a pool, by the account's own way out."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.modules.accounts import service as accounts
from thingprism.modules.gateway.models import GatewayCatalog
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.usage.models import UsageRecord

from .conftest import add_member, login_as
from .hub import Hub
from .llm_fakes import FakeService
from .test_llm_trying import LIST, calls, refuses
from .together import at_once, meeting

KEY = "sk-canary-relay-00001"


class Relay:
    """A service that speaks one format at the address somebody has typed in."""

    def __init__(self) -> None:
        self.speaks = "messages"
        self.accepts = KEY
        self.lists = True
        self.asked: list[str] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request.url.path)
        given = request.headers.get("authorization", "") + request.headers.get("x-api-key", "")
        script = refuses(404, "Not Found")
        if self.accepts not in given:
            script = refuses(401, "invalid api key")
        elif request.url.path.endswith("/models") and self.lists:
            script = LIST
        elif request.url.path.endswith("/messages") and self.speaks == "messages":
            script = calls("messages")
        elif request.url.path.endswith("/chat/completions") and self.speaks == "chat":
            script = calls("chat")
        return FakeService([script]).handle(request)


@pytest.fixture
def relay(app: FastAPI) -> Iterator[Relay]:
    service = Relay()
    gateway = app.state.gateway
    gateway.transport = httpx2.MockTransport(service.handle)
    gateway._clients.clear()
    yield service
    gateway.transport = None


def add(hub: Hub, speaks: str = "chat", **values: Any) -> str:
    account_id = hub.account("Relay", provider="custom", base_url="https://relay.test/v1", **values)
    with hub.session() as session:
        row = accounts.get(session, hub.ws, account_id)
        accounts.keep_key(hub.app.state.secret_box, row, KEY)
        row.options = {"speaks": speaks}
    return str(account_id)


def tried(hub: Hub, **asked: Any) -> dict[str, Any]:
    return hub.call("POST", "/gateway/models/test", json=asked)


def account(hub: Hub, id: str) -> dict[str, Any]:
    return next(a for a in hub.call("GET", "/accounts") if a["id"] == id)


def test_the_wrong_format_is_found_and_changed(hub: Hub, relay: Relay) -> None:
    id = add(hub)
    out = tried(hub, account_id=id)
    assert out["works"] and out["problem"]["code"] == "try_other_format" and out["fix"] == "format"
    assert out["format"] == "messages" and out["help"]["code"] == "hint/try_other_format"
    assert (out["account_name"], out["model"]) == ("Relay", "gpt-5.5-mini")
    assert KEY not in json.dumps(out)
    hub.call("PATCH", f"/accounts/{id}", json={"options": {"speaks": out["format"]}})
    out = tried(hub, account_id=id, model="gpt-5.5")
    assert out["works"] and out["problem"] is None and out["latency_ms"] is not None
    with hub.session() as session:
        assert len(session.get_one(GatewayCatalog, uuid.UUID(id)).models) == 3, "the list was read by the way"
        records = session.scalars(select(UsageRecord)).all()
    assert len(records) == 4 and {str(r.account_id) for r in records} == {id}, "every answer is counted"


def test_it_is_told_line_by_line(hub: Hub, relay: Relay) -> None:
    """That it answers is known long before whether it can use tools."""
    id = add(hub, speaks="messages")

    def lines(**asked: Any) -> list[dict[str, Any]]:
        answer = hub.client.post(f"/api/workspaces/{hub.ws}/gateway/models/test/steps", json=asked)
        assert answer.status_code == 200 and answer.headers["content-type"] == "application/x-ndjson"
        return [json.loads(line) for line in answer.text.splitlines()]

    first, last = lines(account_id=id)
    assert first["answers_after_ms"] >= 0 and "result" not in first
    assert last["result"] == tried(hub, account_id=id) | {"latency_ms": last["result"]["latency_ms"]}
    relay.accepts = "another"
    [only] = lines(account_id=id)
    assert only["result"]["problem"]["code"] == "try_key_refused"


def test_the_account_shows_what_was_found(hub: Hub, relay: Relay) -> None:
    id = add(hub, speaks="messages")
    relay.accepts = "another"
    assert tried(hub, account_id=id)["problem"]["code"] == "try_key_refused"
    assert account(hub, id)["status"] == "needs_login"
    relay.accepts = KEY
    assert tried(hub, account_id=id)["problem"] is None
    assert account(hub, id)["status"] == "ok"


def test_a_model_is_tried_with_who_would_answer(hub: Hub, relay: Relay) -> None:
    id = add(hub, speaks="messages")
    hub.call("POST", "/gateway/models/refresh")
    hub.call("POST", "/gateway/aliases", status=201, json={"name": "fast", "alias_of": "gpt-5.5-mini"})
    out = tried(hub, model="fast")
    assert (out["problem"], out["account_id"], out["model"]) == (None, id, "gpt-5.5-mini")
    nobody = tried(hub, model="nobody-has-it")
    assert nobody["problem"]["code"] == "gateway_model_unknown" and nobody["account_id"] is None
    assert hub.refused("POST", "/gateway/models/test", json={})["status"] == 422


def test_an_account_with_a_proxy_is_not_tried_without_it(hub: Hub, relay: Relay) -> None:
    with hub.session() as session:
        row = Proxy(workspace_id=hub.ws, name="Tokyo", kind="http", host="p.example", port=1080, state="down")
        session.add(row)
        session.flush()
        proxy_id = row.id
    id = add(hub, speaks="messages", proxy_id=proxy_id)
    out = tried(hub, account_id=id)
    assert not out["works"] and (out["problem"]["code"], out["fix"]) == ("proxy_down", "proxy")
    assert relay.asked == []


def listed(hub: Hub) -> dict[str, tuple[bool, str | None]]:
    """The models of the gateway: whether the name was typed, and what it makes."""
    models = hub.call("GET", "/gateway/models")
    return {m["name"]: (m["order"][0]["typed"], m["makes"]) for m in models}


@pytest.fixture
def unlisted(hub: Hub) -> list[httpx2.Response]:
    """What the service answers where its list should be, the first one first."""
    answers: list[httpx2.Response] = []
    handle = lambda _: answers[0]  # noqa: E731
    hub.app.state.outbound = type(hub.app.state.outbound)(transport=httpx2.MockTransport(handle))
    return answers


NEW = {"provider": "custom", "name": "Own", "api_key": KEY, "base_url": "https://own.test/v1"}
PAGE = httpx2.Response(200, text="<!doctype html><html></html>")
NONE = httpx2.Response(404, json={"error": "not found"})


def begin(hub: Hub, **more: Any) -> dict[str, Any]:
    return hub.call("POST", "/sign-ins", status=201, json={**NEW, "method": "api_key", **more})


def test_a_page_stops_only_who_has_typed_no_names(hub: Hub, unlisted: list[httpx2.Response]) -> None:
    unlisted.append(PAGE)
    stopped = begin(hub)
    assert (stopped["state"], stopped["message"]["code"]) == ("failed", "try_address_page")
    assert hub.call("GET", "/accounts") == []

    added = begin(hub, models=["maker/my-model", " my-embed-1 ", "maker/my-model", ""])
    assert (added["state"], added["message"]["code"]) == ("done", "try_address_page"), (
        "it is said all the same"
    )
    assert listed(hub) == {"my-model": (True, None), "my-embed-1": (True, "embeddings")}
    known = hub.call("GET", f"/accounts/{added['account_id']}/models")
    assert known == {"listed": False, "typed": ["maker/my-model", "my-embed-1"]}, "to be changed as typed"
    # 刷新 sees the same page again, and it is no news.
    hub.call("POST", f"/accounts/{added['account_id']}/refresh")
    assert account(hub, added["account_id"])["status"] == "ok"


def test_without_a_list_the_names_can_be_typed_later(hub: Hub, unlisted: list[httpx2.Response]) -> None:
    unlisted.append(NONE)
    added = begin(hub)
    assert (added["state"], added["message"]["code"]) == ("done", "try_no_list")
    assert added["help"]["code"] == "hint/try_no_list" and listed(hub) == {}
    path = f"/accounts/{added['account_id']}"
    hub.call("PATCH", path, json={"models": ["one", "two"]})
    hub.call("PATCH", path, json={"models": ["two", "three"]})
    assert listed(hub) == {"two": (True, None), "three": (True, None)}
    hub.call("PATCH", path, json={"note": "x"})
    assert len(listed(hub)) == 2, "what is not given stays"
    key = hub.call("POST", "/gateway/apps", status=201, json={"name": "Chat"})["key"]
    shown = TestClient(hub.app).get("/v1/models", headers={"authorization": f"Bearer {key}"}).json()
    assert [m["id"] for m in shown["data"]] == ["three", "two"], "programs see them"


def test_a_list_that_comes_later_wins_and_loses_nothing(hub: Hub, relay: Relay) -> None:
    relay.lists = False  # the gateway also asks by itself, which may be before the first look here
    id = add(hub, speaks="messages")
    hub.call("PATCH", f"/accounts/{id}", json={"models": ["gpt-5.5", "secret-model"]})
    assert listed(hub) == {"gpt-5.5": (True, None), "secret-model": (True, None)}
    relay.lists = True
    hub.call("POST", "/gateway/models/refresh")
    assert listed(hub) == {
        "gpt-5.5": (False, None),
        "gpt-5.5-mini": (False, None),
        "secret-model": (True, None),
    }
    relay.lists = False  # the next one does not come
    hub.call("POST", "/gateway/models/refresh")
    assert len(listed(hub)) == 3
    known = hub.call("GET", f"/accounts/{id}/models")
    assert known == {"listed": True, "typed": ["secret-model"]}
    hub.call("PATCH", f"/accounts/{id}", json={"models": []})
    assert set(listed(hub)) == {"gpt-5.5", "gpt-5.5-mini"}


def test_a_name_typed_while_the_list_is_read_is_kept(hub: Hub, relay: Relay) -> None:
    id = add(hub, speaks="messages")
    hub.call("POST", "/gateway/models/refresh")
    with meeting(hub.app, at="gateway_catalogs"):
        at_once(
            lambda: hub.call("PATCH", f"/accounts/{id}", json={"models": ["secret-model"]}),
            lambda: hub.app.state.gateway_models.refresh_now(hub.ws),
        )
    assert set(listed(hub)) == {"gpt-5.5", "gpt-5.5-mini", "secret-model"}


def test_other_names_still_get_through_where_there_is_no_list(hub: Hub, relay: Relay) -> None:
    """Typed names are those people want to see; the service may know more."""
    relay.lists = False
    id = add(hub, speaks="messages")
    hub.call("PATCH", f"/accounts/{id}", json={"models": ["one"]})
    key = hub.call("POST", "/gateway/apps", status=201, json={"name": "Chat"})["key"]
    body = {"model": "two", "max_tokens": 9, "messages": [{"role": "user", "content": "x"}]}
    answer = TestClient(hub.app).post("/v1/messages", json=body, headers={"x-api-key": key})
    assert answer.status_code == 200


def test_only_who_looks_after_the_gateway_may(hub: Hub, relay: Relay, client: TestClient) -> None:
    id = add(hub)
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    login_as(client, "member@example.com")
    assert hub.refused("POST", "/gateway/models/test", json={"account_id": id})["status"] == 403
    assert relay.asked == []


def test_two_people_try_the_same_key(hub: Hub, relay: Relay) -> None:
    id = add(hub, speaks="messages")
    with meeting(hub.app, at="gateway_catalogs"):
        first, second = at_once(lambda: tried(hub, account_id=id), lambda: tried(hub, account_id=id))
    assert first["problem"] is None and second["problem"] is None
