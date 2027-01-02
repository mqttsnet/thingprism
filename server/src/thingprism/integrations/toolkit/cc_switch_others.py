"""How CC Switch keeps the services of tools that are not opened from here, and so have no folder of their
own: OpenClaw, Hermes and Pi. Their keys are as good for a service of one's own as any other.

Checked against CC Switch 4.0 (MIT, farion1231/cc-switch: ``openclaw_config.rs``, ``hermes_config.rs``,
``pi_config/mod.rs`` and the forms that save them).
"""

import re
from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.shapes import Protocol

from .cc_switch import NO_KEY, Kept, NotAKey, Services, protocol, text

APIS: dict[str, Protocol] = {
    "openai-completions": "chat",
    "openai-responses": "responses",
    "anthropic-messages": "messages",
    "google-generative-ai": "generate",
}
"""The words OpenClaw and Pi share. OpenClaw was built on Pi."""
MODES: dict[str, Protocol] = {
    "chat_completions": "chat",
    "codex_responses": "responses",
    "anthropic_messages": "messages",
}
_REFERENCE = re.compile(r"\$(\$|!|\{[A-Za-z_]\w*\}|[A-Za-z_]\w*)", re.ASCII)


def _openclaw(settings: Mapping[str, Any], _meta: Mapping[str, Any]) -> Kept:
    """An entry of ``models.providers`` in ``openclaw.json``."""
    return Kept(
        text(settings, "baseUrl"),
        protocol(APIS, text(settings, "api"), "chat"),
        text(settings, "apiKey"),
    )


def _hermes(settings: Mapping[str, Any], _meta: Mapping[str, Any]) -> Kept:
    """An entry of ``custom_providers`` in ``config.yaml``. One that came by a link of an earlier CC Switch
    has other names for the same until it is used; where both are there, the right ones count."""
    return Kept(
        text(settings, "base_url") or text(settings, "baseUrl"),
        protocol(MODES, text(settings, "api_mode") or text(settings, "apiMode"), "chat"),
        text(settings, "api_key") or text(settings, "apiKey"),
    )


def _pi(settings: Mapping[str, Any], _meta: Mapping[str, Any]) -> Kept:
    """An entry of ``providers`` in ``models.json``. Address and interface may stand with its models."""
    models = settings.get("models")
    places = [settings, *(models if isinstance(models, list) else ())]

    def said(name: str) -> str:
        return next((found for place in places if (found := text(place, name))), "")

    return Kept(said("baseUrl"), protocol(APIS, said("api"), "chat"), _written_out(text(settings, "apiKey")))


def _written_out(key: str) -> str:
    """Pi takes a part that begins with ``$`` from a variable, and runs what begins with ``!``; ``$$`` and
    ``$!`` are the signs themselves. What is somewhere else is not looked for."""

    def sign(found: re.Match[str]) -> str:
        if found[1] not in ("$", "!"):
            raise NotAKey(NO_KEY)
        return found[1]

    return "" if key.startswith("!") else _REFERENCE.sub(sign, key)


OTHERS = (
    Services(apps=("openclaw",), read=_openclaw),
    Services(apps=("hermes",), read=_hermes),
    Services(apps=("pi",), read=_pi),
)
