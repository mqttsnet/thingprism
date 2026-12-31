"""How CC Switch keeps a service for OpenCode: as an entry of ``provider`` in ``opencode.json``. The package
that speaks with it says which interface it has."""

from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.toolkit.cc_switch import Kept, Services, protocol, text

from .config_switch import PACKAGES

FORMATS: dict[str, Protocol] = {"@ai-sdk/google": "generate", **{PACKAGES[name]: name for name in PACKAGES}}


def _read(settings: Mapping[str, Any], _meta: Mapping[str, Any]) -> Kept:
    return Kept(
        text(settings, "options", "baseURL"),
        protocol(FORMATS, text(settings, "npm"), "chat"),
        text(settings, "options", "apiKey"),
    )


SERVICES = Services(apps=("opencode",), read=_read)
