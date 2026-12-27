"""Grok behind the gateway."""

from thingprism.core.schemas import TokenCount
from thingprism.integrations.providers.xai.gateway import GATEWAY

from .vendor_gateway import ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_settings_it_refuses_stay_out() -> None:
    sent = ask(GATEWAY, "messages", "grok-4", stop_sequences=["END"])
    assert "stop" not in sent.body and "reasoning_effort" not in sent.body


def test_reasoning_is_counted_once() -> None:
    apart = {
        "prompt_tokens": 32,
        "completion_tokens": 9,
        "total_tokens": 135,
        "prompt_tokens_details": {"cached_tokens": 6},
        "completion_tokens_details": {"reasoning_tokens": 94},
    }
    assert GATEWAY.read_usage("chat", apart) == TokenCount.of(
        input=26, cache_read=6, output=103, reasoning=94
    )
    within = apart | {"completion_tokens": 103}
    assert GATEWAY.read_usage("chat", within) == TokenCount.of(
        input=26, cache_read=6, output=103, reasoning=94
    )
    assert GATEWAY.read_usage("chat", {}) is None
