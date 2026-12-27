"""MiniMax as an upstream of the gateway. It reports errors inside answers with status 200."""

import re
from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.errors import FailureKind, UpstreamFailure
from thingprism.integrations.llm.shapes import Protocol, mapping, number
from thingprism.integrations.llm.upstream import Upstream

_CODES: dict[int, FailureKind] = {
    1002: "rate_limited",
    1004: "unauthorized",
    1008: "quota_exhausted",
    1026: "content_refused",
    1027: "content_refused",
    1039: "rate_limited",
    1041: "too_many_parallel",
    2013: "bad_request",
    2049: "unauthorized",
    2056: "quota_exhausted",
}


class MiniMax(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "https://api.minimaxi.com/v1",
        "messages": "https://api.minimaxi.com/anthropic",
    }

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if request is not None and protocol == "chat":
            body["reasoning_split"] = True  # otherwise the reasoning stands in the middle of the text
        return body

    def failure(self, status: int | None, headers: Mapping[str, str], error: Any) -> UpstreamFailure:
        found = super().failure(status, headers, error)
        code = number(mapping(mapping(error).get("base_resp")).get("status_code"))
        if code is None and (match := re.search(r"\((\d{4})\)", found.detail)):
            code = int(match[1])
        if code in _CODES:
            found.kind = _CODES[code]
        return found


GATEWAY = MiniMax()
