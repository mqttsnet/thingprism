"""Ways in that lead to somebody else: another person's address, an old link, guessing."""

import io
import zipfile
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core import totp
from thingprism.modules.identity.models import User

from .conftest import OWNER, add_member, login_as, login_owner, use_csrf
from .fakes import FakeMailer
from .test_mfa import enable, password_step, step
from .test_oauth import Account, FakeProviders, error_of, providers
from .test_oauth import sign_in as with_provider
from .test_registration import NEW, registration, visitor

__all__ = ["providers", "step"]
VERA = {**NEW, "email": "vera@example.com", "display_name": "Vera"}
VERAS_GOOGLE = Account("77", [("vera@example.com", True)])


def refused(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["error"]["code"]


def proven(app: FastAPI, email: str) -> bool:
    with app.state.session_factory() as session:
        return session.scalars(select(User.email_proven).where(User.email == email)).one()


# ---------------------------------------------------------------- somebody else's address


@pytest.mark.parametrize("how", ["sign-up", "invitation"])
def test_an_account_with_somebody_elses_address_does_not_wait_for_them(
    app: FastAPI, client: TestClient, workspace_id: str, providers: FakeProviders, how: str
) -> None:
    """Mallory writes down Vera's address. When Vera comes with Google she must not work in Mallory's account,
    whose password Mallory has. An invitation shows its link to whoever makes it: that proves nothing."""
    mallory = visitor(app)
    if how == "sign-up":
        assert (
            client.put("/api/admin/system/registration", json=registration(verify=False)).status_code == 200
        )
        assert mallory.post("/api/register", json=VERA).status_code == 200
    else:
        invited = {"role": "viewer", "days": 1, "email": VERA["email"]}
        made = client.post(f"/api/workspaces/{workspace_id}/invitations", json=invited).json()
        assert mallory.post(f"/api/invitations/{made['token']}/accept", json=VERA).status_code == 200
    assert not proven(app, VERA["email"])
    vera = visitor(app)
    assert error_of(with_provider(vera, providers, "google", VERAS_GOOGLE, proven=False)) == "link_first"
    assert vera.get("/api/auth/me").status_code == 401

    # Nor does Mallory prove it by linking an account of their own, with an address of their own.
    use_csrf(mallory)
    own = Account("66", [("mallory@example.com", True)])
    assert error_of(with_provider(mallory, providers, "google", own, "b", proven=False, link=True)) is None
    assert not proven(app, VERA["email"])


def test_an_address_is_proven_by_a_code_or_by_the_provider(
    app: FastAPI, client: TestClient, owner: dict, providers: FakeProviders, mailer: FakeMailer
) -> None:
    client.put("/api/admin/system/registration", json=registration())
    guest = visitor(app)
    guest.post("/api/register/code", json={"email": VERA["email"]})
    code = mailer.code_for(VERA["email"])
    assert guest.post("/api/register", json={**VERA, "code": code}).status_code == 200
    assert proven(app, VERA["email"])

    assert not proven(app, OWNER["email"])
    theirs = Account("88", [(OWNER["email"], True)])
    assert error_of(with_provider(client, providers, "google", theirs, proven=False, link=True)) is None
    assert proven(app, OWNER["email"]), "linked from inside, and it is the same address"


# ---------------------------------------------------------------- old links


@pytest.mark.parametrize("change", ["removed", "a viewer now", "disabled"])
def test_an_invitation_is_worth_what_its_maker_may_do_now(
    app: FastAPI, client: TestClient, workspace_id: str, change: str
) -> None:
    base = f"/api/workspaces/{workspace_id}"
    add_member(app, workspace_id, "ada@example.com", "admin")
    login_as(client, "ada@example.com")
    ada = client.get("/api/auth/me").json()["id"]
    token = client.post(f"{base}/invitations", json={"role": "member", "days": 30}).json()["token"]
    assert visitor(app).get(f"/api/invitations/{token}").json()["status"] == "pending"
    login_owner(client)
    if change == "removed":
        client.delete(f"{base}/members/{ada}")
    elif change == "disabled":
        client.patch(f"/api/admin/users/{ada}", json={"status": "disabled"})
    else:
        client.patch(f"{base}/members/{ada}", json={"role": "viewer"})

    stranger = visitor(app)
    assert stranger.get(f"/api/invitations/{token}").json()["status"] == "revoked"
    assert refused(stranger.post(f"/api/invitations/{token}/accept", json=NEW)) == (
        410,
        "invitation_unavailable",
    )
    assert [i["status"] for i in client.get(f"{base}/invitations").json()] == ["revoked"]
    if change == "removed":
        login_as(client, "ada@example.com")
        assert client.post(f"/api/invitations/{token}/accept", json={}).status_code == 410
        assert client.get(base).status_code == 404, "they do not come back by a link of their own"


# ---------------------------------------------------------------- guessing


def test_the_second_step_cannot_be_guessed(client: TestClient, owner: dict, step: list[int]) -> None:
    """All questions for a code count together: turning off, new recovery codes, signing in."""
    secret, codes = enable(client, at=step[0])
    step[0] += 5
    near = {totp.code_at(secret, step[0] + d) for d in range(-2, 3)}
    wrong = next(f"{n:06d}" for n in range(1000) if f"{n:06d}" not in near)
    own = {"password": OWNER["password"]}
    for path in ("disable", "disable", "recovery-codes", "recovery-codes", "disable"):
        assert client.post(f"/api/auth/mfa/{path}", json={**own, "code": wrong}).status_code == 403
    for path in ("disable", "recovery-codes"):
        locked = client.post(f"/api/auth/mfa/{path}", json={**own, "code": codes[0]})
        assert refused(locked) == (429, "mfa_locked"), "not even a right one"
    assert client.get("/api/auth/me").status_code == 200, "nobody is thrown out"


def test_a_first_step_ends_with_the_password_it_was_passed_with(
    app: FastAPI, client: TestClient, owner: dict, step: list[int]
) -> None:
    _, codes = enable(client, at=step[0])
    thief = visitor(app)
    password_step(thief)
    changed = {"current_password": OWNER["password"], "new_password": "another long password"}
    assert client.post("/api/auth/password", json=changed).status_code == 204
    assert refused(thief.post("/api/auth/login/mfa", json={"code": codes[0]})) == (401, "mfa_expired")


def test_a_stranger_does_not_lock_somebody_out(
    app: FastAPI, owner: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    def tries(network: str, password: str) -> int:
        there = TestClient(app, client=(network, 40000))
        return there.post("/api/auth/login", json={"email": OWNER["email"], "password": password}).status_code

    assert [tries("203.0.113.7", "wrong wrong wrong") for _ in range(11)] == [401] * 10 + [429]
    assert tries("203.0.113.7", OWNER["password"]) == 429, "whoever guesses there locks out themselves"
    assert tries("198.51.100.4", OWNER["password"]) == 200, "not the person elsewhere"
    monkeypatch.setattr("thingprism.modules.identity.service.LOGIN_FAILURES_EVERYWHERE", 10)
    assert tries("198.51.100.4", OWNER["password"]) == 429, "against somebody who has many networks"


def test_asking_who_is_registered_is_counted(
    app: FastAPI, client: TestClient, owner: dict, mailer: FakeMailer
) -> None:
    client.put("/api/admin/system/registration", json=registration())
    stranger = visitor(app)
    asked = [stranger.post("/api/register/code", json={"email": OWNER["email"]}) for _ in range(21)]
    assert {refused(a) for a in asked[:20]} == {(409, "email_taken")}
    assert refused(asked[20]) == (429, "signup_limit")
    client.put("/api/admin/system/registration", json=registration(verify=False))
    asked = [stranger.post("/api/register", json={**NEW, "email": OWNER["email"]}) for _ in range(11)]
    assert {refused(a) for a in asked[:10]} == {(409, "email_taken")}
    assert refused(asked[10]) == (429, "signup_limit")


# ---------------------------------------------------------------- what the whole server says


def test_the_technical_log_is_only_for_whoever_runs_the_server(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    """It tells of every workspace here, and with an open sign-up everybody owns one."""
    base = f"/api/workspaces/{workspace_id}"
    add_member(app, workspace_id, "boss@example.com", "owner")

    def within(method: str, path: str) -> list[str]:
        answer = client.request(method, base + path)
        assert answer.status_code == 200, answer.text
        return zipfile.ZipFile(io.BytesIO(answer.content)).namelist()

    detailed = {"keep_days": 30, "technical": "detailed"}
    login_as(client, "boss@example.com")
    assert client.get(f"{base}/logs/technical").status_code == 403
    assert not [n for n in within("POST", "/logs/export") if n.startswith("technical/")]
    assert "logs.txt" not in within("GET", "/diagnostics")
    assert refused(client.put(f"{base}/log-settings", json=detailed)) == (403, "technical_log_not_yours")
    assert client.put(f"{base}/log-settings", json={**detailed, "technical": "normal"}).status_code == 200

    login_owner(client)
    assert client.get(f"{base}/logs/technical").status_code == 200
    assert [n for n in within("POST", "/logs/export") if n.startswith("technical/")]
    assert "logs.txt" in within("GET", "/diagnostics")
    assert client.put(f"{base}/log-settings", json=detailed).status_code == 200
    login_as(client, "boss@example.com")
    kept = client.put(f"{base}/log-settings", json={**detailed, "keep_days": 14})
    assert kept.status_code == 200, "the rest of the settings is theirs"
