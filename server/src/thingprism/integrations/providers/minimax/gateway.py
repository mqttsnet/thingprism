"""MiniMax as an upstream of the gateway. It reports errors inside answers with status 200.

Read in its documentation (December 2026): both addresses (they were at ``api.minimaxi.com``
before); the numbers of the errors; ``base_resp``, where they stand.

Not confirmed, to be tried with a real key: ``reasoning_split``, which the current page does not
mention any more; that 1039 is a limit per minute and not the length of one request.
"""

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
    2022: "model_not_found",
    2045: "rate_limited",  # these three: grown too fast
    2046: "rate_limited",
    2047: "too_many_parallel",
    2049: "unauthorized",
    2053: "quota_exhausted",
    2056: "quota_exhausted",
    2057: "forbidden",
    2061: "forbidden",  # not in this subscription; another account may have the model
    2062: "rate_limited",
    2064: "upstream_error",
    2066: "upstream_error",
    2067: "quota_exhausted",
    2068: "forbidden",
    2069: "model_not_found",
}


class MiniMax(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "https://api.minimax.cn/v1",
        "messages": "https://api.minimax.cn/anthropic",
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
