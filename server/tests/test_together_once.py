"""What works once is used twice at the same moment. See ``together.py``.

Each of these is given to one person, for one use: a link in a mail, a code that is typed in, the token that
makes the first administrator. Two who come with it at the same moment have both looked and found it good."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from thingprism.core import totp
from thingprism.modules.devices.models import Device
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.models import AuthSession, User
from thingprism.runner import joining
from thingprism.runner.joining import read_link
from thingprism.runner.protocol import PROTOCOL

from .conftest import OWNER, SETUP_TOKEN
from .fakes import FakeMailer
from .hub import Hub
from .test_mfa import enable, password_step, step
from .test_registration import NEW, set_registration
from .together import at_once, meeting, no_deadlock, statuses

__all__ = ["no_deadlock", "step"]
pytestmark = pytest.mark.usefixtures("no_deadlock")


def count(app: FastAPI, model: Any) -> int:
    with app.state.session_factory() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def twice(app: FastAPI, use: Callable[[TestClient, str], Any], *, at: str) -> list[Any]:
    """Two browsers in which nobody is signed in."""
    with meeting(app, at=at):
        return at_once(*[lambda name=name: use(TestClient(app), name) for name in ("ann", "bob")])


@pytest.mark.parametrize("at", ["users", "email_codes", "auth_sessions"])
def test_a_password_is_chosen_once(hub: Hub, at: str) -> None:
    """Whoever reads the mail of somebody else would have their own password in place a moment later, and
    the person would believe that theirs is the one."""
    with hub.session() as session:
        boss = identity.UserOut.model_validate(session.scalars(select(User)).one())
        person = identity.create_user(
            session, identity.NewUser(email="ann@example.com", display_name="Ann", password="x" * 12)
        )
        _, token, _ = identity.new_password_link(session, boss, person.id)

    def choose(client: TestClient, name: str) -> Any:
        body = {"token": token, "new_password": f"{name} has chosen this"}
        return client.put("/api/auth/password-link", json=body)

    answers = twice(hub.app, choose, at=at)
    assert statuses(answers) == [204, 410]
    first = "ann" if answers[0].status_code == 204 else "bob"
    works = password_step(TestClient(hub.app), "ann@example.com", f"{first} has chosen this")
    assert works["mfa_required"] is False


def test_an_administrator_sets_a_password_while_the_link_is_used(hub: Hub) -> None:
    """Both change the user and end the link, in the same order."""
    with hub.session() as session:
        boss = identity.UserOut.model_validate(session.scalars(select(User)).one())
        person = identity.create_user(
            session, identity.NewUser(email="ann@example.com", display_name="Ann", password="x" * 12)
        )
        _, token, _ = identity.new_password_link(session, boss, person.id)

    def sets() -> None:
        with hub.session() as session:
            identity.set_password(session, boss, person.id, "the administrator set this")

    body = {"token": token, "new_password": "ann has chosen this"}
    with meeting(hub.app, at="email_codes"):
        answers = at_once(sets, lambda: TestClient(hub.app).put("/api/auth/password-link", json=body))
    assert answers[0] is None and answers[1].status_code in (204, 410), answers


@pytest.mark.parametrize("at", ["users", "workspaces", "system_settings"])
def test_there_is_one_first_administrator(app: FastAPI, client: TestClient, at: str) -> None:
    def setup(browser: TestClient, name: str) -> Any:
        body = {**OWNER, "email": f"{name}@example.com", "setup_token": SETUP_TOKEN, "registration": "invite"}
        return browser.post("/api/setup", json=body)

    assert statuses(twice(app, setup, at=at)) == [200, 403]
    assert count(app, User) == 1


@pytest.mark.parametrize("at", ["users", "email_codes"])
def test_a_code_from_a_mail_makes_one_user(hub: Hub, mailer: FakeMailer, at: str) -> None:
    set_registration(hub.client)
    TestClient(hub.app).post("/api/register/code", json={"email": NEW["email"]})
    code = mailer.code_for(NEW["email"])

    def register(browser: TestClient, name: str) -> Any:
        return browser.post("/api/register", json={**NEW, "display_name": name, "code": code})

    answers = twice(hub.app, register, at=at)
    assert [a.status_code < 300 for a in answers].count(True) == 1
    assert all(a.status_code < 500 for a in answers), answers
    assert count(hub.app, User) == 2


@pytest.mark.parametrize("at", ["users", "signup_links"])
def test_a_sign_up_link_for_one_lets_one_in(hub: Hub, at: str) -> None:
    set_registration(hub.client, verify=False)
    made = hub.client.post("/api/admin/signup-links", json={"note": "", "max_uses": 1, "days": 1})
    link = made.json()["code"]

    def register(browser: TestClient, name: str) -> Any:
        return browser.post("/api/register", json={**NEW, "email": f"{name}@example.com", "invite": link})

    assert statuses(twice(hub.app, register, at=at)) == [200, 403]
    assert count(hub.app, User) == 2


@pytest.mark.parametrize("what", ["authenticator", "recovery code"])
def test_a_second_step_lets_one_in(hub: Hub, step: list[int], what: str) -> None:
    secret, recovery = enable(hub.client, at=step[0])
    step[0] += 1
    code = totp.code_at(secret, step[0]) if what == "authenticator" else recovery[0]
    before = count(hub.app, AuthSession)

    def come_in(browser: TestClient, _name: str) -> Any:
        password_step(browser)
        return browser.post("/api/auth/login/mfa", json={"code": code})

    assert statuses(twice(hub.app, come_in, at="users")) == [200, 401]
    assert count(hub.app, AuthSession) == before + 1


@pytest.mark.parametrize("at", ["device_pairings", "devices"])
def test_a_link_connects_one_computer(hub: Hub, at: str) -> None:
    hub.app.state.join_limit.reset()
    code = read_link(hub.call("POST", "/devices/pairing", status=201)["link"]).code

    def join(browser: TestClient, name: str) -> Any:
        body = {
            "pairing": joining.name_of(code),
            "protocol": PROTOCOL,
            "name": name,
            "os": "Linux",
            "version": "1",
        }
        return browser.post("/api/runner/join", json=body)

    assert statuses(twice(hub.app, join, at=at)) == [200, 404]
    with hub.session() as session:
        assert session.scalar(select(func.count()).select_from(Device).where(Device.kind == "runner")) == 1


@pytest.mark.parametrize("at", ["memberships", "invitations"])
def test_an_invitation_is_used_or_withdrawn(hub: Hub, at: str) -> None:
    """Whoever withdraws it and reads that it is withdrawn believes that nobody came in with it."""
    link = hub.call("POST", "/invitations", status=201, json={"role": "member"})
    body = {"email": "ann@example.com", "display_name": "Ann", "password": "correct horse battery"}
    with meeting(hub.app, at=at):
        joined, withdrawn = at_once(
            lambda: TestClient(hub.app).post(f"/api/invitations/{link['token']}/accept", json=body),
            lambda: hub.client.delete(
                f"/api/workspaces/{hub.workspace_id}/invitations/{uuid.UUID(link['id'])}"
            ),
        )
    [shown] = hub.call("GET", "/invitations")
    assert (joined.status_code, shown["status"]) in ((200, "accepted"), (410, "revoked")), withdrawn.text
