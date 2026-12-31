"""What the gateway has to know about a vendor. Each API vendor's folder exports one ``Upstream``.

The class works as it is for a service that follows a protocol to the letter. A vendor overrides only
what is different there: a field it does not know, an error it words in its own way, a number it
counts differently. So a change for one vendor cannot reach another. Changing this class can: add
methods with a default, do not change existing ones.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from thingprism.core.schemas import TokenCount

from .conversation import EFFORTS, Effort, Request
from .counting import chat_usage, messages_usage, responses_usage
from .errors import UpstreamFailure
from .reading_errors import classify, error_words, retry_after
from .shapes import Protocol, items, mapping, text

ANTHROPIC_VERSION = "2023-06-01"
MAX_TOKENS = 8192
"""For services that insist on a limit when the client gives none."""

_NOT_FOR_TALKING = re.compile(
    r"embed|whisper|tts|speech|transcri|dall-?e|image|moderation|rerank|realtime|sora|video|audio|ocr", re.I
)


@dataclass(frozen=True, slots=True)
class Model:
    id: str
    """What the vendor calls it."""
    name: str
    """The same model's name without the vendor's prefix, so that vendors can stand in for each other."""
    talks: bool = True
    """``False``: it is for speech, pictures, embeddings and the like."""


class Upstream:
    addresses: Mapping[Protocol, str] = {}
    """The vendor's own address for every protocol it speaks, the preferred one first. An account may
    have another one (``needs_base_url``)."""

    efforts: tuple[Effort, ...] = ()
    """The levels of thinking its Chat Completions accept. Empty: it does not know the setting."""

    keeps_reasoning: bool = False
    """Chat Completions only: it wants its own reasoning back with the history."""

    keeps_call_extras: bool = False
    """Chat Completions only: it wants back what it hung on a call of a tool (``extra_content``)."""

    def configured(self, options: Mapping[str, Any]) -> "Upstream":
        """For an account with settings of its own (``accounts.options``)."""
        return self

    # -------------------------------------------------------------- where and how

    def protocol(self, client: Protocol, model: str) -> Protocol:
        """What to speak with it. The client's own protocol loses nothing, so it comes first."""
        return client if client in self.addresses else next(iter(self.addresses))

    def address(self, protocol: Protocol, base_url: str | None) -> str:
        """``base_url``: an address of the account's own, such as the vendor's servers in another
        region. It is given once, but a vendor may serve each protocol under a path of its own."""
        if not base_url:
            return self.addresses[protocol]
        given = urlsplit(_pasted(base_url))
        for own in self.addresses.values():
            if urlsplit(own).netloc and given.path.strip("/") == urlsplit(own).path.strip("/"):
                return f"{given.scheme}://{given.netloc}{urlsplit(self.addresses[protocol]).path}"
        return with_version(base_url, protocol)

    def headers(self, protocol: Protocol, key: str, client: Mapping[str, str]) -> dict[str, str]:
        """``client``: the headers of the client's request (lower-case names). Only what is listed
        here goes out; a client's own credentials never do."""
        if protocol != "messages":
            return {"Authorization": f"Bearer {key}"} if key else {}
        version = client.get("anthropic-version") or ANTHROPIC_VERSION
        out = {"x-api-key": key, "anthropic-version": version}
        if beta := client.get("anthropic-beta"):
            out["anthropic-beta"] = beta
        return out

    # -------------------------------------------------------------- requests

    def prepare(self, protocol: Protocol, body: dict[str, Any], request: Request | None) -> dict[str, Any]:
        """The last word on a request. ``request`` is what it was translated from; ``None``: the client
        speaks this protocol itself and its request is passed on as it is."""
        body = self.ask_for_usage(protocol, body)
        if request is None:
            return body
        if protocol == "chat":
            return self.adapt_chat(body)
        if protocol == "messages":
            return {"max_tokens": MAX_TOKENS, **body}
        return body

    def ask_for_usage(self, protocol: Protocol, body: dict[str, Any]) -> dict[str, Any]:
        """Streams of Chat Completions count tokens only on request."""
        if protocol == "chat" and body.get("stream") is True:
            return body | {"stream_options": {**mapping(body.get("stream_options")), "include_usage": True}}
        return body

    def adapt_chat(self, body: dict[str, Any]) -> dict[str, Any]:
        """Leaves out what a service that knows only the basics would refuse."""
        wanted = body.pop("reasoning_effort", None)
        if wanted is not None and self.efforts:
            body["reasoning_effort"] = nearest(wanted, self.efforts)
        if not self.keeps_reasoning:
            for message in body["messages"]:
                message.pop("reasoning_content", None)
        if not self.keeps_call_extras:
            for call in (call for message in body["messages"] for call in message.get("tool_calls") or ()):
                call.pop("extra_content", None)
        return body

    # -------------------------------------------------------------- answers

    def read_usage(self, protocol: Protocol, usage: dict[str, Any]) -> TokenCount | None:
        """The vendor's usage object in our classes. ``None`` when its numbers are missing."""
        read = {"chat": chat_usage, "responses": responses_usage, "messages": messages_usage}
        return read[protocol](usage)

    def failure(self, status: int | None, headers: Mapping[str, str], error: Any) -> UpstreamFailure:
        """What an error means. ``error`` is the answer's body, or the error object inside a stream
        (then without a status)."""
        words = error_words(error)
        return UpstreamFailure(classify(status, words), status, words, retry_after(headers))

    # -------------------------------------------------------------- models

    def models_url(self, base_url: str | None) -> str:
        protocol = next(iter(self.addresses))
        address = self.address(protocol, base_url)
        return f"{address}/v1/models?limit=1000" if protocol == "messages" else f"{address}/models"

    def models_headers(self, key: str) -> dict[str, str]:
        return self.headers(next(iter(self.addresses)), key, {})

    def read_models(self, data: Any) -> list[Model]:
        """The models a list names, without those that do not hold conversations."""
        listed = items(data.get("data") if isinstance(data, dict) else data)
        ids = sorted({id for item in listed if (id := text(item.get("id")))})
        return [Model(id, self.name_of(id)) for id in ids if self.converses(id)]

    def read_others(self, data: Any) -> list[Model]:
        """The rest of the same list: nobody chooses them for a conversation, but the endpoints for speech,
        pictures and embeddings ask for them by name."""
        listed = items(data.get("data") if isinstance(data, dict) else data)
        ids = sorted({id for item in listed if (id := text(item.get("id")))})
        return [Model(id, self.name_of(id), talks=False) for id in ids if not self.converses(id)]

    def name_of(self, id: str) -> str:
        return id

    def converses(self, id: str) -> bool:
        """Lists also name models for speech, pictures, embeddings and the like."""
        return not _NOT_FOR_TALKING.search(id)


def with_version(base_url: str, protocol: Protocol) -> str:
    """An address as people paste it: with or without ``/v1``, sometimes with the whole path."""
    url = _pasted(base_url)
    if protocol == "messages":
        return url.removesuffix("/v1")
    return url if urlsplit(url).path.strip("/") else f"{url}/v1"


def _pasted(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    for ending in ("/chat/completions", "/responses", "/messages"):
        url = url.removesuffix(ending)
    return url


def nearest(wanted: Effort, known: tuple[Effort, ...]) -> Effort:
    """The level closest to the wanted one, the lower one of two."""
    place = EFFORTS.index(wanted)
    return min(known, key=lambda level: (abs(EFFORTS.index(level) - place), EFFORTS.index(level)))
