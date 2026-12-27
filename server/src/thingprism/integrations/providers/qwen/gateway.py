"""Qwen (Alibaba Cloud Model Studio) as an upstream of the gateway."""

import re
from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.errors import UpstreamFailure
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream


class Qwen(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "messages": "https://dashscope.aliyuncs.com/apps/anthropic",
    }

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        body = super().prepare(protocol, body, request)
        if request is not None and protocol == "chat" and request.effort is not None:
            body["enable_thinking"] = request.effort != "none"
        return body

    def failure(self, status: int | None, headers: Mapping[str, str], error: Any) -> UpstreamFailure:
        """``Throttling.RateQuota`` is a limit per minute although it says quota; an account in arrears
        gets a plain 400."""
        found = super().failure(status, headers, error)
        if re.search(r"arrearage|overdue|FreeTierOnly", found.detail, re.I):
            found.kind = "quota_exhausted"
        elif re.search(r"Throttling|RateQuota|limit_requests|limit_burst_rate", found.detail, re.I):
            found.kind = "rate_limited"
        elif "DataInspection" in found.detail or "data_inspection" in found.detail:
            found.kind = "content_refused"
        return found

    def converses(self, id: str) -> bool:
        return super().converses(id) and not re.search(r"-mt-|wan|paraformer|cosyvoice|-asr", id)


GATEWAY = Qwen()
