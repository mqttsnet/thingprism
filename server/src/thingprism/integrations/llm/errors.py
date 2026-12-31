"""Why a request to a model service failed, and what follows from it for the gateway."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import httpx2

from thingprism.core.reasons import register_reasons
from thingprism.core.redact import redact
from thingprism.integrations.web.addresses import AddressRefused

FailureKind = Literal[
    # Another account may do better.
    "rate_limited",  # too many requests or tokens in a short time
    "quota_exhausted",  # the plan or the balance is used up
    "too_many_parallel",  # only too many at the same moment
    "unauthorized",
    "forbidden",
    "upstream_error",  # the service is broken, overloaded or silent
    "proxy_down",
    "address_refused",  # this server may not reach where the account's address leads
    "no_room",  # too much is going on here, which is nobody's fault out there
    # The request itself is the problem: nobody else would answer it.
    "too_long",
    "model_not_found",
    "bad_request",
    "content_refused",
]

LONGEST_WAIT = 7 * 86400.0
"""Seconds. Whoever says "come back next year" is not believed: the account is tried again after a week."""

SWITCHING: frozenset[FailureKind] = frozenset(
    {
        "rate_limited",
        "quota_exhausted",
        "too_many_parallel",
        "unauthorized",
        "forbidden",
        "upstream_error",
        "proxy_down",
        "address_refused",
        "no_room",
    }
)

TEXTS: dict[FailureKind, str] = {
    "rate_limited": "请求太频繁，对方暂时不回答",
    "quota_exhausted": "这个密钥的额度或余额用完了",
    "too_many_parallel": "同时进行的请求太多",
    "unauthorized": "密钥无效或已失效",
    "forbidden": "这个密钥没有权限，或所在地区不能用",
    "upstream_error": "模型服务暂时不可用",
    "proxy_down": "账号的代理连不上",
    "address_refused": "这个账号的地址在内网里，这台服务器不允许访问",
    "no_room": "这台服务器同时进行的请求太多，请过一会儿再试",
    "too_long": "对话太长，超过了模型的上限",
    "model_not_found": "这家没有这个模型",
    "bad_request": "请求的内容不被接受",
    "content_refused": "内容被模型服务拒绝",
}
register_reasons({f"upstream_{kind}": text for kind, text in TEXTS.items()})


@dataclass
class UpstreamFailure(Exception):
    """A request failed. ``text`` is Chinese and can be shown; ``detail`` is what the service said,
    shortened and redacted: services quote the key they refuse."""

    kind: FailureKind
    status: int | None = None
    detail: str = ""
    retry_after: float | None = None
    """Seconds, as the service asked."""
    resets_at: datetime | None = None
    about_model: bool = False
    """The account is refused this one model, not everything."""
    unreached: Literal["unknown", "silent", "slow"] | None = None
    """There was no answer at all: the name leads nowhere, nobody is there, or it took too long."""
    quoted: bool = False
    """``detail`` is what the service said, and not a word of ours."""
    no_list: bool = False
    """The service gave no list of its models, which says nothing about the key."""
    page: bool = False
    """A web page answered: something for people is there, not the service."""

    def __post_init__(self) -> None:
        self.detail = redact(self.detail)[:500]
        if self.retry_after is not None:
            self.retry_after = min(max(self.retry_after, 0.0), LONGEST_WAIT)

    def __str__(self) -> str:
        return self.kind

    @property
    def text(self) -> str:
        return TEXTS[self.kind]

    @property
    def reason_code(self) -> str:
        """For ``core.reasons.reason``."""
        return f"upstream_{self.kind}"

    @property
    def switches(self) -> bool:
        """Whether the request may go to another account."""
        return self.kind in SWITCHING


class RequestError(ValueError):
    """The client's request cannot be read or cannot be carried over. The message is for the client's
    developer: English, as in the protocols themselves."""

    def __init__(self, message: str, *, param: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.param = param


def connection_failure(exc: Exception) -> UpstreamFailure:
    """A request that got no answer at all."""
    name = type(exc).__name__
    if isinstance(exc, AddressRefused):
        if exc.code == "address_unknown":
            return UpstreamFailure("upstream_error", unreached="unknown")
        return UpstreamFailure("address_refused")
    if isinstance(exc, httpx2.PoolTimeout):
        return UpstreamFailure("no_room")
    if isinstance(exc, httpx2.ProxyError) or name in ("SOCKSError", "ProtocolError"):
        return UpstreamFailure("proxy_down")
    if isinstance(exc, httpx2.HTTPError | OSError):
        slow = isinstance(exc, httpx2.ReadTimeout | httpx2.WriteTimeout)
        gone = isinstance(exc, httpx2.ConnectError | httpx2.ConnectTimeout)
        return UpstreamFailure(
            "upstream_error", detail=name, unreached="slow" if slow else "silent" if gone else None
        )
    raise exc
