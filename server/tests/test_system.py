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
from sqlalchemy import inspect, text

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


def test_upgrading_sqlite_keeps_the_rows_of_rebuilt_tables(tmp_path: Path) -> None:
    """SQLite batch migrations drop and recreate a table. With foreign keys on, the drop would run
    ON DELETE CASCADE and silently empty every child table (drafts and revisions of ``documents``)."""
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_db_engine(url)
    with engine.begin() as connection:
        config = migrate.alembic_config(url)
        config.attributes["connection"] = connection
        command.upgrade(config, "0004")
    ws, work, doc, rev = (uuid7().hex for _ in range(4))
    now = "2026-01-01 00:00:00"
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO workspaces VALUES (:ws, 'W', :now)"), {"ws": ws, "now": now})
        connection.execute(
            text("INSERT INTO works VALUES (:work, :ws, '陶杯', '', NULL, NULL, NULL, :now, :now)"),
            {"work": work, "ws": ws, "now": now},
        )
        connection.execute(
            text("INSERT INTO documents VALUES (:doc, :ws, :work, 'master', NULL, :now)"),
            {"doc": doc, "ws": ws, "work": work, "now": now},
        )
        connection.execute(
            text(
                "INSERT INTO revisions VALUES"
                " (:rev, :ws, :doc, 1, NULL, NULL, 'manual', '陶杯', '{}', NULL, 1, 'h', NULL, :now)"
            ),
            {"rev": rev, "ws": ws, "doc": doc, "now": now},
        )
        connection.execute(
            text("INSERT INTO drafts VALUES (:doc, :ws, 3, '陶杯', '{}', NULL, 1, 'h', :rev, :now, NULL)"),
            {"doc": doc, "ws": ws, "rev": rev, "now": now},
        )

    migrate.upgrade(engine)

    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM drafts")) == 1
        assert connection.scalar(text("SELECT count(*) FROM revisions")) == 1
        assert connection.scalar(text("SELECT base_revision_id FROM drafts")) == rev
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
    assert {"agent_tasks", "official_apps", "outbound_mail"} <= set(inspect(engine).get_table_names())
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
