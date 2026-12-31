"""How CC Switch keeps a service for Kimi Code: as an entry of ``providers`` in ``config.toml``. One of a Kimi
account has ``oauth`` instead of a key."""

from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.toolkit.cc_switch import SIGN_IN, Kept, NotAKey, Services, protocol, text

FORMATS: dict[str, Protocol] = {
    "kimi": "chat",
    "openai": "chat",
    "openai_legacy": "chat",
    "openai_responses": "responses",
    "anthropic": "messages",
    "google-genai": "generate",
}


def _read(settings: Mapping[str, Any], _meta: Mapping[str, Any]) -> Kept:
    entry = settings.get("provider")
    if isinstance(entry, Mapping) and entry.get("oauth"):
        raise NotAKey(SIGN_IN)
    return Kept(
        text(entry, "base_url"), protocol(FORMATS, text(entry, "type"), "chat"), text(entry, "api_key")
    )


SERVICES = Services(apps=("kimi",), read=_read)
