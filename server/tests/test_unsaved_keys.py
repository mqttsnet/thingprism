"""An API key before it is added: what is behind it, and whether a model of it works. Nothing is kept."""

import json
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts.models import Account, SignIn
from thingprism.modules.gateway.models import GatewayCatalog
from thingprism.modules.proxies.models import Proxy, ProxySettings
from thingprism.modules.usage.models import UsageRecord

from .conftest import add_member, login_as
from .hub import Hub
from .test_gateway_trying import KEY, Relay, relay

__all__ = ["relay"]

RELAY = {"provider": "custom", "base_url": "https://relay.test/v1", "api_key": KEY}


def read(hub: Hub, **values: Any) -> dict[str, Any]:
    return hub.call("POST", "/unsaved-keys/models", json=RELAY | values)


def steps(hub: Hub, **values: Any) -> list[dict[str, Any]]:
    path = f"/api/workspaces/{hub.ws}/unsaved-keys/test/steps"
    answer = hub.client.post(path, json=RELAY | values)
    assert answer.status_code == 200, answer.text
    assert KEY not in answer.text
    return [json.loads(line) for line in answer.text.splitlines()]


def kept(hub: Hub) -> int:
    with hub.session() as session:
        tables = (Account, SignIn, GatewayCatalog, UsageRecord)
        return sum(session.scalar(select(func.count()).select_from(table)) or 0 for table in tables)


def test_what_is_behind_a_key_is_seen_before_it_is_added(hub: Hub, relay: Relay) -> None:
    before = kept(hub)
    found = read(hub)
    assert found["listed"] and found["problem"] is None
    models = {m["name"]: m for m in found["models"]}
    assert models["gpt-5.5"] == {"name": "gpt-5.5", "maker": "openai", "makes": None}
    relay.speaks = "chat"
    first, last = steps(hub, model="gpt-5.5")
    assert first["answers_after_ms"] >= 0
    assert last["result"]["works"] and last["result"]["problem"] is None
    assert (last["result"]["model"], last["result"]["account_id"]) == ("gpt-5.5", None)
    assert kept(hub) == before, "neither the key nor its models nor what the test took"


def test_what_is_wrong_is_said_in_the_same_words_as_later(hub: Hub, relay: Relay) -> None:
    relay.speaks = "messages"
    [*_, last] = steps(hub, model="gpt-5.5")
    assert last["result"]["problem"]["code"] == "try_other_format" and last["result"]["format"] == "messages"
    relay.accepts = "another"
    found = read(hub)
    assert (found["listed"], found["models"]) == (False, [])
    assert (found["problem"]["code"], found["fix"]) == ("try_key_refused", "key")
    assert found["help"]["code"] == "hint/try_key_refused" and KEY not in json.dumps(found)
    [only] = steps(hub)
    assert only["result"]["problem"]["code"] == "try_key_refused"


def test_a_service_without_a_list_says_nothing_about_the_key(hub: Hub, relay: Relay) -> None:
    relay.lists = False
    found = read(hub)
    assert (found["listed"], found["problem"]["code"], found["fix"]) == (False, "try_no_list", None)
    relay.speaks = "chat"
    assert steps(hub, model="my-own")[-1]["result"]["works"], "a name can be typed all the same"


def test_a_web_page_is_no_list(hub: Hub, relay: Relay, monkeypatch: pytest.MonkeyPatch) -> None:
    page = httpx2.Response(200, text="<!doctype html><html><body>Welcome</body></html>")
    monkeypatch.setattr(hub.app.state.gateway, "transport", httpx2.MockTransport(lambda _: page))
    found = read(hub)
    assert (found["problem"]["code"], found["fix"]) == ("try_address_page", "address")


def test_the_settings_are_checked_as_for_an_account(hub: Hub, relay: Relay) -> None:
    def refused(**values: Any) -> str:
        codes = {
            hub.refused("POST", f"/unsaved-keys/{path}", json=RELAY | values)["code"]
            for path in ("models", "test/steps")
        }
        [code] = codes
        return code

    assert refused(base_url=None) == "base_url_missing"
    assert refused(base_url="http://relay.test/v1") == "base_url_invalid"
    assert refused(options={"speaks": "morse"}) == "options_invalid"
    assert refused(provider="codex") == "sign_in_method_unsupported"
    assert relay.asked == []


def test_it_goes_through_the_proxy_or_not_at_all(hub: Hub, relay: Relay) -> None:
    with hub.session() as session:
        proxy = Proxy(workspace_id=hub.ws, name="东京", kind="socks5", host="203.0.113.9", port=1080)
        proxy.state = "down"
        session.add(proxy)
        session.flush()
        proxy_id = str(proxy.id)
    found = read(hub, proxy_id=proxy_id)
    assert (found["listed"], found["fix"]) == (False, "proxy") and "东京" in found["problem"]["text"]
    assert steps(hub, proxy_id=proxy_id)[-1]["result"]["fix"] == "proxy"
    assert relay.asked == [], "never without it"


def test_not_told_which_proxy_it_takes_the_one_a_new_account_gets(hub: Hub, relay: Relay) -> None:
    """A page that does not know the default yet says nothing of it. The key must not go out directly then."""
    with hub.session() as session:
        proxy = Proxy(workspace_id=hub.ws, name="东京", kind="socks5", host="203.0.113.9", port=1080)
        proxy.state = "down"
        session.add(proxy)
        session.flush()
        session.merge(ProxySettings(workspace_id=hub.ws, default_proxy_id=proxy.id))
    assert read(hub)["fix"] == "proxy" and steps(hub)[-1]["result"]["fix"] == "proxy"
    assert relay.asked == []
    assert read(hub, proxy_id=None)["listed"], "direct only where that was said"


def test_only_who_may_add_accounts_may_ask(hub: Hub, relay: Relay, client: TestClient) -> None:
    add_member(hub.app, hub.workspace_id, "mia@example.com", "member")
    login_as(client, "mia@example.com")
    for path in ("models", "test/steps"):
        assert hub.refused("POST", f"/unsaved-keys/{path}", json=RELAY)["status"] == 403
    assert relay.asked == []


def test_every_service_tells_its_own_address() -> None:
    """The page fills it in. Only whoever has no address of its own leaves that to people."""
    told = {p.id: p.describe() for p in registry.all() if p.gateway is not None}
    assert told["openai"].default_base_url == "https://api.openai.com/v1"
    assert told["ollama"].default_base_url == "http://127.0.0.1:11434/v1"
    assert [id for id, out in told.items() if not out.default_base_url] == ["custom"]
