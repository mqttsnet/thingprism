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
from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import create_db_engine
from thingprism.core.ids import uuid7
from thingprism.models import Base
from thingprism.modules.accounts.models import Account
from thingprism.modules.gateway.models import GatewayInFlight

from .conftest import OWNER, SECRET_KEY, use_csrf

OTHER_KEY = "another-secret-key-for-tests-0002"


API_KEY = "sk-backup-0001"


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
def populated(app: FastAPI, client: TestClient, workspace_id: str) -> uuid.UUID:
    """An installation in use: a user, a workspace and an account whose API key is sealed."""
    box: SecretBox = app.state.secret_box
    with app.state.session_factory.begin() as session:
        account = Account(
            workspace_id=uuid.UUID(workspace_id),
            provider="custom",
            kind="api",
            login_method="api_key",
            name="公司",
            tags=["主力"],
        )
        session.add(account)
        session.flush()
        account.secret_sealed = box.seal(API_KEY, context=f"account:{account.id}")
        return account.id


def _api_key(settings: Settings, account_id: uuid.UUID) -> str | None:
    """The account's key as the restored installation reads it; ``None``: it cannot."""
    app = create_app(settings)
    with app.state.session_factory() as session:
        sealed = session.get_one(Account, account_id).secret_sealed
    app.state.engine.dispose()
    assert sealed
    try:
        return app.state.secret_box.open(sealed, context=f"account:{account_id}")
    except SecretUnreadable:
        return None


def _rows(url: str) -> dict[str, list[list[Any]]]:
    """Every row of every table, as a backup reads it (JSON parsed, SQL NULL told apart)."""
    engine = create_db_engine(url)
    try:
        with engine.connect() as connection:
            result: dict[str, list[list[Any]]] = {}
            for table in Base.metadata.sorted_tables:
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


def _assert_restored(target: Settings, source: Settings) -> None:
    """Persistent data is restored, and the target starts with fresh runtime state."""
    before, after = _rows(source.resolved_database_url), _rows(target.resolved_database_url)
    assert before.pop("auth_sessions") and after.pop("auth_sessions") == []
    for name in ("server_leases", "gateway_in_flight"):
        assert after.pop(name) == []
        before.pop(name)
    assert after == before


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
    app: FastAPI,
    settings: Settings,
    populated: uuid.UUID,
    workspace_id: str,
    new_database: Callable[[], str | None],
    tmp_path: Path,
) -> None:
    if not settings.is_sqlite:
        with app.state.session_factory.begin() as session:
            session.add(
                GatewayInFlight(
                    request_id=uuid7(),
                    workspace_id=uuid.UUID(workspace_id),
                    app_id=uuid7(),
                    account_id=populated,
                    replica_id="original-replica",
                )
            )
    made = backup.create(settings, tmp_path)

    assert made.path is not None and made.path.parent == tmp_path
    assert made.path.stat().st_mode & 0o777 == 0o600
    assert made.secret_key is False  # the tests' key comes from the environment, not the data folder
    if not settings.is_sqlite:
        rows = backup.inspect_archive(made.path).rows
        assert rows["server_leases"] == rows["gateway_in_flight"] == 1

    target = _settings(tmp_path / "restored", new_database())
    restored = backup.restore(target, made.path)

    assert restored.key is backup.KeyOutcome.MATCHES
    assert restored.rows == made.rows
    _assert_restored(target, settings)
    assert _api_key(target, populated) == API_KEY
    with _signed_in(create_app(target)) as client:
        assert [w["name"] for w in client.get("/api/workspaces").json()] == ["我的工作区"]


def test_sign_ins_of_official_programs_are_not_in_a_backup(
    settings: Settings, populated: uuid.UUID, tmp_path: Path
) -> None:
    """A sign-in has one home: a copy renewed somewhere else would sign both out."""
    assert settings.runner_dir is not None
    home = settings.runner_dir / "accounts" / str(populated)
    home.mkdir(parents=True)
    (home / "auth.json").write_text("CANARY-SIGN-IN")

    made = backup.create(settings, tmp_path)

    assert made.path is not None
    with tarfile.open(made.path) as tar:
        names = tar.getnames()
        assert all(n.startswith("database/") or n in ("manifest.json", "contents.json") for n in names)
        for member in tar.getmembers():
            file = tar.extractfile(member)
            assert file is not None and b"CANARY-SIGN-IN" not in file.read()


def test_a_generated_secret_key_travels_with_the_backup(
    settings: Settings, populated: uuid.UUID, new_database: Callable[[], str | None], tmp_path: Path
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
    assert _api_key(target, populated) == API_KEY


def test_another_secret_key_is_refused_unless_asked_for(
    settings: Settings, populated: uuid.UUID, new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)
    assert made.path is not None
    target = _settings(tmp_path / "restored", new_database(), key=OTHER_KEY)

    with pytest.raises(backup.BackupError, match="--ignore-secret-key"):
        backup.restore(target, made.path)
    assert not (target.data_dir / "thingprism.db").exists()

    restored = backup.restore(target, made.path, ignore_secret_key=True)

    assert restored.key is backup.KeyOutcome.IGNORED
    assert _api_key(target, populated) is None


def test_an_installation_with_data_is_only_replaced_when_asked(
    settings: Settings, populated: uuid.UUID, new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)
    assert made.path is not None
    target = _settings(tmp_path / "restored", new_database())
    backup.restore(target, made.path)

    with pytest.raises(backup.BackupError, match="--replace"):
        backup.restore(target, made.path)

    again = backup.restore(target, made.path, replace=True)

    assert again.moved_aside is not None
    if target.is_sqlite:
        assert (again.moved_aside / "thingprism.db").is_file()
    else:
        assert backup.inspect_archive(again.moved_aside).rows["users"] == 1
    _assert_restored(target, settings)


def test_a_fresh_installation_counts_as_empty(
    settings: Settings, populated: uuid.UUID, new_database: Callable[[], str | None], tmp_path: Path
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
    _assert_restored(target, settings)


def test_nothing_changes_when_the_archive_is_cut_short(
    settings: Settings, populated: uuid.UUID, new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)
    assert made.path is not None
    whole = made.path.read_bytes()
    target = _settings(tmp_path / "restored", new_database())

    for cut in (whole[: len(whole) // 2], whole[:-200]):
        with pytest.raises(backup.BackupError, match="没有改动现有数据"):
            backup.restore(target, io.BytesIO(cut))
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
    settings: Settings, populated: uuid.UUID, tmp_path: Path
) -> None:
    made = backup.create(settings, tmp_path)
    assert made.path is not None

    def newer(manifest: dict[str, Any]) -> None:
        manifest["revision"] = "0999"
        manifest["version"] = "9.9.9"

    def other_line(manifest: dict[str, Any]) -> None:
        manifest["history"][-1]["sha256"] = "0" * 64

    def old_product(manifest: dict[str, Any]) -> None:
        manifest["format"] = 1
        manifest["version"] = "0.0.9"

    target = _settings(tmp_path / "restored", None)
    with pytest.raises(backup.BackupError, match=r"旧版 ThingPrism（0\.0\.9）"):
        backup.restore(target, _rewrite_manifest(made.path, old_product))
    with pytest.raises(backup.BackupError, match=r"9\.9\.9 或更新的版本"):
        backup.restore(target, _rewrite_manifest(made.path, newer))
    with pytest.raises(backup.BackupError, match="另一条开发线"):
        backup.restore(target, _rewrite_manifest(made.path, other_line))
    assert not (target.data_dir / "thingprism.db").exists()


def test_restore_refuses_while_a_server_runs(
    settings: Settings, populated: uuid.UUID, tmp_path: Path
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
    settings: Settings, populated: uuid.UUID, tmp_path: Path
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
    settings: Settings, populated: uuid.UUID, new_database: Callable[[], str | None], tmp_path: Path
) -> None:
    url = new_database()
    if url is None:
        pytest.skip("needs PostgreSQL (make test-pg)")
    made = backup.create(settings, tmp_path / "one.tar.gz")
    assert made.path is not None
    in_sqlite = _settings(tmp_path / "sqlite", None)
    backup.restore(in_sqlite, made.path)
    _assert_restored(in_sqlite, settings)

    second = backup.create(in_sqlite, tmp_path / "two.tar.gz")
    assert second.path is not None
    in_postgresql = _settings(tmp_path / "postgresql", url)
    backup.restore(in_postgresql, second.path)

    _assert_restored(in_postgresql, settings)


def test_the_commands_stream_through_standard_output_and_input(
    settings: Settings,
    populated: uuid.UUID,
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
    _assert_restored(restored, settings)
