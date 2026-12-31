"""Qwen (Alibaba Cloud Model Studio) as an upstream of the gateway.

Read in its documentation (December 2026): its error codes; that its Messages interface has no list
of models.

Not confirmed, to be tried with a real key: the addresses here. The documentation now gives one per
workspace (``https://<workspace>.<region>.maas.aliyuncs.com/…``) and does not mention these; an
account can be given such an address, with either path. Also ``enable_thinking`` for every model.
"""

import re
from collections.abc import Mapping
from typing import Any

from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.errors import FailureKind, UpstreamFailure
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Kind, Upstream

_WORDS: tuple[tuple[re.Pattern[str], FailureKind], ...] = (
    (re.compile(r"arrearage|overdue|FreeTierOnly|BudgetLimitExceeded", re.I), "quota_exhausted"),
    (re.compile(r"Throttling\.Concurrency", re.I), "too_many_parallel"),
    (re.compile(r"ServiceOverloaded|ResourceExhausted", re.I), "upstream_error"),
    (
        re.compile(r"Throttling|RateQuota|limit_requests|limit_burst_rate|insufficient_quota", re.I),
        "rate_limited",
    ),
    (re.compile(r"data_?inspection", re.I), "content_refused"),
)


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
        """``insufficient_quota`` and the like are limits per minute although they say quota; an account
        in arrears gets a plain 400. The first that fits counts."""
        found = super().failure(status, headers, error)
        for word, kind in _WORDS:
            if word.search(found.detail):
                found.kind = kind
                break
        if found.kind == "content_refused" and (status or 0) >= 500:
            found.kind = "upstream_error"  # its inspection did not answer in time
        return found

    def converses(self, id: str) -> bool:
        return super().converses(id) and not re.search(r"-mt-|wan|paraformer|cosyvoice|-asr", id)

    def makes(self, id: str) -> Kind | None:
        """Pictures and speech have an interface of their own there, which is not OpenAI's."""
        return "embeddings" if super().makes(id) == "embeddings" else None


GATEWAY = Qwen()
