"""Any other compatible service behind the gateway."""

from typing import Any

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


def _steps(model: str, speaks: Protocol, client: Protocol) -> list[dict[str, Any]]:
    """What the service is told of the answer before, in which a tool was called."""
    service = GATEWAY.configured({"speaks": speaks})
    sent = ask(service, client, model, base_url="https://relay.test/v1")
    return [m for m in sent.body["messages"] if m["role"] == "assistant"]


def test_reasoning_goes_back_to_the_models_that_ask_for_it() -> None:
    """They answer 400 otherwise, in the middle of the work with a tool, and it looks like a broken key."""
    for model, wanted in (("deepseek-ai/DeepSeek-V4", True), ("kimi-k3", True), ("gpt-5.5", False)):
        (step,) = _steps(model, "chat", "messages")
        assert ("reasoning_content" in step) is wanted, model
        (step,) = _steps(model, "chat", "generate")  # a client that has lost it
        assert step.get("reasoning_content") == ("" if wanted else None), model
        (step,) = _steps(model, "messages", "responses")
        kinds = [block["type"] for block in step["content"]]
        assert kinds == (["thinking", "tool_use"] if wanted else ["tool_use"]), model


def test_reasoning_without_a_seal_is_passed_on_where_it_was_said() -> None:
    """Claude Code with a relay that speaks its format: the thinking of such models has no signature."""
    thought = {"type": "thinking", "thinking": "look", "signature": ""}
    foreign = {"type": "thinking", "thinking": "before", "signature": "tp-seal:responses:Z"}
    use = {"type": "tool_use", "id": "t1", "name": "read", "input": {}}
    result = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "x"}]}
    messages = [
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": [foreign, thought, use]},
        result,
    ]
    service = GATEWAY.configured({"speaks": "messages"})
    for model, kept in (
        ("deepseek-v4-pro", [foreign | {"signature": ""}, thought, use]),
        ("claude-opus-5-6", [use]),
    ):
        sent = ask(service, "messages", model, base_url="https://relay.test", messages=messages)
        assert sent.body["messages"][1]["content"] == kept, model


def test_nonsense_in_the_settings_changes_nothing() -> None:
    for options in ({}, {"speaks": "klingon"}, {"speaks": None}):
        assert GATEWAY.configured(options) is GATEWAY
    assert PROVIDER.options_model is not None and PROVIDER.options_model().model_dump() == {"speaks": "chat"}
    assert [m.name for m in GATEWAY.read_models([{"id": "openai/gpt-5"}, {"id": "glm-5"}])] == [
        "glm-5",
        "gpt-5",
    ]
