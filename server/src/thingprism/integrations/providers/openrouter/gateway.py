"""OpenRouter as an upstream of the gateway: other vendors' models under names of its own.

Read in its documentation (December 2026): the three addresses; that Messages is only for
Anthropic's models; the levels of thinking; that a setting a model does not know is ignored; that
streams count tokens without being asked; that its list says what comes out of each model.

Not confirmed, to be tried with a real key: how a model answers that always thinks when it is told
``none`` (the documentation says it refuses).
"""

import re

from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream


class OpenRouter(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "https://openrouter.ai/api/v1",
        "messages": "https://openrouter.ai/api",
        "responses": "https://openrouter.ai/api/v1",
    }
    efforts = ("none", "minimal", "low", "medium", "high", "xhigh", "max")

    def protocol(self, client: Protocol, model: str) -> Protocol:
        """Its Messages interface is meant for Anthropic's models only."""
        if client == "messages" and not model.startswith("anthropic/"):
            return "chat"
        return super().protocol(client, model)

    def endpoint(self, path: str) -> str:
        """The same question and the same answer, at a shorter address."""
        return {"/images/generations": "/images"}.get(path, path)

    def models_url(self, base_url: str | None) -> str:
        """Without the word it names only models that write text."""
        return f"{super().models_url(base_url)}?output_modalities=all"

    def name_of(self, id: str) -> str:
        """``anthropic/claude-opus-4.6`` is what Anthropic itself calls ``claude-opus-4-6``."""
        maker, _, name = id.rpartition("/")
        return re.sub(r"(?<=\d)\.(?=\d)", "-", name) if maker == "anthropic" else name


GATEWAY = OpenRouter()
