"""OpenAI as an upstream of the gateway."""

import re
from typing import Any

from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream

_TALKS = re.compile(r"^(gpt|chatgpt|o\d|codex)")
_SAMPLES = re.compile(r"^(gpt-4|gpt-3|chatgpt-4)")
"""Models that still take ``temperature`` and ``top_p``. The reasoning models refuse them."""


class OpenAI(Upstream):
    # Its reasoning models call tools properly only through Responses.
    addresses = {"responses": "https://api.openai.com/v1", "chat": "https://api.openai.com/v1"}  # noqa: RUF012

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if request is None:
            return body
        if not _SAMPLES.match(request.model):
            body.pop("temperature", None)
            body.pop("top_p", None)
        reasoning = body.get("reasoning")
        if reasoning and _SAMPLES.match(request.model):
            del body["reasoning"]
        elif reasoning and reasoning["effort"] == "max":
            body["reasoning"] = reasoning | {"effort": "xhigh"}
        return body

    def converses(self, id: str) -> bool:
        return bool(_TALKS.match(id)) and super().converses(id)


GATEWAY = OpenAI()
