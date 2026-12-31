"""Any other compatible service behind the gateway."""

import pytest

from thingprism.integrations.llm.shapes import PROTOCOLS, Protocol
from thingprism.integrations.providers.custom import PROVIDER
from thingprism.integrations.providers.custom.gateway import GATEWAY

from .vendor_gateway import REQUESTS, ask

PATHS = {
    "chat": "/v1/chat/completions",
    "responses": "/v1/responses",
    "messages": "/v1/messages",
    "generate": "/v1beta/models/model-1:streamGenerateContent?alt=sse",
}


@pytest.mark.parametrize("speaks", PROTOCOLS)
def test_it_speaks_what_the_user_says(speaks: Protocol) -> None:
    service = GATEWAY.configured({"speaks": speaks})
    for client in REQUESTS:
        sent = ask(service, client, base_url="https://relay.test/v1")
        assert sent.url == f"https://relay.test{PATHS[speaks]}" and sent.said == "done"
        assert sent.outcome.tokens is not None


def test_nonsense_in_the_settings_changes_nothing() -> None:
    for options in ({}, {"speaks": "klingon"}, {"speaks": None}):
        assert GATEWAY.configured(options) is GATEWAY
    assert PROVIDER.options_model is not None and PROVIDER.options_model().model_dump() == {"speaks": "chat"}
    assert [m.name for m in GATEWAY.read_models([{"id": "openai/gpt-5"}, {"id": "glm-5"}])] == [
        "glm-5",
        "gpt-5",
    ]
