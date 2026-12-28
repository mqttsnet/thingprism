import threading
import time
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import JSON, Connection, inspect, text

from thingprism.app import create_app
from thingprism.core import migrate
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine, create_session_factory
from thingprism.core.ids import uuid7
from thingprism.models import Base


def test_health_reports_schema(client: TestClient, app: FastAPI) -> None:
    body = client.get("/api/health").json()

    assert body["status"] == "ok"
    assert body["schema_revision"] == body["schema_head"] is not None
    assert body["database"] == app.state.engine.dialect.name


def test_every_response_names_the_server_version(client: TestClient) -> None:
    """Open pages compare it with the version they were built as (and offer to reload)."""
    version = client.get("/api/health").json()["version"]
    assert client.get("/api/health").headers["x-thingprism-version"] == version
    assert client.get("/api/auth/me").headers["x-thingprism-version"] == version  # errors too


def test_models_match_migrations(app: FastAPI) -> None:
    """Fails when a model changes without a matching Alembic migration."""
    with app.state.engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"include_name": migrate.include_name})
        diff = compare_metadata(context, Base.metadata)
    assert diff == []


def test_upgrade_is_idempotent(app: FastAPI) -> None:
    assert migrate.upgrade(app.state.engine) is None


def test_sqlite_savepoint_waits_for_a_concurrent_write(tmp_path: Path) -> None:
    """A savepoint opened before the transaction's first write holds SQLite's write lock from the
    start. Otherwise its first read pins a snapshot, and a commit from another connection before its
    first write makes that write fail at once with "database is locked", busy_timeout or not. Batch
    account deletes failed this way while the runner wrote its heartbeat."""
    engine = create_db_engine(f"sqlite:///{tmp_path / 'lock.db'}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE t (id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO t VALUES (1)"))
    factory = create_session_factory(engine)
    errors: list[BaseException] = []
    written = threading.Event()

    def write_elsewhere() -> None:
        try:
            with factory() as other:
                other.execute(text("INSERT INTO t VALUES (2)"))
                other.commit()
        except BaseException as exc:  # reported by the assertion below
            errors.append(exc)
        finally:
            written.set()

    writer = threading.Thread(target=write_elsewhere)
    with factory() as session:
        with session.begin_nested():
            assert session.execute(text("SELECT id FROM t")).scalars().all() == [1]
            writer.start()
            # Without the lock, the other connection commits here and the insert below is refused.
            written.wait(timeout=1)
            session.execute(text("INSERT INTO t VALUES (3)"))
        session.commit()
    writer.join(timeout=30)

    assert errors == []
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM t ORDER BY id")).scalars().all() == [1, 2, 3]
    engine.dispose()


def test_fresh_sqlite_database_migrates_to_head(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, setup_token="x")
    fresh = create_app(settings)

    assert migrate.current_revision(fresh.state.engine) == migrate.head_revision(
        settings.resolved_database_url
    )
    assert {"users", "workspaces", "memberships"} <= set(inspect(fresh.state.engine).get_table_names())
    assert (tmp_path / "setup-token").read_text().strip() == "x"


def test_upgrading_the_old_product_keeps_people_and_drops_the_rest(tmp_path: Path) -> None:
    """0025 on a database that was in use: everyone can sign in and finds their workspace, with a role
    that still exists; what the old product stored is gone, and nothing points at it."""
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_db_engine(url)
    with engine.begin() as connection:
        config = migrate.alembic_config(url)
        config.attributes["connection"] = connection
        command.upgrade(config, "0024")
    ws, user, work, account = (uuid7().hex for _ in range(4))
    now = "2026-01-01 00:00:00"

    def insert(connection: Connection, table: str, **values: object) -> None:
        columns = {c["name"]: c for c in inspect(connection).get_columns(table)}
        for name, column in columns.items():
            if name not in values and not column["nullable"] and column["default"] is None:
                if name.endswith("_at"):
                    values[name] = now
                else:
                    kind = column["type"]
                    values[name] = "[]" if isinstance(kind, JSON) else kind.python_type()
        names = ", ".join(values)
        marks = ", ".join(f":{n}" for n in values)
        connection.execute(text(f"INSERT INTO {table} ({names}) VALUES ({marks})"), values)  # noqa: S608

    with engine.begin() as connection:
        insert(connection, "users", id=user, email="old@example.com", display_name="Old", status="active")
        insert(connection, "workspaces", id=ws, name="W", features='["content", "publishing"]')
        insert(connection, "memberships", workspace_id=ws, user_id=user, role="operator")
        insert(connection, "works", id=work, workspace_id=ws, title="陶杯")
        insert(connection, "platform_accounts", id=account, workspace_id=ws, platform="x", name="主号")
        insert(connection, "account_grants", account_id=account, user_id=user, workspace_id=ws)
        insert(connection, "notifications", id=uuid7().hex, user_id=user, category="publish_failed")
        insert(connection, "audit_events", id=uuid7().hex, workspace_id=ws, action="publish.failed")

    backup = migrate.upgrade(engine, tmp_path / "backups")

    assert backup is not None and Path(backup).exists()
    tables = set(inspect(engine).get_table_names())
    assert not tables & {"works", "platform_accounts", "publish_jobs", "ai_providers", "blobs"}
    with engine.connect() as connection:
        assert connection.execute(text("SELECT email, status FROM users")).one() == (
            "old@example.com",
            "active",
        )
        assert connection.scalar(text("SELECT role FROM memberships")) == "member"
        assert connection.scalar(text("SELECT features FROM workspaces")) == '["accounts", "gateway"]'
        for table in ("notifications", "audit_events", "accounts"):
            assert connection.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table  # noqa: S608
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


@pytest.mark.parametrize("preview", ["0004", "0005"])
def test_database_from_the_sign_in_preview_upgrades(tmp_path: Path, preview: str) -> None:
    """The sign-in preview image numbered its migrations 0004 and 0005 (0012 and 0013 here). Its
    databases get this history's 0004-0011 and keep their users, linked accounts and super admins."""
    url = f"sqlite:///{tmp_path / 'preview.db'}"
    engine = create_db_engine(url)
    user, identity = uuid7().hex, uuid7().hex
    with engine.begin() as connection:
        config = migrate.alembic_config(url)
        config.attributes["connection"] = connection
        command.upgrade(config, "0003")
        script = ScriptDirectory.from_config(config)
        with Operations.context(MigrationContext.configure(connection, opts={"render_as_batch": True})):
            script.get_revision("0012").module.upgrade()  # the preview's 0004
            if preview == "0005":
                script.get_revision("0013").module.upgrade()
        connection.execute(text("UPDATE alembic_version SET version_num = :v"), {"v": preview})
        connection.execute(
            text(
                "INSERT INTO users (id, email, display_name, password_hash, is_active, created_at)"
                " VALUES (:id, 'first@example.com', 'First', 'x', 1, '2026-12-01 00:00:00')"
            ),
            {"id": user},
        )
        connection.execute(
            text(
                "INSERT INTO user_identities (id, user_id, provider, subject, label, created_at)"
                " VALUES (:id, :user, 'github', '42', 'first', '2026-12-02 00:00:00')"
            ),
            {"id": identity, "user": user},
        )
        if preview == "0005":
            connection.execute(text("UPDATE users SET is_superadmin = 1"))

    migrate.upgrade(engine)

    assert migrate.current_revision(engine) == migrate.head_revision(url)
    assert {"accounts", "outbound_mail"} <= set(inspect(engine).get_table_names())
    with engine.connect() as connection:
        assert connection.execute(text("SELECT email, platform_role FROM users")).one() == (
            "first@example.com",
            "superadmin",
        )
        assert connection.scalar(text("SELECT subject FROM user_identities")) == "42"
        context = MigrationContext.configure(connection, opts={"include_name": migrate.include_name})
        assert compare_metadata(context, Base.metadata) == []


def test_sqlite_backup_is_readable(tmp_path: Path) -> None:
    fresh = create_app(Settings(data_dir=tmp_path, setup_token="x"))
    url = fresh.state.engine.url.render_as_string(hide_password=False)

    backup = migrate._backup_sqlite(url, tmp_path / "backups", "0001")

    restored = create_app(
        Settings(
            data_dir=tmp_path / "restore",
            database_url=f"sqlite:///{backup}",
            setup_token="x",
            auto_migrate=False,
        )
    )
    assert migrate.current_revision(restored.state.engine) == migrate.head_revision(url)


def test_uuid7_layout_and_order() -> None:
    first = uuid7()
    time.sleep(0.002)
    second = uuid7()

    assert first.version == 7
    assert first.variant == uuid.RFC_4122
    assert first < second
    burst = [uuid7() for _ in range(2000)]  # many within one millisecond
    assert burst == sorted(burst) and len(set(burst)) == len(burst)
    assert all(u.version == 7 and u.variant == uuid.RFC_4122 for u in burst)


def test_spa_fallback_and_api_404(tmp_path: Path, settings: Settings) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>spa</html>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("nope")
    spa = create_app(settings.model_copy(update={"web_dist": dist}))

    with TestClient(spa) as client:
        assert client.get("/library/123").text == "<html>spa</html>"
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert "nope" not in client.get("/..%2Fsecret.txt").text
        missing = client.get("/api/does-not-exist")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"
