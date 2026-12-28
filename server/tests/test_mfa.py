"""Two-step sign-in: turning it on and off, the second step, recovery codes, and resets."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.core import totp
from thingprism.core.crypto import SecretBox
from thingprism.modules.identity import service as identity

from .conftest import MEMBER_PASSWORD, OWNER, add_member, login_as, use_csrf

MEMBER = "member@example.com"


@pytest.fixture
def step(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """Freeze the authenticator clock. ``step[0]`` is the current time step; tests move it on."""
    now = [totp.step_at()]
    monkeypatch.setattr(totp, "step_at", lambda _now=None: now[0])
    yield now


def enable(client: TestClient, password: str = OWNER["password"], *, at: int) -> tuple[str, list[str]]:
    """Turn on two-step sign-in for the signed-in user; returns the secret and the recovery codes."""
    response = client.post("/api/auth/mfa/totp", json={"password": password})
    assert response.status_code == 200, response.text
    secret = response.json()["secret"]
    response = client.post("/api/auth/mfa/totp/confirm", json={"code": totp.code_at(secret, at)})
    assert response.status_code == 200, response.text
    return secret, response.json()["codes"]


def log_out(client: TestClient) -> None:
    client.cookies.clear()
    client.headers.pop("x-csrf-token", None)


def password_step(client: TestClient, email: str = OWNER["email"], password: str = OWNER["password"]) -> dict:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def second_step(client: TestClient, code: str) -> TestClient:
    response = client.post("/api/auth/login/mfa", json={"code": code})
    assert response.status_code == 200, response.text
    use_csrf(client)
    return client


def events(client: TestClient, **params: str | int | bool) -> list[dict]:
    return client.get("/api/admin/security-events", params={"limit": 100, **params}).json()["items"]


def test_turning_it_on(client: TestClient, owner: dict, step: list[int]) -> None:
    assert owner["mfa_enabled"] is False
    assert client.get("/api/auth/mfa").json() == {
        "enabled": False,
        "enabled_at": None,
        "recovery_codes_left": 0,
    }

    response = client.post("/api/auth/mfa/totp", json={"password": "wrong password"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "wrong_password"

    setup = client.post("/api/auth/mfa/totp", json={"password": OWNER["password"]}).json()
    assert setup["uri"].startswith("otpauth://totp/ThingPrism:owner@example.com?")
    assert f"secret={setup['secret']}" in setup["uri"]
    # Not on until a code from the app is entered.
    assert client.get("/api/auth/mfa").json()["enabled"] is False
    wrong = client.post("/api/auth/mfa/totp/confirm", json={"code": "000000"})
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "mfa_setup_code_wrong"

    codes = client.post("/api/auth/mfa/totp/confirm", json={"code": totp.code_at(setup["secret"], step[0])})
    assert codes.status_code == 200
    assert len(codes.json()["codes"]) == 10
    status = client.get("/api/auth/mfa").json()
    assert status["enabled"] is True
    assert status["recovery_codes_left"] == 10
    assert client.get("/api/auth/me").json()["mfa_enabled"] is True
    # Setting up again needs it turned off first.
    again = client.post("/api/auth/mfa/totp", json={"password": OWNER["password"]})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "mfa_already_enabled"
    # The secret is sealed, never stored as typed.
    with client.app.state.engine.connect() as conn:  # type: ignore[attr-defined]
        stored = conn.exec_driver_sql("select secret_sealed from user_totp").scalar_one()
    assert setup["secret"] not in stored


def test_turning_it_on_signs_out_other_devices(
    client: TestClient, app: FastAPI, owner: dict, step: list[int]
) -> None:
    other = TestClient(app)
    password_step(other)
    assert other.get("/api/auth/me").status_code == 200

    enable(client, at=step[0])

    assert other.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me").status_code == 200
    sessions = client.get("/api/auth/sessions").json()
    assert len(sessions) == 1
    assert sessions[0]["mfa"] is True


def test_signing_in_needs_the_second_step(client: TestClient, owner: dict, step: list[int]) -> None:
    secret, _ = enable(client, at=step[0])
    log_out(client)

    first = password_step(client)

    assert first == {"mfa_required": True, "user": None}
    assert "tp_session" not in client.cookies
    assert client.get("/api/auth/me").status_code == 401
    challenge = next(c for c in client.cookies.jar if c.name == "tp_mfa")
    assert challenge.path == "/api/auth/"
    assert str(owner["id"]) not in (challenge.value or "")  # sealed

    step[0] += 1
    response = client.post("/api/auth/login/mfa", json={"code": totp.code_at(secret, step[0])})
    assert response.status_code == 200
    assert response.json()["email"] == OWNER["email"]
    assert "tp_mfa" not in client.cookies
    use_csrf(client)
    assert client.get("/api/auth/me").status_code == 200
    login = events(client, group="auth")[0]
    assert (login["action"], login["details"]) == ("auth.login", {"method": "password", "mfa": "totp"})


def test_a_code_works_once(client: TestClient, owner: dict, step: list[int]) -> None:
    secret, _ = enable(client, at=step[0])
    step[0] += 1
    code = totp.code_at(secret, step[0])
    log_out(client)
    password_step(client)
    second_step(client, code)

    log_out(client)
    password_step(client)
    reused = client.post("/api/auth/login/mfa", json={"code": code})
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "mfa_invalid_left"
    # An older code, still inside the clock window, is refused too.
    older = client.post("/api/auth/login/mfa", json={"code": totp.code_at(secret, step[0] - 1)})
    assert older.status_code == 401


def test_the_second_step_needs_the_challenge(
    client: TestClient, app: FastAPI, owner: dict, step: list[int]
) -> None:
    secret, _ = enable(client, at=step[0])
    log_out(client)

    response = client.post("/api/auth/login/mfa", json={"code": totp.code_at(secret, step[0] + 1)})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "mfa_expired"

    # A challenge made with another key (or tampered with) does not count either.
    client.cookies.set(
        "tp_mfa", SecretBox(b"another-secret-key-0123").seal("{}", context="mfa-challenge"), path="/api/auth/"
    )
    response = client.post("/api/auth/login/mfa", json={"code": totp.code_at(secret, step[0] + 1)})
    assert response.json()["error"]["code"] == "mfa_expired"


def test_wrong_codes_lock_the_second_step(client: TestClient, owner: dict, step: list[int]) -> None:
    secret, _ = enable(client, at=step[0])
    log_out(client)
    password_step(client)

    for left in (4, 3, 2, 1, 0):
        response = client.post("/api/auth/login/mfa", json={"code": "000000"})
        assert response.status_code == 401
        assert response.json()["error"]["details"] == {"attempts_left": left}

    response = client.post("/api/auth/login/mfa", json={"code": totp.code_at(secret, step[0] + 1)})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "mfa_locked"
    assert 0 < response.json()["error"]["details"]["retry_after"] <= 900


def test_recovery_codes_sign_in_once_each(client: TestClient, owner: dict, step: list[int]) -> None:
    _, codes = enable(client, at=step[0])
    log_out(client)

    password_step(client)
    second_step(client, codes[0].upper().replace("-", " "))
    assert client.get("/api/auth/mfa").json()["recovery_codes_left"] == 9
    used = events(client, group="auth")
    assert used[0]["action"] == "auth.login"
    assert used[0]["details"]["mfa"] == "recovery"
    assert used[1]["action"] == "auth.recovery_code_used"
    assert used[1]["details"] == {"left": 9}

    log_out(client)
    password_step(client)
    again = client.post("/api/auth/login/mfa", json={"code": codes[0]})
    assert again.status_code == 401
    second_step(client, codes[1])


def test_new_recovery_codes_replace_the_old(client: TestClient, owner: dict, step: list[int]) -> None:
    _, old = enable(client, at=step[0])

    path, own = "/api/auth/mfa/recovery-codes", {"password": OWNER["password"], "code": old[1]}
    assert client.post(path, json={**own, "password": "wrong password"}).status_code == 403
    alone = client.post(path, json={**own, "code": "000000"})
    assert (alone.status_code, alone.json()["error"]["code"]) == (403, "mfa_invalid_left"), (
        "each of them is a second step, so the password alone does not get them"
    )
    new = client.post(path, json=own).json()["codes"]
    assert len(new) == 10
    assert not set(new) & set(old)

    log_out(client)
    password_step(client)
    assert client.post("/api/auth/login/mfa", json={"code": old[0]}).status_code == 401
    second_step(client, new[0])


def test_turning_it_off_needs_password_and_code(client: TestClient, owner: dict, step: list[int]) -> None:
    secret, codes = enable(client, at=step[0])

    no_code = client.post("/api/auth/mfa/disable", json={"password": OWNER["password"], "code": "000000"})
    assert no_code.status_code == 403
    assert no_code.json()["error"]["code"] == "mfa_invalid_left"
    no_password = client.post(
        "/api/auth/mfa/disable",
        json={"password": "wrong password", "code": totp.code_at(secret, step[0] + 1)},
    )
    assert no_password.json()["error"]["code"] == "wrong_password"

    response = client.post("/api/auth/mfa/disable", json={"password": OWNER["password"], "code": codes[3]})
    assert response.status_code == 204
    assert client.get("/api/auth/mfa").json() == {
        "enabled": False,
        "enabled_at": None,
        "recovery_codes_left": 0,
    }
    log_out(client)
    assert password_step(client)["mfa_required"] is False
    with client.app.state.engine.connect() as conn:  # type: ignore[attr-defined]
        assert conn.exec_driver_sql("select count(*) from user_totp").scalar_one() == 0
        assert conn.exec_driver_sql("select count(*) from recovery_codes").scalar_one() == 0


def test_recovery_codes_survive_a_new_secret_key(
    client: TestClient, app: FastAPI, owner: dict, step: list[int]
) -> None:
    secret, codes = enable(client, at=step[0])
    log_out(client)
    previous = app.state.secret_box
    app.state.secret_box = SecretBox(b"a-completely-different-key")
    try:
        password_step(client)
        unreadable = client.post("/api/auth/login/mfa", json={"code": totp.code_at(secret, step[0] + 1)})
        assert unreadable.status_code == 409
        assert unreadable.json()["error"]["code"] == "totp_unreadable"
        second_step(client, codes[0])
        assert client.get("/api/auth/me").status_code == 200
    finally:
        app.state.secret_box = previous


def test_a_super_admin_resets_someone_elses(
    client: TestClient, app: FastAPI, workspace_id: str, step: list[int]
) -> None:
    add_member(app, workspace_id, MEMBER, "member")
    member = TestClient(app)
    login_as(member, MEMBER)
    enable(member, MEMBER_PASSWORD, at=step[0])
    member_id = member.get("/api/auth/me").json()["id"]
    owner_id = client.get("/api/auth/me").json()["id"]

    users = client.get("/api/admin/users", params={"q": MEMBER}).json()["items"]
    assert users[0]["mfa_enabled"] is True
    assert client.delete(f"/api/admin/users/{owner_id}/mfa").json()["error"]["code"] == "cannot_reset_own_mfa"
    from_member = member.delete(f"/api/admin/users/{member_id}/mfa")
    assert from_member.status_code == 403

    assert client.delete(f"/api/admin/users/{member_id}/mfa").status_code == 204

    assert member.get("/api/auth/me").status_code == 401  # signed out everywhere
    assert client.get("/api/admin/users", params={"q": MEMBER}).json()["items"][0]["mfa_enabled"] is False
    log_out(member)
    assert password_step(member, MEMBER, MEMBER_PASSWORD)["mfa_required"] is False
    reset = events(client, group="admin")[0]
    assert (reset["action"], reset["email"], reset["actor_name"]) == ("admin.mfa_reset", MEMBER, "Owner")


def test_the_command_line_unlocks_an_account(
    client: TestClient, app: FastAPI, owner: dict, step: list[int]
) -> None:
    enable(client, at=step[0])
    with app.state.session_factory.begin() as session:
        assert identity.reset_mfa_by_email(session, "OWNER@example.com") is True
        assert identity.reset_mfa_by_email(session, "nobody@example.com") is False

    assert client.get("/api/auth/me").status_code == 401
    log_out(client)
    assert password_step(client)["mfa_required"] is False
    use_csrf(client)
    reset = events(client, group="admin")[0]
    assert (reset["action"], reset["actor_name"], reset["details"]) == (
        "admin.mfa_reset",
        "命令行",
        {"cli": True},
    )
