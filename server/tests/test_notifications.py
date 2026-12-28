import smtplib
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.integrations import mail
from thingprism.integrations.web import AddressRule
from thingprism.modules.notifications import service
from thingprism.modules.notifications.models import NotificationEvent, OutboundMail
from thingprism.modules.notifications.schemas import Category

from .conftest import OWNER, add_member, login_as
from .fakes import note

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


def tell_admins(app: FastAPI, workspace_id: str, category: Category, title: str, **kwargs: Any) -> None:
    with app.state.session_factory.begin() as session:
        service.notify_admins(session, uuid.UUID(workspace_id), category, title=note(title), **kwargs)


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
    add_member(app, workspace_id, "editor@example.com", "member")
    login_as(client, "editor@example.com")

    assert client.get(f"/api/workspaces/{workspace_id}/mail").status_code == 403
    assert client.put(f"/api/workspaces/{workspace_id}/mail", json=MAIL).status_code == 403
    # Everyone has their own notification settings.
    assert client.get(f"/api/workspaces/{workspace_id}/notifications/preferences").status_code == 200


def test_a_test_mail_uses_the_form_as_it_is(client: TestClient, workspace_id: str, mailbox: Mailbox) -> None:
    configure(client, workspace_id)
    form = MAIL | {"from_name": "公司", "password": None}

    response = client.post(
        f"/api/workspaces/{workspace_id}/mail/test", json={"settings": form, "to": "me@example.com"}
    )

    assert response.status_code == 200, response.text
    server, message = mailbox.sent[0]
    assert server.from_name == "公司"
    assert server.password == "app-password-1"  # the saved one, since the form left it out
    assert message.to == "me@example.com" and "测试邮件" in message.subject


@pytest.mark.parametrize(
    "change",
    [{"host": "smtp.other.example.com"}, {"port": 25}, {"security": "none"}],
    ids=lambda c: next(iter(c)),
)
def test_the_saved_password_goes_to_no_other_server(
    client: TestClient, workspace_id: str, mailbox: Mailbox, change: dict[str, Any]
) -> None:
    configure(client, workspace_id)
    url, form = f"/api/workspaces/{workspace_id}/mail", MAIL | change
    asked = {"settings": form | {"password": None}, "to": "me@example.com"}

    for answer in (client.post(f"{url}/test", json=asked), client.put(url, json=form | {"password": None})):
        assert answer.status_code == 409
        assert answer.json()["error"]["code"] == "mail_address_needs_password"
    assert not mailbox.sent
    # Without a sign-in none is needed, and the old one is not kept for later.
    assert configure(client, workspace_id, **change, password=None, username="")["password_set"] is False
    assert configure(client, workspace_id, **change)["password_set"] is True


def test_a_name_cannot_write_into_the_head_of_a_mail() -> None:
    server = mail.Server("h", 25, "none", "", None, "a@example.com", "Thing\nPrism")
    built = mail.build(server, mail.Mail("b@example.com", "Ann\r\nBcc: everybody@example.com 邀请你", "text"))
    assert built["Bcc"] is None and built["To"] == "b@example.com"
    assert built["Subject"] == "Ann Bcc: everybody@example.com 邀请你" and "Thing Prism" in built["From"]


def test_a_mail_that_cannot_be_written_does_not_hold_up_the_others(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure(client, workspace_id)
    for name in ("first", "second"):
        body = {"role": "member", "email": f"{name}@example.com", "send_email": True}
        client.post(f"/api/workspaces/{workspace_id}/invitations", json=body)
    send = mailbox.send

    def sometimes(server: mail.Server, message: mail.Mail, **more: Any) -> None:
        if message.to == "first@example.com":
            raise ValueError("not a mail")
        send(server, message, **more)

    monkeypatch.setattr(mail, "send", sometimes)
    assert app.state.mailer.tick() == 1
    assert len(mailbox.to("second@example.com")) == 1
    with app.state.session_factory() as session:
        rows = session.scalars(select(OutboundMail).where(OutboundMail.to_address == "first@example.com"))
        assert [(row.status, row.error and row.error.code) for row in rows] == [
            ("queued", "mail_send_failed")
        ]


def test_a_failed_test_mail_says_why(client: TestClient, workspace_id: str, mailbox: Mailbox) -> None:
    mailbox.fail = mail.MailError("auth_failed", "535 bad credentials")

    response = client.post(
        f"/api/workspaces/{workspace_id}/mail/test", json={"settings": MAIL, "to": "me@example.com"}
    )

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "mail_auth_failed" and "授权码" in error["message"]
    assert error["details"] == {"detail": "535 bad credentials"}


def test_an_invitation_can_be_mailed(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox
) -> None:
    configure(client, workspace_id)

    created = client.post(
        f"/api/workspaces/{workspace_id}/invitations",
        json={"role": "member", "email": "new@example.com", "send_email": True},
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

    no_address = client.post(url, json={"role": "member", "send_email": True})
    no_mail = client.post(url, json={"role": "member", "email": "new@example.com", "send_email": True})

    assert no_address.status_code == 422
    assert no_mail.status_code == 409
    assert no_mail.json()["error"]["code"] == "mail_off"
    # Nothing was half-made: the invitation went with the refused mail.
    assert client.get(url).json() == []


def test_problems_reach_admins_in_one_digest(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox
) -> None:
    configure(client, workspace_id)
    add_member(app, workspace_id, "editor@example.com", "member")
    link = f"/w/{workspace_id}/accounts?account=1"

    tell_admins(app, workspace_id, Category.SIGN_IN_NEEDED, "「工作」需要重新登录", link=link)
    tell_admins(app, workspace_id, Category.ALL_USED_UP, "「主力池」用完了", detail=note("最早 14:20 恢复"))
    app.state.mailer.tick()

    [digest] = mailbox.to(OWNER["email"])
    assert digest.subject.endswith("2 件事需要你留意")
    assert "「工作」需要重新登录" in digest.text and "「主力池」用完了" in digest.text
    assert "最早 14:20 恢复" in digest.text
    assert f"{SITE}{link}" in digest.text
    assert mailbox.to("editor@example.com") == []
    # Sent events are not sent again.
    app.state.mailer.tick()
    assert len(mailbox.to(OWNER["email"])) == 1


def test_muted_categories_and_switched_off_mail_send_nothing(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    tell_admins(app, workspace_id, Category.PROXY_PROBLEM, "代理连不上")  # mail not set up yet
    configure(client, workspace_id)
    prefs = client.put(
        f"/api/workspaces/{workspace_id}/notifications/preferences",
        json={"categories": [{"key": "proxy_problem", "email": False}]},
    ).json()
    mailed = {c["key"]: c["email"] for c in prefs["categories"] if c["email"] is not None}
    assert mailed == {
        "quota_low": True,
        "sign_in_needed": True,
        "proxy_problem": False,
        "computer_lost": True,
        "temporary_window": True,
        "member_limit": True,
        "accounts_exported": True,
        "member_joined": True,
        "membership": True,
    }

    tell_admins(app, workspace_id, Category.PROXY_PROBLEM, "代理连不上")
    tell_admins(app, workspace_id, Category.ACCOUNT_SWITCHED, "换到了「个人」")
    configure(client, workspace_id, enabled=False)
    tell_admins(app, workspace_id, Category.SIGN_IN_NEEDED, "需要重新登录")

    assert events(app) == []


def test_members_choose_only_from_what_concerns_them(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    add_member(app, workspace_id, "editor@example.com", "member")
    login_as(client, "editor@example.com")

    prefs = client.get(f"/api/workspaces/{workspace_id}/notifications/preferences").json()

    assert prefs["email"] == "editor@example.com" and prefs["mail_enabled"] is False
    # They have accounts, pools and windows of their own; proxies and invitations are for admins.
    offered = {c["key"] for c in prefs["categories"]}
    assert offered == set(Category) - {
        "all_used_up",
        "accounts_exported",
        "proxy_problem",
        "member_joined",
        "system_update",
    }


def test_failed_mail_is_retried_then_given_up(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox
) -> None:
    configure(client, workspace_id)
    client.post(
        f"/api/workspaces/{workspace_id}/invitations",
        json={"role": "member", "email": "new@example.com", "send_email": True},
    )
    mailbox.fail = mail.MailError("unavailable")

    statuses = []
    for attempt in range(1, service.MAX_ATTEMPTS + 1):
        app.state.mailer.tick()
        with app.state.session_factory.begin() as session:
            row = session.scalars(select(OutboundMail)).one()
            assert row.attempts == attempt
            assert row.error is not None and row.error.code == "mail_unavailable"
            statuses.append(row.status)
            if row.status == "queued":
                assert row.next_attempt_at > utcnow()
                row.next_attempt_at = utcnow() - timedelta(seconds=1)
    assert statuses == ["queued"] * (service.MAX_ATTEMPTS - 1) + ["failed"]
    outbox = client.get(f"/api/workspaces/{workspace_id}/mail/outbox").json()
    assert [(m["kind"], m["status"], m["attempts"]) for m in outbox] == [("invitation", "failed", 5)]
    assert outbox[0]["error"]["code"] == "mail_unavailable"


def test_a_refused_address_is_not_retried(
    app: FastAPI, client: TestClient, workspace_id: str, mailbox: Mailbox
) -> None:
    configure(client, workspace_id)
    client.post(
        f"/api/workspaces/{workspace_id}/invitations",
        json={"role": "member", "email": "nobody@example.com", "send_email": True},
    )
    mailbox.fail = mail.MailError("recipient_refused")

    app.state.mailer.tick()

    outbox = client.get(f"/api/workspaces/{workspace_id}/mail/outbox").json()
    assert [(m["status"], m["attempts"]) for m in outbox] == [("failed", 1)]


def test_a_new_member_is_announced_to_admins(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    configure(client, workspace_id)
    token = client.post(f"/api/workspaces/{workspace_id}/invitations", json={"role": "member"}).json()[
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
    assert event.detail == "角色：成员"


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


def test_others_hear_of_every_new_line_in_an_inbox(
    app: FastAPI, client: TestClient, workspace_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from thingprism.modules.notifications import service

    heard: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        service, "_on_notified", [lambda _s, row: heard.append((row.title, row.id is not None))]
    )
    tell_admins(app, workspace_id, Category.SIGN_IN_NEEDED, "「工作」需要重新登录")
    assert heard == [("「工作」需要重新登录", True)]


def test_what_is_still_unread_and_how_it_is_called(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    from thingprism.core.reasons import reason
    from thingprism.modules.notifications import service

    owner = uuid.UUID(client.get(f"/api/workspaces/{workspace_id}/members").json()[0]["user_id"])
    with app.state.session_factory.begin() as session:
        title = reason("note_update", version="0.2.0")
        service.notify(session, uuid.UUID(workspace_id), [owner], Category.SIGN_IN_NEEDED, title=title)
        [row] = session.query(service.Notification).all()
        assert service.still_unread(session, [row.id, uuid.uuid4()]) == [row]
        assert service.title_of(row, service.language_of("en")) == "ThingPrism 0.2.0 is available"
        assert service.title_of(row, service.language_of("auto")) == "ThingPrism 0.2.0 可以更新了"
        row.read_at = row.created_at
        session.flush()
        assert service.still_unread(session, [row.id]) == []


def test_the_mail_server_is_an_address_somebody_typed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """It is looked up once, and the connection goes to what was checked."""
    asked: list[tuple[str, int]] = []

    def connect(address: tuple[str, int], *_: Any, **__: Any) -> Any:
        asked.append(address)
        raise ConnectionRefusedError("nobody there")

    monkeypatch.setattr(mail.socket, "create_connection", connect)
    message = mail.Mail(to="you@example.com", subject="hi", text="hello")

    def fails(rule: AddressRule, security: mail.Security = "none") -> str:
        server = mail.Server("smtp.example.com", 25, security, "", None, "me@example.com")
        with pytest.raises(mail.MailError) as caught:
            mail.send(server, message, rule=rule)
        return caught.value.code

    def leads_to(*addresses: str) -> Any:
        return lambda host, port, **_: [(2, 1, 6, "", (address, port)) for address in addresses]

    assert fails(AddressRule(resolver=leads_to("169.254.169.254"))) == "not_allowed"
    own = leads_to("192.168.1.20")
    assert fails(AddressRule(own_network=False, resolver=own)) == "not_allowed"
    assert asked == []
    assert fails(AddressRule(resolver=own)) == "unavailable"
    two = leads_to("93.184.215.14", "93.184.215.15")
    assert fails(AddressRule(resolver=two), "ssl") == "unavailable"
    assert asked == [("192.168.1.20", 25), ("93.184.215.14", 25), ("93.184.215.15", 25)]
