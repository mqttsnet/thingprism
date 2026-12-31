"""OpenRouter behind the gateway."""

import asyncio
from typing import Any

from thingprism.core.schemas import TokenCount
from thingprism.integrations.llm import Target, send_endpoint
from thingprism.integrations.providers.openrouter.gateway import GATEWAY

from .llm_fakes import FakeService, Script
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


def test_its_list_says_what_comes_out_of_each_model() -> None:
    """Better than the name does: one that writes and draws can hold a conversation."""

    def made(id: str, *kinds: str) -> dict[str, Any]:
        return {"id": id, "architecture": {"output_modalities": list(kinds)}}

    listed = {
        "data": [
            made("google/gemini-3-pro-image", "image", "text"),
            made("openai/text-embedding-3-small", "embeddings"),
            made("maker/song-1", "audio"),
            made("maker/voice", "speech"),
        ]
    }
    assert GATEWAY.models_url(None) == "https://openrouter.ai/api/v1/models?output_modalities=all"
    assert [model.name for model in GATEWAY.read_models(listed)] == ["gemini-3-pro-image"]
    others = {model.name: model.makes for model in GATEWAY.read_others(listed)}
    assert others == {"song-1": None, "voice": "speech", "text-embedding-3-small": "embeddings"}


def test_pictures_are_asked_for_where_it_makes_them() -> None:
    async def run() -> str:
        service = FakeService([Script(body={"created": 1, "data": []})])
        async with service.client() as http:
            target = Target(GATEWAY, "openai/gpt-image-1", "sk-canary")
            await send_endpoint(http, target, "/images/generations", body={"model": "x", "prompt": "a cat"})
        return str(service.requests[0].url)

    assert asyncio.run(run()) == "https://openrouter.ai/api/v1/images"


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
