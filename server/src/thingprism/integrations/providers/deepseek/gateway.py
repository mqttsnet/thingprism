"""DeepSeek as an upstream of the gateway. It speaks all three protocols itself.

Read in its documentation (December 2026): the three addresses; the levels ``low``, ``high`` and
``max``; that with tools the reasoning has to come back with the history; the setup for Codex.

Not confirmed, to be tried with a real key: that an empty text is enough where the reasoning was
lost on the way.
"""

from typing import Any

from thingprism.core.schemas import TokenCount
from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.counting import inclusive
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream


class DeepSeek(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "https://api.deepseek.com/v1",
        "responses": "https://api.deepseek.com/v1",
        "messages": "https://api.deepseek.com/anthropic",
    }
    efforts = ("low", "high", "max")
    keeps_reasoning = True

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if protocol != "chat" or not body.get("tools"):
            return body
        # With tools it refuses a history in which an answer comes without its reasoning.
        messages = [
            {"reasoning_content": "", **message} if message.get("role") == "assistant" else message
            for message in body["messages"]
        ]
        return body | {"messages": messages}

    def read_usage(self, protocol: Protocol, usage: dict[str, Any]) -> TokenCount | None:
        """In chat it reports what came from the cache in a field of its own."""
        found = super().read_usage(protocol, usage)
        if protocol != "chat" or found is None or found.cache_read:
            return found
        return inclusive(
            usage["prompt_tokens"],
            usage["completion_tokens"],
            read=usage.get("prompt_cache_hit_tokens"),
            reasoning=found.reasoning,
        )


GATEWAY = DeepSeek()
