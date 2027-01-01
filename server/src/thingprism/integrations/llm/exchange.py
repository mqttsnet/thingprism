"""One request to one account: sent in the vendor's protocol, answered in the client's.

When both are the same protocol the request and the answer are passed on as they are, and only read
along to count tokens and to notice errors. Otherwise they are translated.

An account can be left for another one only as long as the client has received nothing. ``send``
therefore waits for the first piece of the real answer before it returns; everything that goes wrong
before that raises ``UpstreamFailure``, everything after it ends the client's stream with an error.
"""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncIterator, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import httpx2

from thingprism.core.redact import hiding
from thingprism.core.schemas import TokenCount

from .chat import ChatCodec
from .codec import Codec, StreamBroken
from .conversation import Event, Finished, Reply, Request, Started, collect
from .errors import RequestError, UpstreamFailure, connection_failure
from .forms import Part
from .generate import FOLDER, GenerateCodec, bare, place
from .messages import MessagesCodec
from .reading_errors import is_about_model, is_page
from .responses import ResponsesCodec
from .shapes import Protocol, mapping
from .sse import Decoder
from .upstream import Upstream

log = logging.getLogger("thingprism.gateway")

CODECS: dict[Protocol, Codec] = {
    codec.protocol: codec for codec in (ChatCodec(), ResponsesCodec(), MessagesCodec(), GenerateCodec())
}

TIMEOUT = httpx2.Timeout(connect=15.0, read=600.0, write=60.0, pool=15.0)
"""Models may think for minutes without sending anything."""
PATIENCE = 20.0
"""How long to hold back a stream that has begun but says nothing yet. After that the client gets it,
and with it the chance to change accounts is gone: clients give up on a silent connection."""
KEEP_ALIVE = 15.0
LONGEST_ERROR = 64 * 1024
LONGEST_ANSWER = 64 * 1024 * 1024
LONGEST_LIST = 16 * 1024 * 1024
"""Some services list thousands of models with descriptions."""
_ALIVE = b": keep-alive\n\n"  # a comment, which every reader of such streams ignores


@dataclass(frozen=True, slots=True)
class Target:
    """An account as the gateway uses it."""

    vendor: Upstream
    model: str
    """The vendor's own name of the model."""
    key: str = field(default="", repr=False)
    base_url: str | None = None


@dataclass(slots=True)
class Outcome:
    """What became of a request. Complete once the answer has been sent."""

    protocol: Protocol
    """What was spoken with the vendor."""
    response_id: str = ""
    model: str = ""
    usage: dict[str, Any] | None = None
    """The vendor's own usage object."""
    tokens: TokenCount | None = None
    """``None``: the vendor reported none."""
    dropped: tuple[str, ...] = ()
    failure: UpstreamFailure | None = None
    """It went wrong after the client had already received a part."""
    complete: bool = False
    first_output_ms: int | None = None


@dataclass(slots=True)
class Answer:
    outcome: Outcome
    body: dict[str, Any] | None = None
    """The whole answer, or ``None`` for a stream."""
    chunks: AsyncIterator[bytes] | None = field(default=None, repr=False)
    """The stream for the client."""
    stream: "_Stream | None" = field(default=None, repr=False)

    async def read_on(self, seconds: float) -> None:
        """The client has left. Read a little further for the vendor's count, which comes last: whoever
        leaves just before it has had the answer. What takes longer is not known, and is not guessed."""
        if self.stream is not None:
            await self.stream.read_on(seconds)

    async def aclose(self) -> None:
        """Let go of the connection to the vendor, however far the client has read. May be called
        twice."""
        if self.stream is not None:
            await self.stream.close()


@dataclass(slots=True)
class MediaAnswer:
    """The whole answer of anything that is no conversation (embeddings, images, audio, a count)."""

    outcome: Outcome
    content: bytes = field(repr=False)
    media_type: str = "application/json"


async def send_endpoint(
    client: httpx2.AsyncClient,
    target: Target,
    path: str,
    *,
    body: dict[str, Any] | list[Part],
    headers: Mapping[str, str] | None = None,
) -> MediaAnswer:
    """Forward an OpenAI-compatible endpoint (``/embeddings``, ``/images/generations``, ``/audio/...``)
    to an API-key account, parsing vendor-reported token usage when present. ``body``: JSON, or a form."""
    given = {k: v for k, v in (headers or {}).items() if v.isascii() and v.isprintable()}
    vendor = target.vendor
    if "chat" not in vendor.addresses:  # it speaks another language, which has no such endpoints
        raise UpstreamFailure("model_not_found")
    url = vendor.address("chat", target.base_url) + vendor.endpoint(path)
    req_headers = dict(vendor.headers("chat", target.key, given))
    if isinstance(body, dict):
        sent = {**body, "model": target.model}
        built = client.build_request("POST", url, json=sent, headers=req_headers, timeout=TIMEOUT)
    else:
        parts = [replace(p, content=target.model.encode()) if p.name == "model" else p for p in body]
        files = [(p.name, (p.file_name, p.content, p.media_type)) for p in parts]
        built = client.build_request("POST", url, files=files, headers=req_headers, timeout=TIMEOUT)
    raw, media_type = await _in_one_piece(client, target, built)
    outcome = Outcome("chat", model=target.model, complete=True)
    for said in _said(raw, media_type.lower()):
        if isinstance(said.get("model"), str) and said["model"]:
            outcome.model = said["model"]
        usage = said.get("usage")
        if isinstance(usage, Mapping):
            outcome.usage = dict(usage)
            outcome.tokens = _media_tokens(usage)
    return MediaAnswer(outcome=outcome, content=raw, media_type=media_type)


async def count_tokens(client: httpx2.AsyncClient, target: Target, body: dict[str, Any]) -> MediaAnswer:
    """How long a conversation is, as the vendor itself counts it. Only services that speak ``generate``
    are asked: the others have no such question, or count something else."""
    vendor = target.vendor
    if "generate" not in vendor.addresses:
        raise UpstreamFailure("model_not_found")
    codec = CODECS["generate"]
    sent = {name: value for name, value in codec.clean(body).items() if name not in ("model", "stream")}
    for name in ("generateContentRequest", "generate_content_request"):
        if isinstance(whole := sent.get(name), dict):  # it names the model once more
            sent[name] = codec.clean(whole) | {"model": FOLDER + bare(target.model)}
    built = client.build_request(
        "POST",
        vendor.address("generate", target.base_url) + place(target.model, "countTokens"),
        json=sent,
        headers=vendor.headers("generate", target.key, {}),
        timeout=TIMEOUT,
    )
    raw, media_type = await _in_one_piece(client, target, built)
    return MediaAnswer(Outcome("generate", model=target.model, complete=True), raw, media_type)


async def _in_one_piece(
    client: httpx2.AsyncClient, target: Target, request: httpx2.Request
) -> tuple[bytes, str]:
    try:
        response = await client.send(request, stream=True, follow_redirects=False)
    except Exception as exc:
        raise connection_failure(exc) from None
    try:
        if response.status_code >= 300:
            raise failure(target, response.status_code, response.headers, await _beginning(response))
        raw = await _whole(response, LONGEST_ANSWER)
    except (httpx2.HTTPError, OSError) as exc:
        raise connection_failure(exc) from None
    finally:
        await response.aclose()
    return raw, response.headers.get("content-type") or "application/json"


def _said(raw: bytes, media_type: str) -> list[dict[str, Any]]:
    """What an answer says about itself: in one piece, or, when the application asked for events, in the
    last of them. A picture or a voice says nothing."""
    if "json" in media_type:
        texts = [raw]
    elif media_type.startswith("text/event-stream"):
        texts = [line[5:] for line in raw.splitlines() if line.startswith(b"data:") and b'"usage"' in line]
    else:
        return []
    found = []
    for text in texts:
        with contextlib.suppress(ValueError, RecursionError):
            found.append(json.loads(text))
    return [value for value in found if isinstance(value, dict)]


def _media_tokens(usage: Mapping[str, Any]) -> TokenCount | None:
    """Count vendor-reported tokens for embeddings, image generation, or audio responses."""
    try:
        inp = usage.get("input_tokens")
        if inp is None:
            inp = usage.get("prompt_tokens")
        out = usage.get("output_tokens")
        if out is None:
            out = usage.get("completion_tokens")
        total = usage.get("total_tokens")
        if inp is None and out is None and isinstance(total, int) and total > 0:
            inp = total
        if inp is None and out is None:
            return None
        count = TokenCount.of(input=max(0, int(inp or 0)), output=max(0, int(out or 0)))
        return count if count.total > 0 else None
    except (TypeError, ValueError):
        return None


async def ask(
    client: httpx2.AsyncClient, target: Target, request: Request, protocol: Protocol
) -> tuple[Reply, Outcome]:
    """A question of our own, in one of the vendor's protocols and streamed, as programs would send it.
    Raises ``UpstreamFailure``."""
    vendor, codec, outcome = target.vendor, CODECS[protocol], Outcome(protocol)
    request = replace(request, model=target.model, stream=True)
    sent = codec.write_request(request, reasons_back=vendor.reasons_back(target.model))
    path, body = codec.addressed(vendor.prepare(protocol, sent, request))
    passage, started = _Passage(target, codec, codec, request, outcome), time.monotonic()
    try:
        response = await _post(client, target, protocol, path, body, accept="text/event-stream", given={})
        try:
            if response.status_code >= 300:
                raise failure(target, response.status_code, response.headers, await _beginning(response))
            if not response.headers.get("content-type", "").startswith("text/event-stream"):
                reply, _ = passage.read(await _whole(response, LONGEST_ANSWER))
                return reply, outcome
            stream = _Stream(response, passage, {}, started)
            try:
                return await stream.everything(), outcome
            finally:
                await stream.close()
        finally:
            await response.aclose()
    except UpstreamFailure:
        raise
    except Exception as exc:
        raise connection_failure(exc) from None


async def send(
    client: httpx2.AsyncClient,
    target: Target,
    protocol: Protocol,
    body: dict[str, Any],
    *,
    headers: Mapping[str, str] | None = None,
) -> Answer:
    """Send a client's request to an account. ``client`` leads through the account's proxy.

    Raises ``RequestError`` when the request cannot be carried over, ``UpstreamFailure`` when the
    account did not answer it.
    """
    given = {
        k: v for k, v in (headers or {}).items() if v.isascii() and v.isprintable()
    }  # the rest cannot go out
    usual = target.vendor.protocol(protocol, target.model)
    others: list[Protocol] = [each for each in target.vendor.addresses if each != usual]
    if not others or not target.vendor.supposed:
        return await _send_in(client, target, protocol, usual, body, given)
    about = (target.base_url or "", target.model, usual)
    failed, until = _BREAKS.get(about, (0, 0.0))
    started = time.monotonic()
    if failed < OFTEN or time.monotonic() > until:
        try:
            answer = await _send_in(client, target, protocol, usual, body, given)
        except UpstreamFailure as exc:
            if not _may_be_the_format(exc) or time.monotonic() - started > QUICKLY:
                raise
            first = exc
        else:
            _BREAKS.pop(about, None)
            return answer
    else:
        first = None
    try:
        answer = await _send_in(client, target, protocol, others[0], body, given)
    except (UpstreamFailure, RequestError):
        _BREAKS.pop(about, None)  # then it was not the format, or not everything can be said in the other
        if first is not None:
            raise first from None
        return await _send_in(client, target, protocol, usual, body, given)
    if first is not None:
        if len(_BREAKS) >= 1000:
            _BREAKS.clear()
        _BREAKS[about] = failed + 1, time.monotonic() + INSTEAD
        log.info("a model fails in %s and answers in %s", usual, others[0])
    return answer


_BREAKS: dict[tuple[str, str, Protocol], tuple[int, float]] = {}
"""Address, model and format -> how often in a row it has failed where another format worked at once, and
until when that one is asked first."""
OFTEN = 2
"""Once may be chance: a service that is overloaded for a moment answers the second question as well."""
QUICKLY = 20.0
"""Seconds. Whoever has waited longer for a failure is given to another account, not to a second question."""
INSTEAD = 3600.0
"""Seconds. Something is lost whenever a request is written in another format, so its own is tried again."""


def _may_be_the_format(exc: UpstreamFailure) -> bool:
    """The service broke over it. Refusals have a reason that would be the same in every format."""
    return exc.kind == "upstream_error" and exc.status is not None and exc.status >= 500 and not exc.page


async def _send_in(
    client: httpx2.AsyncClient,
    target: Target,
    protocol: Protocol,
    spoken: Protocol,
    body: dict[str, Any],
    given: Mapping[str, str],
) -> Answer:
    """``protocol``: what the client speaks, ``spoken``: what the service is asked in."""
    vendor = target.vendor
    there, back = CODECS[spoken], vendor.reasons_back(target.model)
    outcome = Outcome(spoken)
    if spoken == protocol:
        request = None
        sent = there.clean({**body, "model": target.model}, reasons_back=back)
    else:
        request = replace(CODECS[protocol].read_request(body), model=target.model)
        outcome.dropped = request.dropped
        sent = there.write_request(request, reasons_back=back)
    sent = vendor.prepare(spoken, sent, request)
    path, given_out = there.addressed(sent)
    passage = _Passage(target, there, CODECS[protocol], request, outcome)

    started = time.monotonic()
    accept = "text/event-stream" if sent.get("stream") else "application/json"
    try:
        response = await _post(client, target, spoken, path, given_out, accept=accept, given=given)
    except Exception as exc:
        raise connection_failure(exc) from None
    stream: _Stream | None = None
    try:
        if response.status_code >= 300:
            raise failure(target, response.status_code, response.headers, await _beginning(response))
        if not response.headers.get("content-type", "").startswith("text/event-stream"):
            return passage.whole(await _whole(response, LONGEST_ANSWER))
        opened = _Stream(response, passage, body, started)
        await opened.begin()
        if body.get("stream") is not True:
            return Answer(outcome, body=await opened.whole())
        stream = opened
        return Answer(outcome, chunks=stream.chunks(), stream=stream)
    except (httpx2.HTTPError, OSError) as exc:
        raise connection_failure(exc) from None
    finally:
        if stream is None:
            await response.aclose()


_BEARER_FIRST: set[str] = set()
"""Addresses that took the key as a bearer token after they had refused it as ``x-api-key``. When this process
begins again, the first request finds it out once more."""


async def _post(
    client: httpx2.AsyncClient,
    target: Target,
    protocol: Protocol,
    path: str,
    body: Any,
    *,
    accept: str,
    given: Mapping[str, str],
) -> httpx2.Response:
    """Some services that speak Messages read the key only where OpenAI has it (Baseten; vLLM with
    ``--api-key``). At an address somebody has typed in, a key that is refused in one place is shown in the
    other, once, to the same address. A vendor's own address says where it wants the key. Never both at once:
    Anthropic asks for one, and some relays refuse two."""
    own, headers = target.base_url, target.vendor.headers(protocol, target.key, given)
    url = target.vendor.address(protocol, own) + path

    async def post(way: Mapping[str, str]) -> httpx2.Response:
        built = client.build_request(
            "POST", url, json=body, headers={"Accept": accept, **way}, timeout=TIMEOUT
        )
        return await client.send(built, stream=True, follow_redirects=False)

    if not own or protocol != "messages" or not headers.get("x-api-key"):
        return await post(headers)
    rest = {name: value for name, value in headers.items() if name != "x-api-key"}
    bearer = rest | {"Authorization": f"Bearer {target.key}"}
    first, second = (bearer, headers) if own in _BEARER_FIRST else (headers, bearer)
    response = await post(first)
    if response.status_code != 401:
        return response
    await response.aclose()
    response = await post(second)
    if response.status_code != 401:  # others may find it out at the same moment
        (_BEARER_FIRST.add if second is bearer else _BEARER_FIRST.discard)(own)
    return response


def failure(target: Target, status: int | None, headers: Mapping[str, str], error: Any) -> UpstreamFailure:
    """What an error of the vendor means, without the account's key: many services quote the key they
    refuse, and not every key looks like one."""
    with hiding(target.key):
        found = target.vendor.failure(status, headers, error)
    found.detail, found.quoted = _without_beginning(found.detail, target.key), True
    found.about_model = found.kind == "forbidden" and is_about_model(found.detail)
    if is_page(error):
        found.page, found.detail = True, ""  # nothing in it is said to a program
    return found


async def _beginning(response: httpx2.Response) -> bytes:
    """As much of an error as anybody needs. Some services send a whole web page, and one that means harm
    sends without end."""
    data = bytearray()
    async for piece in response.aiter_bytes():
        data += piece
        if len(data) >= LONGEST_ERROR:
            break
    return bytes(data[:LONGEST_ERROR])


async def _whole(response: httpx2.Response, most: int) -> bytes:
    data = bytearray()
    async for piece in response.aiter_bytes():
        data += piece
        if len(data) > most:
            raise UpstreamFailure("upstream_error", detail="the answer has no end")
    return bytes(data)


def _without_beginning(words: str, key: str) -> str:
    """Long words are cut off, perhaps in the middle of the key."""
    for length in range(min(len(key), len(words)), 3, -1):
        if words.endswith(key[:length]):
            return words[:-length].rstrip() + "…"
    return words


class _Passage:
    """Turns what the vendor says into what the client reads."""

    def __init__(
        self, target: Target, there: Codec, here: Codec, request: Request | None, outcome: Outcome
    ) -> None:
        self.target = target
        self.there = there
        self.here = here
        self.request = request
        """``None``: both speak the same protocol."""
        self.outcome = outcome

    def count(self, event: Event) -> Event:
        """Notes what the outcome needs and fills in the tokens."""
        match event:
            case Started(id, model):
                self.outcome.response_id, self.outcome.model = id, model
            case Finished(_, usage):
                self.outcome.complete = True
                self.outcome.usage = usage
                self.outcome.tokens = self._tokens(usage)
                return replace(event, tokens=self.outcome.tokens)
        return event

    def _tokens(self, usage: dict[str, Any] | None) -> TokenCount | None:
        if not usage:
            return None
        try:
            return self.target.vendor.read_usage(self.there.protocol, usage)
        except Exception:
            # Counting must never cost the user an answer; without it the count is unknown.
            log.exception("usage could not be read")
            return None

    def whole(self, raw: bytes) -> Answer:
        """An answer in one piece."""
        reply, body = self.read(raw)
        if self.request is not None:
            body = self.here.write_reply(reply, self.request)
        return Answer(self.outcome, body=body)

    def read(self, raw: bytes) -> tuple[Reply, dict[str, Any]]:
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, dict):
            raise UpstreamFailure("upstream_error", detail="the answer is not JSON", page=is_page(raw))
        try:
            reply = collect(map(self.count, self.there.read_reply(body)))
        except StreamBroken as exc:
            raise failure(self.target, None, {}, exc.error) from None
        return reply, body


class _Stream:
    def __init__(
        self, response: httpx2.Response, passage: _Passage, body: dict[str, Any], started: float
    ) -> None:
        self._response = response
        self._passage = passage
        self._started = started
        self._source = response.aiter_bytes()
        self._decoder = Decoder()
        self._reader = passage.there.reader()
        self._writer = passage.here.writer(passage.request or Request("", ()))
        self._verbatim = passage.request is None and body.get("stream") is True
        """The vendor's own events go to the client."""
        self._shows_counts = mapping(body.get("stream_options")).get("include_usage") is True
        self._events: list[Event] = []  # read, not yet written
        self._held: list[bytes] = []  # the same for events that are passed on as they are
        self._pending: asyncio.Future[bytes | None] | None = None
        self._answering = False
        self._over = False

    async def begin(self) -> None:
        """Read until the answer really begins."""
        deadline = time.monotonic() + PATIENCE
        while not self._answering and not self._over:
            chunk = await self._next(max(deadline - time.monotonic(), 0.0))
            if self._pending is not None:
                return  # it is taking its time: let the client see that something happens
            self._take(chunk)

    async def _next(self, seconds: float) -> bytes | None:
        """The next bytes, or ``None`` at the end. When nothing came in time, ``_pending`` is set."""
        if self._pending is None:
            self._pending = asyncio.ensure_future(anext(self._source, None))
        done, _ = await asyncio.wait({self._pending}, timeout=seconds)
        if not done:
            return None
        arrived, self._pending = self._pending, None
        return arrived.result()

    def _take(self, chunk: bytes | None) -> None:
        """Work through some bytes, or through the end. Raises ``UpstreamFailure``."""
        try:
            for event in self._decoder.finish() if chunk is None else self._decoder.feed(chunk):
                self._note(self._reader.feed(event))
                if self._verbatim and (self._shows_counts or not self._passage.there.only_counts(event)):
                    self._held.append(event.encode())
            if chunk is None:
                self._over = True
                self._note(self._reader.finish())
        except StreamBroken as exc:
            raise failure(self._passage.target, None, {}, exc.error) from None
        except ValueError:
            raise UpstreamFailure("upstream_error", detail="the stream is not readable") from None

    def _note(self, events: Iterable[Event]) -> None:
        for event in events:
            event = self._passage.count(event)
            if not isinstance(event, Started) and not self._answering:
                self._answering = True
                self._passage.outcome.first_output_ms = round((time.monotonic() - self._started) * 1000)
            if not self._verbatim:
                self._events.append(event)

    def _written(self) -> Iterator[bytes]:
        held, self._held = self._held, []
        yield from held
        events, self._events = self._events, []
        for event in events:
            if out := self._writer.write(event):
                yield out

    async def whole(self) -> dict[str, Any]:
        """The client wants one piece, but the vendor streams."""
        reply = await self.everything()
        return self._passage.here.write_reply(reply, self._passage.request or Request(reply.model, ()))

    async def everything(self) -> Reply:
        while not self._over:
            chunk = await self._next(KEEP_ALIVE)
            if self._pending is None:
                self._take(chunk)
        return collect(self._events)

    async def chunks(self) -> AsyncIterator[bytes]:
        outcome = self._passage.outcome
        try:
            while True:
                for out in self._written():
                    yield out
                if self._over:
                    await self.close()
                    return
                chunk = await self._next(KEEP_ALIVE)
                if self._pending is not None:
                    yield _ALIVE
                else:
                    self._take(chunk)
        except UpstreamFailure as exc:
            outcome.failure = exc
        except (httpx2.HTTPError, OSError) as exc:
            outcome.failure = connection_failure(exc)
        # When the client leaves, the connection stays: its owner may want the count (``Answer.read_on``),
        # and closes it.
        await self.close()
        for out in self._written():
            yield out
        yield self._writer.fail(outcome.failure.text, outcome.failure.kind)

    async def read_on(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        with contextlib.suppress(UpstreamFailure, httpx2.HTTPError, OSError):
            while not self._over and (left := deadline - time.monotonic()) > 0:
                chunk = await self._next(left)
                if self._pending is not None:
                    return
                self._take(chunk)
                self._held.clear()
                self._events.clear()

    async def close(self) -> None:
        pending, self._pending = self._pending, None
        if pending is not None:
            pending.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await pending
        await self._response.aclose()


async def list_models(client: httpx2.AsyncClient, target: Target) -> Any:
    """The vendor's list of models, as ``Upstream.read_models`` takes it. Raises ``UpstreamFailure``."""
    refused: UpstreamFailure | None = None
    for headers in target.vendor.ways_to_list(target.key):
        try:
            return await _list_with(client, target, headers)
        except UpstreamFailure as exc:
            if exc.kind != "unauthorized":
                raise
            refused = refused or exc
    raise refused or UpstreamFailure("unauthorized")


async def _list_with(client: httpx2.AsyncClient, target: Target, headers: dict[str, str]) -> Any:
    vendor = target.vendor
    try:
        async with client.stream(
            "GET",
            vendor.models_url(target.base_url),
            headers=headers,
            timeout=30.0,
            follow_redirects=False,
        ) as response:
            if response.status_code >= 300:
                raise failure(target, response.status_code, response.headers, await _beginning(response))
            raw = await _whole(response, LONGEST_LIST)
    except UpstreamFailure:
        raise
    except Exception as exc:
        raise connection_failure(exc) from None
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        raise failure(target, None, {}, raw[:LONGEST_ERROR]) from None
