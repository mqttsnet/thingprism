"""Trying a key: one sentence that says what is wrong, and what helps."""

import asyncio
import json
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
    assert asked == ["models", "chat", "responses", "messages", "messages"], "and no further than needed"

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


def test_without_a_name_the_services_own_list_decides() -> None:
    found, _, _ = tried({"models": LIST, "chat": calls("chat")}, model="")
    assert says(found) == (None, None) and found.model == "gpt-5.5-mini"
    found, asked, _ = tried({}, model="")
    assert says(found) == ("try_no_model", "model") and asked == ["models"]
    assert (
        cheapest(["b", "a-flash-1", "a-flash-2", "claude-haiku-4"]) == "a-flash-2"
        and cheapest(["b", "a"]) == "b"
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
