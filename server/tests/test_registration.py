"""Signing up with an email code, under the registration settings super admins control.

Sign-up links, approval and sign-up without email are in ``test_platform_users.py``."""

from datetime import timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.integrations.mail import MailError
from thingprism.modules.identity.models import EmailCode

from .conftest import OWNER, use_csrf
from .fakes import FakeMailer

NEW = {"email": "new.person@example.com", "display_name": "New Person", "password": "new person password"}


def registration(
    mode: str = "open", *, verify: bool = True, approval: bool = False, domains: list[str] | None = None
) -> dict:
    return {
        "mode": mode,
        "email_verification": verify,
        "approval_required": approval,
        "domains": domains or [],
    }


def set_registration(client: TestClient, open: bool = True, domains: list[str] | None = None, **kw) -> dict:
    body = registration("open" if open else "closed", domains=domains, **kw)
    response = client.put("/api/admin/system/registration", json=body)
    assert response.status_code == 200, response.text
    return response.json()


OPEN = {
    "mode": "open",
    "available": True,
    "invite": None,
    "email_verification": True,
    "approval": False,
    "domains": [],
}


def visitor(app: FastAPI) -> TestClient:
    """A browser nobody is signed in to."""
    return TestClient(app)


def age_codes(app: FastAPI, seconds: int) -> None:
    """Pretend the codes were sent ``seconds`` earlier."""
    with app.state.session_factory.begin() as session:
        for row in session.scalars(select(EmailCode)):
            row.created_at -= timedelta(seconds=seconds)
            row.expires_at -= timedelta(seconds=seconds)


def test_registration_is_closed_by_default(client: TestClient, owner: dict, mailer: FakeMailer) -> None:
    guest = visitor(client.app)  # type: ignore[arg-type]
    assert guest.get("/api/register").json() == {**OPEN, "mode": "closed", "available": False}

    response = guest.post("/api/register/code", json={"email": NEW["email"]})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "registration_closed"
    assert mailer.sent == []


def test_opening_registration_needs_mail(client: TestClient, owner: dict) -> None:
    response = client.put("/api/admin/system/registration", json=registration())

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "mail_not_configured"
    # Without email verification it needs no mail server.
    assert client.put("/api/admin/system/registration", json=registration(verify=False)).status_code == 200


def test_sign_up_with_an_email_code(
    client: TestClient, app: FastAPI, owner: dict, mailer: FakeMailer
) -> None:
    set_registration(client)
    guest = visitor(app)
    assert guest.get("/api/register").json() == OPEN

    sent = guest.post("/api/register/code", json={"email": " New.Person@Example.com "})
    assert sent.status_code == 202, sent.text
    assert sent.json() == {"resend_after": 60, "expires_in": 600}
    assert [m.to for m in mailer.sent] == [NEW["email"]]
    code = mailer.code_for(NEW["email"])
    assert code in mailer.sent[0].subject

    response = guest.post("/api/register", json={**NEW, "code": code})

    assert response.status_code == 200, response.text
    assert response.json()["pending"] is False
    assert response.json()["user"]["platform_role"] == "user"
    assert guest.get("/api/auth/me").json()["email"] == NEW["email"]
    workspaces = guest.get("/api/workspaces").json()
    assert [(w["name"], w["role"]) for w in workspaces] == [("New Person 的工作区", "owner")]
    assert workspaces[0]["id"] not in {w["id"] for w in client.get("/api/workspaces").json()}

    use_csrf(guest)
    guest.post("/api/auth/logout")
    login = guest.post("/api/auth/login", json={"email": NEW["email"], "password": NEW["password"]})
    assert login.status_code == 200
    use_csrf(guest)
    again = guest.post("/api/register", json={**NEW, "code": code})
    assert again.json()["error"]["code"] == "email_taken"


def test_wrong_codes_count_and_run_out(
    client: TestClient, app: FastAPI, owner: dict, mailer: FakeMailer
) -> None:
    set_registration(client)
    guest = visitor(app)
    guest.post("/api/register/code", json={"email": NEW["email"]})
    code = mailer.code_for(NEW["email"])
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"

    messages = []
    for _ in range(5):
        response = guest.post("/api/register", json={**NEW, "code": wrong})
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "code_invalid"
        messages.append(response.json()["error"]["message"])
    assert "还可以再试 4 次" in messages[0]
    assert "请重新获取" in messages[-1]

    response = guest.post("/api/register", json={**NEW, "code": code})
    assert response.json()["error"]["code"] == "code_expired"
    assert guest.get("/api/auth/me").status_code == 401


def test_codes_expire_and_resending_waits(
    client: TestClient, app: FastAPI, owner: dict, mailer: FakeMailer
) -> None:
    set_registration(client)
    guest = visitor(app)
    guest.post("/api/register/code", json={"email": NEW["email"]})
    first = mailer.code_for(NEW["email"])

    too_soon = guest.post("/api/register/code", json={"email": NEW["email"]})
    assert too_soon.status_code == 429
    assert too_soon.json()["error"]["code"] == "code_cooldown"
    assert 0 < too_soon.json()["error"]["details"]["retry_after"] <= 60

    age_codes(app, 61)
    assert guest.post("/api/register/code", json={"email": NEW["email"]}).status_code == 202
    second = mailer.code_for(NEW["email"])
    if second != first:  # one in a million they are equal; otherwise the earlier code stopped working
        assert (
            guest.post("/api/register", json={**NEW, "code": first}).json()["error"]["code"] == "code_invalid"
        )

    age_codes(app, 601)
    expired = guest.post("/api/register", json={**NEW, "code": second})
    assert expired.json()["error"]["code"] == "code_expired"


def test_codes_per_hour_are_limited(
    client: TestClient, app: FastAPI, owner: dict, mailer: FakeMailer
) -> None:
    set_registration(client)
    guest = visitor(app)
    for _ in range(5):
        assert guest.post("/api/register/code", json={"email": NEW["email"]}).status_code == 202
        age_codes(app, 61)

    response = guest.post("/api/register/code", json={"email": NEW["email"]})

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "code_limit"
    assert len(mailer.sent) == 5


def test_allowed_domains(client: TestClient, app: FastAPI, owner: dict, mailer: FakeMailer) -> None:
    settings = set_registration(client, domains=["@Example.COM", "corp.example.org", "example.com"])
    assert settings["registration"]["domains"] == ["example.com", "corp.example.org"]
    guest = visitor(app)

    refused = guest.post("/api/register/code", json={"email": "someone@elsewhere.test"})
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "domain_not_allowed"
    assert "@example.com" in refused.json()["error"]["message"]
    assert guest.post("/api/register/code", json={"email": "a@corp.example.org"}).status_code == 202

    bad = client.put("/api/admin/system/registration", json=registration(domains=["not a domain"]))
    assert bad.status_code == 422


def test_taken_addresses_get_no_code(
    client: TestClient, app: FastAPI, owner: dict, mailer: FakeMailer
) -> None:
    set_registration(client)

    response = visitor(app).post("/api/register/code", json={"email": OWNER["email"].upper()})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"
    assert mailer.sent == []


def test_a_failed_send_keeps_no_code(
    client: TestClient, app: FastAPI, owner: dict, mailer: FakeMailer
) -> None:
    set_registration(client)
    guest = visitor(app)
    mailer.fail = MailError("unavailable", "connection refused")

    response = guest.post("/api/register/code", json={"email": NEW["email"]})

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "mail_failed"
    mailer.fail = None
    assert guest.post("/api/register/code", json={"email": NEW["email"]}).status_code == 202


def test_closing_registration_stops_pending_sign_ups(
    client: TestClient, app: FastAPI, owner: dict, mailer: FakeMailer
) -> None:
    set_registration(client)
    guest = visitor(app)
    guest.post("/api/register/code", json={"email": NEW["email"]})
    set_registration(client, open=False)

    response = guest.post("/api/register", json={**NEW, "code": mailer.code_for(NEW["email"])})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "registration_closed"
