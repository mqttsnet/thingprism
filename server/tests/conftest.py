"""Shared fixtures.

Tests run against SQLite by default. Set ``THINGPRISM_TEST_DATABASE_URL`` to a PostgreSQL URL
(``make test-pg``) to run the same suite on PostgreSQL; the database is wiped first.
"""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from thingprism.app import create_app
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine
from thingprism.models import Base
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import NewUser
from thingprism.modules.workspace.models import Membership
from thingprism.modules.workspace.schemas import Role

from .fakes import FakeMailer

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
        # Never GitHub: test_updates.py scripts the releases API.
        update_url="https://releases.invalid/repos/mqttsnet/thingprism/releases",
    )


@pytest.fixture(scope="session")
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture(autouse=True)
def clean_database(app: FastAPI) -> Iterator[None]:
    yield
    with app.state.engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    app.state.setup_token = SETUP_TOKEN
    for limit in app.state.signup_limits.values():
        limit.reset()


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


def png_bytes(seed: int = 0) -> bytes:
    """Bytes the server recognises as PNG; ``seed`` makes them unique."""
    return b"\x89PNG\r\n\x1a\n" + seed.to_bytes(4, "big") + b"\x00" * 64


def upload(client: TestClient, workspace_id: str, name: str, data: bytes) -> dict:
    response = client.post(
        f"/api/workspaces/{workspace_id}/assets",
        params={"filename": name},
        content=data,
        headers={"content-type": "application/octet-stream"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_member(app: FastAPI, workspace_id: str, email: str, role: str) -> None:
    """Create a user with ``role`` in the workspace (no invitation API before M4)."""
    with app.state.session_factory.begin() as session:
        user = identity.create_user(
            session, NewUser(email=email, display_name=email.split("@")[0], password=MEMBER_PASSWORD)
        )
        session.add(Membership(workspace_id=uuid.UUID(workspace_id), user_id=user.id, role=Role(role)))


def login_as(client: TestClient, email: str) -> None:
    client.cookies.clear()
    response = client.post("/api/auth/login", json={"email": email, "password": MEMBER_PASSWORD})
    assert response.status_code == 200, response.text
    use_csrf(client)
