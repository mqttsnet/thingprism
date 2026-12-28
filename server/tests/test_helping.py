"""Helping somebody who cannot sign in, without becoming them."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.integrations.mail import MailError
from thingprism.modules.identity.models import EmailCode, User
from thingprism.modules.workspace.models import Membership

from .conftest import MEMBER_PASSWORD, OWNER, add_member, login_as, login_owner, use_csrf
from .fakes import FakeMailer
from .test_mfa import enable, step
from .test_registration import visitor

__all__ = ["step"]
HELPER = "helper@example.com"
BOSS = "boss@example.com"
NEW_PASSWORD = "chosen by myself"
SITE = "https://hub.example.com"


@pytest.fixture
def people(
    app: FastAPI, client: TestClient, workspace_id: str, mailer: FakeMailer, monkeypatch: pytest.MonkeyPatch
) -> dict[str, str]:
    """The helper is an administrator of the platform and in no workspace; ``client`` is signed in as them.
    By address, everybody's ID."""
    monkeypatch.setattr(app.state.settings, "public_url", SITE)
    for email in (BOSS, HELPER, "other@example.com"):
        add_member(app, workspace_id, email, "owner")
    with app.state.session_factory.begin() as session:
        found = {u.email: u for u in session.scalars(select(User))}
        for email in (HELPER, "other@example.com"):
            found[email].platform_role = "admin"
        session.delete(session.get(Membership, (uuid.UUID(workspace_id), found[HELPER].id)))
        ids = {email: str(user.id) for email, user in found.items()}
    login_as(client, HELPER)
    return ids


def refused(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["error"]["code"]


def signs_in(app: FastAPI, email: str, password: str) -> bool:
    return (
        visitor(app).post("/api/auth/login", json={"email": email, "password": password}).status_code == 200
    )


def token_in(mailer: FakeMailer, email: str) -> str:
    text = next(m for m in reversed(mailer.sent) if m.to == email).text
    link = next(line for line in text.splitlines() if "/new-password" in line)
    assert link.startswith(f"{SITE}/new-password#"), "behind the #, so that no server on the way sees it"
    return link.partition("#")[2]


def choose(app: FastAPI, token: str, password: str = NEW_PASSWORD) -> Any:
    return visitor(app).put("/api/auth/password-link", json={"token": token, "new_password": password})


def waited(app: FastAPI) -> None:
    """The last mail was sent more than a minute ago."""
    with app.state.session_factory.begin() as session:
        for row in session.scalars(select(EmailCode)):
            row.created_at -= timedelta(minutes=2)


# ---------------------------------------------------------------- what would let the helper in


@pytest.mark.parametrize("whom", [BOSS, "other@example.com", OWNER["email"]])
def test_a_platform_admin_becomes_nobody(
    app: FastAPI, client: TestClient, people: dict[str, str], mailer: FakeMailer, whom: str
) -> None:
    """Not the owner of a workspace, not another admin and not whoever runs the server."""
    user = f"/api/admin/users/{people[whom]}"
    assert refused(client.put(f"{user}/password", json={"password": "known to the helper"}))[0] == 403
    assert client.delete(f"{user}/mfa").status_code == 403
    assert signs_in(app, whom, OWNER["password"] if whom == OWNER["email"] else MEMBER_PASSWORD)

    answer = client.post(f"{user}/password-link")
    if whom == BOSS:
        assert answer.status_code == 202
        assert set(answer.json()) == {"expires_at"}, "the helper gets to know that it was sent, no more"
    else:
        assert refused(answer) == (403, "superadmin_required")
        assert mailer.sent == []


def test_the_link_is_for_the_person_and_works_once(
    app: FastAPI, client: TestClient, people: dict[str, str], mailer: FakeMailer
) -> None:
    boss = visitor(app)
    boss.post("/api/auth/login", json={"email": BOSS, "password": MEMBER_PASSWORD})
    client.post(f"/api/admin/users/{people[BOSS]}/password-link")
    token = token_in(mailer, BOSS)
    assert signs_in(app, BOSS, MEMBER_PASSWORD), "nothing changes until they use it"

    seen = [visitor(app).post("/api/auth/password-link/look", json={"token": token}).json() for _ in range(2)]
    assert [s["email"] for s in seen] == [BOSS, BOSS], "looking does not use it up"
    assert refused(choose(app, token, "short"))[0] == 422
    done = choose(app, token)
    assert done.status_code == 204 and "set-cookie" not in done.headers, "it signs nobody in"
    assert boss.get("/api/auth/me").status_code == 401, "whoever was in with the old one is out"
    assert signs_in(app, BOSS, NEW_PASSWORD) and not signs_in(app, BOSS, MEMBER_PASSWORD)
    assert refused(choose(app, token, "and once again")) == (410, "password_link_gone")
    with app.state.session_factory() as session:
        assert session.scalars(select(User.email_proven).where(User.email == BOSS)).one()


def test_a_second_step_stays(
    app: FastAPI, client: TestClient, people: dict[str, str], mailer: FakeMailer, step: list[int]
) -> None:
    login_as(client, BOSS)
    enable(client, MEMBER_PASSWORD, at=step[0])
    login_as(client, HELPER)
    client.post(f"/api/admin/users/{people[BOSS]}/password-link")
    assert choose(app, token_in(mailer, BOSS)).status_code == 204
    first = visitor(app).post("/api/auth/login", json={"email": BOSS, "password": NEW_PASSWORD}).json()
    assert first == {"mfa_required": True, "user": None}


def test_a_link_ends_with_the_next_one_and_with_another_password(
    app: FastAPI, client: TestClient, people: dict[str, str], mailer: FakeMailer
) -> None:
    path = f"/api/admin/users/{people[BOSS]}/password-link"
    client.post(path)
    first = token_in(mailer, BOSS)
    assert refused(client.post(path)) == (429, "link_cooldown")
    waited(app)
    assert client.post(path).status_code == 202
    second = token_in(mailer, BOSS)
    assert refused(choose(app, first)) == (410, "password_link_gone")

    login_as(client, BOSS)
    changed = {"current_password": MEMBER_PASSWORD, "new_password": "another way to it"}
    assert client.post("/api/auth/password", json=changed).status_code == 204
    assert refused(choose(app, second)) == (410, "password_link_gone")
    assert signs_in(app, BOSS, "another way to it")

    login_as(client, HELPER)
    for _ in range(4):
        waited(app)
        client.post(path)
    waited(app)
    assert refused(client.post(path)) == (429, "link_limit")


def test_somebody_who_was_disabled_gets_no_way_in(
    app: FastAPI, client: TestClient, people: dict[str, str], mailer: FakeMailer
) -> None:
    user = f"/api/admin/users/{people[BOSS]}"
    client.post(f"{user}/password-link")
    client.patch(user, json={"status": "disabled"})
    assert refused(choose(app, token_in(mailer, BOSS))) == (410, "password_link_gone")
    waited(app)
    assert refused(client.post(f"{user}/password-link")) == (409, "user_not_active")


# ---------------------------------------------------------------- when no link can go out


def test_without_a_way_to_send_it_the_page_says_what_helps(
    app: FastAPI, client: TestClient, people: dict[str, str], mailer: FakeMailer, monkeypatch: Any
) -> None:
    path = f"/api/admin/users/{people[BOSS]}/password-link"
    mailer.fail = MailError("recipient_refused")
    assert refused(client.post(path)) == (502, "password_link_not_sent")
    mailer.fail = None
    assert client.post(path).status_code == 202, "the one that did not go out does not count"
    monkeypatch.setattr(app.state.settings, "public_url", None)
    evil = client.post(path, headers={"host": "evil.example", "x-forwarded-host": "evil.example"})
    assert refused(evil) == (409, "password_link_no_address"), "never the address the request came to"
    app.state.system_mailer = None  # the fixture puts back what was there
    assert refused(client.post(path)) == (409, "password_link_no_mail")
    new = {"email": "eve@example.com", "display_name": "Eve"}
    assert refused(client.post("/api/admin/users", json=new)) == (409, "password_link_no_mail")
    with app.state.session_factory() as session:
        assert session.scalar(select(User.id).where(User.email == new["email"])) is None


# ---------------------------------------------------------------- a new user


def test_a_new_user_chooses_the_password_themselves(
    app: FastAPI, client: TestClient, people: dict[str, str], mailer: FakeMailer
) -> None:
    new = {"email": "eve@example.com", "display_name": "Eve"}
    known = {**new, "password": "known to the helper"}
    assert refused(client.post("/api/admin/users", json=known)) == (403, "password_is_theirs")
    made = client.post("/api/admin/users", json=new)
    assert made.status_code == 201 and made.json()["has_password"] is False
    for guess in ("", "thingprism-timing-equaliser", "known to the helper"):
        assert not signs_in(app, new["email"], guess), "no password fits until they have chosen one"
    assert choose(app, token_in(mailer, new["email"])).status_code == 204
    assert signs_in(app, new["email"], NEW_PASSWORD)
    listed = client.get("/api/admin/users?q=eve").json()["items"]
    assert [u["has_password"] for u in listed] == [True]


# ---------------------------------------------------------------- the person is told


def test_whoever_is_helped_is_told_by_whom(
    app: FastAPI, client: TestClient, people: dict[str, str], workspace_id: str, mailer: FakeMailer
) -> None:
    def inbox() -> list[tuple[str, str]]:
        reader = visitor(app)
        reader.post("/api/auth/login", json={"email": BOSS, "password": password})
        use_csrf(reader)
        items = reader.get(f"/api/workspaces/{workspace_id}/notifications?category=your_sign_in").json()[
            "items"
        ]
        return [(i["title_reason"]["code"], i["title_reason"]["params"]["by"]) for i in items]

    password = MEMBER_PASSWORD
    names = {u["email"]: u["display_name"] for u in client.get("/api/admin/users").json()["items"]}
    client.post(f"/api/admin/users/{people[BOSS]}/password-link")
    assert inbox() == [("note_password_link", names[HELPER])]
    assert names[HELPER] in mailer.sent[-1].text

    login_owner(client)
    password = "set by the superadmin"
    assert (
        client.put(f"/api/admin/users/{people[BOSS]}/password", json={"password": password}).status_code
        == 204
    )
    assert client.delete(f"/api/admin/users/{people[BOSS]}/mfa").status_code == 204
    told = {("note_password_link", names[HELPER])}
    told |= {(code, OWNER["display_name"]) for code in ("note_password_reset", "note_two_step_off")}
    assert set(inbox()) == told
    assert [m.to for m in mailer.sent] == [BOSS] * 3 and OWNER["display_name"] in mailer.sent[-1].text
    log = client.get(f"/api/admin/security-events?user_id={people[BOSS]}").json()["items"]
    actions = {e["action"] for e in log}
    assert {"admin.password_link_sent", "admin.password_reset", "admin.mfa_reset"} <= actions
