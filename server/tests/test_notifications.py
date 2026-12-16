import smtplib
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.core.db import utcnow
from thingprism.integrations import mail
from thingprism.modules.accounts.models import Runner
from thingprism.modules.audit import service as audit
from thingprism.modules.notifications import service
from thingprism.modules.notifications.models import NotificationEvent, OutboundMail

from .conftest import OWNER, add_member, login_as

SITE = "https://thingprism.example.com"
MAIL = {
    "enabled": True,
    "host": "smtp.example.com",
    "port": 465,
    "security": "ssl",
    "username": "notice@example.com",
    "password": "app-password-1",
    "from_address": "notice@example.com",
    "from_name": "ThingPrism",
    "site_url": SITE + "/",
}


class Mailbox:
    def __init__(self) -> None:
        self.sent: list[tuple[mail.Server, mail.Mail]] = []
        self.fail: mail.MailError | None = None

    def send(self, server: mail.Server, message: mail.Mail, **_: Any) -> None:
        if self.fail:
            raise self.fail
        self.sent.append((server, message))

    def to(self, address: str) -> list[mail.Mail]:
        return [m for _, m in self.sent if m.to == address]


@pytest.fixture
def mailbox(app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[Mailbox]:
    """Mail goes here instead of an SMTP server; digests go out without waiting."""
    box = Mailbox()
    monkeypatch.setattr(mail, "send", box.send)
    mailer = app.state.mailer
    delay, mailer.delay = mailer.delay, timedelta(0)
    yield box
    mailer.delay = delay


def configure(client: TestClient, workspace_id: str, **change: Any) -> dict[str, Any]:
    response = client.put(f"/api/workspaces/{workspace_id}/mail", json=MAIL | change)
    assert response.status_code == 200, response.text
    return response.json()


def record(app: FastAPI, workspace_id: str, action: str, **kwargs: Any) -> None:
    with app.state.session_factory.begin() as session:
        audit.record(session, None, action, workspace_id=uuid.UUID(workspace_id), **kwargs)


def events(app: FastAPI) -> list[NotificationEvent]:
    with app.state.session_factory() as session:
        return list(session.scalars(select(NotificationEvent)).all())


def test_mail_settings_keep_the_password_to_themselves(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    empty = client.get(f"/api/workspaces/{workspace_id}/mail").json()
    assert empty["configured"] is False

    saved = configure(client, workspace_id)

    assert saved["configured"] and saved["password_set"]
    assert "password" not in saved and "app-password-1" not in str(saved)
    assert saved["site_url"] == SITE
    assert saved["updated_by_name"] == OWNER["display_name"]
    # Leaving the password out keeps it; an empty one removes it.
    assert configure(client, workspace_id, password=None)["password_set"] is True
    assert configure(client, workspace_id, password="")["password_set"] is False
    actions = [e["action"] for e in client.get(f"/api/workspaces/{workspace_id}/audit").json()["items"]]
    assert actions.count("settings.mail_changed") == 3


def test_only_admins_see_the_mail_settings(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    add_member(app, workspace_id, "editor@example.com", "editor")
    login_as(client, "editor@example.com")

    assert client.get(f"/api/workspaces/{workspace_id}/mail").status_code == 403
    assert client.put(f"/api/workspaces/{workspace_id}/mail", json=MAIL).status_code == 403
    # Everyone has their own notification settings.
    assert client.get(f"/api/workspaces/{workspace_id}/notifications/preferences").status_code == 200


def test_a_test_mail_uses_the_form_as_it_is(client: TestClient, workspace_id: str, mailbox: Mailbox) -> None:
    configure(client, workspace_id)
    form = MAIL | {"host": "smtp.other.example.com", "password": None}

    response = client.post(
        f"/api/workspaces/{workspace_id}/mail/test", json={"settings": form, "to": "me@example.com"}
    )

    assert response.status_code == 200, response.text
    server, message = mailbox.sent[0]
    assert server.host == "smtp.other.example.com"
    assert server.password == "app-password-1"  # the saved one, since the form left it out
    assert message.to == "me@example.com" and "测试邮件" in message.subject


def test_a_failed_test_mail_says_why(client: TestClient, workspace_id: str, mailbox: Mailbox) -> None:
    mailbox.fail = mail.MailError("auth_failed", "邮件服务拒绝了用户名或密码", "535 bad credentials")

    response = client.post(
        f"/api/workspaces/{workspace_id}/mail/test", json={"settings": MAIL, "to": "me@example.com"}
    )

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "mail_failed"
    assert error["details"] == {"reason": "auth_failed", "detail": "535 bad credentials"}


def test_an_invitation_can_be_mailed(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox
) -> None:
    configure(client, workspace_id)

    created = client.post(
        f"/api/workspaces/{workspace_id}/invitations",
        json={"role": "editor", "email": "new@example.com", "send_email": True},
    )

    assert created.status_code == 201, created.text
    invitation = created.json()
    assert invitation["email_delivery"]["status"] == "queued"
    assert app.state.mailer.tick() == 1
    [message] = mailbox.to("new@example.com")
    assert f"{SITE}/invite/{invitation['token']}" in message.text
    assert message.html and f"{SITE}/invite/{invitation['token']}" in message.html
    assert OWNER["display_name"] in message.subject
    listed = client.get(f"/api/workspaces/{workspace_id}/invitations").json()
    assert listed[0]["email_delivery"]["status"] == "sent"


def test_an_invitation_mail_needs_mail_and_an_address(client: TestClient, workspace_id: str) -> None:
    url = f"/api/workspaces/{workspace_id}/invitations"

    no_address = client.post(url, json={"role": "editor", "send_email": True})
    no_mail = client.post(url, json={"role": "editor", "email": "new@example.com", "send_email": True})

    assert no_address.status_code == 422
    assert no_mail.status_code == 409
    assert no_mail.json()["error"]["code"] == "mail_not_configured"
    # Nothing was half-made: the invitation went with the refused mail.
    assert client.get(url).json() == []


def test_problems_reach_admins_in_one_digest(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox
) -> None:
    configure(client, workspace_id)
    add_member(app, workspace_id, "editor@example.com", "editor")

    for title in ("春日露营装备清单", "上海周末咖啡地图"):
        record(
            app,
            workspace_id,
            "publish.failed",
            target_type="job",
            target_id=uuid.uuid4(),
            target_label=title,
            details={"platform": "xiaohongshu", "account": "生活研究所", "reason": "登录已失效"},
        )
    app.state.mailer.tick()

    [digest] = mailbox.to(OWNER["email"])
    assert digest.subject.endswith("2 件事需要你留意")
    assert "发布失败：春日露营装备清单" in digest.text and "发布失败：上海周末咖啡地图" in digest.text
    assert "小红书 · 生活研究所 · 登录已失效" in digest.text
    assert f"{SITE}/w/{workspace_id}/publish?job=" in digest.text
    # The editor did not create these jobs and owns no account.
    assert mailbox.to("editor@example.com") == []
    # Sent events are not sent again.
    app.state.mailer.tick()
    assert len(mailbox.to(OWNER["email"])) == 1


def test_a_filled_in_semi_automatic_post_asks_its_creator_to_publish(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox
) -> None:
    configure(client, workspace_id)
    job_id = uuid.uuid4()
    record(
        app,
        workspace_id,
        "publish.ready",
        target_type="job",
        target_id=job_id,
        target_label="手作陶杯",
        details={"platform": "xiaohongshu", "account": "主号"},
    )
    app.state.mailer.tick()

    [message] = mailbox.to(OWNER["email"])
    assert message.subject.endswith("已填好，等你发布：手作陶杯")
    assert "主号" in message.text and f"/publish?job={job_id}" in message.text
    assert [e.category for e in events(app)] == ["publish_ready"]


def test_account_problems_also_reach_the_account_owner(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox
) -> None:
    configure(client, workspace_id)
    add_member(app, workspace_id, "operator@example.com", "operator")
    members = client.get(f"/api/workspaces/{workspace_id}/members").json()
    operator = next(m["user_id"] for m in members if m["email"] == "operator@example.com")
    account = client.post(
        f"/api/workspaces/{workspace_id}/accounts",
        json={"platform": "douyin", "name": "小满的厨房", "owner_id": operator},
    ).json()

    record(
        app,
        workspace_id,
        "account.verification_needed",
        target_type="account",
        target_id=uuid.UUID(account["id"]),
        target_label="小满的厨房",
        account_id=uuid.UUID(account["id"]),
        details={"message": "平台要求短信验证"},
    )
    app.state.mailer.tick()

    [message] = mailbox.to("operator@example.com")
    assert message.subject.endswith("账号需要验证：小满的厨房")
    assert f"/accounts?account={account['id']}" in message.text
    assert len(mailbox.to(OWNER["email"])) == 1


def test_muted_categories_and_switched_off_mail_send_nothing(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    failed = {"target_type": "job", "target_id": uuid.uuid4(), "target_label": "作品"}
    record(app, workspace_id, "publish.failed", **failed)  # mail not set up yet
    configure(client, workspace_id)
    prefs = client.put(
        f"/api/workspaces/{workspace_id}/notifications/preferences", json={"muted": ["publish_problem"]}
    ).json()
    assert {c["key"]: c["email"] for c in prefs["categories"]} == {
        "publish_problem": False,
        "publish_ready": True,
        "publish_done": False,  # never by mail
        "account_problem": True,
        "runner_offline": True,
        "platform_paused": True,
        "member_joined": True,
        "membership": True,
        "agent_approval": True,
        "agent_report": True,
        "announcement": False,  # never by mail
        "system_update": False,  # the owner is a super admin; never by mail
    }

    record(app, workspace_id, "publish.failed", **failed)
    configure(client, workspace_id, enabled=False)
    record(app, workspace_id, "account.login_lost", target_type="account", target_label="账号")

    assert events(app) == []


def test_editors_choose_only_from_what_concerns_them(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    add_member(app, workspace_id, "editor@example.com", "editor")
    login_as(client, "editor@example.com")

    prefs = client.get(f"/api/workspaces/{workspace_id}/notifications/preferences").json()

    assert prefs["email"] == "editor@example.com" and prefs["mail_enabled"] is False
    assert [c["key"] for c in prefs["categories"]] == [
        "publish_problem",
        "publish_ready",
        "publish_done",
        "account_problem",
        "membership",
        "agent_approval",
        "agent_report",
        "announcement",
    ]


def test_failed_mail_is_retried_then_given_up(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox
) -> None:
    configure(client, workspace_id)
    client.post(
        f"/api/workspaces/{workspace_id}/invitations",
        json={"role": "editor", "email": "new@example.com", "send_email": True},
    )
    mailbox.fail = mail.MailError("unavailable", "无法连接邮件服务，检查地址和端口")

    statuses = []
    for attempt in range(1, service.MAX_ATTEMPTS + 1):
        app.state.mailer.tick()
        with app.state.session_factory.begin() as session:
            row = session.scalars(select(OutboundMail)).one()
            assert row.attempts == attempt
            assert row.last_error == "无法连接邮件服务，检查地址和端口"
            statuses.append(row.status)
            if row.status == "queued":
                assert row.next_attempt_at > utcnow()
                row.next_attempt_at = utcnow() - timedelta(seconds=1)
    assert statuses == ["queued"] * (service.MAX_ATTEMPTS - 1) + ["failed"]
    outbox = client.get(f"/api/workspaces/{workspace_id}/mail/outbox").json()
    assert [(m["kind"], m["status"], m["attempts"]) for m in outbox] == [("invitation", "failed", 5)]


def test_a_refused_address_is_not_retried(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox
) -> None:
    configure(client, workspace_id)
    client.post(
        f"/api/workspaces/{workspace_id}/invitations",
        json={"role": "editor", "email": "nobody@example.com", "send_email": True},
    )
    mailbox.fail = mail.MailError("recipient_refused", "邮件服务拒收这个收件地址")

    app.state.mailer.tick()

    outbox = client.get(f"/api/workspaces/{workspace_id}/mail/outbox").json()
    assert [(m["status"], m["attempts"]) for m in outbox] == [("failed", 1)]


def test_an_offline_runner_is_mentioned_once_per_outage(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    configure(client, workspace_id)
    runner = client.post(f"/api/workspaces/{workspace_id}/runners", json={"name": "工作室电脑"}).json()
    now = utcnow()

    def seen(at: Any) -> None:
        with app.state.session_factory.begin() as session:
            session.execute(
                update(Runner).where(Runner.id == uuid.UUID(runner["id"])).values(last_seen_at=at)
            )

    def check(at: Any) -> int:
        with app.state.session_factory.begin() as session:
            return service.check_runners(session, at)

    seen(now - timedelta(minutes=2))
    assert check(now) == 0  # not long enough yet
    seen(now - timedelta(minutes=10))
    assert check(now) == 1
    assert check(now + timedelta(minutes=30)) == 0
    # Back online later, then gone again: a new outage.
    seen(now + timedelta(hours=1))
    assert check(now + timedelta(hours=2)) == 1
    titles = [e.title for e in events(app)]
    assert titles == ["执行节点离线：工作室电脑", "执行节点离线：工作室电脑"]


def test_a_new_member_is_announced_to_admins(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    configure(client, workspace_id)
    token = client.post(f"/api/workspaces/{workspace_id}/invitations", json={"role": "operator"}).json()[
        "token"
    ]
    client.cookies.clear()

    joined = client.post(
        f"/api/invitations/{token}/accept",
        json={"email": "new@example.com", "display_name": "新成员", "password": "new member password"},
    )

    assert joined.status_code == 200, joined.text
    [event] = events(app)
    assert event.title == "新成员 通过邀请加入了工作区"
    assert event.detail == "角色：运营"


def test_smtp_errors_become_messages_an_admin_can_act_on(monkeypatch: pytest.MonkeyPatch) -> None:
    class RefusingSMTP:
        def __init__(self, *_: Any, **__: Any) -> None:
            pass

        def __enter__(self) -> "RefusingSMTP":
            return self

        def __exit__(self, *_: Any) -> None:
            pass

        def ehlo(self) -> None:
            pass

        def starttls(self, **_: Any) -> None:
            raise smtplib.SMTPNotSupportedError("STARTTLS extension not supported by server.")

        def login(self, *_: Any) -> None:
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Authentication failed")

    monkeypatch.setattr(smtplib, "SMTP", RefusingSMTP)
    server = mail.Server("smtp.example.com", 587, "none", "me@example.com", "wrong", "me@example.com")
    message = mail.Mail(to="you@example.com", subject="hi", text="hello", html="<p>hello</p>")

    with pytest.raises(mail.MailError) as auth:
        mail.send(server, message)
    with pytest.raises(mail.MailError) as tls:
        mail.send(mail.Server("smtp.example.com", 587, "starttls", "", None, "me@example.com"), message)

    assert auth.value.code == "auth_failed" and "授权码" in auth.value.message
    assert auth.value.detail == "535 5.7.8 Authentication failed"
    assert tls.value.code == "tls_unsupported"
    built = mail.build(server, message)
    assert built["From"] == "me@example.com"
    assert [p.get_content_type() for p in built.iter_parts()] == ["text/plain", "text/html"]
