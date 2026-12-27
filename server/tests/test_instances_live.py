"""What open pages hear of windows while they work: only what really happened, and only who may know."""

# ruff: noqa: F401, F811 - ``world`` is a fixture

import json
import time
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from thingprism.core import live
from thingprism.core.db import utcnow
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.proxies.service import tell as proxy_changed

from .computer import wait_until
from .test_instances import World, running, world


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[live.Told]]:
    heard: list[live.Told] = []
    send = live.channel.send
    monkeypatch.setattr(live.channel, "send", lambda one: (heard.append(one), send(one))[1])
    yield heard


def of(told: list[live.Told], kind: str) -> list[Any]:
    events: list[Any] = [one.event for one in told]
    return [event for event in events if event.kind == kind]


def activities(told: list[live.Told]) -> list[live.Told]:
    return [one for one in told if str(getattr(one.event, "kind", "")).startswith("activity.")]


def states(told: list[live.Told], window: str) -> list[str]:
    """What the window was shown as, one after the other, without repeats."""
    found = [e.source.state for e in of(told, "activity.source") if str(e.source.id) == window]
    return [state for n, state in enumerate(found) if n == 0 or found[n - 1] != state]


def sources(world: World) -> list[dict[str, Any]]:
    return world.client.get(f"{world.url}/activity", params={"tz": "UTC"}).json()["sources"]


def test_a_window_from_opening_to_the_end(world: World, told: list[live.Told]) -> None:
    first, second = world.account("claude", "a@example.com"), world.account("claude", "b@example.com")
    made = world.create("claude", first)
    world.until(made["id"], lambda r: running(r) and r["conversation_id"])
    world.computer.tools.set(waiting=True)
    row = world.until(made["id"], lambda r: r["state"] == "waiting")
    since = row["state_since"]
    assert since is not None and since >= row["started_at"]
    world.client.patch(f"{world.url}/instances/{made['id']}", json={"name": "新名字"})
    assert world.get(made["id"])["state_since"] == since, "it is about the state and nothing else"
    (seen,) = sources(world)
    assert (seen["id"], seen["kind"], seen["state"], seen["account_id"]) == (
        made["id"],
        "window",
        "waiting",
        first,
    )
    world.computer.tools.set(waiting=False)
    world.until(made["id"], lambda r: r["state"] == "running")
    world.post(made["id"], "switch", account_id=second)
    world.until(made["id"], lambda r: running(r) and r["active_account_id"] == second)
    (switch,) = of(told, "activity.switched")
    assert (str(switch.from_account_id), str(switch.to_account_id)) == (first, second)
    assert switch.reason.code == "switch_by_hand"
    world.post(made["id"], "stop")
    world.until(made["id"], lambda r: r["state"] == "stopped")
    seen_states = states(told, made["id"])
    assert seen_states[0] == "opening" and seen_states[-1] == "gone"
    assert "waiting" in seen_states and "switching" in seen_states
    assert sources(world) == []
    # Whom it is told: a private computer's windows are nobody else's business.
    devices = {one.device_id for one in activities(told)}
    assert devices == {uuid.UUID(world.devices()[0]["id"])}
    assert {one.permission for one in activities(told)} == {"usage.read"}
    words = " ".join(t.event.model_dump_json() for t in told)
    assert world.computer.project.name not in words and "example.com" not in words


def test_only_its_owner_hears_of_a_window_with_their_own_account(
    world: World,
    told: list[live.Told],
) -> None:
    me = uuid.UUID(world.client.get("/api/auth/me").json()["id"])
    first = world.account("claude", "a@example.com", owner_id=me)
    second = world.account("claude", "b@example.com", owner_id=me)
    made = world.create("claude", first)
    world.until(made["id"], running)
    world.post(made["id"], "switch", account_id=second)
    world.until(made["id"], lambda r: running(r) and r["active_account_id"] == second)
    world.post(made["id"], "stop")
    world.until(made["id"], lambda r: r["state"] == "stopped")
    assert of(told, "activity.switched") and {one.user_id for one in activities(told)} == {me}


def read(world: World) -> None:
    """One round of reading, now. With the clock set forward the computer would count as gone."""
    world.keeper._done.clear()
    world.keeper.tick(utcnow())


def test_a_finished_answer_is_told_with_its_tokens(world: World, told: list[live.Told]) -> None:
    account = world.account("claude", "a@example.com")
    made = world.create("claude", account)
    row = world.until(made["id"], lambda r: running(r) and r["conversation_id"])
    folder = world.computer.home / ".claude" / "projects"
    file = next(folder.glob(f"*/{row['conversation_id']}.jsonl"))
    write_answer(file, "msg_new", utcnow(), 40)
    write_answer(file, "msg_old", utcnow() - timedelta(days=2), 7)
    read(world)
    wait_until(lambda: of(told, "activity.answer"))
    (answer,) = of(told, "activity.answer")
    assert (str(answer.source_id), str(answer.account_id), answer.answers) == (made["id"], account, 1)
    assert answer.tokens.output == 40, "what is two days old is counted, and not shown as happening now"
    # The same file again: nothing has happened.
    read(world)
    time.sleep(1.5)
    assert len(of(told, "activity.answer")) == 1


def test_a_window_whose_proxy_is_down_is_cut_off(world: World, told: list[live.Told]) -> None:
    account = world.account("codex", "a@example.com")
    made = world.create("codex", account)
    world.until(made["id"], running)
    with world.app.state.session_factory.begin() as session:
        proxy = Proxy(
            workspace_id=uuid.UUID(world.workspace_id), name="出口", kind="http", host="proxy.example", port=1
        )
        session.add(proxy)
        session.flush()
        proxy_id = proxy.id
    world.client.patch(f"{world.url}/instances/{made['id']}", json={"proxy_id": str(proxy_id)})
    for state, expected in (("down", "cut"), ("ok", None)):
        with world.app.state.session_factory.begin() as session:
            row = session.get(Proxy, proxy_id)
            assert row is not None
            row.state = state
            session.flush()
            proxy_changed(session, row)
        now = states(told, made["id"])[-1]
        assert now == expected if expected else now != "cut"
    (seen,) = sources(world)
    assert seen["state"] != "cut" and seen["reason"] is None


def write_answer(file: Path, message: str, at: datetime, output: int) -> None:
    entry = {
        "type": "assistant", "uuid": str(uuid.uuid4()), "sessionId": file.stem, "timestamp": at.isoformat(),
        "requestId": f"req_{message}",
        "message": {"id": message, "model": "claude-test", "role": "assistant", "stop_reason": "end_turn",
                    "usage": {"input_tokens": 3, "output_tokens": output, "cache_read_input_tokens": 0,
                              "cache_creation_input_tokens": 0}},
    }  # fmt: skip
    with file.open("a") as out:
        out.write(json.dumps(entry) + "\n")
