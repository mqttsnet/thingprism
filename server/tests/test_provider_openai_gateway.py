"""OpenAI behind the gateway."""

from thingprism.integrations.providers.openai.gateway import GATEWAY, _effort

from .vendor_gateway import CHAT, ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_claude_code_reaches_it_through_responses() -> None:
    sent = ask(GATEWAY, "messages", "gpt-5.5", temperature=0.3)
    assert sent.url == "https://api.openai.com/v1/responses"
    assert sent.body["reasoning"]["effort"] == "high" and sent.body["store"] is False
    assert "temperature" not in sent.body and "max_output_tokens" in sent.body
    sent = ask(GATEWAY, "messages", "gpt-5.5", output_config={"effort": "max"})
    assert sent.body["reasoning"]["effort"] == "xhigh"
    levels = {
        ("gpt-6.1-sol", "none"): "low",
        ("gpt-5.5", "none"): "none",
        ("gpt-5.4", "minimal"): "low",
        ("gpt-5", "max"): "high",
        ("gpt-6.3-astra", "max"): "xhigh",
    }
    for (model, wanted), level in levels.items():
        sent = ask(GATEWAY, "chat", model, reasoning_effort=wanted, script=None)
        assert sent.url.endswith("/chat/completions")  # its own protocol is passed on untouched
        assert sent.body["reasoning_effort"] == wanted
        assert _effort(wanted, model) == level
    # The older models do not think, but can be steered.
    sent = ask(GATEWAY, "messages", "gpt-4.1", temperature=0.3)
    assert "reasoning" not in sent.body and sent.body["temperature"] == 0.3


def test_what_a_relay_has_of_others_is_asked_as_it_was_wanted() -> None:
    """Only its own reasoning models refuse these, and only its own know these levels."""
    for model in ("deepseek-v4-flash", "claude-opus-5-6", "qwen4-max"):
        sent = ask(GATEWAY, "messages", model, temperature=0.3, output_config={"effort": "max"})
        assert sent.body["temperature"] == 0.3 and sent.body["reasoning"]["effort"] == "max"
    for model in ("openai/gpt-5.5", "ft:o4-mini:acme"):
        assert "temperature" not in ask(GATEWAY, "messages", model, temperature=0.3).body


def test_its_own_clients_are_passed_on() -> None:
    sent = ask(GATEWAY, "chat", "gpt-5.5", temperature=0.3)
    assert sent.body == CHAT | {
        "model": "gpt-5.5",
        "temperature": 0.3,
        "stream_options": {"include_usage": True},
    }


def test_only_models_that_talk_are_listed() -> None:
    names = ["gpt-5.5", "o4-mini", "codex-mini", "chatgpt-5", "gpt-image-2", "text-embedding-3", "whisper-1"]
    names += ["gpt-realtime", "gpt-4o-transcribe", "sora-2", "babbage-002", "omni-moderation"]
    found = [model.id for model in GATEWAY.read_models({"data": [{"id": name} for name in names]})]
    assert found == ["chatgpt-5", "codex-mini", "gpt-5.5", "o4-mini"]
