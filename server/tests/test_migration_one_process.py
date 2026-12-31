"""Migration 0062 on both databases, from the schema of 0.1.0 and from the one before it: three tables go,
custom roles lose what only owners have, and everything else stays."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text

from thingprism.core import migrate
from thingprism.core.db import create_db_engine
from thingprism.models import Base

from .test_backup import _settings, new_database  # noqa: F401 - the fixture
from .test_backup_upgrade import _Old

GONE = {"gateway_in_flight", "live_events", "rate_limit_hits"}
KEPT = (
    "users",
    "workspaces",
    "memberships",
    "accounts",
    "pools",
    "proxies",
    "gateway_apps",
    "gateway_requests",
)
HELD = {
    "Keeper": ["accounts.read", "accounts.export"],
    "Taker": ["accounts.export"],
    "Reader": ["logs.read"],
}


@pytest.mark.parametrize("start", ["0052", "0061"])
def test_from(start: str, tmp_path: Path, new_database: Callable[[], str | None]) -> None:  # noqa: F811
    settings = _settings(tmp_path / "data", new_database())
    settings.ensure_data_dir()
    engine = create_db_engine(settings.resolved_database_url)
    with engine.begin() as connection:
        migrate.create_schema(connection, start)
        old = _Old(connection)
        user, place = old.add("users", email="a@example.com"), old.add("workspaces", name="Mine")
        old.add("memberships", user_id=user, workspace_id=place, role="owner")
        old.add("accounts", workspace_id=place)
        old.add("pools", workspace_id=place)
        old.add("proxies", workspace_id=place)
        app = old.add("gateway_apps", workspace_id=place, created_by=user)
        old.add("gateway_requests", workspace_id=place, app_id=app, route=[])
        if start == "0061":
            for name in GONE:
                old.add(name)
            for name, permissions in HELD.items():
                old.add("custom_roles", workspace_id=place, name=name, permissions=permissions)
        before = {name: _count(connection, name) for name in KEPT}

    migrate.upgrade(engine, tmp_path / "backups", build="test")

    with engine.connect() as connection:
        there = set(inspect(connection).get_table_names())
        assert not GONE & there and "server_leases" in there
        assert {name: _count(connection, name) for name in KEPT} == before and all(before.values())
        roles = dict(connection.execute(text("SELECT name, permissions FROM custom_roles")).all())
        shown = {name: json.loads(p) if isinstance(p, str) else p for name, p in roles.items()}
        wanted = {"Keeper": ["accounts.read"], "Taker": [], "Reader": ["logs.read"]}
        assert shown == (wanted if start == "0061" else {})
        found = MigrationContext.configure(
            connection, opts={"include_name": migrate.include_name, "render_as_batch": True}
        )
        assert compare_metadata(found, Base.metadata) == []
    engine.dispose()


def _count(connection, name: str) -> int:
    return connection.execute(text(f"SELECT count(*) FROM {name}")).scalar_one()  # noqa: S608 - ours
