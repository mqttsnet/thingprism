"""Gemini as an upstream of the gateway, through Google's OpenAI-compatible interface and an API
key.

Read in its documentation (December 2026): the address; ``reasoning_effort`` from ``minimal`` to
``high``, with thinking that newer models cannot switch off; the word for a missing signature and
where a signature stands (in the pages of Vertex AI, which serves the same models).

Not confirmed, to be tried with a real key: that this address takes that word as well; that its
completion tokens leave the thinking out.
"""

import json
from typing import Any

from thingprism.core.schemas import TokenCount
from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.counting import inclusive
from thingprism.integrations.llm.shapes import Protocol, items, mapping, number
from thingprism.integrations.llm.upstream import Upstream

NO_SIGNATURE = "skip_thought_signature_validator"
"""Google's own word for a tool call in the history that comes without the model's seal, because
another model made it or the seal was lost on the way. Without either the request is refused."""


class Google(Upstream):
    addresses = {"chat": "https://generativelanguage.googleapis.com/v1beta/openai"}  # noqa: RUF012
    efforts = ("minimal", "low", "medium", "high")
    keeps_call_extras = True

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        messages = []
        for message in items(body.get("messages")):
            calls = items(message.get("tool_calls"))
            if calls and not any(_signed(call) for call in calls):
                extra = {"extra_content": {"google": {"thought_signature": NO_SIGNATURE}}}
                message = message | {"tool_calls": [calls[0] | extra, *calls[1:]]}
            messages.append(message)
        return body | {"messages": messages}

    def read_usage(self, protocol: Protocol, usage: dict[str, Any]) -> TokenCount | None:
        """Its completion leaves out the thinking, which only shows in the total."""
        asked, answered = number(usage.get("prompt_tokens")), number(usage.get("completion_tokens"))
        whole = number(usage.get("total_tokens"))
        details = mapping(usage.get("prompt_tokens_details"))
        if asked is None or answered is None or whole is None:
            return super().read_usage(protocol, usage)
        thought = max(whole - asked - answered, 0)
        return inclusive(
            asked, answered + thought, read=details.get("cached_tokens"), reasoning=thought or None
        )

    def name_of(self, id: str) -> str:
        return id.removeprefix("models/")

    def converses(self, id: str) -> bool:
        return "gemini" in id and super().converses(id)


def _signed(call: dict[str, Any]) -> bool:
    return "thought_signature" in json.dumps(call.get("extra_content") or {})


GATEWAY = Google()
