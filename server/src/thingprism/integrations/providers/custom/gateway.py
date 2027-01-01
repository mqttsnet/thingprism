"""Any service with a compatible interface. The user says which protocol it speaks."""

import re
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field

from thingprism.integrations.llm.shapes import PROTOCOLS, Protocol
from thingprism.integrations.llm.upstream import Upstream


class CustomOptions(BaseModel):
    speaks: Literal["auto", "chat", "responses", "messages", "generate"] = Field(
        default="chat", title="接口格式"
    )
    """OpenAI Chat Completions, OpenAI Responses, Anthropic Messages or Google's generateContent; auto: the
    first three."""


_REASONS_BACK = re.compile(r"deepseek|kimi|moonshot|mimo", re.I)
"""Models that refuse to go on after a tool when their own reasoning is missing from the history, whoever
passes them on. The others may not know the field, and some refuse what they do not know."""


class Custom(Upstream):
    def __init__(self, speaks: Protocol | Literal["auto"] = "chat") -> None:
        # There is no address of its own: an account without one cannot be used.
        self.addresses = {"chat": "", "messages": "", "responses": ""} if speaks == "auto" else {speaks: ""}
        self.supposed = speaks == "auto"

    def configured(self, options: Mapping[str, Any]) -> Upstream:
        speaks = options.get("speaks")
        if speaks == "auto":
            return Custom("auto")
        return Custom(speaks) if speaks in PROTOCOLS else self

    def formats(self, options: Mapping[str, Any]) -> Mapping[Protocol, Upstream]:
        return {protocol: Custom(protocol) for protocol in PROTOCOLS}

    def reasons_back(self, model: str) -> bool:
        return _REASONS_BACK.search(model) is not None

    def name_of(self, id: str) -> str:
        """Relays often put the maker in front, as in ``openai/gpt-5``."""
        return id.rpartition("/")[2]


GATEWAY = Custom()
