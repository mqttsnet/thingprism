"""Quotas (modules/accounts/quota.py, keeper.py): numbers with their time, failures that change nothing,
a jump that is confirmed first, and when an account is read again."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.integrations.providers.base import QuotaReading, QuotaWindow, Resets
from thingprism.modules.accounts import resetting, service
from thingprism.modules.accounts.keeper import AccountKeeper
from thingprism.modules.accounts.models import Account, QuotaState
from thingprism.modules.accounts.quota import next_reading, resets_left
from thingprism.modules.notifications.models import Notification

from .hub import KEY_PROVIDER, TOOL, Hub

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
FIVE = timedelta(minutes=5)


def shown(hub: Hub, account: uuid.UUID) -> dict[str, Any]:
    return hub.call("GET", f"/accounts/{account}")["quota"]


def read(
    hub: Hub, account: uuid.UUID, left: int | None = None, at: datetime | None = None, **more: Any
) -> None:
    at = at or utcnow()
    windows = (
        [QuotaWindow(kind="week", remaining=left, resets_at=at + timedelta(days=2))]
        if left is not None
        else []
    )
    reading = QuotaReading(windows=windows, source="cli", observed_at=at, **more)
    hub.with_session(lambda s: service.record_quota(s, account, reading, at))


def test_a_failed_reading_keeps_the_numbers_and_says_why(hub: Hub) -> None:
    account = hub.account()
    read(hub, account, error=reason("tool_timeout", tool="X"))
    never = shown(hub, account)
    assert (never["windows"], never["observed_at"], never["stale"]) == ([], None, True)
    assert never["error"]["code"] == "tool_timeout"
    then = utcnow() - timedelta(minutes=10)
    read(hub, account, 62, at=then)
    read(hub, account, error=reason("tool_timeout", tool="X"))
    out = shown(hub, account)
    assert out["windows"][0]["remaining"] == 62, "not cleared"
    assert datetime.fromisoformat(out["observed_at"]) == then and out["stale"] is False
    assert out["error"]["params"] == {"tool": "X"}
    read(hub, account, 60)
    assert shown(hub, account)["error"] is None


def test_the_workspace_is_noted_with_the_first_reading_and_then_has_to_stay(hub: Hub) -> None:
    """Accounts from before 0.2.0 have the address alone. Nobody is told that it is another account."""
    account = hub.account(identity_key="p1", email="a@example.com")
    read(hub, account, 62)
    assert hub.row(account).identity_key == "p1"
    read(hub, account, 60, workspace="w1")
    assert (hub.row(account).identity_key, hub.row(account).status) == ("p1.w1", "ok")
    read(hub, account, 58)  # an older version again
    read(hub, account, 57, workspace="w1")
    assert hub.row(account).status == "ok"
    read(hub, account, 99, workspace="w2")
    row, out = hub.row(account), shown(hub, account)
    assert (row.status, row.identity_key) == ("needs_login", "p1.w1")
    assert row.status_reason is not None and row.status_reason.code == "other_workspace"
    assert out["windows"][0]["remaining"] == 57, "those are the numbers of another quota"
    nobody = hub.account("无名", identity_key=None)
    read(hub, nobody, 50, workspace="w1")
    assert (hub.row(nobody).identity_key, hub.row(nobody).status) == (None, "ok")


def resets(count: int, *days: float) -> Resets:
    return Resets(count=count, until=[utcnow() + timedelta(days=d) for d in days])


def test_resets_are_shown_as_long_as_they_last(hub: Hub) -> None:
    account = hub.account()
    read(hub, account, 62)
    assert shown(hub, account)["resets"] is None
    read(hub, account, 62, resets=resets(0))
    assert shown(hub, account)["resets"] is None, "none is not worth a line"
    read(hub, account, 62, resets=resets(2))
    assert shown(hub, account)["resets"] == {"count": 2, "until": None}
    both = resets(3, 20, 4)
    read(hub, account, 62, resets=both)
    assert shown(hub, account)["resets"]["count"] == 3
    assert datetime.fromisoformat(shown(hub, account)["resets"]["until"]) == both.until[1]
    read(hub, account, error=reason("tool_timeout", tool="X"))
    assert shown(hub, account)["resets"]["count"] == 3, "like the numbers, it stays when a reading fails"
    with hub.session() as session:
        state = session.get_one(QuotaState, account)
        later = resets_left(state, utcnow() + timedelta(days=5))
        assert later is not None and (later.count, later.until) == (2, both.until[0])
        state.resets = resets(1, -1).model_dump(mode="json")
    assert shown(hub, account)["resets"] is None, "it has lapsed since"


def test_resets_are_nothing_a_pool_counts(hub: Hub) -> None:
    empty, other = hub.account("甲"), hub.account("乙")
    read(hub, empty, 0, resets=resets(2, 5))
    read(hub, other, 3)
    made = hub.call(
        "POST",
        "/pools",
        status=201,
        json={"name": "x", "provider": TOOL, "account_ids": [str(empty), str(other)]},
    )
    assert made["next_account_id"] == str(other)
    read(hub, other, 0)
    [pool] = hub.call("GET", "/pools")
    assert (pool["next_account_id"], pool["next_reason"]["code"], pool["remaining"]) == (
        None,
        "all_used_up",
        0,
    )


def test_a_reset_that_is_about_to_lapse_is_said_twice_and_then_forgotten(hub: Hub) -> None:
    account = hub.account("公司")
    until = utcnow() + timedelta(days=10)
    read(hub, account, 62, resets=Resets(count=1, until=[until]))

    def told(before: timedelta) -> list[str]:
        with hub.session() as session:
            for _ in range(2):
                resetting.tell(session, until - before)
            rows = session.scalars(
                select(Notification).where(Notification.ref_id == account, Notification.settled_at.is_(None))
            ).all()
            assert all(r.card is not None and r.card.line.code == "line_reset_lapses" for r in rows)
            return [r.title_reason.code for r in rows if r.title_reason is not None]

    assert told(timedelta(days=4)) == []
    assert told(timedelta(days=3)) == told(timedelta(days=2)) == ["note_reset_lapses"]
    assert told(timedelta(hours=20)) == told(timedelta(hours=1)) == ["note_reset_last_day"]
    assert told(timedelta(0)) == [], "it has lapsed"
    with hub.session() as session:
        assert session.scalar(select(func.count()).select_from(Notification)) == 2
    assert told(timedelta(hours=5)) == ["note_reset_last_day"]
    for _ in range(2):  # used: the number jumps up, and is read once more before it is believed
        read(hub, account, 100)
    assert told(timedelta(hours=5)) == []


def test_old_numbers_are_marked_and_so_are_windows_that_have_reset(hub: Hub) -> None:
    account = hub.account()
    read(hub, account, 62, at=utcnow() - timedelta(hours=2))
    assert shown(hub, account)["stale"] is True
    other = hub.account("乙")
    hub.quota(other, 40, 50, at=utcnow() - timedelta(minutes=9), five_resets=timedelta(minutes=5))
    assert shown(hub, other)["stale"] is True, "the five hours have begun again since"


def test_a_number_that_jumps_up_is_confirmed_before_it_is_believed(hub: Hub) -> None:
    account = hub.account()
    read(hub, account, 5)
    read(hub, account, 100)
    assert shown(hub, account)["windows"][0]["remaining"] == 5
    with hub.session() as session:
        again = session.get_one(QuotaState, account).next_at
    assert again is not None and again - utcnow() <= timedelta(minutes=1)
    read(hub, account, 99)
    assert shown(hub, account)["windows"][0]["remaining"] == 99
    read(hub, account, 40)
    assert shown(hub, account)["windows"][0]["remaining"] == 40, "going down needs no second look"


def test_a_reading_that_finds_nobody_signed_in_says_so(hub: Hub) -> None:
    account = hub.account()
    read(hub, account, error=reason("sign_in_needed", tool="X"))
    out = hub.call("GET", f"/accounts/{account}")
    assert (out["status"], out["status_reason"]["code"]) == ("needs_login", "sign_in_needed")
    read(hub, account, 50)
    assert hub.call("GET", f"/accounts/{account}")["status"] == "ok"


@pytest.mark.parametrize(
    ("more", "minutes"),
    [
        ({"in_use": True}, 5),
        ({"in_use": False}, 10),
        ({"in_use": True, "left": 20}, 1),
        ({"in_use": False, "left": 20}, 10),
        ({"in_use": True, "left": 0}, 10),
        ({"in_use": True, "failures": 1}, 10),
        ({"in_use": True, "failures": 9}, 30),
        ({"in_use": False, "confirm": True}, 1),
        ({"in_use": False, "left": 50, "resets": 4}, 5),
        ({"in_use": False, "left": 50, "resets": -4}, 10),
    ],
)
def test_when_an_account_is_read_again(more: dict[str, Any], minutes: int) -> None:
    left, resets = more.pop("left", 80), more.pop("resets", 600)
    windows = [QuotaWindow(kind="week", remaining=left, resets_at=NOW + timedelta(minutes=resets))]
    again = next_reading(NOW, every=FIVE, limit=15, windows=windows, **more)
    assert again - NOW == timedelta(minutes=minutes)


def test_the_keeper_asks_a_few_at_a_time_and_only_where_it_helps(hub: Hub) -> None:
    computer = hub.computer()
    here = [hub.account(f"账号 {n}", computer=computer) for n in range(6)]
    hub.account("没有电脑")
    hub.account("公司", provider=KEY_PROVIDER)
    paused, signed_out = hub.account("停用", computer=computer), hub.account("过期", computer=computer)
    with hub.session() as session:
        service.get(session, hub.ws, paused).paused = True
        service.get(session, hub.ws, signed_out).status = "needs_login"
        service.touch(session, here[5])
    state = hub.app.state
    keeper = AccountKeeper(state.session_factory, box=state.secret_box, outbound=state.outbound)
    now = utcnow()

    assert keeper.tick(now) == 4
    first = [c.payload["account"]["id"] for c in computer.commands() if c.kind == "quota"]
    assert first[0] == str(here[5]), "the one in use comes first"
    assert keeper.tick(now) == 2, "nobody is asked twice"
    asked = first + [c.payload["account"]["id"] for c in computer.commands()]
    assert sorted(asked) == sorted(map(str, here))
    assert keeper.tick(now + timedelta(seconds=30)) == 0
    computer.set(last_seen_at=now - timedelta(hours=1))
    assert keeper.tick(now + timedelta(minutes=20)) == 0, "the computer is away"


def test_imported_keys_are_tried_in_the_background(hub: Hub) -> None:
    hub.serve_keys()
    text = f"{KEY_PROVIDER} 好 sk-good-0123456789abcdef\n{KEY_PROVIDER} 坏 sk-bad-0123456789abcdef"
    hub.call("POST", "/accounts/import", json={"text": text})
    state = hub.app.state
    keeper = AccountKeeper(state.session_factory, box=state.secret_box, outbound=state.outbound)
    keeper.tick(utcnow())
    states = {a["name"]: a["status"] for a in hub.call("GET", "/accounts")}
    assert states == {"好": "ok", "坏": "needs_login"}


def test_low_quota_is_told_once(hub: Hub) -> None:
    account = hub.account("工作")
    assert hub.call("PUT", "/account-settings", json={"quota_refresh_minutes": 10, "low_quota_percent": 20})
    for left in (30, 18, 12):
        read(hub, account, left)
    [note] = hub.call("GET", "/notifications?category=quota_low")["items"]
    assert note["title_reason"] == {
        "code": "note_quota_low",
        "text": "「工作」只剩 18%",
        "params": {"name": "工作", "left": 18},
    }
    pool = {"name": "池", "provider": TOOL, "account_ids": [str(hub.account("乙"))]}
    hub.call("POST", "/pools", status=201, json=pool)
    other = uuid.UUID(pool["account_ids"][0])  # type: ignore[index]
    read(hub, other, 3)
    assert len(hub.call("GET", "/notifications?category=quota_low")["items"]) == 1, "its pool speaks for it"


def test_a_quota_that_is_back_is_told_once(hub: Hub) -> None:
    """When a reading shows it. The hour of the reset alone tells nothing."""
    account = hub.account("我的账号")
    now = utcnow()

    def told() -> list[str]:
        notes = hub.call("GET", "/notifications")["items"]
        return [n["title"] for n in notes if n["category"] == "quota_back"]

    read(hub, account, 60, at=now)
    read(hub, account, 0, at=now)
    assert told() == []
    after_the_reset = now + timedelta(days=3)
    read(hub, account, error=reason("tool_timeout", tool="X"), at=after_the_reset)
    assert told() == [], "nobody could look"

    for left in (100, 90):
        read(hub, account, left, at=after_the_reset)
    assert told() == ["「我的账号」的额度恢复了"]


def test_a_paused_account_says_nothing(hub: Hub) -> None:
    account = hub.account("停用的")
    read(hub, account, 0)
    with hub.session() as session:
        session.get_one(Account, account).paused = True
    read(hub, account, 100)
    read(hub, account, 100)
    assert "quota_back" not in [n["category"] for n in hub.call("GET", "/notifications")["items"]]
