"""Gemini as an upstream of the gateway, with an API key: in Google's own format, and through its
OpenAI-compatible interface for programs that speak Chat Completions anyway.

Read in its documentation (January 2027, ai.google.dev): both addresses; which model knows which level
of thinking, and that those before Gemini 3 take a budget instead; the budgets that stand for the levels;
that calls of tools want their signature back, and the word for a missing one; that pictures in the result
of a tool are for Gemini 3 and later.

Not confirmed, to be tried with a real key: that the OpenAI-compatible address takes that word as well;
that its completion tokens leave the thinking out.
"""

import json
import re
from typing import Any

from thingprism.core.schemas import TokenCount
from thingprism.integrations.llm.conversation import Effort, Request
from thingprism.integrations.llm.counting import inclusive
from thingprism.integrations.llm.shapes import Protocol, effort, items, mapping, number
from thingprism.integrations.llm.upstream import Kind, Upstream, nearest

NO_SIGNATURE = "skip_thought_signature_validator"
"""Google's own word for a tool call in the history that comes without the model's seal, because
another model made it or the seal was lost on the way. Without either the request is refused."""


_HOST = "https://generativelanguage.googleapis.com"
_BEFORE_LEVELS = re.compile(r"gemini-[12]\b")
"""Models that take a budget for thinking, and no pictures in the result of a tool."""
_BUDGETS = {"NONE": 0, "MINIMAL": 1024, "LOW": 1024, "MEDIUM": 8192}
_MOST = 24_576
_CAN_BARELY_THINK = re.compile(r"gemini-(helium|3-flash|3\.[1-7]-flash)")
_OTHER_OWN = re.compile(r"gemma|learnlm|\baqa\b|bison|lyria|deep-research")
"""Of its own list: what is not for this. What it does not make itself comes from a relay, and may be."""
_THINKS_HARDEST = re.compile(r"gemini-(helium|4-(neon|hydrogen))")


class Google(Upstream):
    addresses = {"generate": _HOST, "chat": f"{_HOST}/v1beta/openai"}  # noqa: RUF012
    efforts = ("minimal", "low", "medium", "high")
    keeps_call_extras = True

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if protocol == "generate":
            return body | {"contents": [_sealed(content) for content in items(body.get("contents"))]}
        messages = []
        for message in items(body.get("messages")):
            calls = items(message.get("tool_calls"))
            if calls and not any(_signed(call) for call in calls):
                extra = {"extra_content": {"google": {"thought_signature": NO_SIGNATURE}}}
                message = message | {"tool_calls": [calls[0] | extra, *calls[1:]]}
            messages.append(message)
        return body | {"messages": messages}

    def adapt_generate(self, body: dict[str, Any]) -> dict[str, Any]:
        model = self.name_of(body["model"])
        thinking = (body.get("generationConfig") or {}).get("thinkingConfig")
        if not _BEFORE_LEVELS.match(model):
            if thinking:
                level = effort(thinking["thinkingLevel"].lower()) or "medium"
                thinking["thinkingLevel"] = nearest(level, _levels(model)).upper()
            return body
        if thinking:
            budget = _BUDGETS.get(thinking.pop("thinkingLevel"), _MOST)
            # Pro cannot do without.
            thinking["thinkingBudget"] = max(budget, 128) if "pro" in model else budget
        for content in body["contents"]:
            content["parts"] = [one for part in content["parts"] for one in _pictures_after(part)]
        return body

    def read_usage(self, protocol: Protocol, usage: dict[str, Any]) -> TokenCount | None:
        """The completion of its OpenAI-compatible interface leaves out the thinking, which only shows in
        the total."""
        if protocol != "chat":
            return super().read_usage(protocol, usage)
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
        return ("gemini" in id or not _OTHER_OWN.search(id)) and super().converses(id)

    def makes(self, id: str) -> Kind | None:
        """Its OpenAI-compatible interface has no speech."""
        kind = "image" if "nano-banana" in id else super().makes(id)
        return kind if kind in ("embeddings", "image") else None


def _levels(model: str) -> tuple[Effort, ...]:
    least: tuple[Effort, ...] = ("minimal",) if _CAN_BARELY_THINK.match(model) else ()
    most: tuple[Effort, ...] = ("xhigh",) if _THINKS_HARDEST.match(model) else ()
    return (*least, "low", "medium", "high", *most)


def _pictures_after(part: dict[str, Any]) -> list[dict[str, Any]]:
    result = mapping(part.get("functionResponse"))
    if not (pictures := items(result.get("parts"))):
        return [part]
    return [{"functionResponse": {k: v for k, v in result.items() if k != "parts"}}, *pictures]


def _sealed(content: dict[str, Any]) -> dict[str, Any]:
    """Of the calls in one answer the first has to have a signature."""
    parts = content.get("parts")
    if not isinstance(parts, list):
        return content
    calls = [
        place
        for place, part in enumerate(parts)
        if isinstance(part, dict) and ("functionCall" in part or "function_call" in part)
    ]
    if not calls or parts[calls[0]].get("thoughtSignature") or parts[calls[0]].get("thought_signature"):
        return content
    signed = parts[calls[0]] | {"thoughtSignature": NO_SIGNATURE}
    return content | {"parts": [*parts[: calls[0]], signed, *parts[calls[0] + 1 :]]}


def _signed(call: dict[str, Any]) -> bool:
    return "thought_signature" in json.dumps(call.get("extra_content") or {})


GATEWAY = Google()
