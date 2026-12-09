import time
import uuid
from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from thingprism.app import create_app
from thingprism.core import migrate
from thingprism.core.config import Settings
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
