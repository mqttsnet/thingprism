"""OpenAI as an upstream of the gateway.

Read in its documentation (December 2026): function calls belong to Responses, and some models
refuse them in Chat Completions; the levels of thinking differ by model, GPT-6 refuses ``none`` and
GPT-5.4 ``minimal``; ``max`` exists only in Responses and not for every model, ``xhigh`` is what it
advises instead.

Not confirmed, to be tried with a real key: which models before GPT-5.4 take ``xhigh`` and ``none``;
that every reasoning model refuses ``temperature`` and ``top_p`` (documented for GPT-5.4).
"""

import re
from typing import Any

from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream

_OTHER_OWN = re.compile(r"^(davinci|babbage|computer-use)")
"""Of its own list: what holds no conversation, and no word in the name says so. Everything else may be the
model of somebody else, as the account can lead to a relay."""
_OWN = re.compile(r"(^|/|^ft:)(gpt|chatgpt|o\d|codex)")
"""Its own models, which what follows is about. What a relay has of others is asked as it was wanted."""
_SAMPLES = re.compile(r"^(gpt-4|gpt-3|chatgpt-4)")
"""Models that still take ``temperature`` and ``top_p``. The reasoning models refuse them."""
_CAN_REST = re.compile(r"^gpt-5\.\d")
"""Models that can be told not to think. Later ones and the first ones refuse ``none``."""
_THINKS_HARDER = re.compile(r"^gpt-(5\.[2-9]|[6-9])")
"""Models that know ``xhigh``."""


class OpenAI(Upstream):
    # Its reasoning models call tools properly only through Responses.
    addresses = {"responses": "https://api.openai.com/v1", "chat": "https://api.openai.com/v1"}  # noqa: RUF012

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if request is None or not _OWN.search(request.model):
            return body
        if not _SAMPLES.match(request.model):
            body.pop("temperature", None)
            body.pop("top_p", None)
        reasoning = body.get("reasoning")
        if reasoning and _SAMPLES.match(request.model):
            del body["reasoning"]
        elif reasoning:
            body["reasoning"] = reasoning | {"effort": _effort(reasoning["effort"], request.model)}
        return body

    def converses(self, id: str) -> bool:
        return not _OTHER_OWN.match(id) and super().converses(id)


def _effort(wanted: str, model: str) -> str:
    """A level this model takes. A refused one would fail the whole request."""
    match wanted:
        case "none":
            return "none" if _CAN_REST.match(model) else "low"
        case "minimal":
            return "low"  # known only to the first of them
        case "xhigh" | "max":
            return "xhigh" if _THINKS_HARDER.match(model) else "high"
        case _:
            return wanted


GATEWAY = OpenAI()
