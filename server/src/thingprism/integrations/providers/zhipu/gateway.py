"""GLM (Zhipu) as an upstream of the gateway. Its errors are told apart by a number of its own.

Read in its documentation (December 2026): the numbers; the address of its Messages interface.

Not confirmed, to be tried with a real key: that ``thinking`` can be switched for every model.
"""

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
    "1003": "unauthorized",
    "1005": "unauthorized",
    "1113": "quota_exhausted",  # the account is in arrears
    "1211": "model_not_found",
    "1220": "forbidden",
    "1261": "too_long",
    "1301": "content_refused",
    "1302": "rate_limited",
    "1305": "upstream_error",  # the model is too busy
    "1308": "quota_exhausted",
    "1309": "quota_exhausted",  # the subscription has ended
    "1310": "quota_exhausted",
    "1311": "forbidden",  # not in this subscription; another account may have the model
    "1313": "rate_limited",
    "1314": "quota_exhausted",  # the company's subscription has ended
    "1315": "forbidden",  # the wrong kind of key
    **dict.fromkeys(("1316", "1317", "1318", "1319", "1320", "1321"), "quota_exhausted"),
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
