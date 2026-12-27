"""GLM (Zhipu) as an upstream of the gateway. Its errors are told apart by a number of its own."""

import re
from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.errors import FailureKind, UpstreamFailure
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream

_CODES: dict[str, FailureKind] = {
    "1000": "unauthorized",
    "1001": "unauthorized",
    "1002": "unauthorized",
    "1003": "unauthorized",
    "1113": "quota_exhausted",  # the account is in arrears
    "1211": "model_not_found",
    "1220": "forbidden",
    "1261": "too_long",
    "1301": "content_refused",
    "1302": "too_many_parallel",
    "1303": "rate_limited",
    "1304": "quota_exhausted",  # calls of the day
    "1305": "upstream_error",  # too busy
    "1308": "quota_exhausted",  # limit of the subscription
    "1310": "quota_exhausted",
}


class Zhipu(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "https://open.bigmodel.cn/api/paas/v4",
        "messages": "https://open.bigmodel.cn/api/anthropic",
    }

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if request is not None and protocol == "chat" and request.effort is not None:
            body["thinking"] = {"type": "disabled" if request.effort == "none" else "enabled"}
        return body

    def failure(self, status: int | None, headers: Mapping[str, str], error: Any) -> UpstreamFailure:
        found = super().failure(status, headers, error)
        code = re.search(r"\b1\d{3}\b", found.detail)
        if code and code[0] in _CODES:
            found.kind = _CODES[code[0]]
        return found


GATEWAY = Zhipu()
