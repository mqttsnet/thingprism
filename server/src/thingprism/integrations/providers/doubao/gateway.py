"""Doubao (Volcano Ark) as an upstream of the gateway.

Not confirmed, to be tried with a real key: everything here. Its documentation could not be opened,
only a summary of the page about errors: that has the names used below, though ``QuotaExceeded``
stands only in some copies of it. The addresses, Responses and ``thinking`` are from memory.
"""

import re
from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.errors import UpstreamFailure
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream


class Doubao(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "https://ark.cn-beijing.volces.com/api/v3",
        "responses": "https://ark.cn-beijing.volces.com/api/v3",
    }

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if request is not None and protocol == "chat" and request.effort is not None:
            body["thinking"] = {"type": "disabled" if request.effort == "none" else "enabled"}
        return body

    def failure(self, status: int | None, headers: Mapping[str, str], error: Any) -> UpstreamFailure:
        found = super().failure(status, headers, error)
        if "AccountOverdue" in found.detail or "QuotaExceeded" in found.detail:
            found.kind = "quota_exhausted"
        elif re.search(r"RateLimitExceeded|(Rpm|Tpm|Ipm)RateLimit", found.detail):
            found.kind = "rate_limited"
        elif "ServerOverloaded" in found.detail:
            found.kind = "upstream_error"
        elif "SensitiveContent" in found.detail:
            found.kind = "content_refused"
        return found

    def converses(self, id: str) -> bool:
        return super().converses(id) and "seedream" not in id and "seedance" not in id


GATEWAY = Doubao()
