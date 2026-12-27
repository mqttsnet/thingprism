"""Kimi behind the gateway."""

import pytest

from thingprism.integrations.providers.kimi.gateway import GATEWAY

from .vendor_gateway import CODEX, ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_calls_come_with_their_reasoning() -> None:
    sent = ask(GATEWAY, "responses")
    call = next(m for m in sent.body["messages"] if m.get("tool_calls"))
    assert call["reasoning_content"] == "look" and "temperature" not in sent.body
    assert sent.body["reasoning_effort"] == "high"
    without = [item for item in CODEX["input"] if item.get("type") != "reasoning"]
    sent = ask(GATEWAY, "responses", input=without)
    assert next(m for m in sent.body["messages"] if m.get("tool_calls"))["reasoning_content"] == ""


@pytest.mark.parametrize(
    ("type_", "message", "kind"),
    [
        ("exceeded_current_quota_error", "please check your billing", "quota_exhausted"),
        ("engine_overloaded_error", "The engine is currently overloaded", "upstream_error"),
        ("rate_limit_reached_error", "max organization concurrency: 3", "too_many_parallel"),
        ("rate_limit_reached_error", "max RPM: 20", "rate_limited"),
    ],
)
def test_its_errors(type_: str, message: str, kind: str) -> None:
    assert GATEWAY.failure(429, {}, {"error": {"type": type_, "message": message}}).kind == kind
