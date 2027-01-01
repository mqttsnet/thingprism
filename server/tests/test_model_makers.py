"""Who made a model and what it is for, by nothing but its name: a service that passes on requests lists the
models of everybody. The names are those such a service had in January 2027."""

import httpx2
import pytest

from thingprism.integrations.llm.upstream import Upstream
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.providers.vendors import maker_of

from .hub import Hub

MADE = {
    "openai": [
        "gpt-6.3-astra",
        "gpt-4o",
        "o4-mini",
        "codex-auto-review",
        "text-embedding-3-large",
        "openai/gpt-5.5",
    ],
    "anthropic": ["claude-opus-5-6", "claude-haiku-4-5-20251001", "anthropic/claude-sonnet-5"],
    "google": ["gemini-4-argon", "nano-banana-pro", "veo-3.1-fast", "google/gemma-3-27b"],
    "xai": ["grok-4.7-build-fast", "grok-imagine-image"],
    "meta": ["muse-spark-1.3", "meta-llama/Llama-4-Scout", "llama-3.3-70b"],
    "bytedance": ["doubao-seedance-2.5", "doubao-seedream-5-pro", "seed-oss-36b"],
    "alibaba": ["qwen4-max", "qwq-32b", "wan3.0-video", "z-image-turbo"],
    "tencent": ["hy4.1-flash", "hunyuan-large"],
    "moonshot": ["kimi-k3.1-pro", "moonshot-v1-128k", "Pro/moonshotai/Kimi-K3"],
    "deepseek": ["DeepSeek-V4-Flash-0731", "deepseek-v4-pro-uncensored", "deepseek-r1-distill-llama-70b"],
    "zhipu": ["glm-5.4", "THUDM/glm-4-9b-chat", "cogview-4"],
    "minimax": ["minimax-m4", "MiniMax-M2.5", "abab6.5s-chat"],
    "mistral": ["mistral-5-nano", "codestral-latest", "open-mixtral-8x22b"],
    None: ["step-5", "mimo-v2.6-pro", "flux-3-image", "my-gpt-like", "hybrid-1", "owner/model", "overlord-9"],
}


def test_who_made_a_model() -> None:
    for maker, names in MADE.items():
        found = {name: vendor.id if (vendor := maker_of(name)) else None for name in names}
        assert found == dict.fromkeys(names, maker)


@pytest.mark.parametrize(
    "name",
    [
        "veo-3.1",
        "kling-3.0-omni",
        "viduq3-pro",
        "doubao-seedance-2.0-mini",
        "happyhorse-1.1",
        "wan3.0-video-prime",
    ],
)
def test_films_are_not_for_talking_and_have_no_endpoint(name: str) -> None:
    service = Upstream()
    service.addresses = {"chat": "https://service.test/v1"}
    assert not service.converses(name) and service.makes(name) is None


@pytest.mark.parametrize(
    "name",
    [
        "midjourney-v8.2",
        "nano-banana-3",
        "ideogram-4",
        "nai-diffusion-5-full",
        "flux.2-max",
        "doubao-seedream-5",
    ],
)
def test_pictures_are_not_for_talking(name: str) -> None:
    service = Upstream()
    service.addresses = {"chat": "https://service.test/v1"}
    assert not service.converses(name) and service.makes(name) == "image"


@pytest.mark.parametrize("vendor", ["openai", "google", "anthropic", "deepseek", "qwen", "xai"])
def test_an_account_that_leads_to_a_relay_has_the_models_of_everybody(vendor: str) -> None:
    """Somebody takes OpenAI's format and gives the address of a relay: then Claude is among its models."""
    provider = registry.get(vendor)
    assert provider is not None and provider.gateway is not None
    talking = ["gpt-5.5", "claude-opus-5-6", "gemini-4-argon", "deepseek-v4-flash", "qwen4-max", "glm-5.4"]
    listed = {"data": [{"id": name} for name in [*talking, "veo-3.1", "text-embedding-3-large"]]}
    assert sorted(m.id for m in provider.gateway.read_models(listed)) == sorted(talking)


def test_what_a_vendor_itself_has_for_other_purposes_stays_out() -> None:
    for vendor, names in {
        "openai": ["davinci-002", "babbage-002", "whisper-1", "sora-2", "omni-moderation-latest"],
        "google": ["models/gemma-3-27b-it", "models/aqa", "models/learnlm-2.0", "models/imagen-4"],
    }.items():
        provider = registry.get(vendor)
        assert provider is not None and provider.gateway is not None
        assert provider.gateway.read_models({"data": [{"id": name} for name in names]}) == []


def test_the_gateway_says_who_made_each_and_what_every_service_calls_it(hub: Hub) -> None:
    listed = ["openai/gpt-5.5", "anthropic/claude-opus-5-6", "step-5", "veo-3.1", "nano-banana-3"]
    hub.app.state.gateway.transport = httpx2.MockTransport(
        lambda _request: httpx2.Response(200, json={"data": [{"id": name} for name in listed]})
    )
    hub.serve_keys()
    added = {"provider": "openrouter", "name": "中转", "api_key": "sk-good-0123456789abcdef"}
    account = hub.call("POST", "/accounts", status=201, json=added)["id"]
    hub.call("POST", "/gateway/models/refresh")
    hub.call("POST", "/gateway/aliases", status=201, json={"name": "daily", "alias_of": "claude-opus-5-6"})
    found = {
        m["name"]: (m["maker"], m["makes"], m["order"][0]["model"])
        for m in hub.call("GET", "/gateway/models")
    }
    hub.app.state.gateway.transport = None
    assert (
        found.items()
        >= {
            "gpt-5.5": ("openai", None, "openai/gpt-5.5"),
            "claude-opus-5-6": ("anthropic", None, "anthropic/claude-opus-5-6"),
            "daily": ("anthropic", None, "anthropic/claude-opus-5-6"),
            "step-5": (None, None, "step-5"),
            "nano-banana-3": ("google", "image", "nano-banana-3"),
        }.items()
    ), "a window without the gateway has to ask by the last of these"
    assert "veo-3.1" not in found
    assert account
