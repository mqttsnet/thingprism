"""OpenRouter as an upstream of the gateway: other vendors' models under names of its own."""

import re

from thingprism.integrations.llm.upstream import Upstream


class OpenRouter(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "https://openrouter.ai/api/v1",
        "messages": "https://openrouter.ai/api",
        "responses": "https://openrouter.ai/api/v1",
    }
    efforts = ("none", "minimal", "low", "medium", "high", "xhigh")

    def name_of(self, id: str) -> str:
        """``anthropic/claude-opus-4.6`` is what Anthropic itself calls ``claude-opus-4-6``."""
        maker, _, name = id.rpartition("/")
        return re.sub(r"(?<=\d)\.(?=\d)", "-", name) if maker == "anthropic" else name


GATEWAY = OpenRouter()
