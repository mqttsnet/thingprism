"""ThingRoute gateway provider and custom base_url + protocol selection during API key onboarding."""

import httpx2

from thingprism.integrations.providers.registry import registry

from .hub import Hub


def test_thingroute_provider_supports_auto_and_pinned_protocols() -> None:
    provider = registry.get("thingroute")
    assert provider is not None
    assert provider.gateway is not None

    auto = provider.gateway.configured({"speaks": "auto"})
    assert auto.address("chat", None) == "https://thingroute.com/v1"
    assert auto.address("messages", None) == "https://thingroute.com"
    assert auto.address("responses", None) == "https://thingroute.com/v1"
    assert auto.name_of("anthropic/claude-opus-4-6") == "claude-opus-4-6"

    pinned = provider.gateway.configured({"speaks": "messages"})
    assert list(pinned.addresses) == ["messages"]
    assert pinned.address("messages", "https://thingroute.com/v1") == "https://thingroute.com"

    custom = registry.get("custom")
    assert custom is not None and custom.gateway is not None
    custom_auto = custom.gateway.configured({"speaks": "auto"})
    assert set(custom_auto.addresses) == {"chat", "messages", "responses"}
    assert custom_auto.address("chat", "https://relay.example.com") == "https://relay.example.com/v1"
    assert custom_auto.address("messages", "https://relay.example.com/v1") == "https://relay.example.com"


def test_add_custom_and_thingroute_accounts_with_protocol_options(hub: Hub) -> None:
    seen: list[tuple[str, dict[str, str]]] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append((str(request.url), dict(request.headers)))
        return httpx2.Response(200, json={"data": [{"id": "claude-opus-4-6"}]})

    previous = hub.app.state.outbound
    hub.app.state.outbound = type(previous)(
        transport=httpx2.MockTransport(handle), addresses=previous.addresses
    )
    try:
        custom_acc = hub.call(
            "POST",
            "/accounts",
            status=201,
            json={
                "provider": "custom",
                "name": "ThingRoute Claude",
                "api_key": "sk-canary-custom-msg-1",
                "base_url": "https://thingroute.com",
                "options": {"speaks": "messages"},
            },
        )
        assert custom_acc["base_url"] == "https://thingroute.com"
        assert custom_acc["options"] == {"speaks": "messages"}
        assert seen[0][0].startswith("https://thingroute.com/v1/models")
        assert seen[0][1].get("x-api-key") == "sk-canary-custom-msg-1"

        tr_acc = hub.call(
            "POST",
            "/accounts",
            status=201,
            json={
                "provider": "thingroute",
                "name": "ThingRoute Main",
                "api_key": "sk-canary-tr-auto-1",
                "options": {"speaks": "auto"},
            },
        )
        assert tr_acc["provider"] == "thingroute"
        assert tr_acc["options"] == {"speaks": "auto"}
        assert seen[1][0] == "https://thingroute.com/v1/models"
        assert seen[1][1].get("authorization") == "Bearer sk-canary-tr-auto-1"
    finally:
        hub.app.state.outbound = previous
