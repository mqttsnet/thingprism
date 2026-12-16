"""Page changes and paused platform queues, through the runner protocol: a page change before
submitting is a plain failure; repeated on several accounts it pauses the platform's queue once,
until an admin resumes it. A page change after submitting still waits for a person (R4)."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update

from thingprism.core.db import utcnow
from thingprism.modules.publishing.models import PublishAttempt

from .conftest import add_member, login_as
from .test_publishing import Desk, login_owner


@pytest.fixture
def desk(app: FastAPI, client: TestClient, workspace_id: str) -> Desk:
    return Desk(app, client, workspace_id)


def _changed(desk: Desk, account: dict[str, Any], step: str = "上传入口") -> dict[str, Any]:
    """Publish once on the account; the runner finds the platform's page changed at ``step``."""
    job = desk.publish(account["id"]).json()["jobs"][0]
    task = desk.runner.next()
    assert task is not None and task["job_id"] == job["id"]
    ack = desk.runner.report(task, "page_changed", message=f"平台页面变了：{step}（没有找到）", step=step)
    assert ack == {"ok": True, "stop": True, "message": ""}
    return desk.job(job["id"])


def _pauses(desk: Desk) -> list[dict[str, Any]]:
    response = desk.client.get(f"{desk.base}/publish/pauses")
    assert response.status_code == 200, response.text
    return response.json()


def _audit(desk: Desk, action: str) -> list[dict[str, Any]]:
    items = desk.client.get(f"{desk.base}/audit", params={"group": "publish", "limit": 100}).json()["items"]
    return [e for e in items if e["action"] == action]


def _notifications(desk: Desk, category: str) -> list[dict[str, Any]]:
    items = desk.client.get(f"{desk.base}/notifications", params={"limit": 100}).json()["items"]
    return [n for n in items if n["category"] == category]


def test_a_page_change_fails_the_job_with_its_step_and_can_be_retried(desk: Desk) -> None:
    account = desk.account("主号")
    job = _changed(desk, account)
    assert job["status"] == "failed" and job["phase"] == "ready" and job["needs_review"] is False
    assert job["reason"] == "page_changed" and job["reason_step"] == "上传入口"
    assert job["message"] == "平台页面变了：上传入口。没有发出，平台适配更新后可以重试"
    [attempt] = job["attempts_detail"]
    assert attempt["outcome"] == "page_changed" and attempt["step"] == "上传入口"
    assert attempt["message"] == "平台页面变了：上传入口（没有找到）"
    [failed] = _audit(desk, "publish.failed")
    assert failed["details"]["code"] == "page_changed" and failed["details"]["step"] == "上传入口"
    # One page change is not a pattern: the platform keeps publishing.
    assert _pauses(desk) == []

    # Nothing was sent, so it is retried without a review, and the reason goes with the new attempt.
    retried = desk.act(job["id"], "retry")
    assert retried.status_code == 200, retried.text
    assert retried.json()["reason"] is None and retried.json()["reason_step"] is None
    task = desk.runner.next()
    assert task is not None and task["attempt_no"] == 2
    desk.runner.report(task, "succeeded", message="发布成功", receipt_url="https://creator.example/ok")
    done = desk.job(job["id"])
    assert done["status"] == "succeeded" and done["reason"] is None
    assert [a["outcome"] for a in done["attempts_detail"]] == ["page_changed", "succeeded"]


def test_page_changes_on_several_accounts_pause_the_platform_once(app: FastAPI, desk: Desk) -> None:
    a, b, c = desk.account("主号"), desk.account("小号"), desk.account("备用号")
    _changed(desk, a)
    _changed(desk, b, "发布按钮")
    assert _pauses(desk) == []
    waiting = desk.publish(c["id"]).json()["jobs"][0]
    running = desk.runner.next()
    assert running is not None and running["job_id"] == waiting["id"]
    _changed(desk, a)  # the third, on two accounts: the platform pauses

    [pause] = _pauses(desk)
    assert pause["platform"] == "xiaohongshu" and pause["platform_name"] == "小红书"
    assert pause["reason"] == "page_changed" and pause["step"] == "上传入口"
    assert pause["paused_by_name"] is None
    assert "2 个账号的 3 次发布" in pause["message"]
    [paused] = _audit(desk, "publish.platform_paused")
    assert paused["actor_name"] == "风控" and paused["target_label"] == "小红书"
    assert paused["details"]["steps"] == ["上传入口", "发布按钮"]

    # Due jobs wait; nothing is lost.
    queued = desk.publish(b["id"]).json()["jobs"][0]
    assert desk.runner.next() is None
    assert desk.job(queued["id"])["waiting"] == "小红书的发布页变了，发布队列已暂停，管理员恢复后自动开始"
    assert _pauses(desk)[0]["waiting"] == 1

    # A job that was already running reports one more page change: still one pause, one notice.
    desk.runner.report(running, "page_changed", message="平台页面变了：上传入口（没有找到）", step="上传入口")
    assert len(_audit(desk, "publish.platform_paused")) == 1
    [notice] = _notifications(desk, "platform_paused")
    assert notice["title"] == "小红书的发布队列已暂停" and notice["level"] == "error"
    assert "平台页面变了：上传入口" in notice["detail"] and notice["link"].endswith(
        "/publish?platform=xiaohongshu"
    )
    # The account breaker is untouched by the pause: no account was failing 3 times in a row.
    assert not any(x["paused"] for x in desk.client.get(f"{desk.base}/accounts").json())

    # Only admins resume; then the queue carries on.
    add_member(app, desk.workspace_id, "operator@example.com", "operator")
    login_as(desk.client, "operator@example.com")
    assert desk.client.delete(f"{desk.base}/publish/pauses/xiaohongshu").status_code == 403
    login_owner(desk.client)
    assert desk.client.delete(f"{desk.base}/publish/pauses/xiaohongshu").status_code == 204
    assert _pauses(desk) == []
    [resumed] = _audit(desk, "publish.platform_resumed")
    assert resumed["details"]["code"] == "page_changed" and resumed["details"]["waiting"] == 1
    task = desk.runner.next()
    assert task is not None and task["job_id"] == queued["id"]

    # Page changes from before the resume no longer count: one more does not pause it again.
    desk.runner.report(task, "page_changed", message="平台页面变了：上传入口（没有找到）", step="上传入口")
    assert _pauses(desk) == []
    assert desk.client.delete(f"{desk.base}/publish/pauses/xiaohongshu").status_code == 204  # no-op


def test_page_changes_on_one_account_only_leave_the_platform_running(desk: Desk) -> None:
    """One account may see a page the platform is still trying out; its own breaker stops it."""
    account = desk.account("主号")
    for _ in range(3):
        _changed(desk, account)
    assert _pauses(desk) == []
    state = desk.client.get(f"{desk.base}/accounts/{account['id']}").json()
    assert state["paused"] is True and "连续 3 次" in state["paused_reason"]


def test_a_success_or_an_hour_in_between_starts_the_count_again(app: FastAPI, desk: Desk) -> None:
    a, b, c = desk.account("主号"), desk.account("小号"), desk.account("备用号")
    _changed(desk, a)
    _changed(desk, b)
    desk.publish(c["id"])
    task = desk.runner.next()
    assert task is not None
    desk.runner.report(task, "succeeded", message="发布成功")  # the page works after all
    _changed(desk, c)
    assert _pauses(desk) == []

    # More than an hour ago no longer counts either.
    with app.state.session_factory.begin() as session:
        session.execute(update(PublishAttempt).values(ended_at=utcnow() - timedelta(hours=2)))
    _changed(desk, a)
    _changed(desk, b)
    assert _pauses(desk) == []
    _changed(desk, c)
    assert len(_pauses(desk)) == 1


def test_a_page_change_after_submitting_waits_for_a_person(desk: Desk) -> None:
    """R4: once the publish button may have been clicked, nobody knows whether it went out."""
    a, b = desk.account("主号"), desk.account("小号")
    _changed(desk, a)
    _changed(desk, b)
    job = desk.publish(a["id"]).json()["jobs"][0]
    task = desk.runner.next()
    assert task is not None
    desk.runner.report(task, "submitting")
    desk.runner.report(task, "page_changed", message="平台页面变了：发布按钮（没有找到）", step="发布按钮")
    after = desk.job(job["id"])
    assert after["status"] == "awaiting_confirmation" and after["phase"] == "unknown"
    assert after["needs_review"] is True and after["reason"] is None
    refused = desk.act(job["id"], "retry")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "publish_needs_review"
    # Not a definite page change: it does not count towards pausing the platform.
    assert _pauses(desk) == []


def test_admins_pause_a_platform_by_hand(app: FastAPI, desk: Desk) -> None:
    account = desk.account("主号")
    paused = desk.client.put(f"{desk.base}/publish/pauses/xiaohongshu", json={"reason": "平台在维护"})
    assert paused.status_code == 200, paused.text
    assert paused.json()["reason"] == "manual" and paused.json()["message"] == "平台在维护"
    assert paused.json()["paused_by_name"]
    again = desk.client.put(f"{desk.base}/publish/pauses/xiaohongshu", json={"reason": "又一次"})
    assert again.status_code == 200 and again.json()["message"] == "平台在维护"
    assert len(_audit(desk, "publish.platform_paused")) == 1
    # The admin who paused it is not told about it; other admins are.
    assert _notifications(desk, "platform_paused") == []

    job = desk.publish(account["id"]).json()["jobs"][0]
    assert desk.runner.next() is None
    assert desk.job(job["id"])["waiting"] == "小红书的发布队列已被管理员暂停，恢复后自动开始"
    # Other platforms are not affected, and an unknown one is refused.
    assert desk.client.get(f"{desk.base}/publish/pauses").json()[0]["platform"] == "xiaohongshu"
    unknown = desk.client.put(f"{desk.base}/publish/pauses/nowhere", json={})
    assert unknown.status_code == 422, unknown.text

    add_member(app, desk.workspace_id, "operator@example.com", "operator")
    login_as(desk.client, "operator@example.com")
    assert desk.client.put(f"{desk.base}/publish/pauses/douyin", json={}).status_code == 403
    assert len(desk.client.get(f"{desk.base}/publish/pauses").json()) == 1  # everyone may look
    login_owner(desk.client)
    assert desk.client.delete(f"{desk.base}/publish/pauses/xiaohongshu").status_code == 204
    task = desk.runner.next()
    assert task is not None and task["job_id"] == job["id"]
