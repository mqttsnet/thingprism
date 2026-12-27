"""Gemini behind the gateway, with an API key."""

from thingprism.core.schemas import TokenCount
from thingprism.integrations.providers.google.gateway import GATEWAY, NO_SIGNATURE

from .vendor_gateway import CHAT, ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_a_call_without_its_signature_says_so() -> None:
    sent = ask(GATEWAY, "responses", "gemini-3-pro")
    call = next(m for m in sent.body["messages"] if m.get("tool_calls"))["tool_calls"][0]
    assert call["extra_content"]["google"]["thought_signature"] == NO_SIGNATURE
    assert sent.body["reasoning_effort"] == "high"  # it knows nothing higher

    signed = {"id": "1", "function": {}, "extra_content": {"google": {"thought_signature": "REAL"}}}
    messages = [*CHAT["messages"], {"role": "assistant", "tool_calls": [signed]}]
    sent = ask(GATEWAY, "chat", "gemini-3-pro", messages=messages)
    assert sent.body["messages"][1]["tool_calls"] == [signed]


def test_thinking_only_shows_in_the_total() -> None:
    usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 170}
    assert GATEWAY.read_usage("chat", usage) == TokenCount.of(input=100, output=70, reasoning=50)
    usage |= {"total_tokens": 120, "prompt_tokens_details": {"cached_tokens": 30}}
    assert GATEWAY.read_usage("chat", usage) == TokenCount.of(input=70, cache_read=30, output=20)
    del usage["total_tokens"]
    assert GATEWAY.read_usage("chat", usage) == TokenCount.of(input=70, cache_read=30, output=20)


def test_names_come_without_their_folder() -> None:
    listed = {
        "data": [{"id": "models/gemini-3-pro"}, {"id": "models/gemini-embedding-1"}, {"id": "models/veo-3"}]
    }
    (model,) = GATEWAY.read_models(listed)
    assert (model.id, model.name) == ("models/gemini-3-pro", "gemini-3-pro")
