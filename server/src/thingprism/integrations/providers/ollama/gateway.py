"""Ollama as an upstream of the gateway. The address is the user's; most installations have no key."""

from thingprism.integrations.llm.upstream import Upstream


class Ollama(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "http://127.0.0.1:11434/v1",
        "messages": "http://127.0.0.1:11434",
        "responses": "http://127.0.0.1:11434/v1",
    }
    efforts = ("low", "medium", "high")


GATEWAY = Ollama()
