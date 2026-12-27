"""DeepSeek behind the gateway."""

from thingprism.core.schemas import TokenCount
from thingprism.integrations.providers.deepseek.gateway import GATEWAY

from .vendor_gateway import CHAT, CODEX, ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_codex_and_claude_code_are_passed_on() -> None:
    assert ask(GATEWAY, "responses").body == CODEX | {"model": "model-1"}
    assert ask(GATEWAY, "messages").url == "https://api.deepseek.com/anthropic/v1/messages"


def test_with_tools_no_answer_may_miss_its_reasoning() -> None:
    history = [
        *CHAT["messages"],
        {"role": "assistant", "content": "a"},
        {"role": "assistant", "content": "b", "reasoning_content": "kept"},
        {"role": "user", "content": "go"},
    ]
    sent = ask(GATEWAY, "chat", messages=history, tools=[{"type": "function", "function": {"name": "f"}}])
    assert [m.get("reasoning_content") for m in sent.body["messages"]] == [None, "", "kept", None]
    assert ask(GATEWAY, "chat", messages=history).body["messages"] == history


def test_the_cache_is_counted_from_its_own_field() -> None:
    usage = {"prompt_tokens": 100, "completion_tokens": 20, "prompt_cache_hit_tokens": 64}
    assert GATEWAY.read_usage("chat", usage) == TokenCount.of(input=36, cache_read=64, output=20)
    found = GATEWAY.read_usage("chat", {**usage, "prompt_tokens_details": {"cached_tokens": 60}})
    assert found is not None and found.cache_read == 60 and GATEWAY.read_usage("chat", {}) is None
