"""How CC Switch keeps a service for Gemini CLI: as the variables of ``~/.gemini/.env``."""

from collections.abc import Mapping
from typing import Any

from thingprism.integrations.toolkit.cc_switch import Kept, Services, text


def _read(settings: Mapping[str, Any], _meta: Mapping[str, Any]) -> Kept:
    env = settings.get("env")
    address = text(env, "GOOGLE_GEMINI_BASE_URL") or "https://generativelanguage.googleapis.com"
    return Kept(address, "generate", text(env, "GEMINI_API_KEY") or text(env, "GOOGLE_API_KEY"))


SERVICES = Services(apps=("gemini",), read=_read)
