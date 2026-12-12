"""Publishing rules R1–R7 (docs/product-blueprint.md §2), driven through the HTTP API and the
runner protocol the way a remote runner uses it."""

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update

from thingprism.modules.accounts.models import Runner
from thingprism.modules.dispatch import service as dispatch
from thingprism.modules.publishing import service as publishing

from .conftest import OWNER, add_member, login_as, png_bytes, upload, use_csrf
from .test_content import Editor, doc, figure, para
from .test_variants import Variant


class FakeRunner:
    """A remote runner: its own HTTP client (no cookies), authenticated with its token."""

    def __init__(self, app: FastAPI, token: str) -> None:
        self.http = TestClient(app)
        self.http.headers["Authorization"] = f"Bearer {token}"

    def hello(self, environments: list[str] | None = None) -> dict[str, Any]:
        response = self.http.post(
            "/api/runner/hello",
            json={
                "version": "test",
                "platforms": ["xiaohongshu"],
                "browser": "Chromium (test)",
                "environments": environments or [],
            },
        )
        assert response.status_code == 200, response.text
        return response.json()

    def next(self, busy: list[str] | None = None) -> dict[str, Any] | None:
        response = self.http.post(
            "/api/runner/next", json={"wait_seconds": 0, "capacity": 1, "busy_environments": busy or []}
        )
        assert response.status_code == 200, response.text
        return response.json()["task"]

    def report(
        self, task: dict[str, Any], state: str, *, attempt_no: int | None = None, **extra: Any
    ) -> dict[str, Any]:
        response = self.http.post(
            f"/api/runner/attempts/{task['attempt_id']}/report",
            json={"attempt_no": attempt_no or task["attempt_no"], "state": state, **extra},
        )
        assert response.status_code == 200, response.text
        return response.json()

    def frame(self, session_id: str, *, logged_in: bool | None = None) -> dict[str, Any]:
        response = self.http.post(
            f"/api/runner/sessions/{session_id}/frame",
            content=b"\xff\xd8\xff\xe0frame",
            headers={
                "Content-Type": "image/jpeg",
                "X-Frame-Meta": json.dumps(
                    {"url": "https://creator.example/", "title": "creator", "logged_in": logged_in}
                ),
            },
        )
        assert response.status_code == 200, response.text
        return response.json()

    def end(self, session_id: str, **body: Any) -> None:
        response = self.http.post(f"/api/runner/sessions/{session_id}/end", json=body)
        assert response.status_code == 204, response.text


class Desk:
    """One workspace with a remote runner, accounts on it and a 小红书 platform version."""

    def __init__(self, app: FastAPI, client: TestClient, workspace_id: str) -> None:
        self.app = app
        self.client = client
        self.workspace_id = workspace_id
        self.base = f"/api/workspaces/{workspace_id}"
        created = client.post(f"{self.base}/runners", json={"name": "机房 A"})
        assert created.status_code == 201, created.text
        self.runner_id = created.json()["id"]
        self.runner = FakeRunner(app, created.json()["token"])
        self.runner.hello()
        self.image = upload(client, workspace_id, "cup.png", png_bytes(7))
        editor = Editor(client, workspace_id, title="手作陶杯")
        editor.save("手作陶杯", doc(para("青色的釉面。"), figure(self.image["id"], "")))
        self.work_id = editor.work["id"]
        work = client.post(f"{self.base}/works/{self.work_id}/variants", json={"platforms": ["xiaohongshu"]})
        assert work.status_code == 200, work.text
        variant_id = next(d["id"] for d in work.json()["documents"] if d["kind"] == "variant")
        self.variant = Variant(client, workspace_id, variant_id)

    def account(self, name: str, *, login: bool = True, runner: bool = True, **extra: Any) -> dict[str, Any]:
        response = self.client.post(
            f"{self.base}/accounts",
            json={
                "platform": "xiaohongshu",
                "name": name,
                "runner_id": self.runner_id if runner else None,
                **extra,
            },
        )
        assert response.status_code == 201, response.text
        account = response.json()
        if login:
            self.login(account["id"])
        return self.client.get(f"{self.base}/accounts/{account['id']}").json()

    def login(self, account_id: str) -> None:
        started = self.client.post(f"{self.base}/accounts/{account_id}/sessions", json={"kind": "login"})
        assert started.status_code == 201, started.text
        task = self.runner.next()
        assert task is not None and task["kind"] == "session" and task["session_id"] == started.json()["id"]
        assert self.runner.frame(task["session_id"], logged_in=True)["closed"] is False
        closed = self.client.post(f"{self.base}/browser-sessions/{task['session_id']}/close")
        assert closed.status_code == 200, closed.text
        assert self.runner.frame(task["session_id"])["closed"] is True
        self.runner.end(task["session_id"], reason="done", logged_in=True)

    def publish(self, *account_ids: str, key: str | None = None, **extra: Any) -> Any:
        # One version to several accounts needs the member's confirmation; these tests give it.
        confirmed = ["same_content_accounts"] if len(account_ids) > 1 else []
        return self.client.post(
            f"{self.base}/publish",
            json={
                "request_key": key or f"req-{uuid.uuid4()}",
                "items": [{"variant_id": self.variant.document_id, "account_ids": list(account_ids)}],
                "confirmed": confirmed,
                **extra,
            },
        )

    def job(self, job_id: str) -> dict[str, Any]:
        response = self.client.get(f"{self.base}/publish/jobs/{job_id}")
        assert response.status_code == 200, response.text
        return response.json()

    def act(self, job_id: str, action: str, **body: Any) -> Any:
        return self.client.post(f"{self.base}/publish/jobs/{job_id}/{action}", json=body)


def login_owner(client: TestClient) -> None:
    client.cookies.clear()
    response = client.post("/api/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    assert response.status_code == 200, response.text
    use_csrf(client)


@pytest.fixture
def desk(app: FastAPI, client: TestClient, workspace_id: str) -> Desk:
    return Desk(app, client, workspace_id)


def test_queued_post_is_a_frozen_snapshot_of_the_revision(desk: Desk) -> None:
    """R5: editing the work after queueing does not change what is sent."""
    account = desk.account("主号")
    desk.variant.edit(title="春天的陶杯", fields={"tags": ["陶瓷"]})
    queued = desk.publish(account["id"])
    assert queued.status_code == 201, queued.text
    job = queued.json()["jobs"][0]
    assert job["status"] == "queued" and job["title"] == "春天的陶杯"
    # Queueing recorded the platform version as a revision.
    assert desk.variant.revisions()[0]["reason"] == "publish"

    desk.variant.edit(title="改过的标题")
    task = desk.runner.next()
    assert task is not None and task["kind"] == "publish"
    assert task["post"]["title"] == "春天的陶杯"
    assert task["post"]["tags"] == ["陶瓷"]
    assert task["post"]["text"] == "青色的釉面。"
    assert [m["sha256"] for m in task["post"]["images"]] == [desk.image["sha256"]]
    # The runner can download what the snapshot references, and nothing else.
    blob = desk.runner.http.get(f"/api/runner/blobs/{desk.image['sha256']}")
    assert blob.status_code == 200 and blob.content == png_bytes(7)
    assert desk.runner.http.get(f"/api/runner/blobs/{'0' * 64}").status_code == 404


def test_the_same_request_creates_its_jobs_once(app: FastAPI, desk: Desk) -> None:
    """R2: same key and content → the same jobs; same key, other content → refused."""
    a, b = desk.account("主号"), desk.account("小号")
    first = desk.publish(a["id"], b["id"], key="dialog-0001")
    again = desk.publish(a["id"], b["id"], key="dialog-0001")
    assert first.status_code == 201 and again.status_code == 201
    assert [j["id"] for j in again.json()["jobs"]] == [j["id"] for j in first.json()["jobs"]]
    assert again.json()["replayed"] is True
    assert desk.client.get(f"{desk.base}/publish/jobs").json()["total"] == 2

    desk.variant.edit(title="另一个标题")
    changed = desk.publish(a["id"], b["id"], key="dialog-0001")
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "publish_request_conflict"

    # Many clicks at once still make one set of jobs.
    results: list[int] = []

    def click() -> None:
        with TestClient(app) as other:
            other.cookies.update(desk.client.cookies)
            use_csrf(other)
            response = other.post(
                f"{desk.base}/publish",
                json={
                    "request_key": "dialog-0002",
                    "items": [{"variant_id": desk.variant.document_id, "account_ids": [a["id"]]}],
                },
            )
            results.append(response.status_code)

    threads = [threading.Thread(target=click) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == [201] * 6
    assert desk.client.get(f"{desk.base}/publish/jobs").json()["total"] == 3


def test_one_operation_per_account_and_awaiting_review_blocks_only_that_account(desk: Desk) -> None:
    """R1: a running or unreviewed job holds its account; other accounts carry on."""
    a, b = desk.account("主号"), desk.account("小号")
    jobs = desk.publish(a["id"], a["id"] if False else b["id"]).json()["jobs"]
    second_a = desk.publish(a["id"]).json()["jobs"][0]

    first = desk.runner.next()
    assert first is not None and first["account_id"] == a["id"]
    other = desk.runner.next()
    assert other is not None and other["account_id"] == b["id"]
    assert desk.runner.next() is None  # a's second job waits for the first
    waiting = desk.job(second_a["id"])
    assert waiting["waiting"] == "等待这个账号的上一项操作结束"

    # The account cannot be logged in to or deleted while a job holds it.
    busy = desk.client.post(f"{desk.base}/accounts/{a['id']}/sessions", json={"kind": "takeover"})
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "account_busy"

    desk.runner.report(first, "submitting")
    desk.runner.report(first, "needs_attention", message="没有看到成功提示")
    assert desk.job(jobs[0]["id"])["status"] == "awaiting_confirmation"
    assert desk.runner.next() is None  # still held until someone checks

    desk.runner.report(other, "succeeded", message="发布成功", receipt_url="https://creator.example/ok")
    assert desk.job(jobs[1]["id"])["status"] == "succeeded"

    confirmed = desk.act(jobs[0]["id"], "confirm", published=True, url="https://www.example/note/1")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["completed_by"] == "user"
    task = desk.runner.next()
    assert task is not None and task["job_id"] == second_a["id"]


def test_reports_for_an_older_attempt_are_dropped(desk: Desk) -> None:
    """R3."""
    account = desk.account("主号")
    job = desk.publish(account["id"]).json()["jobs"][0]
    first = desk.runner.next()
    assert first is not None
    assert desk.runner.report(first, "failed", message="上传入口没找到")["ok"] is True
    assert desk.act(job["id"], "retry").status_code == 200
    second = desk.runner.next()
    assert second is not None and second["attempt_no"] == 2

    stale = desk.runner.report(first, "succeeded", message="迟到的回执")
    assert stale["ok"] is False and stale["stop"] is True
    wrong_number = desk.runner.report(second, "succeeded", attempt_no=1)
    assert wrong_number["ok"] is False
    assert desk.job(job["id"])["status"] == "running"


def test_an_attempt_that_may_have_submitted_is_never_retried_by_itself(app: FastAPI, desk: Desk) -> None:
    """R4: after ``submitting``, a failure or a restart needs a member's review."""
    account = desk.account("主号")
    job = desk.publish(account["id"]).json()["jobs"][0]
    task = desk.runner.next()
    assert task is not None
    assert desk.runner.report(task, "submitting") == {"ok": True, "stop": False, "message": ""}
    # A failure after the click is not a failure: nobody knows whether it went out.
    desk.runner.report(task, "failed", message="页面崩溃")
    after = desk.job(job["id"])
    assert after["status"] == "awaiting_confirmation" and after["phase"] == "unknown"
    assert after["needs_review"] is True

    refused = desk.act(job["id"], "retry")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "publish_needs_review"
    assert desk.act(job["id"], "retry", reviewed_attempt=0).status_code == 409
    assert desk.act(job["id"], "retry", reviewed_attempt=1).status_code == 200

    # A restart while running: the job waits for review and the late report is dropped.
    task = desk.runner.next()
    assert task is not None and task["attempt_no"] == 2
    desk.runner.report(task, "submitting")
    with app.state.session_factory() as session:
        assert publishing.recover_after_restart(session) == 1
        session.commit()
    assert desk.runner.report(task, "succeeded")["ok"] is False
    restarted = desk.job(job["id"])
    assert restarted["status"] == "awaiting_confirmation" and "服务重启" in restarted["message"]
    assert desk.runner.next() is None

    not_there = desk.act(job["id"], "confirm", published=False, reviewed_attempt=2)
    assert not_there.status_code == 200
    assert not_there.json()["status"] == "failed" and not_there.json()["needs_review"] is False
    assert desk.act(job["id"], "retry").status_code == 200


def test_a_semi_automatic_post_is_filled_in_and_published_by_a_member(desk: Desk) -> None:
    """The runner fills the post in and stops before publishing; the member publishes and confirms."""
    account = desk.account("主号")
    created = desk.publish(account["id"], mode="semi")
    assert created.status_code == 201, created.text
    job = created.json()["jobs"][0]
    assert job["mode"] == "semi" and job["status"] == "queued"
    task = desk.runner.next()
    assert task is not None and task["post"]["hold"] is True

    desk.runner.report(task, "needs_attention", message="内容已经填好，停在了发布前")
    ready = desk.job(job["id"])
    assert ready["status"] == "awaiting_confirmation" and ready["phase"] == "manual"
    assert ready["status_label"] == "待你发布" and ready["message"] == "内容已经填好，停在了发布前"
    summary = desk.client.get(f"{desk.base}/publish/summary").json()
    assert summary["ready"] == 1 and summary["counts"]["awaiting_confirmation"] == 1
    # The filled-in page is the member's until they say what happened: the account waits (R1).
    state = desk.client.get(f"{desk.base}/accounts/{account['id']}").json()
    assert state["lease"] is not None

    opened = desk.client.post(f"{desk.base}/publish/jobs/{job['id']}/finish")
    assert opened.status_code == 201, opened.text
    session_task = desk.runner.next()
    assert session_task is not None and session_task["session_kind"] == "finish"
    desk.runner.end(session_task["session_id"], reason="done", logged_in=True)

    done = desk.act(job["id"], "confirm", published=True, reviewed_attempt=1, url="https://example.com/p/1")
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "succeeded" and done.json()["completed_by"] == "user"
    assert done.json()["status_label"] == "已发布"


def test_a_semi_automatic_post_is_never_submitted_by_the_runner(desk: Desk) -> None:
    account = desk.account("主号")
    job = desk.publish(account["id"], mode="semi").json()["jobs"][0]
    task = desk.runner.next()
    assert task is not None

    refused = desk.runner.report(task, "submitting")
    assert refused["ok"] is False and refused["stop"] is True
    held = desk.job(job["id"])
    assert held["status"] == "awaiting_confirmation" and held["phase"] == "manual"
    assert held["status_label"] == "待你发布" and "没有发出" in held["message"]
    # Its report after the refusal changes nothing.
    assert desk.runner.report(task, "succeeded")["ok"] is False
    assert desk.job(job["id"])["status"] == "awaiting_confirmation"

    # Filling it in again: the member says they checked the page first.
    refill = desk.act(job["id"], "retry")
    assert refill.status_code == 409 and refill.json()["error"]["code"] == "publish_needs_review"
    assert desk.act(job["id"], "retry", reviewed_attempt=1).status_code == 200
    again = desk.runner.next()
    assert again is not None and again["attempt_no"] == 2 and again["post"]["hold"] is True


def test_the_publish_mode_is_part_of_the_request(desk: Desk) -> None:
    account = desk.account("主号")
    auto = desk.publish(account["id"], key="req-mode-1")
    assert auto.status_code == 201 and auto.json()["jobs"][0]["mode"] == "auto"
    assert desk.runner.next()["post"]["hold"] is False  # type: ignore[index]
    changed = desk.publish(account["id"], key="req-mode-1", mode="semi")
    assert changed.status_code == 409 and changed.json()["error"]["code"] == "publish_request_conflict"


def test_a_silent_runner_leaves_its_job_for_review(app: FastAPI, desk: Desk) -> None:
    account = desk.account("主号")
    job = desk.publish(account["id"]).json()["jobs"][0]
    assert desk.runner.next() is not None
    with app.state.session_factory() as session:
        session.execute(
            update(Runner)
            .where(Runner.id == uuid.UUID(desk.runner_id))
            .values(last_seen_at=datetime.now(UTC) - timedelta(minutes=5))
        )
        dispatch.sweep(session, app.state.session_hub)
        session.commit()
    lost = desk.job(job["id"])
    assert lost["status"] == "awaiting_confirmation"
    # It never reached the submit step, so a retry needs no review.
    assert lost["phase"] == "ready" and lost["needs_review"] is False
    assert "还没有提交" in lost["message"]


def test_access_follows_grants_and_workspaces(app: FastAPI, client: TestClient, desk: Desk) -> None:
    """R6: operators use only granted accounts; editors and viewers do not publish."""
    account = desk.account("主号")
    job = desk.publish(account["id"]).json()["jobs"][0]
    add_member(app, desk.workspace_id, "op@example.com", "operator")
    add_member(app, desk.workspace_id, "editor@example.com", "editor")
    operator_id = next(
        m["user_id"] for m in client.get(f"{desk.base}/members").json() if m["email"] == "op@example.com"
    )
    editor_id = next(
        m["user_id"] for m in client.get(f"{desk.base}/members").json() if m["email"] == "editor@example.com"
    )
    assert (
        client.put(f"{desk.base}/accounts/{account['id']}/grants", json={"user_ids": [editor_id]}).status_code
        == 400
    )

    login_as(client, "op@example.com")
    listed = client.get(f"{desk.base}/accounts").json()
    assert listed[0]["can_use"] is False and listed[0]["grants"] is None
    refused = desk.publish(account["id"])
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "account_not_granted"
    assert desk.act(job["id"], "cancel").status_code == 403
    assert client.get(f"{desk.base}/publish/jobs").json()["items"][0]["can_act"] is False

    login_owner(client)
    granted = client.put(f"{desk.base}/accounts/{account['id']}/grants", json={"user_ids": [operator_id]})
    assert granted.status_code == 200 and granted.json()["grants"] == [operator_id]
    login_as(client, "op@example.com")
    assert desk.publish(account["id"]).status_code == 201

    login_as(client, "editor@example.com")
    assert desk.publish(account["id"]).status_code == 403

    # Another workspace's runner sees none of it.
    login_owner(client)
    assert desk.client.get(f"/api/workspaces/{uuid.uuid4()}/publish/jobs").status_code == 404


def test_a_snapshot_keeps_its_files(desk: Desk) -> None:
    """R7: an image a queued post uses cannot be deleted, even after the work drops it."""
    account = desk.account("主号")
    assert desk.publish(account["id"]).status_code == 201
    desk.variant.edit(body={"type": "doc", "content": [{"type": "paragraph"}]})
    refused = desk.client.delete(f"{desk.base}/assets/{desk.image['id']}")
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["snapshots"] == 1


def test_scheduling_intervals_and_rescheduling(desk: Desk) -> None:
    a, b = desk.account("主号"), desk.account("小号")
    start = datetime.now(UTC) + timedelta(hours=2)
    jobs = desk.publish(a["id"], b["id"], start_at=start.isoformat(), interval_minutes=30).json()["jobs"]
    assert [j["status"] for j in jobs] == ["scheduled", "scheduled"]
    planned = [datetime.fromisoformat(j["scheduled_at"]) for j in jobs]
    assert planned[1] - planned[0] == timedelta(minutes=30)
    assert desk.runner.next() is None

    past = desk.publish(a["id"], start_at=(datetime.now(UTC) - timedelta(hours=1)).isoformat())
    assert past.status_code == 400 and past.json()["error"]["code"] == "start_in_past"

    now = desk.act(jobs[1]["id"], "reschedule", scheduled_at=None)
    assert now.status_code == 200 and now.json()["status"] == "queued"
    task = desk.runner.next()
    assert task is not None and task["job_id"] == jobs[1]["id"]

    calendar = desk.client.get(
        f"{desk.base}/publish/jobs",
        params={
            "since": (start - timedelta(minutes=1)).isoformat(),
            "until": (start + timedelta(hours=1)).isoformat(),
            "order": "upcoming",
        },
    ).json()
    assert [j["id"] for j in calendar["items"]] == [jobs[0]["id"]]


def test_jobs_wait_for_login_and_logged_out_attempts_go_back_to_the_queue(desk: Desk) -> None:
    account = desk.account("新号", login=False)
    job = desk.publish(account["id"]).json()["jobs"][0]
    assert desk.job(job["id"])["waiting"] == "账号未登录，登录后自动开始"
    assert desk.runner.next() is None

    desk.login(account["id"])
    task = desk.runner.next()
    assert task is not None
    desk.runner.report(task, "logged_out", message="打开发布页时要求登录")
    again = desk.job(job["id"])
    assert again["status"] == "queued" and again["waiting"] == "账号未登录，登录后自动开始"
    assert desk.client.get(f"{desk.base}/accounts/{account['id']}").json()["status"] == "logged_out"


def test_repeated_failures_pause_the_account(desk: Desk) -> None:
    account = desk.account("主号")
    for _ in range(3):
        desk.publish(account["id"])
        task = desk.runner.next()
        assert task is not None
        desk.runner.report(task, "failed", message="上传失败")
    paused = desk.client.get(f"{desk.base}/accounts/{account['id']}").json()
    assert paused["paused"] is True and "连续 3 次" in paused["paused_reason"]
    queued = desk.publish(account["id"]).json()["jobs"][0]
    assert desk.runner.next() is None
    assert desk.job(queued["id"])["waiting"].startswith("账号队列已暂停")
    assert desk.client.post(f"{desk.base}/accounts/{account['id']}/resume").status_code == 200
    assert desk.runner.next() is not None


def test_a_platform_check_hands_the_account_to_a_person(desk: Desk) -> None:
    account = desk.account("主号")
    job = desk.publish(account["id"]).json()["jobs"][0]
    task = desk.runner.next()
    assert task is not None
    desk.runner.report(task, "challenge", message="平台要求滑块验证")
    after = desk.job(job["id"])
    assert after["status"] == "awaiting_confirmation" and after["phase"] == "manual"
    state = desk.client.get(f"{desk.base}/accounts/{account['id']}").json()
    assert state["status"] == "needs_verification" and state["paused"] is True

    # The member opens the page the runner left, finishes it and confirms.
    opened = desk.client.post(f"{desk.base}/publish/jobs/{job['id']}/finish")
    assert opened.status_code == 201, opened.text
    session_task = desk.runner.next()
    assert (
        session_task is not None
        and session_task["session_kind"] == "finish"
        and session_task["job_id"] == job["id"]
    )
    desk.runner.frame(session_task["session_id"], logged_in=True)
    desk.client.post(f"{desk.base}/browser-sessions/{session_task['session_id']}/close")
    desk.runner.end(session_task["session_id"], reason="done", logged_in=True)
    assert desk.act(job["id"], "confirm", published=True).status_code == 200
    resumed = desk.client.get(f"{desk.base}/accounts/{account['id']}").json()
    assert resumed["status"] == "active" and resumed["paused"] is False and resumed["lease"] is None


def test_a_changed_proxy_exit_warns_or_stops_publishing(desk: Desk, client: TestClient) -> None:
    proxy = client.post(
        f"{desk.base}/proxies",
        json={
            "name": "上海 1",
            "kind": "http",
            "host": "10.0.0.5",
            "port": 3128,
            "username": "u",
            "password": "p@ss",
        },
    ).json()
    assert proxy["password_hint"] and "p@ss" not in str(proxy)
    account = desk.account("主号", proxy_id=proxy["id"])
    task_spec = None
    jobs = [desk.publish(account["id"]).json()["jobs"][0] for _ in range(3)]

    task = desk.runner.next()
    assert task is not None
    task_spec = task["environment"]["proxy"]
    assert (
        task_spec["server"] == "http://10.0.0.5:3128"
        and task_spec["username"] == "u"
        and task_spec["password"] == "p@ss"
    )
    assert task_spec["url"] == "http://u:p%40ss@10.0.0.5:3128"
    assert desk.runner.report(task, "checking", exit_ip="203.0.113.1", exit_location="上海")["ok"] is True
    desk.runner.report(task, "succeeded")

    # The exit moved: a warning, then (once the environment says so) a stop.
    task = desk.runner.next()
    assert task is not None
    assert desk.runner.report(task, "checking", exit_ip="203.0.113.99")["ok"] is True
    assert "代理出口变成了" in desk.job(jobs[1]["id"])["message"]
    desk.runner.report(task, "succeeded")
    env = client.get(f"{desk.base}/accounts/{account['id']}").json()["environment"]
    assert env["exit_changed"] is True and env["previous_exit_ip"] == "203.0.113.1"

    settings = {
        k: env[k]
        for k in ("runner_id", "proxy_id", "locale", "timezone", "viewport_width", "viewport_height")
    }
    assert (
        client.put(
            f"{desk.base}/accounts/{account['id']}/environment",
            json={**settings, "block_on_exit_change": True},
        ).status_code
        == 200
    )
    task = desk.runner.next()
    assert task is not None
    blocked = desk.runner.report(task, "checking", exit_ip="203.0.113.99")
    assert blocked["ok"] is False and blocked["stop"] is True
    assert desk.job(jobs[2]["id"])["status"] == "failed"

    assert client.post(f"{desk.base}/accounts/{account['id']}/confirm-exit").status_code == 200
    assert desk.act(jobs[2]["id"], "retry").status_code == 200
    task = desk.runner.next()
    assert task is not None
    assert desk.runner.report(task, "checking", exit_ip="203.0.113.99")["ok"] is True
    # The proxy is in use: it cannot be deleted.
    assert client.delete(f"{desk.base}/proxies/{proxy['id']}").status_code == 409


def test_a_publication_with_errors_is_refused_and_nothing_is_queued(desk: Desk) -> None:
    account = desk.account("主号")
    desk.variant.edit(title="这个标题超过了小红书限制的二十个字的长度所以发不出去")
    refused = desk.publish(account["id"])
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "variant_has_errors"
    assert desk.client.get(f"{desk.base}/publish/jobs").json()["total"] == 0
    wrong = desk.client.post(f"{desk.base}/accounts", json={"platform": "douyin", "name": "抖音号"}).json()
    desk.variant.edit(title="手作陶杯")
    mismatch = desk.publish(wrong["id"])
    assert mismatch.status_code == 400 and mismatch.json()["error"]["code"] == "account_platform_mismatch"


def test_deleting_an_account_cancels_its_queue_and_forgets_its_profile(desk: Desk) -> None:
    account = desk.account("主号")
    env_id = account["environment"]["id"]
    job = desk.publish(account["id"]).json()["jobs"][0]
    task = desk.runner.next()
    assert task is not None
    refused = desk.client.delete(f"{desk.base}/accounts/{account['id']}")
    assert refused.status_code == 409
    desk.runner.report(task, "succeeded")
    queued = desk.publish(account["id"]).json()["jobs"][0]
    assert desk.client.delete(f"{desk.base}/accounts/{account['id']}").status_code == 204
    assert desk.job(queued["id"])["status"] == "cancelled"
    assert desk.job(job["id"])["account_name"] == "主号"
    assert desk.runner.hello(environments=[env_id])["forget"] == [env_id]


def test_a_version_is_deleted_only_once_its_publications_are_finished(desk: Desk) -> None:
    """A queued or scheduled job publishes its own snapshot, so deleting the version would not stop it."""
    account = desk.account("主号")
    version = f"{desk.base}/documents/{desk.variant.document_id}"
    later = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    scheduled = desk.publish(account["id"], start_at=later).json()["jobs"][0]

    refused = desk.client.delete(version)
    assert refused.status_code == 409, refused.text
    error = refused.json()["error"]
    assert error["code"] == "variant_has_unfinished_publications"
    assert error["details"] == {"unfinished": 1}
    assert "先在「发布」里取消或处理完" in error["message"]

    assert desk.act(scheduled["id"], "cancel").status_code == 200
    done = desk.publish(account["id"]).json()["jobs"][0]
    assert desk.client.delete(version).status_code == 409, "a queued job counts too"
    task = desk.runner.next()
    assert task is not None
    desk.runner.report(task, "succeeded")

    assert desk.client.delete(version).status_code == 204
    kept = desk.job(done["id"])
    assert (kept["status"], kept["title"], kept["document_id"]) == ("succeeded", done["title"], None)
    assert desk.job(scheduled["id"])["status"] == "cancelled"


def test_summary_counts_what_needs_attention(desk: Desk) -> None:
    account = desk.account("主号")
    desk.publish(account["id"])
    desk.publish(account["id"], start_at=(datetime.now(UTC) + timedelta(days=1)).isoformat())
    task = desk.runner.next()
    assert task is not None
    desk.runner.report(task, "needs_attention", message="请手动设置封面")
    summary = desk.client.get(f"{desk.base}/publish/summary").json()
    assert summary["attention"] == 1 and summary["counts"]["scheduled"] == 1
    assert summary["next_scheduled_at"] is not None
    attention = desk.client.get(f"{desk.base}/publish/jobs", params={"attention": True}).json()
    assert attention["total"] == 1 and attention["items"][0]["phase"] == "manual"


def test_runner_tokens(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    base = f"/api/workspaces/{workspace_id}"
    created = client.post(f"{base}/runners", json={"name": "家里的电脑"}).json()
    runner = FakeRunner(app, created["token"])
    assert runner.hello()["name"] == "家里的电脑"
    listed = client.get(f"{base}/runners").json()
    assert {r["name"]: r["online"] for r in listed}["家里的电脑"] is True
    reset = client.post(f"{base}/runners/{created['id']}/token").json()
    assert reset["token"] != created["token"]
    stale = runner.http.post("/api/runner/next", json={"wait_seconds": 0})
    assert stale.status_code == 401
    nobody = TestClient(app).post(
        "/api/runner/next", json={"wait_seconds": 0}, headers={"Authorization": "Bearer nope"}
    )
    assert nobody.status_code == 401
    # The embedded runner of this server cannot be removed (personal mode lists it, off in tests).
    assert client.delete(f"{base}/runners/{created['id']}").status_code == 204
