"""Anthropic behind the gateway."""

import pytest

from thingprism.integrations.providers.anthropic.gateway import GATEWAY

from .vendor_gateway import CLAUDE, ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


@pytest.mark.parametrize(
    ("model", "thinking", "effort"),
    [
        ("claude-opus-5-6", {"type": "adaptive", "display": "summarized"}, "xhigh"),
        ("claude-sonnet-5", {"type": "adaptive", "display": "summarized"}, "xhigh"),
        ("claude-opus-4-6", {"type": "adaptive", "display": "summarized"}, "high"),
        ("claude-haiku-5-5", {"type": "adaptive", "display": "summarized"}, "xhigh"),
        ("claude-haiku-4-5-20251001", {"type": "enabled", "budget_tokens": 24576}, None),
        ("claude-sonnet-4-5", {"type": "enabled", "budget_tokens": 24576}, None),
        ("claude-3-7-sonnet-20250219", {"type": "enabled", "budget_tokens": 24576}, None),
    ],
)
def test_thinking_is_asked_for_as_each_model_wants_it(model: str, thinking: object, effort: object) -> None:
    sent = ask(GATEWAY, "responses", model, input="hi")
    assert sent.body["thinking"] == thinking
    assert sent.body.get("output_config", {}).get("effort") == effort
    assert "temperature" not in sent.body  # not together with thinking, and never for new models
    assert sent.body["max_tokens"] == 32000


def test_a_budget_needs_the_reasoning_of_the_last_call() -> None:
    """A tool was called in another protocol, so its reasoning is gone: thinking stays off."""
    sent = ask(GATEWAY, "responses", "claude-haiku-4-5")
    assert "thinking" not in sent.body and sent.body["temperature"] == 0.2
    assert ask(GATEWAY, "responses", "claude-opus-5-6").body["thinking"]["type"] == "adaptive"
    small = ask(GATEWAY, "responses", "claude-haiku-4-5", input="hi", max_output_tokens=1500)
    assert "thinking" not in small.body and small.body["max_tokens"] == 1500


def test_calls_cannot_be_forced_on_newer_models() -> None:
    for model, choice in (
        ("claude-opus-5-6", "auto"),
        ("claude-sonnet-5", "any"),
        ("claude-haiku-4-5", "any"),
    ):
        sent = ask(GATEWAY, "responses", model, tool_choice="required", input="hi")
        assert sent.body["tool_choice"]["type"] == choice, model
        assert (sent.body.get("thinking") or {}).get("type") != "enabled"


def test_claude_code_is_passed_on() -> None:
    sent = ask(GATEWAY, "messages", "claude-opus-5-6")
    assert sent.body == CLAUDE | {"model": "claude-opus-5-6"}
    assert sent.headers["x-api-key"].startswith("sk-canary") and "authorization" not in sent.headers
    assert GATEWAY.models_url(None) == "https://api.anthropic.com/v1/models?limit=1000"
