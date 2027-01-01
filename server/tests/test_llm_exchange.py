"""When a service fails: before the client got anything (then another account may answer) and after."""

import asyncio
import json
import logging
import time
from typing import Any

import httpx2
import pytest

from thingprism.core.reasons import reason
from thingprism.integrations.llm import InvalidBaseURL, check_key, exchange, normalize_base_url
from thingprism.integrations.llm.errors import FailureKind, UpstreamFailure
from thingprism.integrations.llm.exchange import Answer, Target, list_models, send
from thingprism.integrations.llm.reading_errors import classify, error_words, retry_after
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.upstream import Upstream, nearest, with_version
from thingprism.integrations.providers.custom.gateway import GATEWAY as CUSTOM

from .llm_fakes import (
    CHAT_USAGE,
    FakeService,
    Script,
    chat_stream,
    messages_stream,
    read_stream,
    responses_stream,
)  # fmt: skip

KEY = "sk-canary-0123456789abcdef"


class Service(Upstream):
    def __init__(self, protocol: Protocol = "chat") -> None:
        self.addresses = {protocol: "https://service.test/v1"}


def _body(stream: bool = True) -> dict[str, Any]:
    return {"model": "m", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 9, "stream": stream}


def _send(
    script: Script, *, client: Protocol = "chat", upstream: Protocol = "chat", stream: bool = True
) -> tuple[FakeService, Answer, bytes]:
    async def run() -> tuple[FakeService, Answer, bytes]:
        service = FakeService([script])
        async with service.client() as http:
            answer = await send(http, Target(Service(upstream), "real", KEY), client, _body(stream))
            raw = b""
            if answer.chunks is not None:
                raw = b"".join([chunk async for chunk in answer.chunks])
            return service, answer, raw

    return asyncio.run(run())


def _fails(script: Script, **options: Any) -> UpstreamFailure:
    with pytest.raises(UpstreamFailure) as caught:
        _send(script, **options)
    return caught.value


# ------------------------------------------------------------------ before the client got anything


@pytest.mark.parametrize(
    ("status", "body", "kind"),
    [
        (401, {"error": {"message": f"Incorrect API key provided: {KEY}"}}, "unauthorized"),
        (402, {"error": {"message": "Insufficient Balance"}}, "quota_exhausted"),
        (403, {"error": {"message": "Country, region, or territory not supported"}}, "forbidden"),
        (404, {"error": {"code": "model_not_found"}}, "model_not_found"),
        (413, "too big", "too_long"),
        (429, {"error": {"message": "Rate limit reached for requests"}}, "rate_limited"),
        (429, {"error": {"code": "insufficient_quota"}}, "quota_exhausted"),
        (429, {"error": {"message": "Too many concurrent requests"}}, "too_many_parallel"),
        (400, {"error": {"code": "context_length_exceeded"}}, "too_long"),
        (400, {"error": {"message": "prompt is too long: 210000 tokens > 200000 maximum"}}, "too_long"),
        (400, {"error": {"message": "API key not valid. Please pass a valid API key."}}, "unauthorized"),
        (400, {"error": {"message": "Your credit balance is too low"}}, "quota_exhausted"),
        (400, {"error": {"message": "The model `x` does not exist"}}, "model_not_found"),
        (400, {"error": {"message": "temperature must be below 2"}}, "bad_request"),
        (422, {"detail": [{"msg": "field required"}]}, "bad_request"),
        (500, "<html>", "upstream_error"),
        (503, {"error": {"message": "overloaded"}}, "upstream_error"),
        (529, {"error": {"type": "overloaded_error"}}, "upstream_error"),
        (302, "", "upstream_error"),
    ],
)
def test_refusals_are_told_apart(status: int, body: Any, kind: FailureKind) -> None:
    failure = _fails(Script(body=body, status=status))
    assert failure.kind == kind and failure.status == status and failure.text
    assert KEY not in failure.detail and KEY not in repr(failure)
    switches = kind not in ("too_long", "model_not_found", "bad_request", "content_refused")
    assert failure.switches is switches


def test_the_waiting_time_is_taken_from_the_answer() -> None:
    assert _fails(Script(body={}, status=429, headers={"retry-after": "7"})).retry_after == 7
    assert retry_after({"retry-after-ms": "1500", "retry-after": "9"}) == 1.5
    assert retry_after({"retry-after": "Fri, 01 Jan 1999 00:00:00 GMT"}) == 0
    assert (retry_after({"retry-after": "Fri, 01 Jan 2100 00:00:00 GMT"}) or 0) > 3000
    assert retry_after({}) is None and retry_after({"retry-after": "soon"}) is None


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (httpx2.ConnectError("refused"), "upstream_error"),
        (httpx2.ConnectTimeout("slow"), "upstream_error"),
        (httpx2.ReadTimeout("silent"), "upstream_error"),
        (httpx2.ProxyError("502 Bad Gateway"), "proxy_down"),
    ],
)
def test_no_answer_at_all(error: Exception, kind: FailureKind) -> None:
    assert _fails(Script(error=error)).kind == kind


@pytest.mark.parametrize("client", ["chat", "messages"])
@pytest.mark.parametrize(
    ("events", "kind"),
    [
        (["data: {}\n\n"], "upstream_error"),  # ends without having said anything
        ([{"error": {"message": "Rate limit reached", "code": "rate_limit_exceeded"}}], "rate_limited"),
        ([{"error": "server exploded"}], "upstream_error"),
        ([chat_stream({"content": ""})[0], httpx2.ReadError("reset")], "upstream_error"),
    ],
)
def test_a_stream_that_breaks_before_it_says_anything_can_be_replaced(
    client: Protocol, events: list[Any], kind: FailureKind
) -> None:
    failure = _fails(Script(events), client=client)
    assert failure.kind == kind and failure.switches


@pytest.mark.parametrize("body", ["<html>", "[]", "{}", '{"error": {"message": "busy"}}', '{"choices": []}'])
def test_answers_that_are_none(body: str) -> None:
    for client in ("chat", "messages"):
        assert _fails(Script(body=body), stream=False, client=client).switches


# ------------------------------------------------------------------ after it


@pytest.mark.parametrize("client", ["chat", "messages"])
def test_once_something_was_said_the_stream_ends_with_an_error(client: Protocol) -> None:
    begun = chat_stream({"content": "Hello"})[:1]
    for rest in ([], [httpx2.ReadError("reset")], [{"error": {"message": f"boom {KEY}"}}]):
        _, answer, raw = _send(Script([*begun, *rest]), client=client)
        assert answer.outcome.failure and answer.outcome.failure.kind == "upstream_error"
        assert not answer.outcome.complete and answer.outcome.tokens is None
        events = read_stream(raw)
        assert "Hello" in raw.decode() and KEY not in raw.decode()
        assert "error" in events[-1][1] and "模型服务暂时不可用" in raw.decode()


def test_a_responses_client_hears_that_it_failed() -> None:
    script = Script(chat_stream({"content": "Hello"})[:1])

    async def run() -> bytes:
        service = FakeService([script])
        async with service.client() as http:
            body = {"model": "m", "input": "hi", "stream": True}
            answer = await send(http, Target(Service(), "real", KEY), "responses", body)
            assert answer.chunks is not None
            return b"".join([chunk async for chunk in answer.chunks])

    name, last = read_stream(asyncio.run(run()))[-1]
    assert name == "response.failed" and last["response"]["error"]["code"] == "upstream_error"


def test_a_client_that_leaves_frees_the_connection() -> None:
    async def run() -> None:
        events = [*chat_stream({"content": "a"})[:1], 60, *chat_stream({"content": "b"})]
        service = FakeService([Script(events)])
        async with service.client() as http:
            answer = await send(http, Target(Service(), "real", KEY), "chat", _body())
            assert answer.chunks is not None
            assert b'"a"' in await anext(answer.chunks)
            await answer.aclose()
            await answer.aclose()
            assert service.streams[0].closed
            # Never read at all: closing is enough as well.
            service.scripts.append(Script(chat_stream({"content": "a"})))
            answer = await send(http, Target(Service(), "real", KEY), "chat", _body())
            await answer.aclose()
            assert service.streams[1].closed

    asyncio.run(asyncio.wait_for(run(), 5))


def test_a_silent_service_is_shown_as_alive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exchange, "PATIENCE", 0.05)
    monkeypatch.setattr(exchange, "KEEP_ALIVE", 0.05)
    first, *rest = chat_stream({"role": "assistant", "content": ""}, {"content": "at last"})
    started = time.monotonic()
    _, answer, raw = _send(Script([first, 0.3, *rest]))
    assert raw.count(b": keep-alive\n\n") >= 2 and b"at last" in raw and answer.outcome.complete
    assert time.monotonic() - started < 3
    # A steady trickle that says nothing does not hold the stream back for ever either.
    trickle: list[Any] = [part for _ in range(20) for part in (first, 0.02)]
    _, answer, raw = _send(Script([*trickle, *rest]), client="messages")
    assert b"at last" in raw and answer.outcome.complete


def test_counting_never_costs_an_answer(caplog: pytest.LogCaptureFixture) -> None:
    class Broken(Service):
        def read_usage(self, protocol: Protocol, usage: dict[str, Any]) -> Any:
            raise KeyError("oops")

    async def run() -> Answer:
        service = FakeService([Script(chat_stream({"content": "ok"}, usage=CHAT_USAGE))])
        async with service.client() as http:
            return await send(http, Target(Broken(), "real", KEY), "messages", _body(stream=False))

    answer = asyncio.run(run())
    assert answer.body and answer.body["content"][0]["text"] == "ok"
    assert answer.outcome.tokens is None and answer.outcome.usage == CHAT_USAGE and "usage" in caplog.text


# ------------------------------------------------------------------ passing on


def test_the_same_protocol_is_passed_on_untouched() -> None:
    events = messages_stream({"type": "text", "text": "Hi"})
    odd = ("new_event", {"type": "new_event", "future": True})
    body = {
        "model": "alias",
        "max_tokens": 5,
        "stream": True,
        "messages": [{"role": "user", "content": [{"type": "text", "text": "x", "cache_control": {"a": 1}}]}],
        "future_field": {"kept": True},
    }

    async def run() -> tuple[FakeService, Answer, bytes]:
        service = FakeService([Script([*events[:2], odd, *events[2:]])])
        async with service.client() as http:
            headers = {"anthropic-beta": "new-thing", "authorization": "Bearer tp-app", "cookie": "x=1"}
            target = Target(Service("messages"), "claude-real", KEY)
            answer = await send(http, target, "messages", body, headers=headers)
            assert answer.chunks is not None
            return service, answer, b"".join([chunk async for chunk in answer.chunks])

    service, answer, raw = asyncio.run(run())
    assert service.bodies[0] == body | {"model": "claude-real"}
    sent = service.requests[0].headers
    assert sent["anthropic-beta"] == "new-thing" and sent["x-api-key"] == KEY
    assert "cookie" not in sent and "tp-app" not in str(sent)  # what the client signs in with stays here
    assert [data["type"] for _, data in read_stream(raw)][2] == "new_event"
    assert answer.outcome.tokens and answer.outcome.tokens.total == 120


def test_reasoning_sealed_for_another_service_stays_out() -> None:
    history = [
        {"role": "user", "content": "x"},
        {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "a", "signature": "tp-seal:responses:Z"},
                {"type": "thinking", "thinking": "b", "signature": ""},
                {"type": "thinking", "thinking": "c", "signature": "GOOD"},
                {"type": "text", "text": "t"},
            ],
        },
        {"role": "assistant", "content": [{"type": "thinking", "thinking": "b", "signature": ""}]},
        {"role": "user", "content": "y"},
    ]
    cleaned = exchange.CODECS["messages"].clean({"messages": history})["messages"]
    assert [block.get("thinking") for block in cleaned[1]["content"]] == ["c", None]
    assert [message["role"] for message in cleaned] == ["user", "assistant", "user"]
    assert len(history) == 4  # the client's own request is left alone


def test_nothing_secret_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    _send(Script(chat_stream({"content": "geheim"})))
    _fails(Script(body={"error": {"message": f"bad key {KEY}"}}, status=401))
    assert KEY not in caplog.text and "geheim" not in caplog.text
    assert KEY not in repr(Target(Service(), "m", KEY))


# ------------------------------------------------------------------ small parts


def test_models_are_listed() -> None:
    async def run(script: Script) -> Any:
        service = FakeService([script])
        async with service.client() as http:
            return service, await list_models(http, Target(Service(), "", KEY))

    listed = {"data": [{"id": "b-chat"}, {"id": "a-chat"}, {"id": "text-embedding-3"}, {"id": 5}, "x"]}
    service, data = asyncio.run(run(Script(body=listed)))
    assert str(service.requests[0].url) == "https://service.test/v1/models"
    assert [model.id for model in Service().read_models(data)] == ["a-chat", "b-chat"]
    assert Service().read_models(None) == [] and Service().read_models([{"id": "m"}])[0].name == "m"
    for script, kind in (
        (Script(body={}, status=401), "unauthorized"),
        (Script(body="<html>"), "upstream_error"),
    ):
        with pytest.raises(UpstreamFailure) as caught:
            asyncio.run(run(script))
        assert caught.value.kind == kind


def test_what_a_model_makes_is_told_by_its_name() -> None:
    for kind, names in {
        "embeddings": ["text-embedding-3-small", "BAAI/bge-m3", "gte-large-zh", "voyage-3"],
        "image": [
            "gpt-image-1",
            "dall-e-3",
            "black-forest-labs/FLUX.1-dev",
            "doubao-seedream-4-0",
            "cogview-4",
        ],
        "speech": ["gpt-4o-mini-tts", "tts-1", "FunAudioLLM/CosyVoice2-0.5B"],
        "transcription": ["whisper-1", "gpt-4o-transcribe", "FunAudioLLM/SenseVoiceSmall", "qwen3-asr"],
        None: ["bge-reranker-v2-m3", "omni-moderation-latest", "gpt-realtime", "gpt-5.5", "deepseek-chat"],
    }.items():
        assert {name: Service().makes(name) for name in names} == dict.fromkeys(names, kind)
    assert Service("messages").makes("text-embedding-3-small") is None, "it has no such endpoint"
    listed = [{"id": "BAAI/bge-m3"}, {"id": "claude-instant"}, {"id": "deepseek-chat"}]
    assert [model.id for model in Service().read_models(listed)] == ["claude-instant", "deepseek-chat"]


class Door:
    """A service with Anthropic's format that reads the key only in ``place``, and says nothing else of it."""

    def __init__(self, place: str, key: str = KEY) -> None:
        self.place, self.key, self.shown = place, key, list[str]()

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        places = {"x-api-key": request.headers.get("x-api-key")}
        places["bearer"] = request.headers.get("authorization", "").removeprefix("Bearer ") or None
        self.shown.append("+".join(name for name, key in places.items() if key))
        if places[self.place] != self.key:
            return httpx2.Response(401, json={"error": {"message": "Unauthorized"}})
        text = [{"type": "text", "text": "pong"}]
        usage = {"input_tokens": 1, "output_tokens": 1}
        return httpx2.Response(
            200, json={"type": "message", "role": "assistant", "content": text, "usage": usage}
        )

    def asked(self, base_url: str | None, *, key: str = KEY, times: int = 1) -> list[str]:
        async def run() -> None:
            async with httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle)) as http:
                for _ in range(times):
                    await send(
                        http, Target(Service("messages"), "m", key, base_url), "messages", _body(False)
                    )

        self.shown.clear()
        try:
            asyncio.run(run())
        except UpstreamFailure as exc:
            self.shown.append(exc.kind)
        return self.shown


@pytest.fixture(autouse=True)
def nothing_found_out() -> None:
    exchange._BEARER_FIRST.clear()
    exchange._BREAKS.clear()


def test_a_service_that_reads_the_key_only_as_a_bearer_token() -> None:
    """Baseten, and vLLM with ``--api-key``: both have the format of Anthropic, and refuse its header."""
    door, own = Door("bearer"), "https://own.test/v1"
    assert door.asked(own, times=3) == ["x-api-key", "bearer", "bearer", "bearer"], "found out once"
    door.place = "x-api-key"
    assert door.asked(own, times=2) == ["bearer", "x-api-key", "x-api-key"], "it may change its mind"
    assert door.asked("https://other.test/v1") == ["x-api-key"]


def test_two_that_find_it_out_at_the_same_moment_both_remember_it() -> None:
    door, own = Door("bearer"), "https://own.test/v1"

    async def handle(request: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(0.01)
        return door.handle(request)

    async def run() -> None:
        target = Target(Service("messages"), "m", KEY, own)
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handle)) as http:
            await asyncio.gather(*(send(http, target, "messages", _body(False)) for _ in range(2)))

    asyncio.run(run())
    assert door.shown == ["x-api-key", "x-api-key", "bearer", "bearer"]
    assert door.asked(own) == ["bearer"]


class Breaks:
    """A relay whose Responses breaks over one model, where its Chat answers."""

    def __init__(self) -> None:
        self.broken = {"/v1/responses": 502}
        self.asked: list[str] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        self.asked.append(path.rpartition("/")[2])
        if status := self.broken.get(path):
            return FakeService([Script(body={"error": {"message": "broke"}}, status=status)]).handle(request)
        answer = responses_stream() if path.endswith("responses") else chat_stream({"content": "ok"})
        return FakeService([Script(answer)]).handle(request)

    def ask(self, *, vendor: Upstream | None = None, model: str = "m", times: int = 1) -> list[str]:
        """What was asked, and how it ended."""
        self.asked.clear()
        target = Target(vendor or CUSTOM.configured({"speaks": "auto"}), model, KEY, "https://own.test/v1")

        async def run() -> None:
            async with httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle)) as http:
                for _ in range(times):
                    answer = await send(
                        http, target, "responses", {"model": "m", "input": "hi", "stream": False}
                    )
                    assert answer.body is not None and answer.body["object"] == "response"

        try:
            asyncio.run(run())
        except UpstreamFailure as exc:
            self.asked.append(f"{exc.kind} {exc.status}")
        return list(self.asked)


def test_a_model_that_fails_in_one_format_is_asked_in_another(monkeypatch: pytest.MonkeyPatch) -> None:
    relay, both = Breaks(), ["responses", "completions"]
    assert relay.ask(times=2) == both * 2, "once may be chance"
    assert relay.ask(times=2) == ["completions"] * 2, "then it is known for a while"
    assert relay.ask(model="other") == both, "and only of this model"
    monkeypatch.setattr(exchange, "INSTEAD", -1.0)
    relay.ask(model="third", times=2)
    relay.broken.clear()
    assert relay.ask(model="third", times=2) == ["responses"] * 2, "its own format is tried again"


def test_when_the_other_format_fails_as_well_its_own_is_asked_again() -> None:
    relay = Breaks()
    relay.ask(times=2)
    relay.broken = {"/v1/chat/completions": 503}
    assert relay.ask(times=2) == ["completions", "responses", "responses"], "what was learned is forgotten"


def test_another_format_is_no_way_around_a_refusal() -> None:
    relay = Breaks()
    for status, kind in ((429, "rate_limited"), (401, "unauthorized"), (400, "bad_request")):
        relay.broken["/v1/responses"] = status
        assert relay.ask() == ["responses", f"{kind} {status}"]
    # Where nothing works it is the service, and another account may do better. The first failure is told.
    relay.broken = {"/v1/responses": 502, "/v1/chat/completions": 503}
    assert relay.ask(times=2) == ["responses", "completions", "upstream_error 502"]
    assert relay.ask() == ["responses", "completions", "upstream_error 502"], "nothing was learned from it"

    class Known(Upstream):  # its maker says what it speaks
        addresses = {"responses": "https://own.test/v1", "chat": "https://own.test/v1"}  # noqa: RUF012

    assert relay.ask(vendor=Known()) == ["responses", "upstream_error 502"]


def test_the_key_is_shown_in_the_other_place_only_where_that_can_help() -> None:
    assert Door("bearer").asked(None) == ["x-api-key", "unauthorized"], "a vendor's own address says where"
    door, own = Door("bearer"), "https://own.test/v1"
    assert door.asked(own, key="sk-wrong") == ["x-api-key", "bearer", "unauthorized"]
    assert door.asked(own) == ["x-api-key", "bearer"], "a wrong key has shown nothing about the place"


def test_a_key_is_looked_for_where_another_format_has_it() -> None:
    """Of a service somebody has typed in, only they know the format, and they may be wrong."""
    seen: list[httpx2.Request] = []

    def only_bearer(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        good = request.headers.get("authorization") == f"Bearer {KEY}"
        return httpx2.Response(200, json={"data": [{"id": "m"}]}) if good else httpx2.Response(401, json={})

    transport = httpx2.MockTransport(only_bearer)
    ask = lambda speaks, key: check_key(  # noqa: E731
        CUSTOM, "https://relay.test/v1", key, None, options={"speaks": speaks}, transport=transport
    )
    assert ask("chat", KEY) is None and len(seen) == 1
    assert ask("messages", KEY) is None and "authorization" not in seen[1].headers, "its own way first"
    refused = ask("messages", "another")
    assert refused is not None and refused.kind == "unauthorized"
    assert {request.url.host for request in seen} == {"relay.test"}


def test_a_key_is_tried_with_the_free_list_of_models() -> None:
    def ask(script: Script, protocol: Protocol = "chat") -> tuple[UpstreamFailure | None, FakeService]:
        service = FakeService([script])
        transport = httpx2.MockTransport(service.handle)
        return check_key(Service(protocol), None, KEY, None, transport=transport), service

    some = {"data": [{"id": "m"}]}
    failure, service = ask(Script(body=some))
    assert failure is None and service.requests[0].method == "GET"
    failure, service = ask(Script(body=some), "messages")
    assert failure is None and service.requests[0].headers["x-api-key"] == KEY
    page = Script(body="<!doctype html><html></html>")
    for script, wrong in (
        (Script(body="", status=404), False),
        (Script(body={"data": []}), False),
        (page, True),
    ):
        failure, _ = ask(script)  # no list, which says nothing about the key
        assert failure is not None and failure.no_list and failure.page is wrong
    for script, kind in (
        (Script(body={"error": {"message": KEY}}, status=401), "unauthorized"),
        (Script(body={}, status=503), "upstream_error"),
        (Script(error=httpx2.ConnectError("x")), "upstream_error"),
        (Script(error=httpx2.ProxyError("x")), "proxy_down"),
    ):
        failure, _ = ask(script)
        assert failure and failure.kind == kind and reason(failure.reason_code).text == failure.text


def test_addresses_a_user_may_enter() -> None:
    for good in (
        "https://api.example.com/v1",
        " https://api.example.com/v1/ ",
        "http://127.0.0.1:11434/v1",
        "http://ollama:11434",
        "http://nas.local/v1",
        "http://192.168.1.5:1234",
    ):
        assert normalize_base_url(good) == good.strip().rstrip("/")
    for bad in (
        "api.example.com",
        "ftp://api.example.com",
        "https://",
        "https://u:p@api.example.com",
        "https://api.example.com/v1?key=1",
        "https://api.example.com/#x",
        "https://api.example.com:0",
        "https://api.example.com:abc",
        "https://api example.com",
        "https://例子.test",
    ):
        with pytest.raises(InvalidBaseURL, match="完整的服务地址"):
            normalize_base_url(bad)
    with pytest.raises(InvalidBaseURL, match="HTTPS"):
        normalize_base_url("http://api.example.com/v1")


@pytest.mark.parametrize(
    ("pasted", "protocol", "address"),
    [
        ("https://relay.test", "chat", "https://relay.test/v1"),
        ("https://relay.test/v1/", "chat", "https://relay.test/v1"),
        ("https://relay.test/v1/chat/completions", "chat", "https://relay.test/v1"),
        ("https://relay.test/api/v4", "chat", "https://relay.test/api/v4"),
        ("https://relay.test/v1/messages", "messages", "https://relay.test"),
        ("https://relay.test/anthropic", "messages", "https://relay.test/anthropic"),
        ("https://relay.test/v1/responses", "responses", "https://relay.test/v1"),
    ],
)
def test_pasted_addresses(pasted: str, protocol: Protocol, address: str) -> None:
    assert with_version(pasted, protocol) == address


def test_levels_of_thinking_are_rounded() -> None:
    assert nearest("xhigh", ("low", "high", "max")) == "high"
    assert nearest("medium", ("low", "high")) == "low" and nearest("none", ("low", "high")) == "low"


def test_words_of_errors() -> None:
    assert error_words(json.dumps([{"error": {"code": 400, "message": "m", "status": "S"}}])) == "400 S m"
    assert error_words({"base_resp": {"status_code": 1}}) == "" and error_words("") == ""
    assert classify(None, "overloaded_error") == "upstream_error"
    assert classify(None, "invalid_request_error something") == "bad_request"
