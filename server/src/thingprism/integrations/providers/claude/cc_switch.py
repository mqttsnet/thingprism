"""How CC Switch keeps a service for Claude Code and the Claude app: as the ``env`` of ``settings.json``.
Which interface the service has stands beside it, since CC Switch can translate."""

from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.toolkit.cc_switch import SIGN_IN, Kept, NotAKey, Services, protocol, text

FORMATS: dict[str, Protocol] = {
    "anthropic": "messages",
    "openai_chat": "chat",
    "openai_responses": "responses",
    "gemini_native": "generate",
}


def _read(settings: Mapping[str, Any], meta: Mapping[str, Any]) -> Kept:
    env = settings.get("env")
    if text(env, "CLAUDE_CODE_OAUTH_TOKEN"):
        raise NotAKey(SIGN_IN)
    return Kept(
        text(env, "ANTHROPIC_BASE_URL") or "https://api.anthropic.com",
        protocol(FORMATS, text(meta, "apiFormat") or text(settings, "api_format"), "messages"),
        text(env, "ANTHROPIC_AUTH_TOKEN") or text(env, "ANTHROPIC_API_KEY"),
    )


SERVICES = Services(apps=("claude", "claude-desktop"), read=_read)
