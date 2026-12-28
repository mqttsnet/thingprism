"""The first start of the desktop app: no registration, no token, no password, and nobody else gets in."""

import re
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from thingprism.core.config import Settings
from thingprism.core.shell import EntryCodes
from thingprism.modules.identity.models import User

from .conftest import OWNER, SETUP_TOKEN, add_member, login_owner, use_csrf

SHELL = {"x-shell-token": "secret of this start"}
ENTER = "/api/shell/enter"


@pytest.fixture
def desktop(app: FastAPI) -> Iterator[Settings]:
    before: Settings = app.state.settings
    app.state.settings = before.model_copy(
        update={"deployment": "desktop", "shell_token": SecretStr(SHELL["x-shell-token"])}
    )
    yield app.state.settings
    app.state.settings = before


@pytest.fixture
def window(app: FastAPI, client: TestClient) -> TestClient:
    """The app's window. ``client`` has started the server and is nobody."""
    return TestClient(app, client=("127.0.0.1", 50000), follow_redirects=False)


def ask(window: TestClient, name: str = "陈小南") -> str | None:
    # The shell has no cookies; the window has them.
    shell = TestClient(window.app, client=("127.0.0.1", 49999))
    response = shell.post(ENTER, json={"display_name": name, "language": "zh-CN"}, headers=SHELL)
    assert response.status_code in {200, 204}, response.text
    return response.json()["code"] if response.status_code == 200 else None


def go_in(window: TestClient, code: str | None, next: str = "/") -> str:
    response = window.get(ENTER, params={"code": code or "", "next": next})
    assert response.status_code == 303
    assert response.headers["cache-control"] == "no-store"
    return response.headers["location"]


def test_the_first_start_asks_for_nothing(desktop: Settings, window: TestClient) -> None:
    assert window.get("/api/setup").json() == {"required": True}
    assert go_in(window, ask(window), "/welcome") == "/welcome"
    me = window.get("/api/auth/me").json()
    assert me["display_name"] == "陈小南"
    assert me["has_password"] is False
    assert me["language"] == "zh-CN"
    assert me["platform_role"] == "superadmin"
    (workspace,) = window.get("/api/workspaces").json()
    assert workspace["role"] == "owner" and "gateway" in workspace["features"]
    assert window.get("/api/setup").json() == {"required": False}


def test_the_app_hears_whether_it_is_the_first_start(
    app: FastAPI, desktop: Settings, client: TestClient
) -> None:
    shell = TestClient(app)
    answers = [shell.post(ENTER, json={}, headers=SHELL).json()["new"] for _ in range(2)]
    assert answers == [True, False]


def test_every_later_start_lets_the_same_person_in(
    app: FastAPI, desktop: Settings, window: TestClient
) -> None:
    go_in(window, ask(window))
    first = window.get("/api/auth/me").json()["id"]
    old = dict(window.cookies)
    again = TestClient(app, client=("127.0.0.1", 50001), follow_redirects=False)
    go_in(again, ask(again, "somebody else"))
    me = again.get("/api/auth/me").json()
    assert (me["id"], me["display_name"]) == (first, "陈小南")
    # This computer stands in the list of devices once.
    assert [s["method"] for s in again.get("/api/auth/sessions").json()] == ["desktop"]
    assert TestClient(app, cookies=old).get("/api/auth/me").status_code == 401


def test_a_code_is_good_once_and_for_a_minute(app: FastAPI, desktop: Settings, window: TestClient) -> None:
    code = ask(window)
    go_in(window, code)
    stranger = TestClient(app, client=("127.0.0.1", 50002), follow_redirects=False)
    for given in (code, "", "guess"):
        assert go_in(stranger, given) == "/"
        assert stranger.get("/api/auth/me").status_code == 401
    codes = EntryCodes(seconds=-1)
    late = codes.make(app.state.entry_codes.take(ask(window) or ""))  # type: ignore[arg-type]
    assert codes.take(late) is None


def test_nobody_but_the_app_gets_a_code(app: FastAPI, desktop: Settings, window: TestClient) -> None:
    for headers in ({}, {"x-shell-token": "guess"}):
        assert window.post(ENTER, json={}, headers=headers).status_code == 404
    code = ask(window)
    from_outside = TestClient(app, client=("192.168.1.9", 50003), follow_redirects=False)
    assert from_outside.get(ENTER, params={"code": code}).status_code == 404
    assert go_in(window, code) == "/"
    assert window.get("/api/auth/me").status_code == 200


def test_only_the_desktop_app_has_this_way(app: FastAPI, desktop: Settings, window: TestClient) -> None:
    app.state.settings = desktop.model_copy(update={"deployment": "docker"})
    assert window.post(ENTER, json={}, headers=SHELL).status_code == 404
    app.state.settings = desktop.model_copy(update={"shell_token": None})
    assert window.post(ENTER, json={}, headers=SHELL).status_code == 404
    assert window.get(ENTER, params={"code": "x"}).status_code == 404


def test_whoever_has_a_password_signs_in(
    app: FastAPI, client: TestClient, owner: dict, desktop: Settings, window: TestClient
) -> None:
    """As after an update from 0.0.9."""
    response = window.post(ENTER, json={}, headers=SHELL)
    assert (response.status_code, response.content) == (204, b"")
    login_owner(client)
    assert client.get("/api/auth/me").json()["has_password"] is True


def test_with_several_people_everybody_signs_in(app: FastAPI, desktop: Settings, window: TestClient) -> None:
    waiting = ask(window)
    go_in(window, ask(window))
    add_member(app, window.get("/api/workspaces").json()[0]["id"], "second@example.com", "member")
    assert ask(window) is None
    late = TestClient(app, client=("127.0.0.1", 50004), follow_redirects=False)
    go_in(late, waiting)  # made before the second one came
    assert late.get("/api/auth/me").status_code == 401


def test_a_code_leads_only_to_our_own_pages(desktop: Settings, window: TestClient) -> None:
    for next in ("https://evil.example/", "//evil.example", "/\\evil.example", ""):
        assert go_in(window, ask(window), next) == "/"
    assert go_in(window, ask(window), "/settings/devices?join=a%26b") == "/settings/devices?join=a%26b"


def test_no_password_fits_until_there_is_one(app: FastAPI, desktop: Settings, window: TestClient) -> None:
    go_in(window, ask(window))
    use_csrf(window)
    email = window.get("/api/auth/me").json()["email"]
    assert email.endswith(".invalid")
    stranger = TestClient(app)
    for password in ("", " ", "None", "correct horse battery"):
        refused = stranger.post("/api/auth/login", json={"email": email, "password": password or "x"})
        assert refused.status_code == 401
    assert window.post("/api/auth/mfa/totp", json={"password": "x"}).status_code == 403

    chosen = {"new_password": "a long new password"}
    assert window.post("/api/auth/password", json=chosen).json()["error"]["code"] == "email_needed"
    for bad in (email, "me@that.invalid"):
        refused = window.post("/api/auth/password", json={**chosen, "email": bad})
        assert refused.json()["error"]["code"] == "email_needed"
    assert window.post("/api/auth/password", json={**chosen, "email": "me@example.com"}).status_code == 204
    signed_in = stranger.post(
        "/api/auth/login", json={"email": "me@example.com", **{"password": chosen["new_password"]}}
    )
    assert signed_in.status_code == 200
    # The app still opens by itself, as it did, and the next password needs this one.
    assert window.get("/api/auth/me").json()["app_asks"] is False
    go_in(window, ask(window))
    use_csrf(window)
    again = window.post("/api/auth/password", json={"new_password": "another long password"})
    assert again.json()["error"]["code"] == "wrong_password"


def test_the_owner_says_whether_the_app_asks(app: FastAPI, desktop: Settings, window: TestClient) -> None:
    go_in(window, ask(window))
    use_csrf(window)
    start = "/api/auth/app-start"
    # There is nothing to ask for yet.
    assert window.put(start, json={"asks": True}).json()["error"]["code"] == "password_needed"
    chosen = {"new_password": "a long new password", "email": "me@example.com"}
    assert window.post("/api/auth/password", json=chosen).status_code == 204
    assert window.put(start, json={"asks": True}).json()["app_asks"] is True
    assert ask(window) is None
    # An app that was left open cannot be made to open by itself.
    for body in ({}, {"my_password": "wrong"}):
        assert window.put(start, json={"asks": False, **body}).json()["error"]["code"] == "wrong_password"
    allowed = window.put(start, json={"asks": False, "my_password": chosen["new_password"]})
    assert allowed.json()["app_asks"] is False
    assert ask(window) is not None


def test_an_app_that_was_left_open_is_no_proof(app: FastAPI, desktop: Settings, window: TestClient) -> None:
    """Backups and sign-ins leave only with a password: without one it is chosen first."""
    go_in(window, ask(window))
    use_csrf(window)
    name = window.post("/api/backups").json()["name"]
    for path, body in (("restore", {}), ("download", {"password": "for the file itself"})):
        refused = window.post(f"/api/backups/{name}/{path}", json={"my_password": "", **body})
        assert (refused.status_code, refused.json()["error"]["code"]) == (403, "password_needed")
    chosen = {"new_password": "a long new password", "email": "me@example.com"}
    assert window.post("/api/auth/password", json=chosen).status_code == 204
    body = {"my_password": chosen["new_password"], "password": "for the file itself"}
    assert window.post(f"/api/backups/{name}/download", json=body).status_code == 200


def test_a_taken_session_cannot_choose_the_first_password(
    app: FastAPI, desktop: Settings, window: TestClient
) -> None:
    go_in(window, ask(window))
    with app.state.session_factory.begin() as session:
        from thingprism.modules.identity import service as identity

        user = identity.let_in_by_the_app(session)
        assert user is not None
        token = identity.start_session(session, user, 1, method="google")
    other = TestClient(app, cookies={"tp_session": token, "tp_csrf": "x"}, headers={"x-csrf-token": "x"})
    refused = other.post(
        "/api/auth/password", json={"new_password": "a long new password", "email": "thief@example.com"}
    )
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "first_password_in_app"


def test_the_token_for_docker_and_source_stays(client: TestClient) -> None:
    assert client.post("/api/setup", json={**OWNER, "setup_token": SETUP_TOKEN}).status_code == 200


def test_the_owner_without_a_password_is_marked_by_an_empty_one(
    app: FastAPI, desktop: Settings, window: TestClient
) -> None:
    ask(window)
    with app.state.session_factory() as session:
        (user,) = session.query(User).all()
        assert user.password_hash == "" and not re.search(r"password", user.email)
