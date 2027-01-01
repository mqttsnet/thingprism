"""How CC Switch keeps a service for DeepSeek Harness."""

from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.toolkit.cc_switch import Kept, Services, protocol, text

FORMATS: dict[str, Protocol] = {
    "openai-completions": "chat",
    "openai-responses": "responses",
    "anthropic-messages": "messages",
}


def _read(settings: Mapping[str, Any], _meta: Mapping[str, Any]) -> Kept:
    return Kept(
        text(settings, "options", "baseURL"),
        protocol(FORMATS, text(settings, "api"), "chat"),
        text(settings, "options", "apiKey"),
    )


SERVICES = Services(apps=("dsh",), read=_read)
