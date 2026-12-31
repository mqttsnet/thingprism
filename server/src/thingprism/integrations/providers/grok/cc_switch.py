"""How CC Switch keeps a service for Grok Build: ``config.toml`` as a text. The model that is the default
names the address and the key."""

import tomllib
from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.toolkit.cc_switch import Kept, Services, protocol, text

FORMATS: dict[str, Protocol] = {"responses": "responses", "chat_completions": "chat", "messages": "messages"}


def _read(settings: Mapping[str, Any], _meta: Mapping[str, Any]) -> Kept:
    try:
        config = tomllib.loads(text(settings, "config"))
    except tomllib.TOMLDecodeError:
        config = {}
    model = text(config, "models", "default")
    return Kept(
        text(config, "model", model, "base_url") or "https://api.x.ai/v1",
        protocol(FORMATS, text(config, "model", model, "api_backend"), "responses"),
        text(config, "model", model, "api_key"),
    )


SERVICES = Services(apps=("grokbuild",), read=_read)
