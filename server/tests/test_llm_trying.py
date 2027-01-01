"""Trying a key: one sentence that says what is wrong, and what helps."""

import asyncio
import json
import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx2
import pytest

from thingprism.core.trace import hint_for
from thingprism.integrations.llm import trying
from thingprism.integrations.llm.errors import connection_failure
from thingprism.integrations.llm.exchange import Outcome, Target
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.trying import Found, cheapest, try_out, what_is_wrong
from thingprism.integrations.llm.upstream import Upstream
from thingprism.integrations.providers.custom.gateway import GATEWAY as RELAY
from thingprism.integrations.web.addresses import AddressRefused

from .llm_fakes import FakeService, Script, chat_stream, generate_stream, messages_stream, responses_stream

KEY = "sk-canary-0123456789abcdef"
PATHS: dict[str, Protocol] = {
    "/chat/completions": "chat",
    "/responses": "responses",
    "/messages": "messages",
    ":streamGenerateContent": "generate",
}
USE = {"word": "ok"}
Answers = Mapping[str, Script | Callable[[dict[str, Any]], Script]]
"""By protocol, and ``models`` for the list. What is not there is not found."""


def calls(protocol: str) -> Script:
    match protocol:
        case "chat":
            function = {"name": "note", "arguments": json.dumps(USE)}
            return Script(chat_stream({"tool_calls": [{"index": 0, "id": "c", "function": function}]}))
        case "responses":
            item = {"type": "function_call", "call_id": "c", "name": "note", "arguments": json.dumps(USE)}
            return Script(responses_stream(item))
        case "messages":
            use = {"type": "tool_use", "id": "c", "name": "note", "input": USE}
            return Script(messages_stream(use, stop="tool_use"))
    return Script(generate_stream({"functionCall": {"id": "c", "name": "note", "args": USE}}))


def refuses(status: int, message: str = "", **headers: str) -> Script:
    return Script(body={"error": {"message": message}}, status=status, headers=headers)


PAGE = Script(body="<!DOCTYPE html><html><body>Welcome</body></html>", headers={"content-type": "text/html"})
LIST = Script(body={"data": [{"id": "gpt-5.5"}, {"id": "gpt-5.5-mini"}, {"id": "text-embedding-3"}]})


def tried(
    answers: Answers,
    *,
    speaks: str = "chat",
    model: str = "gpt-5.5",
    vendor: Upstream | None = None,
    base_url: str | None = "https://relay.test/v1",
    key_in: str | None = None,
) -> tuple[Found, list[str], list[Outcome]]:
    """What was found, what was asked, and what took tokens. ``key_in``: the only header the service looks
    into for the key."""
    asked: list[str] = []
    told: list[Outcome] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        which = (
            "models"
            if path.endswith("/models")
            else next(p for end, p in PATHS.items() if path.endswith(end))
        )
        asked.append(which)
        script = answers.get(which, refuses(404, "Not Found"))
        if key_in and KEY not in request.headers.get(key_in, ""):
            script = refuses(401, "Incorrect API key provided")
        if not isinstance(script, Script):
            script = script(json.loads(request.content))
        return FakeService([script]).handle(request)

    async def count(outcome: Outcome, _took: int) -> None:
        told.append(outcome)

    async def run() -> Found:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handle)) as client:
            options = {"speaks": speaks}
            chosen = vendor or RELAY.configured(options)
            formats = {} if vendor else RELAY.formats(options)
            return await try_out(client, Target(chosen, model, KEY, base_url), formats=formats, told=count)

    return asyncio.run(run()), asked, told


@pytest.fixture(autouse=True)
def at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trying, "AGAIN_AFTER", 0.0)


def says(found: Found) -> tuple[str | None, str | None]:
    return found.problem.code if found.problem else None, found.fix


@pytest.mark.parametrize(
    ("speaks", "right", "key_in", "name"),
    [
        ("messages", "chat", "authorization", "OpenAI Chat"),
        ("generate", "chat", "authorization", "OpenAI Chat"),
        ("chat", "messages", "x-api-key", "Anthropic"),
    ],
)
def test_a_good_key_is_not_blamed_for_the_wrong_format(
    speaks: str, right: Protocol, key_in: str, name: str
) -> None:
    """A service that looks for the key in one place only refuses it in any other."""
    turns = iter([calls(right), Script(chat_stream({"content": "done"}))])
    answer: Callable[[dict[str, Any]], Script] = lambda _: next(turns) if right == "chat" else calls(right)  # noqa: E731
    found, _, _ = tried({"models": LIST, right: answer}, speaks=speaks, key_in=key_in)
    assert says(found) == ("try_other_format", "format") and found.works and found.format == right
    assert found.problem and found.problem.params == {"right": name}
    assert found.models, "and its list is read"


@pytest.mark.parametrize("speaks", ["chat", "messages", "auto"])
def test_a_key_that_is_refused_everywhere_is_what_is_wrong(speaks: str) -> None:
    found, asked, told = tried({"models": LIST, "chat": calls("chat")}, speaks=speaks, key_in="x-nobody")
    assert says(found) == ("try_key_refused", "key") and set(asked) == {"models"} and not told
    # The same without a list: only the formats can tell.
    without = {name: refuses(401) for name in ("chat", "messages", "responses", "generate")}
    found, _, _ = tried(without, speaks=speaks)
    assert says(found) == ("try_key_refused", "key")


def test_a_key_that_works_uses_a_tool_and_goes_on() -> None:
    bodies: list[dict[str, Any]] = []

    def answer(body: dict[str, Any]) -> Script:
        bodies.append(body)
        return calls("chat") if len(bodies) == 1 else Script(chat_stream({"content": "done"}))

    found, asked, told = tried({"models": LIST, "chat": answer})
    assert says(found) == (None, None) and found.works and found.took_ms is not None
    assert asked == ["models", "chat", "chat"] and len(told) == 2, "what takes tokens is counted"
    assert bodies[0]["stream"] is True and bodies[0]["tools"][0]["function"]["name"] == "note"
    assert [m["role"] for m in bodies[1]["messages"]] == ["user", "assistant", "tool"]
    assert found.models is not None and [m.talks for m in found.models] == [True, True, False]


@pytest.mark.parametrize(
    ("script", "problem", "fix"),
    [
        (refuses(401, f"Incorrect API key provided: {KEY}"), "try_key_refused", "key"),
        (refuses(402, "Insufficient Balance"), "try_no_credit", None),
        (refuses(429, "insufficient_quota: check your plan"), "try_no_credit", None),
        (refuses(429, "Rate limit reached"), "try_busy", None),
        (Script(error=AddressRefused("address_unknown")), "try_address_unknown", "address"),
        (Script(error=AddressRefused("address_private")), "upstream_address_refused", "address"),
        (Script(error=httpx2.ConnectError("refused")), "try_address_silent", "address"),
        (Script(error=httpx2.ProxyError("502")), "upstream_proxy_down", "proxy"),
    ],
)
def test_the_free_list_tells_most_of_it(script: Script, problem: str, fix: str | None) -> None:
    found, asked, told = tried({"models": script})
    assert says(found) == (problem, fix) and not found.works
    assert set(asked) == {"models"} and told == [], "nothing was spent"
    assert KEY not in found.said and "Error" not in found.said, "only what the service itself said"


@pytest.mark.parametrize(
    ("answers", "problem", "fix"),
    [
        ({"models": PAGE, "chat": PAGE}, "try_address_page", "address"),
        ({}, "try_address_nothing", "address"),
        ({"models": LIST, "chat": refuses(500, "boom")}, "try_down", None),
        ({"models": LIST, "chat": refuses(400, "temperature is wrong")}, "try_not_accepted", "model"),
        ({"models": LIST, "chat": refuses(403, "Country not supported")}, "try_place_refused", "proxy"),
        (
            {"models": LIST, "chat": refuses(403, "Your key has no access to model gpt-5.5")},
            "try_model_refused",
            "model",
        ),
        ({"models": LIST, "chat": refuses(402, "no money")}, "try_no_credit", None),
        ({"models": LIST, "chat": Script(error=httpx2.ReadTimeout("slow"))}, "try_slow", None),
    ],
)
def test_the_rest_is_told_by_a_question(answers: Answers, problem: str, fix: str | None) -> None:
    found, _, told = tried(answers)
    assert says(found) == (problem, fix) and not found.works and told == []
    assert "JSON" not in found.said and "Timeout" not in found.said


def test_a_model_with_nearly_the_same_name_is_named() -> None:
    gone = refuses(404, "The model `gpt-5.6` does not exist")
    found, _, _ = tried({"models": LIST, "chat": gone}, model="gpt-5.6")
    assert says(found) == ("try_model_unknown", "model") and found.near == "gpt-5.5"
    assert found.problem is not None and found.problem.params == {"model": "gpt-5.6"}
    # Not in the list, and whatever the service says about it: it is the name.
    found, _, _ = tried({"models": LIST, "chat": refuses(500, "no channel")}, model="claude-9")
    assert says(found) == ("try_model_unknown", "model") and found.near is None


def test_the_format_that_works_is_named() -> None:
    """The most usual one: a relay answers in one format, and the account is set to another."""
    found, asked, _ = tried({"models": LIST, "messages": calls("messages")})
    assert says(found) == ("try_other_format", "format") and found.works and found.format == "messages"
    assert found.problem is not None and found.problem.params == {"right": "Anthropic"}
    others = ["generate", "messages", "messages", "responses"]
    assert asked[:2] == ["models", "chat"] and sorted(asked[2:]) == others, "the others only after its own"

    only_chat = {"models": LIST, "chat": calls("chat")}
    found, _, _ = tried(only_chat, speaks="auto")
    assert says(found) == ("try_other_format", "format") and found.format == "chat"
    found, asked, _ = tried(only_chat, speaks="chat")
    assert says(found) == (None, None) and "responses" not in asked


def test_a_service_that_is_known_has_no_format_to_choose() -> None:
    class Known(Upstream):
        addresses = {"chat": "https://api.test/v1", "messages": "https://api.test"}  # noqa: RUF012

    found, asked, _ = tried({"models": LIST, "chat": calls("chat")}, vendor=Known(), base_url=None)
    assert says(found) == (None, None) and asked == ["models", "chat", "chat"]
    # Nobody has typed its address, so it is not the address that is wrong.
    for script, problem, fix in (
        (Script(error=httpx2.ConnectError("x")), "try_unreachable", "proxy"),
        (PAGE, "try_down", None),
    ):
        found, _, _ = tried({"models": script, "chat": script}, vendor=Known(), base_url=None)
        assert says(found) == (problem, fix)


def test_tools_that_do_not_work() -> None:
    def refuses_tools(body: dict[str, Any]) -> Script:
        return (
            refuses(400, "tools are not supported")
            if body.get("tools")
            else Script(chat_stream({"content": "ok"}))
        )

    def breaks_off(body: dict[str, Any]) -> Script:
        said = [message["role"] for message in body["messages"]]
        return refuses(400, "reasoning_content must be passed back") if "tool" in said else calls("chat")

    only_talks = Script(chat_stream({"content": "ok"}))
    for answer, said in ((refuses_tools, "not supported"), (breaks_off, "passed back"), (only_talks, "")):
        found, _, _ = tried({"models": LIST, "chat": answer})
        assert says(found) == ("try_no_tools", "model") and found.works and said in found.said


def test_a_format_that_fails_for_one_model_is_not_the_wrong_one() -> None:
    """Seen at a relay: Chat works, and over the same question with a tool Responses breaks. The account is
    set right, and its other models may well need that format."""

    def breaks_over_tools(body: dict[str, Any]) -> Script:
        return refuses(502, "upstream broke") if body.get("tools") else Script(responses_stream())

    def never_uses(_body: dict[str, Any]) -> Script:
        return Script(messages_stream({"type": "text", "text": "ok"}))

    good = {"models": LIST, "chat": calls("chat"), "messages": calls("messages")}
    for other, code, wrong in (
        ({"responses": breaks_over_tools}, "try_format_fails", "OpenAI Responses"),
        ({"responses": refuses(502, "broke")}, "try_format_fails", "OpenAI Responses"),
        ({"responses": calls("responses"), "messages": never_uses}, "try_format_no_tools", "Anthropic"),
    ):
        found, _, _ = tried({**good, **other}, speaks="auto")
        assert says(found) == (code, None) and found.works and found.format is None
        assert found.problem is not None
        assert found.problem.params == {"model": "gpt-5.5", "right": "OpenAI Chat", "wrong": wrong}
    found, _, _ = tried({**good, "responses": calls("responses")}, speaks="auto")
    assert says(found) == (None, None)


def test_all_formats_are_asked_at_the_same_moment() -> None:
    """Somebody is waiting. And they hear that it answers before it is known whether it can use tools."""
    here, most, heard = 0, 0, []

    async def handle(request: httpx2.Request) -> httpx2.Response:
        nonlocal here, most
        if request.url.path.endswith("/models"):
            return FakeService([LIST]).handle(request)
        here += 1
        most = max(most, here)
        await asyncio.sleep(0.01)
        here -= 1
        which = next(p for end, p in PATHS.items() if request.url.path.endswith(end))
        return FakeService([calls(which)]).handle(request)

    async def told(_outcome: Outcome, _took: int) -> None:
        heard.append("question")

    async def answers(_took: int) -> None:
        heard.append("answers")

    async def run() -> Found:
        options = {"speaks": "auto"}
        target = Target(RELAY.configured(options), "gpt-5.5", KEY, "https://relay.test/v1")
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handle)) as client:
            return await try_out(client, target, formats=RELAY.formats(options), told=told, answers=answers)

    assert says(asyncio.run(run())) == (None, None) and most == 3
    assert heard.count("question") == 6 and heard.count("answers") == 1 and heard.index("answers") <= 3


def test_what_works_is_told_without_waiting_for_the_slowest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trying, "GRACE", 0.05)
    started = time.monotonic()
    silent = Script([30.0])
    answers: Answers = {"models": LIST, "chat": calls("chat"), "responses": silent, "messages": silent}
    found, _, _ = tried(answers, speaks="auto")
    assert says(found) == (None, None) and time.monotonic() - started < 5, "of the others nothing is known"


def test_a_service_that_breaks_for_a_moment_says_nothing_about_the_format(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Seen at a relay: one of two tests blamed a format that worked in six of six requests."""
    broken: dict[str, int] = {}

    def breaks_once(which: Protocol, at: int) -> Callable[[dict[str, Any]], Script]:
        def answer(_body: dict[str, Any]) -> Script:
            broken[which] = broken.get(which, 0) + 1
            return refuses(502, "broke") if broken[which] == at else calls(which)

        return answer

    for at in (1, 2):  # the question, or what comes after the tool
        broken.clear()
        others: Answers = {"responses": breaks_once("responses", at), "messages": calls("messages")}
        found, asked, _ = tried({"models": LIST, "chat": calls("chat"), **others}, speaks="auto")
        assert says(found) == (None, None) and asked.count("responses") == 3
    # It is waited for longer than for one that is only slow, and then nothing is said of it.
    monkeypatch.setattr(trying, "GRACE", 0.02)
    monkeypatch.setattr(trying, "AGAIN_AFTER", 0.1)
    always: Answers = {"models": LIST, "chat": calls("chat"), "responses": refuses(502, "broke")}
    found, _, _ = tried({**always, "messages": calls("messages")}, speaks="auto")
    assert says(found) == ("try_format_fails", None)
    monkeypatch.setattr(trying, "DOUBT", 0.02)
    found, _, _ = tried({**always, "messages": calls("messages")}, speaks="auto")
    assert says(found) == (None, None)


def test_slow_is_not_wrong(monkeypatch: pytest.MonkeyPatch) -> None:
    """Seen at a relay on a slow evening: formats that had not finished were said to have failed."""

    def slow_after(which: Protocol) -> Callable[[dict[str, Any]], Script]:
        asked: list[int] = []

        def answer(_body: dict[str, Any]) -> Script:
            asked.append(1)
            return calls(which) if len(asked) == 1 else Script([30.0])

        return answer

    monkeypatch.setattr(trying, "PATIENCE", 0.1)
    some: Answers = {"models": LIST, "responses": slow_after("responses"), "messages": Script([30.0])}
    found, _, _ = tried({**some, "chat": calls("chat")}, speaks="auto")
    assert says(found) == (None, None)
    found, _, _ = tried({"models": LIST, "chat": slow_after("chat")})
    assert says(found) == ("try_tools_slow", None) and found.works
    # However many questions it takes, it comes to an end.
    monkeypatch.setattr(trying, "PATIENCE", 30.0)
    monkeypatch.setattr(trying, "ALTOGETHER", 0.1)
    started = time.monotonic()
    silent = Script([30.0])
    late: Answers = {"models": LIST, "chat": slow_after("chat"), "messages": silent, "responses": silent}
    found, _, _ = tried(late, speaks="auto")
    assert says(found) == ("try_tools_slow", None) and found.works
    assert says(tried({"models": LIST, "chat": Script([30.0])})[0]) == ("try_slow", None)
    assert time.monotonic() - started < 5


def test_a_model_from_the_list_is_asked_without_waiting_for_the_list() -> None:
    asked: list[str] = []

    def service(answers: Answers, slow: float) -> Callable[[httpx2.Request], Any]:
        async def handle(request: httpx2.Request) -> httpx2.Response:
            which = "models" if request.url.path.endswith("/models") else "chat"
            asked.append(which)
            if which == "models":
                await asyncio.sleep(slow)
            script = answers[which]
            assert isinstance(script, Script)
            return FakeService([script]).handle(request)

        return handle

    async def told(_outcome: Outcome, _took: int) -> None: ...

    async def run(answers: Answers, *, slow: float = 0.0, known: tuple[str, ...] = ("gpt-5.5",)) -> Found:
        asked.clear()
        target = Target(RELAY, "gpt-5.5", KEY, "https://relay.test/v1")
        transport = httpx2.MockTransport(service(answers, slow))
        async with httpx2.AsyncClient(transport=transport) as client:
            return await try_out(client, target, formats=RELAY.formats({}), known=known, told=told)

    found = asyncio.run(run({"models": LIST, "chat": calls("chat")}, slow=0.05))
    assert says(found) == (None, None) and len(found.models or []) == 3
    started = time.monotonic()
    found = asyncio.run(run({"models": LIST, "chat": calls("chat")}, slow=30.0))
    assert says(found) == (None, None) and found.models is None and time.monotonic() - started < 5
    found = asyncio.run(run({"models": refuses(429, "rate limit"), "chat": calls("chat")}))
    assert says(found) == (None, None), "what works is no worse for a list that cannot be read"
    found = asyncio.run(run({"models": refuses(402, "Insufficient Balance"), "chat": refuses(402)}))
    assert says(found) == ("try_no_credit", None)
    asyncio.run(run({"models": LIST, "chat": calls("chat")}, known=()))
    assert asked == ["models", "chat", "chat"], "one that is not known is looked for in the list first"


def test_one_question_at_a_time_is_no_fault_of_the_key() -> None:
    """Some services refuse a second question while the first is being answered."""
    asked: dict[str, int] = {}

    def busy(which: Protocol) -> Callable[[dict[str, Any]], Script]:
        def answer(_body: dict[str, Any]) -> Script:
            asked[which] = asked.get(which, 0) + 1
            return refuses(429, "too many concurrent requests") if asked[which] == 1 else calls(which)

        return answer

    answers: Answers = {
        "models": LIST,
        "chat": calls("chat"),
        "messages": busy("messages"),
        "responses": busy("responses"),
    }
    found, _, _ = tried(answers, speaks="auto")
    assert says(found) == (None, None)
    # Too much is too much: nobody is asked for ever, and what answers is not blamed.
    always = refuses(429, "rate limit")
    many: Answers = {"messages": always, "responses": always}
    found, asked_for, _ = tried({**answers, **many}, speaks="auto")
    assert says(found) == (None, None) and len(asked_for) == 6
    found, asked_for, _ = tried(
        {"models": LIST, "chat": always, "messages": always, "responses": always}, speaks="auto"
    )
    assert says(found) == ("try_busy", None) and len(asked_for) == 5


def test_a_model_is_tried_for_what_it_is_for() -> None:
    def embeds(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/models"):
            return FakeService([LIST]).handle(request)
        assert request.url.path == "/v1/embeddings"
        assert json.loads(request.content) == {"input": "ok", "model": "text-embedding-3"}
        return httpx2.Response(
            200,
            json={"data": [], "model": "text-embedding-3", "usage": {"prompt_tokens": 1, "total_tokens": 1}},
        )

    told: list[int | None] = []

    async def count(outcome: Outcome, _took: int) -> None:
        told.append(outcome.tokens.input if outcome.tokens else None)

    async def run(handle: Callable[[httpx2.Request], httpx2.Response], model: str) -> Found:
        target = Target(RELAY, model, KEY, "https://relay.test/v1")
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handle)) as client:
            return await try_out(client, target, formats=RELAY.formats({}), told=count)

    found = asyncio.run(run(embeds, "text-embedding-3"))
    assert says(found) == (None, None) and found.works and found.makes == "embeddings" and told == [1]

    def refused(request: httpx2.Request) -> httpx2.Response:
        return embeds(request) if request.url.path.endswith("/models") else httpx2.Response(401, json={})

    found = asyncio.run(run(refused, "text-embedding-3"))
    assert says(found) == ("try_key_refused", "key") and not found.works
    # A picture costs money, and nobody here could say whether it is any good.
    found, asked, _ = tried({"models": LIST}, model="gpt-image-2")
    assert says(found) == ("try_other_purpose", None) and asked == ["models"] and not found.works


def test_without_a_name_the_services_own_list_decides() -> None:
    found, _, _ = tried({"models": LIST, "chat": calls("chat")}, model="")
    assert says(found) == (None, None) and found.model == "gpt-5.5-mini"
    found, asked, _ = tried({}, model="")
    assert says(found) == ("try_no_model", "model") and asked == ["models"]
    assert (
        cheapest(["b", "a-flash-1", "a-flash-2", "claude-haiku-4"]) == "a-flash-2"
        and cheapest(["b", "a"]) == "b"
        and cheapest(["gemini-4-argon", "qwen4-35b-abliterated", "gpt-5.4-mini"]) == "gpt-5.4-mini"
    )


def test_nobody_waits_for_ever(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trying, "PATIENCE", 0.05)
    silent = Script([30.0])
    assert says(tried({"models": LIST, "chat": silent})[0]) == ("try_slow", None)


def test_every_sentence_says_what_helps() -> None:
    from thingprism.core import reasons

    codes = [code for code in reasons.registered() if code.startswith("try_")]
    assert len(codes) > 15
    for code in [*codes, "upstream_proxy_down", "upstream_address_refused", "upstream_no_room"]:
        hint = hint_for(code)
        assert hint is not None and hint.text, code
    why, fix = what_is_wrong(connection_failure(httpx2.ConnectTimeout("x")))
    assert (why.code, fix) == ("try_address_silent", "address")
