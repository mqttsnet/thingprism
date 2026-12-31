"""How CC Switch keeps a service for Codex: ``auth.json`` as an object and ``config.toml`` as a text.

With a ChatGPT sign-in the same ``auth.json`` holds its tokens. Then nothing in there is taken for a key, not
even one that stands beside them: which of the two Codex would use is not decided here.
"""

import tomllib
from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.toolkit.cc_switch import SIGN_IN, Kept, NotAKey, Services, protocol, text

FORMATS: dict[str, Protocol] = {
    "responses": "responses",
    "openai_responses": "responses",
    "chat": "chat",
    "chat_completions": "chat",
    "chat-completions": "chat",
    "openai_chat": "chat",
    "openai-chat": "chat",
    "openai_chat_completions": "chat",
    "anthropic": "messages",
    "anthropic_messages": "messages",
    "anthropic-messages": "messages",
    "messages": "messages",
    "gemini_native": "generate",
    "gemini-native": "generate",
    "google_generative_ai": "generate",
    "google-generative-ai": "generate",
}
OF_A_SIGN_IN = ("tokens", "personal_access_token", "agent_identity")


def _read(settings: Mapping[str, Any], meta: Mapping[str, Any]) -> Kept:
    auth = settings.get("auth")
    if isinstance(auth, Mapping) and (
        any(auth.get(name) for name in OF_A_SIGN_IN) or text(auth, "auth_mode").lower().startswith("chatgpt")
    ):
        raise NotAKey(SIGN_IN)
    try:
        config = tomllib.loads(text(settings, "config"))
    except tomllib.TOMLDecodeError:
        config = {}

    def said(name: str) -> str:
        """Of the provider that is in use there, never of another one that is left in the file."""
        return text(config, "model_providers", text(config, "model_provider"), name) or text(config, name)

    return Kept(
        said("base_url") or "https://api.openai.com/v1",
        protocol(FORMATS, text(meta, "apiFormat") or said("wire_api"), "responses"),
        text(auth, "OPENAI_API_KEY") or said("experimental_bearer_token"),
    )


SERVICES = Services(apps=("codex",), read=_read)
