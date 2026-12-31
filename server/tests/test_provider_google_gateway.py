"""Gemini behind the gateway, with an API key."""

import asyncio
import json
from typing import Any

import pytest

from thingprism.core.schemas import TokenCount
from thingprism.integrations.llm import UpstreamFailure
from thingprism.integrations.llm.exchange import Target, count_tokens
from thingprism.integrations.providers.google.gateway import GATEWAY, NO_SIGNATURE

from .llm_fakes import FakeService, Script
from .vendor_gateway import CHAT, CLAUDE, KEY, ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_it_is_asked_in_its_own_format() -> None:
    sent = ask(GATEWAY, "messages", "models/gemini-4-carbon")
    place = "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-carbon:streamGenerateContent"
    assert sent.url == f"{place}?alt=sse", "and never with the key in the address"
    assert sent.headers["x-goog-api-key"] == KEY and "authorization" not in sent.headers
    # Who speaks Chat Completions loses nothing in the interface that is made for it.
    sent = ask(GATEWAY, "chat", "gemini-4-carbon")
    assert sent.url == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


def test_a_call_without_its_signature_says_so() -> None:
    sent = ask(GATEWAY, "responses", "gemini-3-pro")
    (call,) = [
        part for content in sent.body["contents"] for part in content["parts"] if "functionCall" in part
    ]
    assert call["thoughtSignature"] == NO_SIGNATURE

    calls = [{"functionCall": {"name": name, "args": {}}} for name in ("a", "b")]
    for first, wanted in ((calls[0], NO_SIGNATURE), (calls[0] | {"thought_signature": "REAL"}, None)):
        contents = [{"role": "user", "parts": [{"text": "x"}]}, {"role": "model", "parts": [first, calls[1]]}]
        said = ask(GATEWAY, "generate", "gemini-3-pro", contents=contents).body["contents"][1]["parts"]
        assert said[0].get("thoughtSignature") == wanted and "thoughtSignature" not in said[1]

    signed = {"id": "1", "function": {}, "extra_content": {"google": {"thought_signature": "REAL"}}}
    messages = [*CHAT["messages"], {"role": "assistant", "tool_calls": [signed]}]
    sent = ask(GATEWAY, "chat", "gemini-3-pro", messages=messages)
    assert sent.body["messages"][1]["tool_calls"] == [signed]


@pytest.mark.parametrize(
    ("model", "wanted", "config"),
    [
        ("gemini-4-neon", "xhigh", {"thinkingLevel": "XHIGH", "includeThoughts": True}),
        ("gemini-4-carbon", "xhigh", {"thinkingLevel": "HIGH", "includeThoughts": True}),
        ("gemini-4-carbon", "minimal", {"thinkingLevel": "LOW", "includeThoughts": True}),
        ("gemini-3.6-flash", "minimal", {"thinkingLevel": "MINIMAL", "includeThoughts": True}),
        ("gemini-3.8-flash", "none", {"thinkingLevel": "LOW", "includeThoughts": False}),
        ("gemini-2.5-flash", "none", {"thinkingBudget": 0, "includeThoughts": False}),
        ("gemini-2.5-pro", "none", {"thinkingBudget": 128, "includeThoughts": False}),
        ("gemini-2.5-pro", "max", {"thinkingBudget": 24576, "includeThoughts": True}),
    ],
)
def test_every_model_gets_a_level_it_knows(model: str, wanted: str, config: dict[str, Any]) -> None:
    sent = ask(GATEWAY, "responses", model, reasoning={"effort": wanted})
    assert sent.body["generationConfig"]["thinkingConfig"] == config


def test_older_models_get_pictures_beside_the_result() -> None:
    picture = {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="},
    }
    result = {"type": "tool_result", "tool_use_id": "toolu_1", "content": [picture]}
    messages = [*CLAUDE["messages"][:2], {"role": "user", "content": [result]}]
    new = ask(GATEWAY, "messages", "gemini-3-pro", messages=messages).body["contents"][-1]["parts"]
    old = ask(GATEWAY, "messages", "gemini-2.5-pro", messages=messages).body["contents"][-1]["parts"]
    assert len(new) == 1 and new[0]["functionResponse"]["parts"] == [old[1]]
    assert "parts" not in old[0]["functionResponse"] and old[1]["inlineData"]["mimeType"] == "image/png"


def test_only_it_counts_before() -> None:
    contents = [{"role": "user", "parts": [{"text": "x"}]}]

    async def run(body: dict[str, Any]) -> tuple[FakeService, bytes]:
        service = FakeService([Script(body={"totalTokens": 7})])
        async with service.client() as http:
            told = await count_tokens(http, Target(GATEWAY, "models/gemini-3-pro", KEY), body)
        return service, told.content

    service, told = asyncio.run(run({"model": "mine", "stream": False, "contents": contents}))
    assert json.loads(told) == {"totalTokens": 7} and service.bodies == [{"contents": contents}]
    assert str(service.requests[0].url).endswith("/v1beta/models/gemini-3-pro:countTokens")
    whole = {"generateContentRequest": {"model": "models/mine", "contents": contents}}
    service, _ = asyncio.run(run(whole))
    assert service.bodies[0]["generateContentRequest"]["model"] == "models/gemini-3-pro"


def test_its_errors_are_understood() -> None:
    details = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}]
    error = {"code": 400, "message": "API key not valid.", "status": "INVALID_ARGUMENT", "details": details}
    for status, said, kind in (
        (400, error, "unauthorized"),
        (429, {"code": 429, "message": "Resource exhausted", "status": "RESOURCE_EXHAUSTED"}, "rate_limited"),
        (402, {"code": 402, "message": "Your Prepay credit balance is depleted."}, "quota_exhausted"),
        (404, {"code": 404, "message": "models/x is not found for API version v1beta"}, "model_not_found"),
        (
            503,
            {"code": 503, "message": "The model is overloaded.", "status": "UNAVAILABLE"},
            "upstream_error",
        ),
    ):
        with pytest.raises(UpstreamFailure) as caught:
            ask(GATEWAY, "generate", script=Script(body={"error": said}, status=status))
        assert caught.value.kind == kind, said


def test_thinking_only_shows_in_the_total() -> None:
    usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 170}
    assert GATEWAY.read_usage("chat", usage) == TokenCount.of(input=100, output=70, reasoning=50)
    usage |= {"total_tokens": 120, "prompt_tokens_details": {"cached_tokens": 30}}
    assert GATEWAY.read_usage("chat", usage) == TokenCount.of(input=70, cache_read=30, output=20)
    del usage["total_tokens"]
    assert GATEWAY.read_usage("chat", usage) == TokenCount.of(input=70, cache_read=30, output=20)


def test_its_own_count_says_what_was_thought() -> None:
    usage = {"promptTokenCount": 100, "cachedContentTokenCount": 30, "thoughtsTokenCount": 50}
    # What is nothing is left out: here it was cut off while it still thought.
    counted = GATEWAY.read_usage("generate", usage)
    assert counted == TokenCount.of(input=70, cache_read=30, output=50, reasoning=50)
    assert GATEWAY.read_usage("generate", {"totalTokenCount": 9}) is None


def test_names_come_without_their_folder() -> None:
    def named(id: str, *methods: str) -> dict[str, Any]:
        return {"name": f"models/{id}", "supportedGenerationMethods": list(methods)}

    listed = {
        "models": [
            named("gemini-3-pro", "generateContent", "countTokens"),
            named("gemini-live-1", "bidiGenerateContent"),
            named("gemini-embedding-2", "embedContent"),
            named("veo-3", "predictLongRunning"),
        ]
    }
    (model,) = GATEWAY.read_models(listed)
    assert (model.id, model.name) == ("models/gemini-3-pro", "gemini-3-pro")
    assert len(GATEWAY.read_others(listed)) == 3
    assert GATEWAY.models_url(None).endswith(".googleapis.com/v1beta/models?pageSize=1000")
    assert GATEWAY.models_headers(KEY) == {"x-goog-api-key": KEY}
