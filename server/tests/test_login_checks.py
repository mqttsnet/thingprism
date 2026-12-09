"""Login checks: whether an account is still signed in, looked at in the background on its runner.
Started by hand, for several accounts at once, or before a scheduled post. The runner side is scripted
with FakeRunner here; test_runner.py runs real checks in Chromium against the mock platforms."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.modules.accounts.models import BrowserSession, PlatformAccount
from thingprism.modules.dispatch import service as dispatch

from .conftest import OWNER, add_member, login_as
from .test_publishing import Desk, login_owner


@pytest.fixture
def desk(app: FastAPI, client: TestClient, workspace_id: str) -> Desk:
    return Desk(app, client, workspace_id)


def _check(desk: Desk, account_id: str) -> str:
    started = desk.client.post(f"{desk.base}/accounts/{account_id}/sessions", json={"kind": "check"})
    assert started.status_code == 201, started.text
    return started.json()["id"]


def _account(desk: Desk, account_id: str) -> dict[str, Any]:
    return desk.client.get(f"{desk.base}/accounts/{account_id}").json()


def _activity(desk: Desk, account_id: str) -> list[dict[str, Any]]:
    response = desk.client.get(f"{desk.base}/accounts/{account_id}/activity")
    assert response.status_code == 200, response.text
    return response.json()["items"]


def _sweep(app: FastAPI, lead: timedelta | None = None) -> None:
    with app.state.session_factory() as session:
        dispatch.sweep(session, app.state.session_hub, check_lead=lead)
        session.commit()


def test_a_check_puts_what_it_found_on_the_account(desk: Desk) -> None:
    account = desk.account("主号")
    signed_in_at = account["last_login_at"]
    assert account["checking"] is False
    sid = _check(desk, account["id"])
    # Waiting for its runner, the check holds nothing: a post could still go first.
    assert _account(desk, account["id"])["lease"] is None
    assert _account(desk, account["id"])["checking"] is True

    task = desk.runner.next()
    assert task is not None and task["kind"] == "session" and task["session_kind"] == "check"
    assert task["session_id"] == sid and task["check_url"]
    assert _account(desk, account["id"])["lease"]["holder_kind"] == "check"

    desk.runner.end(sid, reason="登录已失效", logged_in=False, exit_ip="203.0.113.9", exit_location="上海")
    found = _account(desk, account["id"])
    assert found["status"] == "logged_out" and "检查时发现登录已失效" in found["status_reason"]
    assert found["last_checked_at"] is not None and found["lease"] is None and found["checking"] is False
    assert found["environment"]["exit_ip"] == "203.0.113.9"
    ended = desk.client.get(f"{desk.base}/browser-sessions/{sid}").json()
    assert ended["status"] == "closed" and ended["end_reason"] == "登录已失效"
    [entry, *_] = _activity(desk, account["id"])
    assert entry["action_label"] == "检查登录" and entry["actor_name"] == OWNER["display_name"]
    assert entry["details"]["result"] == "登录已失效"

    # Signed in again: the status recovers, but a check is not a login.
    sid = _check(desk, account["id"])
    desk.runner.next()
    desk.runner.end(sid, reason="登录正常", logged_in=True, exit_ip="203.0.113.10")
    found = _account(desk, account["id"])
    assert found["status"] == "active" and found["status_reason"] is None
    assert found["last_login_at"] == signed_in_at
    # The exit moved since the last check: shown now rather than when the next post runs.
    assert found["environment"]["exit_changed"] is True

    # Signed out, then still signed out: the reason it shows (here: found by the first check) stays.
    for _ in range(2):
        sid = _check(desk, account["id"])
        desk.runner.next()
        desk.runner.end(sid, reason="登录已失效", logged_in=False)
    assert _account(desk, account["id"])["status_reason"] == "检查时发现登录已失效，需要重新登录"
    assert [e["details"]["result"] for e in _activity(desk, account["id"])[:2]] == ["仍未登录", "登录已失效"]

    sid = _check(desk, account["id"])
    desk.runner.next()
    desk.runner.end(sid, reason="平台要求验证", challenge=True)
    found = _account(desk, account["id"])
    assert found["status"] == "needs_verification" and found["paused"] is True

    # A check that could not look changes nothing but says why.
    sid = _check(desk, account["id"])
    desk.runner.next()
    desk.runner.end(sid, reason="代理不可用：连接超时", failed=True)
    found = _account(desk, account["id"])
    assert found["status"] == "needs_verification" and found["lease"] is None
    assert desk.client.get(f"{desk.base}/browser-sessions/{sid}").json()["status"] == "failed"
    assert _activity(desk, account["id"])[0]["details"]["result"] == "代理不可用：连接超时"


def test_checks_give_way_to_members_and_posts(desk: Desk) -> None:
    a, b, c = desk.account("主号"), desk.account("小号"), desk.account("三号")
    check_a = _check(desk, a["id"])
    job = desk.publish(b["id"]).json()["jobs"][0]
    # Posts go before checks…
    first = desk.runner.next()
    assert first is not None and first["kind"] == "publish" and first["job_id"] == job["id"]
    # …and a busy account cannot start a check.
    busy = desk.client.post(f"{desk.base}/accounts/{b['id']}/sessions", json={"kind": "check"})
    assert busy.status_code == 409
    second = desk.runner.next(busy=[b["environment"]["id"]])
    assert second is not None and second["session_id"] == check_a

    # A member who wants the browser does not wait behind a check that has not started.
    waiting = _check(desk, c["id"])
    login = desk.client.post(f"{desk.base}/accounts/{c['id']}/sessions", json={"kind": "login"})
    assert login.status_code == 201, login.text
    dropped = desk.client.get(f"{desk.base}/browser-sessions/{waiting}").json()
    assert dropped["status"] == "failed" and "检查已取消" in dropped["end_reason"]
    # A check that has started finishes first.
    running = desk.client.post(f"{desk.base}/accounts/{a['id']}/sessions", json={"kind": "login"})
    assert running.status_code == 409 and "正在检查登录" in running.json()["error"]["message"]


def test_several_accounts_are_checked_at_once(app: FastAPI, desk: Desk) -> None:
    a, b = desk.account("主号"), desk.account("小号")
    loose = desk.account("没有节点", login=False, runner=False)
    batch = desk.client.post(
        f"{desk.base}/accounts/batch",
        json={"account_ids": [a["id"], b["id"], loose["id"]], "change": {"action": "check_login"}},
    )
    assert batch.status_code == 200, batch.text
    assert batch.json()["done"] == [a["id"], b["id"]]
    [skipped] = batch.json()["skipped"]
    assert skipped["name"] == "没有节点" and "执行节点" in skipped["reason"]
    with app.state.session_factory() as session:
        queued = session.scalars(
            select(BrowserSession.account_id).where(BrowserSession.kind == "check")
        ).all()
    assert sorted(map(str, queued)) == sorted([a["id"], b["id"]])

    # Operators may check the accounts granted to them, and only those.
    add_member(app, desk.workspace_id, "op@example.com", "operator")
    login_as(desk.client, "op@example.com")
    mine = desk.client.post(
        f"{desk.base}/accounts/batch", json={"account_ids": [a["id"]], "change": {"action": "check_login"}}
    ).json()
    assert mine["done"] == [] and "权限" in mine["skipped"][0]["reason"]
    assert desk.client.get(f"{desk.base}/accounts/{a['id']}/activity").status_code == 403
    login_owner(desk.client)


def test_accounts_with_a_post_coming_up_are_checked_before_it(app: FastAPI, desk: Desk) -> None:
    soon, later, recent = desk.account("一小时后"), desk.account("五小时后"), desk.account("刚检查过")
    now = datetime.now(UTC)
    with app.state.session_factory.begin() as session:
        # Logged in a while ago, except one account checked an hour ago.
        session.execute(update(PlatformAccount).values(last_login_at=now - timedelta(hours=7)))
        session.execute(
            update(PlatformAccount)
            .where(PlatformAccount.name == "刚检查过")
            .values(last_checked_at=now - timedelta(hours=1))
        )
    for account, hours in ((soon, 1), (later, 5), (recent, 1)):
        start = (now + timedelta(hours=hours)).isoformat()
        assert desk.publish(account["id"], start_at=start).status_code == 201

    _sweep(app)  # without a lead time nothing is checked
    with app.state.session_factory() as session:
        assert session.scalars(select(BrowserSession).where(BrowserSession.kind == "check")).all() == []

    _sweep(app, timedelta(hours=2))
    _sweep(app, timedelta(hours=2))  # once is enough
    with app.state.session_factory() as session:
        [row] = session.scalars(select(BrowserSession).where(BrowserSession.kind == "check")).all()
        assert str(row.account_id) == soon["id"] and row.started_by is None
        sid = str(row.id)

    task = desk.runner.next()
    assert task is not None and task["session_id"] == sid
    desk.runner.end(sid, reason="登录已失效", logged_in=False)
    assert _account(desk, soon["id"])["status"] == "logged_out"
    assert _activity(desk, soon["id"])[0]["actor_name"] == "系统（发布前检查）"

    # Checked a moment ago: the next sweeps leave it alone, even though it is still not signed in.
    _sweep(app, timedelta(hours=2))
    with app.state.session_factory() as session:
        assert len(session.scalars(select(BrowserSession).where(BrowserSession.kind == "check")).all()) == 1


def test_checks_that_wait_or_run_too_long_are_dropped(app: FastAPI, desk: Desk) -> None:
    a, b = desk.account("主号"), desk.account("小号")
    running, waiting = _check(desk, a["id"]), _check(desk, b["id"])
    task = desk.runner.next()
    assert task is not None and task["session_id"] == running

    _sweep(app)  # a check sends no frames: a minute of quiet is not a lost runner
    assert desk.client.get(f"{desk.base}/browser-sessions/{running}").json()["status"] == "open"

    now = datetime.now(UTC)
    with app.state.session_factory.begin() as session:
        session.execute(
            update(BrowserSession)
            .where(BrowserSession.account_id == uuid.UUID(a["id"]))
            .values(opened_at=now - timedelta(minutes=4), heartbeat_at=now - timedelta(minutes=4))
        )
        session.execute(
            update(BrowserSession)
            .where(BrowserSession.account_id == uuid.UUID(b["id"]))
            .values(created_at=now - timedelta(minutes=31), heartbeat_at=now - timedelta(minutes=31))
        )
    _sweep(app)
    lost = desk.client.get(f"{desk.base}/browser-sessions/{running}").json()
    assert lost["status"] == "failed" and "没有回报" in lost["end_reason"]
    late = desk.client.get(f"{desk.base}/browser-sessions/{waiting}").json()
    assert late["status"] == "failed" and "还没轮到" in late["end_reason"]
    assert _account(desk, a["id"])["lease"] is None
