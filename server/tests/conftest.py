"""Shared fixtures.

Tests run against SQLite by default. Set ``THINGPRISM_TEST_DATABASE_URL`` to a PostgreSQL URL
(``make test-pg``) to run the same suite on PostgreSQL; the database is wiped first.
"""

import os
import uuid
import webbrowser
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text

from thingprism.app import create_app
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine
from thingprism.integrations.providers.base import Machine
from thingprism.integrations.web import Outbound
from thingprism.models import Base
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.models import User
from thingprism.modules.identity.schemas import NewUser
from thingprism.modules.workspace.models import Membership
from thingprism.modules.workspace.schemas import Role
from thingprism.runner import awake
from thingprism.runner.environments import browsers
from thingprism.runner.instances import opening, supervisor

from .fakes import FakeMailer
from .hub import Hub

SETUP_TOKEN = "test-setup-token"
SECRET_KEY = "test-secret-key-for-sealing-0001"
OWNER = {"email": "owner@example.com", "display_name": "Owner", "password": "correct horse battery"}
MEMBER_PASSWORD = "member long password"


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("data")


@pytest.fixture(scope="session")
def database_url(data_dir: Path) -> str:
    url = os.environ.get("THINGPRISM_TEST_DATABASE_URL")
    if not url:
        return f"sqlite:///{data_dir / 'test.db'}"
    engine = create_db_engine(url)
    with engine.begin() as conn:
        # Drop everything, whatever schema an earlier run left (metadata.drop_all expects the current one).
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    return url


@pytest.fixture(scope="session")
def settings(data_dir: Path, database_url: str) -> Settings:
    return Settings(
        data_dir=data_dir,
        database_url=database_url,
        setup_token=SETUP_TOKEN,
        secret_key=SecretStr(SECRET_KEY),
        embedded_runner=False,
        runner_dir=data_dir / "runner",  # never the real home
        # Never GitHub: test_updates.py scripts the releases API.
        update_url="https://releases.invalid/repos/mqttsnet/thingprism/releases",
    )


@pytest.fixture(scope="session")
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture(autouse=True)
def clean_database(app: FastAPI) -> Iterator[None]:
    yield
    app.state.log_keeper.flush()
    with app.state.engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    app.state.setup_token = SETUP_TOKEN
    for limit in app.state.signup_limits.values():
        limit.reset()


@pytest.fixture(autouse=True)
def nothing_goes_out(app: FastAPI) -> Iterator[None]:
    """A test that reaches a real proxy or service by mistake fails instead."""

    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("this test tried to go out to the network")

    before = app.state.proxy_monitor.probe, app.state.outbound
    app.state.proxy_monitor.probe = refuse
    app.state.outbound = Outbound(transport=httpx2.MockTransport(refuse))  # type: ignore[arg-type]
    yield
    app.state.proxy_monitor.probe, app.state.outbound = before


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "real_browser: looks at the browser that is installed, on a page of ours"
    )


@pytest.fixture(autouse=True)
def no_real_browser(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Computers that run tests have browsers. A test that finds one by mistake would open a window, and a
    page of somebody else in it; it fails instead."""
    if request.node.get_closest_marker("real_browser") is not None:
        return
    own = tmp_path_factory.getbasetemp()

    def guarded(find: Callable[..., Any]) -> Callable[..., Any]:
        def look(*args: Any) -> Any:
            found = find(*args)
            program = getattr(found, "program", found)
            assert program is None or program.is_relative_to(own), (
                f"this test found a real browser: {program}"
            )
            return found

        return look

    for name in ("find", "installed"):
        monkeypatch.setattr(browsers, name, guarded(getattr(browsers, name)))

    def refuse(url: str, *_: object, **__: object) -> bool:
        raise AssertionError(f"this test tried to open {url} in the browser of this computer")

    for name in ("open", "open_new", "open_new_tab"):
        monkeypatch.setattr(webbrowser, name, refuse)


@pytest.fixture(autouse=True)
def lets_the_computer_sleep(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Windows of tests do not keep the computer awake that runs them. The stand-in in a test's own folder
    may be used."""
    own, hold_for = tmp_path_factory.getbasetemp(), awake.hold_for

    def only_ours(machine: Machine) -> awake.Hold | None:
        found = machine.find_command("systemd-inhibit") if machine.system == "linux" else None
        return hold_for(machine) if found is not None and found.is_relative_to(own) else None

    monkeypatch.setattr(awake, "hold_for", only_ours)


@pytest.fixture(autouse=True)
def windows_open_sooner(monkeypatch: pytest.MonkeyPatch) -> None:
    """A window is watched for a while before it counts as open. The official programs need seconds to give
    up; the stand-ins do it at once, or compute until then, which counts as loading however long it takes."""
    monkeypatch.setattr(opening, "SETTLE_SECONDS", 0.2)
    monkeypatch.setattr(supervisor, "SURE_SECONDS", 0.5)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def mailer(app: FastAPI) -> Iterator[FakeMailer]:
    """The deployer's mail server is configured; messages are kept instead of sent."""
    fake = FakeMailer()
    previous = app.state.system_mailer
    app.state.system_mailer = fake
    yield fake
    app.state.system_mailer = previous


def use_csrf(client: TestClient) -> None:
    client.headers["x-csrf-token"] = client.cookies.get("tp_csrf") or ""


@pytest.fixture
def owner(client: TestClient) -> dict[str, str]:
    """Run first-time setup; the client is logged in as the owner afterwards."""
    response = client.post("/api/setup", json={**OWNER, "setup_token": SETUP_TOKEN})
    assert response.status_code == 200, response.text
    use_csrf(client)
    return response.json()


@pytest.fixture
def workspace_id(client: TestClient, owner: dict[str, str]) -> str:
    """The owner's default workspace."""
    return client.get("/api/workspaces").json()[0]["id"]


def add_member(app: FastAPI, workspace_id: str, email: str, role: str) -> None:
    """Create a user with ``role`` in the workspace, without going through an invitation."""
    with app.state.session_factory.begin() as session:
        user = identity.create_user(
            session, NewUser(email=email, display_name=email.split("@")[0], password=MEMBER_PASSWORD)
        )
        session.add(Membership(workspace_id=uuid.UUID(workspace_id), user_id=user.id, role=Role(role)))


def runs_the_server(app: FastAPI, email: str) -> None:
    """Only then may somebody start anything on the server's own computer (test_server_computer.py)."""
    with app.state.session_factory.begin() as session:
        session.scalars(select(User).where(User.email == email)).one().platform_role = "superadmin"


def login_as(client: TestClient, email: str) -> None:
    client.cookies.clear()
    response = client.post("/api/auth/login", json={"email": email, "password": MEMBER_PASSWORD})
    assert response.status_code == 200, response.text
    use_csrf(client)


def login_owner(client: TestClient) -> None:
    client.cookies.clear()
    response = client.post("/api/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    assert response.status_code == 200, response.text
    use_csrf(client)


@pytest.fixture
def hub(app: FastAPI, client: TestClient, workspace_id: str) -> Hub:
    """The owner's workspace, with the short ways of ``hub.py``."""
    return Hub(app, client, workspace_id)
