"""Kimi (Moonshot AI) as an upstream of the gateway.

Read in its documentation (December 2026): its error types; that reasoning has to come back with
tool calls; the levels ``low``, ``high`` and ``max``; that its thinking models refuse a
``temperature``.

Not confirmed, to be tried with a real key: the address of its Messages interface; the word
"concurrency" in the message about too many requests at once.
"""

from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.errors import UpstreamFailure
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream


class Kimi(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "https://api.moonshot.cn/v1",
        "messages": "https://api.moonshot.cn/anthropic",
    }
    efforts = ("low", "high", "max")
    keeps_reasoning = True

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if request is None or protocol != "chat":
            return body
        body.pop("temperature", None)  # fixed for its thinking models, which refuse any other
        # The reasoning that led to a tool call has to be there, even if only as an empty text.
        messages = [
            {"reasoning_content": "", **message} if message.get("tool_calls") else message
            for message in body["messages"]
        ]
        return body | {"messages": messages}

    def failure(self, status: int | None, headers: Mapping[str, str], error: Any) -> UpstreamFailure:
        found = super().failure(status, headers, error)
        if "engine_overloaded" in found.detail:
            found.kind = "upstream_error"  # its servers are busy; it answers 429 for that, too
        elif "rate_limit_reached" in found.detail:
            words = found.detail.lower()
            found.kind = "too_many_parallel" if "concurrency" in words else "rate_limited"
        return found


GATEWAY = Kimi()
