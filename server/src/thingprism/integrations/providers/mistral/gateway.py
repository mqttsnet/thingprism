"""Mistral as an upstream of the gateway.

Read in its documentation (December 2026): the fields it knows, without ``stream_options``; it knows
``reasoning_effort``, but not for which models, so it is not sent.

Not confirmed, to be tried with a real key: that it refuses fields it does not know and counts
tokens in every stream (reported by others); the nine letters or digits of an id (its own error
message, as others quote it).
"""

import hashlib
import re
from typing import Any

from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream

_ITS_OWN = re.compile(r"[A-Za-z0-9]{9}")


class Mistral(Upstream):
    addresses = {"chat": "https://api.mistral.ai/v1"}  # noqa: RUF012

    def ask_for_usage(self, protocol: Protocol, body: dict[str, Any]) -> dict[str, Any]:
        """It always counts, and refuses fields it does not know."""
        return {name: value for name, value in body.items() if name != "stream_options"}

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        """Ids of tool calls have to be nine letters or digits; those of other services are not."""
        body = super().prepare(protocol, body, request)
        messages = []
        for message in body.get("messages") or []:
            if calls := message.get("tool_calls"):
                message = message | {"tool_calls": [call | {"id": _short(call["id"])} for call in calls]}
            if "tool_call_id" in message:
                message = message | {"tool_call_id": _short(message["tool_call_id"])}
            messages.append(message)
        return body | {"messages": messages}


def _short(id: str) -> str:
    return id if _ITS_OWN.fullmatch(id) else hashlib.sha256(id.encode()).hexdigest()[:9]


GATEWAY = Mistral()
