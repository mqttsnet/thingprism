"""Backups of a whole installation and restoring them (``thingprism backup`` / ``restore``).

On ``make test-pg`` the source is PostgreSQL and every restore goes into a new PostgreSQL database;
one test also moves an installation from PostgreSQL to SQLite and back.
"""

import contextlib
import io
import json
import os
import tarfile
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import JSON, Column, Integer, MetaData, Table, null, select, text
from sqlalchemy.engine import make_url

from thingprism import backup, cli
from thingprism.app import create_app
from thingprism.core import datalock, migrate
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine
from thingprism.models import Base

from .conftest import OWNER, SECRET_KEY, png_bytes, upload, use_csrf
from .test_content import Editor, doc, para

OTHER_KEY = "another-secret-key-for-tests-0002"


def figure(asset_id: str) -> dict[str, Any]:
    return {"type": "figure", "attrs": {"assetId": asset_id, "caption": "图一"}}


@pytest.fixture
def new_database(database_url: str) -> Iterator[Callable[[], str | None]]:
    """Gives the URL of a new, empty database like the tests' one (``None``: SQLite in the data
    folder). PostgreSQL databases made here are dropped afterwards."""
    made: list[str] = []
    if not database_url.startswith("postgresql"):
        yield lambda: None
        return
    admin = create_db_engine(database_url).execution_options(isolation_level="AUTOCOMMIT")

    def make() -> str:
        name = f"restore_{uuid.uuid4().hex[:12]}"
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        made.append(name)
        return make_url(database_url).set(database=name).render_as_string(hide_password=False)

    yield make
    with admin.connect() as connection:
        for name in made:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def _settings(data_dir: Path, url: str | None, key: str | None = SECRET_KEY) -> Settings:
    return Settings(
        data_dir=data_dir,
        database_url=url,
        secret_key=SecretStr(key) if key else None,
        setup_token="restore-test",
        embedded_runner=False,
        update_check=False,
    )


@pytest.fixture
def populated(
    app: FastAPI, client: TestClient, workspace_id: str, settings: Settings
) -> Iterator[dict[str, Any]]:
    """An installation with a work (two revisions, the second pointing at the first), an image, a
    model provider whose key is sealed, and a browser profile of this machine's runner."""
    image = png_bytes(4242)
    asset = upload(client, workspace_id, "cup.png", image)
    editor = Editor(client, workspace_id)
    editor.save("陶杯", doc(para("拉坯")))
    editor.save("陶杯 · 上釉", doc(para("拉坯"), figure(asset["id"])))
    provider = client.post(
        f"/api/workspaces/{workspace_id}/ai/providers",
        json={
            "name": "测试模型",
            "base_url": "https://model.test/v1",
            "model": "demo",
            "api_key": "sk-backup-0001",
        },
    )
    assert provider.status_code == 201, provider.text
    profile = settings.data_dir / "environments" / str(uuid.uuid4())
    (profile / "Default" / "Cache").mkdir(parents=True)
    (profile / "Default" / "Cookies").write_bytes(b"cookie jar")
    (profile / "Default" / "Cache" / "data_0").write_bytes(b"cached page")
    (profile / "thingprism-session-cookies.json").write_text("[]")
    (profile / "SingletonLock").symlink_to("host-1234")
    try:
        yield {
            "workspace_id": workspace_id,
            "document_id": editor.document_id,
            "asset": asset,
            "image": image,
            "profile": profile.name,
        }
    finally:
        for path in sorted(profile.rglob("*"), reverse=True):
            path.unlink() if path.is_file() or path.is_symlink() else path.rmdir()
        profile.rmdir()


def _rows(url: str) -> dict[str, list[list[Any]]]:
    """Every row of every table, as a backup reads it (JSON parsed, SQL NULL told apart)."""
    engine = create_db_engine(url)
    try:
        with engine.connect() as connection:
            result: dict[str, list[list[Any]]] = {}
            for table in Base.metadata.sorted_tables:
                if table.name in backup.TRANSIENT_TABLES:
                    continue
                spec = backup._spec(table)
                query = select(*(backup._read_expression(table.c[n], k) for n, k in spec["columns"]))
                rows = connection.execute(query.order_by(*table.primary_key.columns))
                result[table.name] = [
                    [
                        ("SQL NULL" if v is None else json.loads(v)) if k == "json" else backup._encode(k, v)
                        for (_, k), v in zip(spec["columns"], row, strict=True)
                    ]
                    for row in rows
                ]
            history = [{**r, "recorded_at": None} for r in migrate.read_history(connection)]
            result["thingprism_migrations"] = [list(r.values()) for r in history]
            return result
    finally:
        engine.dispose()


@contextlib.contextmanager
def _signed_in(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        response = client.post(
            "/api/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]}
        )
        assert response.status_code == 200, response.text
        use_csrf(client)
        yield client


def test_a_restored_installation_has_everything_back(
    settings: Settings, populated: dict[str, Any], new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)

    assert made.path is not None and made.path.parent == tmp_path
    assert made.path.stat().st_mode & 0o777 == 0o600
    assert (made.blobs, made.missing_blobs, made.environments, made.environments_in_use) == (1, [], 1, 1)
    assert made.secret_key is False  # the tests' key comes from the environment, not the data folder

    target = _settings(tmp_path / "restored", new_database())
    restored = backup.restore(target, made.path)

    assert restored.key is backup.KeyOutcome.MATCHES
    assert (restored.rows, restored.blobs, restored.environments) == (made.rows, 1, 1)
    assert _rows(target.resolved_database_url) == _rows(settings.resolved_database_url)
    profile = target.data_dir / "environments" / populated["profile"]
    assert (profile / "Default" / "Cookies").read_bytes() == b"cookie jar"
    assert (profile / "thingprism-session-cookies.json").is_file()
    assert not (profile / "Default" / "Cache").exists()
    assert not os.path.lexists(profile / "SingletonLock")

    with _signed_in(create_app(target)) as client:
        base = f"/api/workspaces/{populated['workspace_id']}"
        assert client.get(populated["asset"]["content_url"]).content == populated["image"]
        revisions = client.get(f"{base}/documents/{populated['document_id']}/revisions").json()
        assert len(revisions) == 2
        providers = client.get(f"{base}/ai/providers").json()
        assert [p["key_status"] for p in providers] == ["ok"]


def test_a_generated_secret_key_travels_with_the_backup(
    settings: Settings, populated: dict[str, Any], new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    key_file = settings.data_dir / "secret-key"
    key_file.write_text(SECRET_KEY + "\n")
    try:
        made = backup.create(_settings(settings.data_dir, settings.database_url, key=None), tmp_path)
    finally:
        key_file.unlink()
    assert made.secret_key is True
    assert made.path is not None

    target = _settings(tmp_path / "restored", new_database(), key=None)
    restored = backup.restore(target, made.path)

    assert restored.key is backup.KeyOutcome.RESTORED
    assert (target.data_dir / "secret-key").read_text().strip() == SECRET_KEY
    assert (target.data_dir / "secret-key").stat().st_mode & 0o777 == 0o600
    with _signed_in(create_app(target)) as client:
        providers = client.get(f"/api/workspaces/{populated['workspace_id']}/ai/providers").json()
        assert [p["key_status"] for p in providers] == ["ok"]


def test_another_secret_key_is_refused_unless_asked_for(
    settings: Settings, populated: dict[str, Any], new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)
    assert made.path is not None
    target = _settings(tmp_path / "restored", new_database(), key=OTHER_KEY)

    with pytest.raises(backup.BackupError, match="--ignore-secret-key"):
        backup.restore(target, made.path)
    assert not (target.data_dir / "blobs").exists()

    restored = backup.restore(target, made.path, ignore_secret_key=True)

    assert restored.key is backup.KeyOutcome.IGNORED
    with _signed_in(create_app(target)) as client:
        providers = client.get(f"/api/workspaces/{populated['workspace_id']}/ai/providers").json()
        assert [p["key_status"] for p in providers] == ["unreadable"]


def test_an_installation_with_data_is_only_replaced_when_asked(
    settings: Settings, populated: dict[str, Any], new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)
    assert made.path is not None
    target = _settings(tmp_path / "restored", new_database())
    backup.restore(target, made.path)

    if not target.is_sqlite:
        with pytest.raises(backup.BackupError, match="新建一个数据库"):
            backup.restore(target, made.path, replace=True)
        return
    with pytest.raises(backup.BackupError, match="--replace"):
        backup.restore(target, made.path)

    again = backup.restore(target, made.path, replace=True)

    assert again.moved_aside is not None
    assert (again.moved_aside / "thingprism.db").is_file()
    assert (again.moved_aside / "blobs").is_dir()
    assert (again.moved_aside / "environments" / populated["profile"]).is_dir()
    assert _rows(target.resolved_database_url) == _rows(settings.resolved_database_url)


def test_a_fresh_installation_counts_as_empty(
    settings: Settings, populated: dict[str, Any], new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    """A server started once (schema, generated key, setup token, no users) can take a restore."""
    made = backup.create(settings, tmp_path)
    assert made.path is not None
    target = _settings(tmp_path / "restored", new_database())
    with TestClient(create_app(target)):
        pass
    assert (target.data_dir / "setup-token").is_file()

    restored = backup.restore(target, made.path)

    assert restored.moved_aside is None
    assert not (target.data_dir / "setup-token").exists()
    assert _rows(target.resolved_database_url) == _rows(settings.resolved_database_url)


def test_nothing_changes_when_the_archive_is_cut_short(
    settings: Settings, populated: dict[str, Any], new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)
    assert made.path is not None
    whole = made.path.read_bytes()
    target = _settings(tmp_path / "restored", new_database())

    for cut in (whole[: len(whole) // 2], whole[:-200]):
        with pytest.raises(backup.BackupError, match="没有改动现有数据"):
            backup.restore(target, io.BytesIO(cut))
        assert not (target.data_dir / "blobs").exists()
        assert not (target.data_dir / "environments").exists()
        assert not any(target.data_dir.glob(".restore-*"))
        if target.is_sqlite:
            assert not any(target.data_dir.glob("thingprism.db*"))


def _rewrite_manifest(archive: Path, change: Callable[[dict[str, Any]], None]) -> io.BytesIO:
    out = io.BytesIO()
    with tarfile.open(archive, "r:gz") as source, tarfile.open(fileobj=out, mode="w:gz") as tar:
        for member in source:
            data = source.extractfile(member)
            if member.name == backup.MANIFEST and data is not None:
                manifest = json.loads(data.read())
                change(manifest)
                raw = json.dumps(manifest).encode()
                member.size = len(raw)
                data = io.BytesIO(raw)
            tar.addfile(member, data)
    out.seek(0)
    return out


def test_a_backup_from_a_newer_build_is_refused(
    settings: Settings, populated: dict[str, Any], tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)
    assert made.path is not None

    def newer(manifest: dict[str, Any]) -> None:
        manifest["revision"] = "0999"
        manifest["version"] = "9.9.9"

    def other_line(manifest: dict[str, Any]) -> None:
        manifest["history"][-1]["sha256"] = "0" * 64

    target = _settings(tmp_path / "restored", None)
    with pytest.raises(backup.BackupError, match=r"9\.9\.9 或更新的版本"):
        backup.restore(target, _rewrite_manifest(made.path, newer))
    with pytest.raises(backup.BackupError, match="另一条开发线"):
        backup.restore(target, _rewrite_manifest(made.path, other_line))
    assert not (target.data_dir / "thingprism.db").exists()


def test_restore_refuses_while_a_server_runs(
    settings: Settings, populated: dict[str, Any], tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)
    assert made.path is not None
    target = _settings(tmp_path / "restored", None)

    held = datalock.hold_shared(target.data_dir)
    try:
        with pytest.raises(backup.BackupError, match="先停止服务"):
            backup.restore(target, made.path)
    finally:
        if held is not None:
            held.close()
    backup.restore(target, made.path)


def test_a_database_behind_this_build_is_not_backed_up(
    settings: Settings, populated: dict[str, Any], tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)
    assert made.path is not None
    target = _settings(tmp_path / "restored", None)
    backup.restore(target, made.path)
    engine = create_db_engine(target.resolved_database_url)
    with engine.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = '0022'"))
    engine.dispose()

    with pytest.raises(backup.BackupError, match="同一版本"):
        backup.create(target, tmp_path)


def test_json_null_and_sql_null_stay_apart(tmp_path: Path) -> None:
    table = Table("t", MetaData(), Column("id", Integer, primary_key=True), Column("v", JSON))
    restored = Table("t", MetaData(), Column("id", Integer), Column("v", backup._RESTORE_TYPES["json"]()))
    source, target = (create_db_engine(f"sqlite:///{tmp_path / name}") for name in ("a.db", "b.db"))
    with source.begin() as connection:
        table.create(connection)
        connection.execute(
            table.insert(), [{"id": 1, "v": JSON.NULL}, {"id": 2, "v": null()}, {"id": 3, "v": [1]}]
        )
    with source.connect() as connection:
        read = connection.execute(select(table.c.id, backup._read_expression(table.c.v, "json"))).all()
    with target.begin() as connection:
        table.create(connection)
        connection.execute(restored.insert(), [{"id": i, "v": backup._decode("json", v)} for i, v in read])
    with target.connect() as connection:
        assert connection.execute(text("SELECT id, v IS NULL, v FROM t ORDER BY id")).all() == [
            (1, 0, "null"),
            (2, 1, None),
            (3, 0, "[1]"),
        ]
    source.dispose()
    target.dispose()


def test_postgresql_and_sqlite_trade_places(
    settings: Settings, populated: dict[str, Any], new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    url = new_database()
    if url is None:
        pytest.skip("needs PostgreSQL (make test-pg)")
    made = backup.create(settings, tmp_path / "one.tar.gz")
    assert made.path is not None
    in_sqlite = _settings(tmp_path / "sqlite", None)
    backup.restore(in_sqlite, made.path)
    assert _rows(in_sqlite.resolved_database_url) == _rows(settings.resolved_database_url)

    second = backup.create(in_sqlite, tmp_path / "two.tar.gz")
    assert second.path is not None
    in_postgresql = _settings(tmp_path / "postgresql", url)
    backup.restore(in_postgresql, second.path)

    assert _rows(in_postgresql.resolved_database_url) == _rows(settings.resolved_database_url)


def test_the_commands_stream_through_standard_output_and_input(
    settings: Settings,
    populated: dict[str, Any],
    new_database: Callable[[], str | None],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def only(**values: str | None) -> None:
        for name in list(os.environ):
            if name.startswith("THINGPRISM_"):
                monkeypatch.delenv(name)
        for name, value in values.items():
            if value is not None:
                monkeypatch.setenv(f"THINGPRISM_{name}", value)

    only(DATA_DIR=str(settings.data_dir), DATABASE_URL=settings.resolved_database_url, SECRET_KEY=SECRET_KEY)
    archive = io.BytesIO()
    stdout = io.TextIOWrapper(archive)
    monkeypatch.setattr("sys.stdout", stdout)
    cli.main(["backup", "-o", "-"])
    stdout.flush()
    monkeypatch.undo()

    url = new_database()
    only(DATA_DIR=str(tmp_path / "restored"), DATABASE_URL=url, SECRET_KEY=SECRET_KEY)
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(archive.getvalue())))
    cli.main(["restore", "-"])

    assert "现在可以启动 ThingPrism" in capsys.readouterr().out
    restored = _settings(tmp_path / "restored", url)
    assert _rows(restored.resolved_database_url) == _rows(settings.resolved_database_url)
