"""Grok as an upstream of the gateway."""

from typing import Any

from thingprism.core.schemas import TokenCount
from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.counting import inclusive
from thingprism.integrations.llm.shapes import Protocol, mapping, number
from thingprism.integrations.llm.upstream import Upstream


class XAI(Upstream):
    addresses = {"chat": "https://api.x.ai/v1", "responses": "https://api.x.ai/v1"}  # noqa: RUF012

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if request is not None:
            body.pop("stop", None)  # its reasoning models refuse it
        return body

    def read_usage(self, protocol: Protocol, usage: dict[str, Any]) -> TokenCount | None:
        """In chat, its completion leaves out the reasoning; the total has it."""
        if protocol != "chat":
            return super().read_usage(protocol, usage)
        asked, answered = number(usage.get("prompt_tokens")), number(usage.get("completion_tokens"))
        reasoning = number(mapping(usage.get("completion_tokens_details")).get("reasoning_tokens"))
        if asked is None or answered is None:
            return None
        if reasoning and usage.get("total_tokens") == asked + answered + reasoning:
            answered += reasoning
        read = mapping(usage.get("prompt_tokens_details")).get("cached_tokens")
        return inclusive(asked, answered, read=read, reasoning=reasoning)


GATEWAY = XAI()
