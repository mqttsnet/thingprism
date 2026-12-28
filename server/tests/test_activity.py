"""What is going on now (modules/activity), and what open pages hear without anybody saying it at each
place that writes (core/live_rows.py)."""

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest

from thingprism.core import live
from thingprism.core.db import utcnow
from thingprism.core.schemas import TokenCount
from thingprism.modules.activity import service as activity
from thingprism.modules.activity.schemas import ActivitySource
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport

from .hub import KEY_PROVIDER, TOOL, Hub


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch) -> list[live.Told]:
    out: list[live.Told] = []
    monkeypatch.setattr(live.channel, "send", out.append)
    return out


def areas(told: list[live.Told]) -> list[str]:
    """What was told since the last look, without repeats."""
    found = [t.event.what if isinstance(t.event, live.Changed) else t.event.kind for t in told]  # type: ignore[attr-defined]
    told.clear()
    return sorted(set(found))


def report(name: str, tokens: int, at: datetime, **more: Any) -> UsageReport:
    count = TokenCount.of(input=tokens, output=0)
    return UsageReport(source="tool", provider=TOOL, external_id=name, at=at, tokens=count, **more)


def test_what_is_in_use_and_what_it_used(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    window, now = uuid.uuid4(), utcnow()
    account = hub.account("工作")

    def windows(session: Any, ctx: Any) -> list[ActivitySource]:
        spent = activity.minute_of_windows(session, ctx)
        shared: Any = {"tool": TOOL, "account_id": account, "pool_id": None, "state": "busy"}
        return [ActivitySource(id=window, kind="window", name="商城", minute=spent[window], **shared)]

    monkeypatch.setattr(activity, "_sources", [windows])
    reports = [
        report("now", 100, now - timedelta(seconds=20), instance_id=window, account_id=account),
        report("elsewhere", 30, now - timedelta(seconds=30)),
        report("a while ago", 1000, now - timedelta(seconds=90), instance_id=window),
        report("two days ago", 5000, now - timedelta(days=2)),
    ]
    hub.with_session(lambda s: usage.record(s, hub.ws, reports))

    out = hub.call("GET", "/activity", params={"tz": "UTC"})

    [source] = out["sources"]
    assert (source["name"], source["state"]) == ("商城", "busy")
    # When each answer ended, not only how much: a minute later it is out of the minute, and not before.
    [spent] = source["minute"]
    assert spent["tokens"] == 100 and 20 <= spent["ago"] <= 25
    assert [one["tokens"] for one in out["minute"]] == [30, 100]
    assert out["today"]["tokens"] >= 130 and out["today"]["tokens"] < 5000
    assert hub.refused("GET", "/activity", params={"tz": "Mars/Base"})["code"] == "time_zone_unknown"


def test_pages_hear_of_every_change_of_accounts_and_pools(hub: Hub, told: list[live.Told]) -> None:
    hub.serve_keys()
    body = {"provider": KEY_PROVIDER, "api_key": "sk-good-0123456789abcdef"}
    account = hub.call("POST", "/accounts", status=201, json=body)
    assert "accounts" in areas(told)
    hub.call("PATCH", f"/accounts/{account['id']}", json={"note": "公司付费"})
    assert areas(told) == ["accounts"]
    pool = {"name": "池", "use": "gateway", "account_ids": [account["id"]]}
    pool_id = hub.call("POST", "/pools", status=201, json=pool)["id"]
    assert areas(told) == ["pools"]
    hub.call("DELETE", f"/pools/{pool_id}", status=204)
    assert areas(told) == ["pools"]
    hub.call("GET", "/accounts")
    assert areas(told) == [], "reading is no news"


def test_what_nobody_wants_to_hear_is_not_told(hub: Hub, told: list[live.Told]) -> None:
    from thingprism.modules.accounts import service as accounts

    account = hub.account()
    areas(told)
    hub.with_session(lambda s: accounts.touch(s, account))
    assert areas(told) == [], "it is in use, as it was a minute ago"
    hub.account("draft", draft=True)
    assert areas(told) == [], "a sign-in that has not worked is in no list"
    hub.quota(account, 40, 50)
    assert areas(told) == ["account.quota"]


def test_what_is_rolled_back_is_not_told(hub: Hub, told: list[live.Told]) -> None:
    hub.account()
    areas(told)
    refused = {"name": "x", "provider": TOOL, "account_ids": [str(uuid.uuid4())]}
    hub.refused("POST", "/pools", json=refused)
    assert areas(told) == []


def test_a_busy_gateway_does_not_make_pages_add_up_all_the_time(
    hub: Hub, told: list[live.Told], monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [100.0]
    later: list[tuple[float, Any]] = []

    class Timer:
        daemon = False

        def __init__(self, seconds: float, call: Any, args: list[Any]) -> None:
            self._what = (seconds, lambda: call(*args))

        def start(self) -> None:
            later.append(self._what)

    monkeypatch.setattr(usage, "monotonic", lambda: clock[0])
    monkeypatch.setattr(usage.threading, "Timer", Timer)
    for n in range(20):
        clock[0] = 100.0 + n / 10
        hub.with_session(lambda s, n=n: usage.record(s, hub.ws, [report(f"r{n}", 1, utcnow())]))
    assert [t.event for t in told] == [live.Changed(what="usage")]
    [(seconds, tell)] = later
    assert seconds == pytest.approx(4.9)
    tell()
    assert len(told) == 2, "what came in between is told once, at the end"
