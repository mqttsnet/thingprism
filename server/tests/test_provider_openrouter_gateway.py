"""OpenRouter behind the gateway."""

from thingprism.core.schemas import TokenCount
from thingprism.integrations.providers.openrouter.gateway import GATEWAY

from .vendor_gateway import ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_its_names_match_those_of_the_makers() -> None:
    names = ["anthropic/claude-opus-4.6", "openai/gpt-5.5", "deepseek/deepseek-chat:free", "qwen/qwen3-max"]
    found = {model.id: model.name for model in GATEWAY.read_models([{"id": name} for name in names])}
    assert found == {
        "anthropic/claude-opus-4.6": "claude-opus-4-6",
        "openai/gpt-5.5": "gpt-5.5",
        "deepseek/deepseek-chat:free": "deepseek-chat:free",
        "qwen/qwen3-max": "qwen3-max",
    }


def test_each_client_speaks_its_own_protocol() -> None:
    claude = ask(GATEWAY, "messages", "anthropic/claude-opus-4.6")
    assert claude.url == "https://openrouter.ai/api/v1/messages"
    # That interface is only for Anthropic's models; the others are asked in chat.
    other = ask(GATEWAY, "messages", "openai/gpt-5.5", output_config={"effort": "max"})
    assert other.url == "https://openrouter.ai/api/v1/chat/completions"
    assert other.body["reasoning_effort"] == "max"
    assert ask(GATEWAY, "responses").url == "https://openrouter.ai/api/v1/responses"


def test_what_was_written_to_the_cache_is_counted() -> None:
    details = {"cached_tokens": 50, "cache_write_tokens": 30}
    usage = {"prompt_tokens": 100, "completion_tokens": 5, "cost": 0.01, "prompt_tokens_details": details}
    count = TokenCount.of(input=20, cache_read=50, cache_write=30, output=5)
    assert GATEWAY.read_usage("chat", usage) == count
