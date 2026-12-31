"""How CC Switch keeps a service for Copilot CLI: as an entry of its ``providers.json``."""

from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.toolkit.cc_switch import Kept, Services, protocol, text

FORMATS: dict[str, Protocol] = {
    "openai/completions": "chat",
    "openai/responses": "responses",
    "anthropic/completions": "messages",
}


def _read(settings: Mapping[str, Any], _meta: Mapping[str, Any]) -> Kept:
    entry = settings.get("provider")
    kind = f"{text(entry, 'type') or 'openai'}/{text(entry, 'wireApi') or 'completions'}"
    key = text(entry, "apiKey") or text(entry, "bearerToken")
    return Kept(text(entry, "baseUrl"), protocol(FORMATS, kind), key)


SERVICES = Services(apps=("copilot",), read=_read)
