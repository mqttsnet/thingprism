"""ThingRoute as a gateway upstream: supports OpenAI Chat/Responses and Anthropic Messages natively."""

import re
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field

from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream

DEFAULT_ADDRESSES: dict[Protocol, str] = {
    "chat": "https://thingroute.com/v1",
    "messages": "https://thingroute.com",
    "responses": "https://thingroute.com/v1",
}


class ThingRouteOptions(BaseModel):
    speaks: Literal["auto", "chat", "responses", "messages"] = Field(default="auto", title="接口协议")
    """auto: 同时支持 OpenAI 与 Anthropic 协议，按客户端自动适配；也可固定为单一协议。"""


class ThingRoute(Upstream):
    addresses = DEFAULT_ADDRESSES
    supposed = True

    def __init__(self, speaks: Protocol | None = None) -> None:
        if speaks is not None:
            self.addresses = {speaks: DEFAULT_ADDRESSES[speaks]}

    def configured(self, options: Mapping[str, Any]) -> Upstream:
        speaks = options.get("speaks")
        return ThingRoute(speaks) if speaks in DEFAULT_ADDRESSES else self

    def formats(self, options: Mapping[str, Any]) -> Mapping[Protocol, Upstream]:
        return {protocol: ThingRoute(protocol) for protocol in DEFAULT_ADDRESSES}

    def reasons_back(self, model: str) -> bool:
        """These refuse to go on after a tool without their own reasoning, whoever passes them on."""
        return re.search(r"deepseek|kimi|moonshot|mimo", model, re.I) is not None

    def name_of(self, id: str) -> str:
        """Strip optional vendor prefix such as ``openai/gpt-5`` or ``anthropic/claude-opus-4-6``."""
        return id.rpartition("/")[2]


GATEWAY = ThingRoute()
