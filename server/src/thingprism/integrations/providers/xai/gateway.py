"""Grok as an upstream of the gateway.

Read in its documentation (December 2026): the levels of thinking of each model; that Chat
Completions refuse ``stop`` for models that think, while Responses ignore it.

Not confirmed, to be tried with a real key: that completion tokens leave the reasoning out. Google
says so of the same models and others report it; xAI does not say. Either way it is counted once:
the total decides.
"""

import re
from typing import Any

from thingprism.core.schemas import TokenCount
from thingprism.integrations.llm.conversation import Effort, Request
from thingprism.integrations.llm.counting import inclusive
from thingprism.integrations.llm.shapes import Protocol, mapping, number
from thingprism.integrations.llm.upstream import Upstream, nearest

_EFFORTS: tuple[tuple[re.Pattern[str], tuple[Effort, ...]], ...] = (
    (re.compile(r"^grok-4\.3"), ("none", "low", "medium")),
    (re.compile(r"^grok-(4\.[5-9]|[5-9])"), ("low", "medium", "high", "xhigh")),
)
"""The first that fits counts. Other models are not told how hard to think: they may refuse it."""


class XAI(Upstream):
    addresses = {"chat": "https://api.x.ai/v1", "responses": "https://api.x.ai/v1"}  # noqa: RUF012

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if request is not None:
            body.pop("stop", None)  # its reasoning models refuse it
        return body

    def adapt_chat(self, body: dict[str, Any]) -> dict[str, Any]:
        wanted = body.get("reasoning_effort")
        body = super().adapt_chat(body)
        known = next((levels for model, levels in _EFFORTS if model.match(str(body.get("model")))), ())
        if wanted is not None and known:
            body["reasoning_effort"] = nearest(wanted, known)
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
