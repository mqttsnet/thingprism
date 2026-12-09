import time
import uuid
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from thingprism.app import create_app
from thingprism.core import migrate
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine
from thingprism.core.ids import uuid7
from thingprism.models import Base


def test_health_reports_schema(client: TestClient, app: FastAPI) -> None:
    body = client.get("/api/health").json()

    assert body["status"] == "ok"
    assert body["schema_revision"] == body["schema_head"] is not None
    assert body["database"] == app.state.engine.dialect.name


def test_models_match_migrations(app: FastAPI) -> None:
    """Fails when a model changes without a matching Alembic migration."""
    with app.state.engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_upgrade_is_idempotent(app: FastAPI) -> None:
    assert migrate.upgrade(app.state.engine) is None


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
