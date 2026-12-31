"""How CC Switch keeps a service for WorkBuddy and CodeBuddy: as in ``models.json``, where the whole address
of Chat Completions stands with all models or with each."""

from collections.abc import Mapping
from typing import Any

from thingprism.integrations.toolkit.cc_switch import Kept, Services, text


def _read(settings: Mapping[str, Any], _meta: Mapping[str, Any]) -> Kept:
    models = settings.get("models")
    first = models[0] if isinstance(models, list) and models else None
    address = text(settings, "url") or text(first, "url")
    return Kept(address, "chat", text(settings, "apiKey") or text(first, "apiKey"))


SERVICES = Services(apps=("workbuddy", "codebuddy"), read=_read)
