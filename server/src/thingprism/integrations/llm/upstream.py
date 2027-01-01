"""What the gateway has to know about a vendor. Each API vendor's folder exports one ``Upstream``.

The class works as it is for a service that follows a protocol to the letter. A vendor overrides only
what is different there: a field it does not know, an error it words in its own way, a number it
counts differently. So a change for one vendor cannot reach another. Changing this class can: add
methods with a default, do not change existing ones.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit

from thingprism.core.schemas import TokenCount

from .conversation import EFFORTS, Effort, Request
from .counting import chat_usage, generate_usage, messages_usage, responses_usage
from .errors import UpstreamFailure
from .generate import MODELS
from .reading_errors import classify, error_words, retry_after
from .shapes import Protocol, effort, items, mapping, text

ANTHROPIC_VERSION = "2023-06-01"
MAX_TOKENS = 8192
"""For services that insist on a limit when the client gives none."""

_PICTURES = (
    r"image|imagen|dall-?e|\bflux|kolors|cogview|seedream|seededit|diffusion|\bsd(xl|3)|midjourney|ideogram|"
    r"nano-banana|recraft"
)
_FILMS = r"video|sora|\bveo\b|seedance|\bkling|\bvidu|hailuo|happyhorse|runway|\bpika"
_VECTORS = r"embed|\b(bge|gte|m3e|e5|voyage)-"
_NOT_FOR_TALKING = re.compile(
    rf"{_VECTORS}|whisper|tts|speech|cosyvoice|transcri|sensevoice|[-_]asr\b|moderation|rerank|realtime|audio|ocr|"
    rf"{_PICTURES}|{_FILMS}",
    re.I,
)


Kind = Literal["embeddings", "image", "speech", "transcription"]
KINDS: tuple[Kind, ...] = ("embeddings", "image", "speech", "transcription")
"""What a model makes that holds no conversation, in OpenRouter's words. For each there is an endpoint."""

_KINDS: tuple[tuple[re.Pattern[str], Kind | None], ...] = (
    (re.compile(rf"rerank|moderation|realtime|{_FILMS}", re.I), None),
    (re.compile(_VECTORS, re.I), "embeddings"),
    (re.compile(r"whisper|transcri|sensevoice|[-_]asr\b", re.I), "transcription"),
    (re.compile(r"[-_]tts|\btts|speech|cosyvoice", re.I), "speech"),
    (re.compile(_PICTURES, re.I), "image"),
)
"""By the name, which is all that most lists give. The first that fits."""


@dataclass(frozen=True, slots=True)
class Model:
    id: str
    """What the vendor calls it."""
    name: str
    """The same model's name without the vendor's prefix, so that vendors can stand in for each other."""
    talks: bool = True
    """``False``: it is for speech, pictures, embeddings and the like."""
    makes: Kind | None = None
    """What it is for instead, as far as there is an endpoint for it."""


class Upstream:
    addresses: Mapping[Protocol, str] = {}
    """The vendor's own address for every protocol it speaks, the preferred one first. An account may
    have another one (``needs_base_url``)."""

    supposed: bool = False
    """It passes on the models of others, and need not speak every one of ``addresses`` well for each of
    them. So where one fails for a model, another is tried (``exchange.send``)."""

    efforts: tuple[Effort, ...] = ()
    """The levels of thinking its Chat Completions (and ``generate``) accept. Empty: it does not know the
    setting."""

    keeps_reasoning: bool = False
    """It wants its own reasoning back with the history, in Chat Completions and in Messages, where it does
    not seal it."""

    keeps_call_extras: bool = False
    """Chat Completions only: it wants back what it hung on a call of a tool (``extra_content``)."""

    def configured(self, options: Mapping[str, Any]) -> "Upstream":
        """For an account with settings of its own (``accounts.options``)."""
        return self

    def formats(self, options: Mapping[str, Any]) -> Mapping[Protocol, "Upstream"]:
        """The protocols a person can choose for an account of this service (``speaks``), and the service as
        it would be then. Empty: there is nothing to choose, it is known."""
        return {}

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
        if protocol == "generate":
            return {"x-goog-api-key": key} if key else {}
        if protocol != "messages":
            return {"Authorization": f"Bearer {key}"} if key else {}
        version = client.get("anthropic-version") or ANTHROPIC_VERSION
        out = {"x-api-key": key, "anthropic-version": version}
        if beta := client.get("anthropic-beta"):
            out["anthropic-beta"] = beta
        return out

    def endpoint(self, path: str) -> str:
        """Where it has one of OpenAI's endpoints that hold no conversation (``/images/generations``)."""
        return path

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
        if protocol == "generate":
            return self.adapt_generate(body)
        return body

    def ask_for_usage(self, protocol: Protocol, body: dict[str, Any]) -> dict[str, Any]:
        """Streams of Chat Completions count tokens only on request."""
        if protocol == "chat" and body.get("stream") is True:
            return body | {"stream_options": {**mapping(body.get("stream_options")), "include_usage": True}}
        return body

    def reasons_back(self, model: str) -> bool:
        """``keeps_reasoning`` for one model, where a service has models of several makers."""
        return self.keeps_reasoning

    def adapt_chat(self, body: dict[str, Any]) -> dict[str, Any]:
        """Leaves out what a service that knows only the basics would refuse."""
        wanted = body.pop("reasoning_effort", None)
        if wanted is not None and self.efforts:
            body["reasoning_effort"] = nearest(wanted, self.efforts)
        for message in body["messages"]:
            if not self.reasons_back(body["model"]):
                message.pop("reasoning_content", None)
            elif message.get("tool_calls"):  # the place has to be there, even where it was lost on the way
                message.setdefault("reasoning_content", "")
        if not self.keeps_call_extras:
            for call in (call for message in body["messages"] for call in message.get("tool_calls") or ()):
                call.pop("extra_content", None)
        return body

    def adapt_generate(self, body: dict[str, Any]) -> dict[str, Any]:
        """A service that does not know the setting for thinking, or not this level, refuses the request."""
        config = body.get("generationConfig") or {}
        if (thinking := config.get("thinkingConfig")) and self.efforts:
            level = effort(thinking["thinkingLevel"].lower()) or "medium"
            thinking["thinkingLevel"] = nearest(level, self.efforts).upper()
        else:
            config.pop("thinkingConfig", None)
        return body

    # -------------------------------------------------------------- answers

    def read_usage(self, protocol: Protocol, usage: dict[str, Any]) -> TokenCount | None:
        """The vendor's usage object in our classes. ``None`` when its numbers are missing."""
        read = {
            "chat": chat_usage,
            "responses": responses_usage,
            "messages": messages_usage,
            "generate": generate_usage,
        }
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
        if protocol == "generate":
            return f"{address}{MODELS}?pageSize=1000"
        return f"{address}/v1/models?limit=1000" if protocol == "messages" else f"{address}/models"

    def models_headers(self, key: str) -> dict[str, str]:
        return self.headers(next(iter(self.addresses)), key, {})

    def ways_to_list(self, key: str) -> list[dict[str, str]]:
        """The headers to ask for the list with, one after the other for as long as the key is refused. Where
        the key goes depends on the protocol, and where that can be chosen (``formats``), whoever has chosen
        the wrong one still has a good key."""
        ways = [self.models_headers(key), *(self.headers(chosen, key, {}) for chosen in self.formats({}))]
        return [way for number, way in enumerate(ways) if way not in ways[:number]]

    def read_models(self, data: Any) -> list[Model]:
        """The models a list names, without those that do not hold conversations."""
        return [Model(id, self.name_of(id)) for id, (talks, _) in self._listed(data) if talks]

    def read_others(self, data: Any) -> list[Model]:
        """The rest of the same list: nobody chooses them for a conversation, but the endpoints for speech,
        pictures and embeddings ask for them by name."""
        return [
            Model(id, self.name_of(id), False, makes)
            for id, (talks, makes) in self._listed(data)
            if not talks
        ]

    def _listed(self, data: Any) -> list[tuple[str, tuple[bool, Kind | None]]]:
        """Every model of a list, whether it holds conversations, and what it makes if not. Google's kind of
        list has another name for everything, and says of each model what it can be asked; OpenRouter's says
        what comes out of it."""
        found: dict[str, tuple[bool, Kind | None]] = {}
        listed = (data.get("data") or data.get("models")) if isinstance(data, dict) else data
        for item in items(listed):
            if not (id := text(item.get("id")) or text(item.get("name"))):
                continue
            made = mapping(item.get("architecture")).get("output_modalities")
            if isinstance(made, list) and made:
                found[id] = "text" in made, next((kind for kind in KINDS if kind in made), None)
                continue
            asked, makes = item.get("supportedGenerationMethods"), self.makes(id)
            can = not isinstance(asked, list) or "generateContent" in asked
            found[id] = can and makes is None and self.converses(id), makes
        return sorted(found.items())

    def name_of(self, id: str) -> str:
        return id

    def converses(self, id: str) -> bool:
        """Lists also name models for speech, pictures, embeddings and the like."""
        return not _NOT_FOR_TALKING.search(id)

    def makes(self, id: str) -> Kind | None:
        """What a model is for that holds no conversation. Only what the service answers in the way of
        OpenAI, which is how it is asked."""
        if "chat" not in self.addresses:
            return None
        return next((kind for words, kind in _KINDS if words.search(id)), None)


def with_version(base_url: str, protocol: Protocol) -> str:
    """An address as people paste it: with or without ``/v1``, sometimes with the whole path."""
    url = _pasted(base_url)
    if protocol == "messages":
        return url.removesuffix("/v1")
    if protocol == "generate":
        return url.removesuffix("/v1").removesuffix("/v1beta")
    return url if urlsplit(url).path.strip("/") else f"{url}/v1"


def _pasted(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    for ending in ("/chat/completions", "/responses", "/messages"):
        url = url.removesuffix(ending)
    return re.sub(r"/models/[^/]+:\w+$", "", url)


def nearest(wanted: Effort, known: tuple[Effort, ...]) -> Effort:
    """The level closest to the wanted one, the lower one of two."""
    place = EFFORTS.index(wanted)
    return min(known, key=lambda level: (abs(EFFORTS.index(level) - place), EFFORTS.index(level)))
