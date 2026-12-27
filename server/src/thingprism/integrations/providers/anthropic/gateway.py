"""Anthropic as an upstream of the gateway.

The models differ in what they accept: newer ones think by themselves and refuse a thinking budget,
sampling settings and forced tool calls; older ones need the budget.

Read in its reference (December 2026): which models take a budget, sampling settings, ``xhigh`` and
forced tool calls.

Not confirmed, to be tried with a real key: how the oldest models (3.x) answer, and that a conversation
begun through another vendor is accepted when an account of this one goes on with it.
"""

import re
from typing import Any

from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream

MAX_TOKENS = 32_000
"""Every current model can write this much; the client's own limit comes first."""

_BUDGET = re.compile(r"claude-(3|(opus|sonnet)-4(-[015])?(-\d{8})?$|haiku-4)")
"""Models from before adaptive thinking (up to 4.5): ``budget_tokens``, no effort."""
_ADJUSTABLE = re.compile(r"claude-(3|(opus|sonnet)-4(-[0-6])?(-\d{8})?$|haiku-4)")
"""Models that take ``temperature`` and ``top_p`` (up to 4.6)."""
_FORCED = re.compile(r"claude-(3|(opus|sonnet)-4|haiku-|(opus|sonnet|fable|mythos)-5(-\d{8})?$)")
"""Models that can be made to call a tool. Later ones refuse ``any`` and ``tool``."""
_BUDGETS = {"minimal": 1024, "low": 2048, "medium": 8192, "high": 16_384, "xhigh": 24_576, "max": 28_000}


class Anthropic(Upstream):
    addresses = {"messages": "https://api.anthropic.com"}  # noqa: RUF012

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        if request is None:
            return body
        model = request.model
        body = {"max_tokens": MAX_TOKENS, **body}
        self._thinking(body, request)
        if not _ADJUSTABLE.match(model) or "thinking" in body:
            body.pop("temperature", None)
            body.pop("top_p", None)
        elif "temperature" in body:
            body.pop("top_p", None)  # only one of the two is allowed
        choice = body.get("tool_choice")
        if choice and choice["type"] in ("any", "tool") and not _FORCED.match(model):
            kept = {k: v for k, v in choice.items() if k == "disable_parallel_tool_use"}
            body["tool_choice"] = {"type": "auto", **kept}
        return body

    def _thinking(self, body: dict[str, Any], request: Request) -> None:
        effort = request.effort
        if effort in (None, "none"):
            # Off is refused by the newest models; leaving it out means their default.
            body.pop("thinking", None)
            return
        if not _BUDGET.match(request.model):
            if effort == "xhigh" and "4-6" in request.model:
                body["output_config"]["effort"] = "high"
            return
        config = body.pop("output_config", {})
        config.pop("effort", None)
        if config:
            body["output_config"] = config
        budget = min(_BUDGETS[effort], body["max_tokens"] - 1024)
        if budget < 1024 or _calls_without_reasoning(body) or _is_forced(body):
            del body["thinking"]
        else:
            body["thinking"] = {"type": "enabled", "budget_tokens": budget}


def _calls_without_reasoning(body: dict[str, Any]) -> bool:
    """With a budget, a turn that called a tool has to begin with its reasoning. A conversation that
    came through another protocol has lost it."""
    said = [message for message in body["messages"] if message["role"] == "assistant"]
    if not said:
        return False
    blocks = [block["type"] for block in said[-1]["content"]]
    return "tool_use" in blocks and blocks[0] not in ("thinking", "redacted_thinking")


def _is_forced(body: dict[str, Any]) -> bool:
    return body.get("tool_choice", {}).get("type") in ("any", "tool")


GATEWAY = Anthropic()
