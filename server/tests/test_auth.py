from typing import Any

from fastapi.testclient import TestClient

from .conftest import OWNER, SETUP_TOKEN, use_csrf


def test_setup_creates_owner_and_logs_in(client: TestClient) -> None:
    assert client.get("/api/setup").json() == {"required": True}

    response = client.post("/api/setup", json={**OWNER, "setup_token": SETUP_TOKEN})

    assert response.status_code == 200
    assert response.json()["email"] == OWNER["email"]
    assert client.get("/api/auth/me").json()["display_name"] == "Owner"
    assert client.get("/api/setup").json() == {"required": False}


def test_setup_requires_token(client: TestClient) -> None:
    response = client.post("/api/setup", json={**OWNER, "setup_token": "wrong"})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "invalid_setup_token"
    assert client.get("/api/setup").json() == {"required": True}


def test_setup_only_once(client: TestClient, owner: dict[str, str]) -> None:
    client.app.state.setup_token = SETUP_TOKEN  # type: ignore[attr-defined]
    other = {**OWNER, "email": "intruder@example.com", "setup_token": SETUP_TOKEN}

    response = client.post("/api/setup", json=other)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "setup_done"


def test_setup_validates_password_length(client: TestClient) -> None:
    response = client.post("/api/setup", json={**OWNER, "password": "short", "setup_token": SETUP_TOKEN})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_login_logout(client: TestClient, owner: dict[str, str]) -> None:
    client.post("/api/auth/logout")
    client.cookies.clear()
    client.headers.pop("x-csrf-token", None)
    assert client.get("/api/auth/me").status_code == 401

    response = client.post(
        "/api/auth/login", json={"email": "OWNER@example.com ", "password": OWNER["password"]}
    )
    assert response.status_code == 200
    assert client.get("/api/auth/me").json()["email"] == OWNER["email"]

    use_csrf(client)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_login_rejects_bad_credentials(client: TestClient, owner: dict[str, str]) -> None:
    client.cookies.clear()
    for email, password in ((OWNER["email"], "wrong password"), ("nobody@example.com", OWNER["password"])):
        response = client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "invalid_credentials"


def test_state_changing_request_needs_csrf_header(client: TestClient, owner: dict[str, str]) -> None:
    client.headers.pop("x-csrf-token")

    response = client.post("/api/auth/logout")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"
    assert client.get("/api/auth/me").status_code == 200


def test_session_token_is_stored_as_digest(client: TestClient, owner: dict[str, str]) -> None:
    token = client.cookies.get("tp_session")
    assert token
    with client.app.state.engine.connect() as conn:  # type: ignore[attr-defined]
        stored = conn.exec_driver_sql("SELECT token_digest FROM auth_sessions").scalars().all()
    assert token not in stored
    assert len(stored) == 1


def test_ones_own_password_cannot_be_guessed_from_an_open_session(client: TestClient, owner: Any) -> None:
    """Every question for it counts with the sign-in, whatever it is asked for."""
    wrong = {"current_password": "a wrong guess", "new_password": "something long enough"}
    answers = [client.post("/api/auth/password", json=wrong) for _ in range(6)]
    assert {a.json()["error"]["code"] for a in answers} == {"wrong_password"}
    for _ in range(4):
        assert client.post("/api/auth/mfa/totp", json={"password": "another one"}).status_code == 403
    right = client.post("/api/auth/password", json={**wrong, "current_password": OWNER["password"]})
    assert (right.status_code, right.json()["error"]["code"]) == (429, "login_locked"), (
        "not even the right one"
    )
    assert client.get("/api/auth/me").status_code == 200, "nobody is thrown out"

    log = client.get("/api/admin/security-events").json()["items"]
    failed = [e["details"] for e in log if e["action"] == "auth.login_failed"]
    assert len(failed) == 10 and failed[0] == {"method": "confirm", "reason": "wrong_password"}
