"""Any service with a compatible interface. The user says which protocol it speaks."""

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field

from thingprism.integrations.llm.shapes import PROTOCOLS, Protocol
from thingprism.integrations.llm.upstream import Upstream


class CustomOptions(BaseModel):
    speaks: Literal["chat", "responses", "messages"] = Field(default="chat", title="接口格式")
    """OpenAI Chat Completions, OpenAI Responses or Anthropic Messages."""


class Custom(Upstream):
    def __init__(self, speaks: Protocol = "chat") -> None:
        # There is no address of its own: an account without one cannot be used.
        self.addresses = {speaks: ""}

    def configured(self, options: Mapping[str, Any]) -> Upstream:
        speaks = options.get("speaks")
        return Custom(speaks) if speaks in PROTOCOLS else self

    def name_of(self, id: str) -> str:
        """Relays often put the maker in front, as in ``openai/gpt-5``."""
        return id.rpartition("/")[2]


GATEWAY = Custom()
