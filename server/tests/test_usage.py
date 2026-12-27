"""Counting tokens (modules/usage): nothing twice, the gateway before the tool's files, unknown said as
unknown, days in the reader's time zone, and quick enough with many records."""

import csv
import io
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import event as events
from sqlalchemy import insert
from sqlalchemy.orm import Session

from thingprism.core.schemas import TokenCount
from thingprism.modules.usage import service
from thingprism.modules.usage.models import UsageRecord
from thingprism.modules.usage.schemas import UsageReport

from .hub import OTHER_TOOL, TOOL, Hub

NOON = datetime.now(UTC).replace(hour=12, minute=5, second=0, microsecond=0)


def report(
    external_id: str, *, total: int | None = 100, source: Any = "tool", at: datetime = NOON, **more: Any
) -> UsageReport:
    tokens = None if total is None else TokenCount.of(input=total // 2, output=total - total // 2)
    more.setdefault("provider", TOOL)
    return UsageReport(source=source, external_id=external_id, at=at, tokens=tokens, **more)


def take(hub: Hub, *reports: UsageReport) -> int:
    return hub.with_session(lambda s: service.record(s, hub.ws, reports))


def total(hub: Hub, **params: Any) -> dict[str, Any]:
    return hub.call("GET", "/usage", params={"days": "7", **params})


def test_the_same_answer_reported_again_is_counted_once_and_the_last_word_counts(hub: Hub) -> None:
    assert take(hub, report("msg_1", total=10), report("msg_1", total=40), report("msg_2")) == 2
    assert take(hub, report("msg_1", total=60), report("msg_2")) == 0
    out = total(hub)
    assert (out["total"]["total"], out["requests"], out["unknown_requests"]) == (160, 2, 0)


def test_token_classes_add_up_and_reasoning_is_a_part(hub: Hub) -> None:
    tokens = TokenCount.of(input=100, cache_read=900, cache_write=50, output=30, reasoning=20)
    take(hub, UsageReport(source="tool", provider=TOOL, external_id="a", at=NOON, tokens=tokens))
    take(hub, report("b"))
    out = total(hub)["total"]
    assert (out["input"], out["cache_read"], out["cache_write"], out["output"]) == (150, 900, 50, 80)
    assert out["total"] == 1180 and out["reasoning"] == 20


def test_an_answer_without_numbers_is_a_request_and_not_a_zero(hub: Hub) -> None:
    take(hub, report("a", total=None, source="gateway"), report("b", source="gateway"))
    out = total(hub)
    assert (out["requests"], out["unknown_requests"], out["total"]["total"]) == (2, 1, 100)


@pytest.mark.parametrize("gateway_first", [True, False])
def test_a_tool_behind_the_gateway_is_counted_by_the_gateway(hub: Hub, gateway_first: bool) -> None:
    key, person = hub.account("公司", provider="openai"), uuid.uuid4()
    seen = report(
        "req-1", total=500, source="gateway", response_id="resp_9", account_id=key, provider="openai"
    )
    noted = report("resp_9", total=480, project="~/code/shop", user_id=person)
    for one in (seen, noted) if gateway_first else (noted, seen):
        take(hub, one)
    out = total(hub)
    assert (out["total"]["total"], out["requests"]) == (500, 1)
    assert [r["name"] for r in out["by_project"]] == ["shop"], "the project comes from the tool"
    assert [r["name"] for r in out["by_account"]] == ["公司"]


def test_a_relay_that_calls_every_answer_the_same_loses_nothing(hub: Hub) -> None:
    for n in range(3):
        take(hub, report(f"req-{n}", source="gateway", response_id="chatcmpl-default"))
    assert total(hub)["total"]["total"] == 300


def test_what_belongs_to_nobody_is_said_so(hub: Hub) -> None:
    account = hub.account("工作")
    take(hub, report("a", account_id=account, model="big"), report("b", total=50, model="small"))
    out = total(hub)
    assert [(r["id"], r["name"], r["total"]["total"]) for r in out["by_account"]] == [
        (str(account), "工作", 100),
        (None, "", 50),
    ]
    assert [(r["name"], r["provider"]) for r in out["by_model"]] == [("big", TOOL), ("small", TOOL)]
    assert total(hub, account_id=str(account))["total"]["total"] == 100
    # The account may go; what it used stays.
    hub.call("DELETE", f"/accounts/{account}", status=204)
    assert total(hub)["total"]["total"] == 150


@pytest.mark.parametrize(
    ("tz", "day"),
    [
        ("UTC", "12-26"),
        ("Asia/Shanghai", "12-27"),
        ("America/New_York", "12-26"),
        ("Asia/Kathmandu", "12-27"),
        ("Asia/Kolkata", "12-27"),
    ],
)
def test_days_are_those_of_the_reader(hub: Hub, tz: str, day: str) -> None:
    at = datetime(2026, 12, 26, 18, 45, tzinfo=UTC)  # 00:30 in Kathmandu, 00:15 in Kolkata
    take(hub, report("a", at=at))
    now = datetime(2026, 12, 27, 12, tzinfo=UTC)
    with hub.session() as session:
        out = service.report(session, hub.ws, days=7, tz=ZoneInfo(tz), names=service.Names(), now=now)
    assert [p.label for p in out.series if p.total.total] == [day]
    assert len(out.series) == 7 and out.series[-1].label == "12-27"


def test_a_day_with_a_clock_change_is_as_long_as_it_is(hub: Hub) -> None:
    tz = ZoneInfo("Europe/Berlin")
    now = datetime(2026, 10, 26, 12, tzinfo=UTC)
    last_minutes = datetime(2026, 10, 25, 22, 50, tzinfo=UTC)  # 23:50 local, in the 25th hour of the day
    take(hub, report("a", at=last_minutes))
    with hub.session() as session:
        out = service.report(session, hub.ws, days=7, tz=tz, names=service.Names(), now=now)
    assert [p.label for p in out.series if p.total.total] == ["10-25"]


def test_today_is_shown_in_hours_and_a_month_in_weeks(hub: Hub) -> None:
    today = hub.call("GET", "/usage", params={"days": "1", "tz": "Asia/Shanghai"})
    assert [p["label"] for p in today["series"]] == ["00:00", "04:00", "08:00", "12:00", "16:00", "20:00"]
    month = hub.call("GET", "/usage", params={"days": "30"})
    assert 4 <= len(month["series"]) <= 5
    assert (
        hub.refused("GET", "/usage", params={"days": "30", "tz": "Mars/Base"})["code"] == "time_zone_unknown"
    )


def read(hub: Hub, days: int, tz: str, now: datetime) -> Any:
    with hub.session() as session:
        return service.report(session, hub.ws, days=days, tz=ZoneInfo(tz), names=service.Names(), now=now)


def test_today_by_the_hour_and_yesterday_until_now(hub: Hub) -> None:
    now = datetime(2026, 12, 27, 6, 20, tzinfo=UTC)  # 14:20 in Shanghai
    midnight = datetime(2026, 12, 26, 16, tzinfo=UTC)
    take(
        hub,
        report("early", at=midnight + timedelta(minutes=5)),
        report("just now", at=now - timedelta(minutes=2), total=30),
        report("yesterday, before this time", at=now - timedelta(days=1, minutes=1), total=70),
        report("yesterday, after this time", at=now - timedelta(days=1) + timedelta(minutes=1), total=500),
        report("the day before", at=midnight - timedelta(days=1, minutes=1), total=900),
    )

    out = read(hub, 1, "Asia/Shanghai", now)

    assert [(p.label, p.total.total) for p in out.hours if p.total.total] == [("00:00", 100), ("14:00", 30)]
    assert len(out.hours) == 15, "15:00 has not begun"
    assert sum(p.total.total for p in out.series) == out.total.total == 130
    assert out.before is not None and (out.before.total.total, out.before.requests) == (70, 1)
    week = read(hub, 7, "Asia/Shanghai", now)
    assert week.hours == [] and week.before is None, "nothing was counted in the week before"


def test_a_quiet_time_before_is_zero_and_no_time_before_is_nothing(hub: Hub) -> None:
    now = datetime(2026, 12, 27, 12, tzinfo=UTC)
    take(hub, report("a", at=now))
    assert read(hub, 1, "UTC", now).before is None, "the first day ever"
    take(hub, report("b", at=now - timedelta(days=5)))
    before = read(hub, 1, "UTC", now).before
    assert before is not None and before.requests == 0


def test_hours_of_the_day_the_clock_goes_forward(hub: Hub) -> None:
    now = datetime(2026, 3, 29, 20, tzinfo=UTC)
    take(hub, report("a", at=datetime(2026, 3, 29, 1, 10, tzinfo=UTC)))  # 03:10 in Berlin, 02 is left out
    out = read(hub, 1, "Europe/Berlin", now)
    assert [p.label for p in out.hours if p.total.total] == ["03:00"]


def test_the_export_is_a_table_of_days(hub: Hub) -> None:
    account = hub.account("=工作")
    take(
        hub,
        report("a", account_id=account, project="~/shop", model="big"),
        report("b", provider=OTHER_TOOL, total=None),
    )
    text = hub.call("GET", "/usage/export", params={"days": "7"}).text
    rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
    assert [(r["account"], r["provider"], r["project"], r["requests"], r["total"]) for r in rows] == [
        ("", OTHER_TOOL, "", "1", "0"),
        ("'=工作", TOOL, "~/shop", "1", "100"),
    ]
    assert rows[0]["unknown_requests"] == "1"


def test_members_have_their_own_sum_of_the_month(hub: Hub) -> None:
    person = uuid.uuid4()
    start = datetime(NOON.year, NOON.month, 1, tzinfo=UTC)
    take(
        hub,
        report("a", user_id=person, at=start),
        report("b", user_id=person, at=start - timedelta(minutes=1)),
    )
    assert hub.call("GET", "/usage/members") == [{"user_id": str(person), "tokens": 100}]


def test_a_month_of_200_000_records_is_added_up_quickly(hub: Hub) -> None:
    accounts = [hub.account(f"账号 {n}") for n in range(8)]
    start = NOON - timedelta(days=29)
    count = 200_000
    with hub.session() as session:
        for begin in range(0, count, 20_000):
            session.execute(
                insert(UsageRecord),
                [
                    {
                        "id": uuid.UUID(int=n + 1),
                        "workspace_id": hub.ws,
                        "source": "tool",
                        "provider": (TOOL, OTHER_TOOL)[n % 2],
                        "external_id": f"m{n}",
                        "response_id": f"m{n}",
                        "superseded": False,
                        "account_id": accounts[n % 8],
                        "device_id": None,
                        "model": f"model-{n % 5}",
                        "project": f"~/code/p{n % 20}",
                        "conversation_id": "",
                        "at": (at := start + timedelta(seconds=n * 29 * 86400 / count)),
                        "slot": int(at.timestamp()) // 900,
                        "known": True,
                        "input": 10,
                        "cache_read": 100,
                        "cache_write": 0,
                        "output": 5,
                        "total": 115,
                        "recorded_at": NOON,
                    }
                    for n in range(begin, begin + 20_000)
                ],
            )
    with hub.session() as session:
        plans: list[str] = []
        if session.get_bind().dialect.name == "sqlite":
            explain(session, plans)
        started = time.perf_counter()
        # At the time of the last record: in the evening it is already the next day in Shanghai.
        shanghai = ZoneInfo("Asia/Shanghai")
        out = service.report(session, hub.ws, days=30, tz=shanghai, names=service.Names(), now=NOON)
        seconds = time.perf_counter() - started
    assert out.requests == count and out.total.total == count * 115
    assert len(out.by_account) == 8 and len(out.by_project) == 20
    assert all("USING INDEX ix_usage_records_workspace_id_slot" in p for p in plans if "usage_records" in p)
    # About 0.3 s on a quiet machine. The limit is for a mistake, not for a slow one.
    assert seconds < 5.0, f"{seconds:.2f} s"


def explain(session: Session, plans: list[str]) -> None:
    """Collect how SQLite goes about every query of the session."""

    def before(conn: Any, cursor: Any, statement: str, parameters: Any, *_: Any) -> None:
        if statement.startswith("SELECT"):
            cursor.execute(f"EXPLAIN QUERY PLAN {statement}", parameters)
            plans.extend(row[3] for row in cursor.fetchall())

    connection = session.connection()
    events.listen(connection, "before_cursor_execute", before)
