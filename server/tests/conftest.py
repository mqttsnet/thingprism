"""Shared fixtures.

Tests run against SQLite by default. Set ``THINGPRISM_TEST_DATABASE_URL`` to a PostgreSQL URL
(``make test-pg``) to run the same suite on PostgreSQL; the database is wiped first.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from thingprism.app import create_app
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine
from thingprism.models import Base

SETUP_TOKEN = "test-setup-token"
OWNER = {"email": "owner@example.com", "display_name": "Owner", "password": "correct horse battery"}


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
        Base.metadata.drop_all(conn)
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    engine.dispose()
    return url


@pytest.fixture(scope="session")
def settings(data_dir: Path, database_url: str) -> Settings:
    return Settings(data_dir=data_dir, database_url=database_url, setup_token=SETUP_TOKEN)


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


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def use_csrf(client: TestClient) -> None:
    client.headers["x-csrf-token"] = client.cookies.get("tp_csrf") or ""


@pytest.fixture
def owner(client: TestClient) -> dict[str, str]:
    """Run first-time setup; the client is logged in as the owner afterwards."""
    response = client.post("/api/setup", json={**OWNER, "setup_token": SETUP_TOKEN})
    assert response.status_code == 200, response.text
    use_csrf(client)
    return response.json()
