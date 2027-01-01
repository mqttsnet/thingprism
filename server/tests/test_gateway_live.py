"""What open pages see while applications ask: the steps as they really happen, numbers that add up, and
never a word of what is said."""

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2
import pytest

from thingprism.core import live
from thingprism.core.schemas import TokenCount
from thingprism.modules.activity.schemas import AnswerEvent
from thingprism.modules.gateway import telling
from thingprism.modules.gateway.telling import MANAGE, TELLING

from .llm_fakes import CHAT_USAGE, Script, chat_stream
from .test_gateway import OPENAI, ROUTER, Desk, desk, vendors

__all__ = ["desk", "vendors"]

MODEL = "gpt-5.5"


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch) -> list[live.Told]:
    found: list[live.Told] = []
    monkeypatch.setattr(live.channel, "send", found.append)
    monkeypatch.setattr(telling, "SETTLES", 0.1)
    TELLING._apps.clear()
    return found


def _events(told: list[live.Told], *kinds: str) -> list[Any]:
    """The events of the gateway, in their order."""
    found: list[Any] = [one.event for one in told if one.event.kind.startswith("activity.")]  # type: ignore[attr-defined]
    return [event for event in found if not kinds or event.kind.removeprefix("activity.") in kinds]


def _work(desk: Desk, key: str, *bodies: dict[str, Any], together: bool = False, wait: float = 0.3) -> None:
    """Requests on one event loop, which goes on until everything is told."""
    gateway = desk.hub.app.state.gateway

    async def one(body: dict[str, Any]) -> None:
        caller = await gateway.caller(key, "127.0.0.1")
        said = {"model": MODEL, "messages": [{"role": "user", "content": "geheime frage"}], "stream": True}
        reply = await gateway.answer(caller, "chat", said | body, {})
        if reply.chunks is not None:
            async for _ in reply.chunks:
                pass

    async def all_of_them() -> None:
        work: list[Callable[[], Awaitable[None]]] = [lambda body=body: one(body) for body in bodies]
        if together:
            await asyncio.gather(*(ask() for ask in work))
        else:
            for ask in work:
                await ask()
        await asyncio.sleep(wait)

    asyncio.run(all_of_them())


def test_the_steps_of_a_request(desk: Desk, told: list[live.Told]) -> None:
    account = desk.account("openai")
    desk.read_lists()
    app = desk.app(icon="cherrystudio")
    _work(desk, app["key"], {})
    events = _events(told)
    assert [e.kind for e in events] == [
        "activity.source", "activity.request", "activity.first_output", "activity.answer", "activity.source",
    ]  # fmt: skip
    begins, asks, speaks, ends, rests = events
    assert (begins.source.state, begins.source.name, begins.source.tool) == (
        "busy",
        "Cherry Studio",
        "cherrystudio",
    )
    assert asks.account_id == speaks.account_id == ends.account_id == account
    assert asks.request_id == speaks.request_id == ends.request_id is not None
    assert asks.at <= speaks.at <= ends.at and ends.tokens.total == 120 and ends.ok and ends.answers == 1
    assert (rests.source.state, [s.tokens for s in rests.source.minute]) == ("idle", [120])
    assert (begins.source.account_id, rests.source.account_id) == (None, account)
    (seen,) = desk.hub.call("GET", "/activity", params={"tz": "UTC"})["sources"]
    assert (seen["state"], seen["account_id"]) == ("idle", str(account)), "its line stays when it rests"
    assert {(one.permission, one.workspace_id) for one in told if one.event in events} == {
        (MANAGE, desk.hub.ws)
    }
    text = "".join(one.event.model_dump_json() for one in told)
    assert "geheime" not in text and app["key"] not in text


def test_another_account_takes_over(desk: Desk, told: list[live.Told]) -> None:
    first, second = desk.account("openai"), desk.account("openrouter")
    desk.read_lists()
    desk.vendors.script(OPENAI, Script(body={"error": {"message": "Rate limit"}}, status=429))
    _work(desk, desk.app()["key"], {})
    asks, reroutes, speaks, ends = _events(told, "request", "rerouted", "first_output", "answer")
    assert asks.account_id == first
    assert (reroutes.from_account_id, reroutes.to_account_id) == (first, second)
    assert reroutes.reason.code == "upstream_rate_limited"
    assert speaks.account_id == ends.account_id == second
    assert _events(told, "source")[-1].source.account_id == second


def test_an_answer_that_breaks_off_says_so(desk: Desk, told: list[live.Told]) -> None:
    desk.account("openai")
    desk.read_lists()
    begun = [*chat_stream({"content": "half"})[:1], httpx2.ReadError("reset")]
    desk.vendors.script(OPENAI, Script(begun))
    _work(desk, desk.app()["key"], {})
    (ends,) = _events(told, "answer")
    assert ends.ok is False and ends.tokens is None  # unknown is not zero


def test_a_request_that_reaches_nobody_makes_no_light(desk: Desk, told: list[live.Told]) -> None:
    desk.account("openai")
    desk.read_lists()
    _work(desk, desk.app()["key"], {"model": "gpt-99"})
    assert [e.kind for e in _events(told)] == ["activity.source", "activity.source"]
    assert [e.source.state for e in _events(told, "source")] == ["busy", "idle"]


def test_many_at_once_are_not_told_one_by_one_but_all_are_counted(
    desk: Desk, told: list[live.Told], monkeypatch: pytest.MonkeyPatch
) -> None:
    desk.account("openai")
    desk.account("openrouter")
    desk.read_lists()
    for host in (OPENAI, ROUTER):
        desk.vendors.script(
            host, *(Script(chat_stream({"content": "x"}, usage=CHAT_USAGE)) for _ in range(40))
        )
    monkeypatch.setattr(telling, "SETTLES", 1.0)
    _work(desk, desk.app()["key"], *({} for _ in range(40)), together=True, wait=1.6)
    events = _events(told)
    answers = [e for e in events if isinstance(e, AnswerEvent)]
    assert sum(e.answers for e in answers) == 40
    assert sum(e.tokens.total for e in answers if e.tokens) == 40 * 120
    assert len(_events(told, "request")) == 2 and len(events) < 20
    moments = [e.at.timestamp() for e in events if hasattr(e, "at")]
    assert max(sum(0 <= other - at < 1 for other in moments) for at in moments) <= telling.A_SECOND
    # Whoever is seen to begin is also seen to end.
    begun = {e.request_id for e in _events(told, "request")}
    assert begun == {e.request_id for e in answers if e.request_id is not None}


def test_between_two_questions_it_is_not_idle(
    desk: Desk, told: list[live.Told], monkeypatch: pytest.MonkeyPatch
) -> None:
    desk.account("openai")
    desk.read_lists()
    monkeypatch.setattr(telling, "SETTLES", 60.0)  # a slow computer takes its time between them
    _work(desk, desk.app()["key"], {}, {}, {}, wait=0)
    assert [e.source.state for e in _events(told, "source")] == ["busy"]


def test_it_goes_on_after_the_door_was_closed(
    desk: Desk, told: list[live.Told], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The event loop of the door for the network ends with it, and with it what it had been asked to do."""
    desk.account("openai")
    desk.read_lists()
    key = desk.app()["key"]
    monkeypatch.setattr(telling, "SETTLES", 60.0)
    _work(desk, key, {}, wait=0)  # this loop ends long before
    assert [e.source.state for e in _events(told, "source")] == ["busy"]
    monkeypatch.setattr(telling, "SETTLES", 0.1)
    (app,) = TELLING._apps.values()
    app.settles_at = time.monotonic() - 1  # the time has come, and nobody was there
    _work(desk, key, {})
    assert [e.source.state for e in _events(told, "source")] == ["busy", "idle"]


def test_a_sum_names_only_a_few_accounts() -> None:
    waiting = {uuid.uuid4(): telling._Sum(answers=n, tokens=TokenCount.of(input=n)) for n in range(1, 7)}
    found = telling._few(waiting)
    assert [added.answers for _, added in found] == [6, 5, 10] and found[-1][0] is None
    assert sum(added.tokens.total for _, added in found if added.tokens) == 21
    assert telling._few({uuid.uuid4(): telling._Sum(1)})[0][1].tokens is None


# ------------------------------------------------------------------ at the start of a page


def test_the_applications_at_work(desk: Desk, told: list[live.Told]) -> None:
    desk.account("openai")
    desk.read_lists()
    used, unused = desk.app(name="Used", icon="cherrystudio"), desk.app(name="Unused")
    _work(desk, used["key"], {})

    def sources() -> dict[str, dict[str, Any]]:
        found = desk.hub.call("GET", "/activity", params={"tz": "UTC"})["sources"]
        return {source["name"]: source for source in found}

    (name,) = sources()
    source = sources()[name]
    assert (name, source["kind"], source["tool"], source["state"]) == ("Used", "app", "cherrystudio", "idle")
    assert [s["tokens"] for s in source["minute"]] == [120] and source["id"] == used["id"]
    told.clear()
    desk.hub.call("DELETE", f"/gateway/apps/{used['id']}", status=204)
    assert sources() == {} and unused["id"]
    (gone,) = _events(told, "source")
    assert gone.source.state == "gone" and str(gone.source.id) == used["id"]


def test_lists_change_by_themselves(desk: Desk, told: list[live.Told]) -> None:
    def areas() -> set[str]:
        found = {one.event.what for one in told if isinstance(one.event, live.Changed)}
        told.clear()
        return found

    desk.account("openai")
    desk.read_lists()
    areas()
    created = desk.app()
    assert "gateway" in areas()
    desk.hub.call("PATCH", "/gateway/models/gpt-5.5", json={"enabled": False})
    assert "gateway" in areas()
    desk.hub.call("PUT", "/gateway", json={"enabled": True, "scope": "server"})
    assert "gateway" in areas()
    desk.ask(created["key"], model="gpt-5.5-mini")
    assert "gateway" not in areas()  # a request is no change of the list
