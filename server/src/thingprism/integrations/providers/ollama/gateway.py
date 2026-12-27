"""Ollama as an upstream of the gateway. The address is the user's; most installations have no key.

Read in its documentation (December 2026): the three interfaces; Responses without
``previous_response_id``; Messages without ``tool_choice``, caching and pictures at an address. Each
model names its own levels of thinking; the three here have names in all of them.

Not confirmed, to be tried with a real key: how versions before 0.13.3 answer, which had no
Responses.
"""

from thingprism.integrations.llm.upstream import Upstream


class Ollama(Upstream):
    addresses = {  # noqa: RUF012
        "chat": "http://127.0.0.1:11434/v1",
        "messages": "http://127.0.0.1:11434",
        "responses": "http://127.0.0.1:11434/v1",
    }
    efforts = ("low", "medium", "high")


GATEWAY = Ollama()
