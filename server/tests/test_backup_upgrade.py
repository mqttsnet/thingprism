"""An upgrade from before migration 0025 clears a part of the data: there is a copy before that, and it
can be put back for the version it came from (``backup.before_upgrade``, ``restore --no-upgrade``).

A server makes the copy on PostgreSQL only, since SQLite is copied as a file. Most of it works the same on
both and is tested on both."""

import os
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Column, Connection, Engine, MetaData, inspect, select, text, update

from thingprism import backup
from thingprism.core import migrate
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine

from .test_backup import _settings, new_database  # noqa: F401 - the fixture

OLD = "0023"
"""The schema of 0.0.6 to 0.0.9."""
BUILD = "0.0.9, commit bfd264a0"
NewDatabase = Callable[[], str | None]


class _Old:
    """The database before migration 0025, filled without its models: every column that has to have
    something gets it, and the rows it points to are made on the way."""

    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        found = MetaData()
        found.reflect(connection)
        self.tables = found.tables

    def add(self, into: str, /, **given: object) -> Any:
        """Returns the new row's ID."""
        table, row = self.tables[into], dict(given)
        for column in table.columns:
            if column.name in row or column.nullable:
                continue
            target = next(iter(column.foreign_keys), None)
            row[column.name] = self.add(target.column.table.name) if target else _something(column)
        self.connection.execute(table.insert(), row)
        return row.get("id")

    def change(self, table_name: str, row_id: object, /, **values: object) -> None:
        table = self.tables[table_name]
        self.connection.execute(update(table).where(table.c.id == row_id).values(**values))


def _something(column: Column[Any]) -> object:
    kind = backup._kind(column)
    if kind == "str":  # SQLite keeps an ID as text, and says no more about the column
        return uuid.uuid4().hex[: getattr(column.type, "length", None) or 32]
    return {
        "uuid": uuid.uuid4(),
        "bool": False,
        "int": 1,
        "float": 1.0,
        "json": {},
        "datetime": datetime(2026, 12, 1, tzinfo=UTC),
    }[kind]


def _old_installation(settings: Settings) -> Engine:
    """0.0.9 with a work whose text another one was derived from: ``documents`` and ``revisions`` point at
    each other."""
    engine = create_db_engine(settings.resolved_database_url)
    with engine.begin() as connection:
        migrate.create_schema(connection, OLD)
        migrate.write_history(connection, [_applied(revision) for revision in ("0022", OLD)])
        old = _Old(connection)
        old.add("users", email="a@example.com")
        workspace = old.add("workspaces", name="原来的")
        work = old.add("works", workspace_id=workspace, title="升级前的作品")
        first, second = (old.add("documents", workspace_id=workspace, work_id=work) for _ in range(2))
        revision = old.add("revisions", workspace_id=workspace, document_id=first)
        old.change("documents", second, derived_from_revision_id=revision)
        connection.execute(text("CREATE TABLE not_ours (id INTEGER PRIMARY KEY)"))
    return engine


def _applied(revision: str) -> dict[str, object]:
    scripts = migrate.ScriptDirectory.from_config(migrate.alembic_config("sqlite://"))
    found = migrate.migrations(scripts)[revision]
    return {
        "revision": revision, "name": found.name, "sha256": found.sha256,
        "recorded_at": datetime(2026, 12, 13, tzinfo=UTC), "recorded_by": BUILD,
    }  # fmt: skip


def _everything(connection: Connection) -> dict[str, list[Any]]:
    found = MetaData()
    found.reflect(connection)
    return {
        name: sorted(connection.execute(select(table)).all(), key=repr)
        for name, table in sorted(found.tables.items())
        if name != "not_ours"
    }


@pytest.fixture
def old(tmp_path: Path, new_database: NewDatabase) -> Iterator[tuple[Settings, Engine]]:  # noqa: F811
    settings = _settings(tmp_path / "old", new_database(), key=None)
    settings.ensure_data_dir()
    engine = _old_installation(settings)
    yield settings, engine
    engine.dispose()


def test_what_the_upgrade_removes_can_be_put_back_for_the_version_it_came_from(
    old: tuple[Settings, Engine],
    tmp_path: Path,
    new_database: NewDatabase,  # noqa: F811
) -> None:
    settings, engine = old
    with engine.connect() as connection:
        before = _everything(connection)
    copy = backup.before_upgrade(settings, engine, OLD)
    assert copy is not None and copy.name.endswith(f"-{OLD}.tar.gz")
    assert copy.stat().st_mode & 0o077 == 0
    assert backup.inspect_archive(copy).rows["works"] == 1

    back = _settings(tmp_path / "back", new_database(), key=None)
    report = backup.restore(back, copy, no_upgrade=True)
    assert (report.revision, report.migrated_to, report.belongs_to) == (OLD, None, BUILD)
    again = create_db_engine(back.resolved_database_url)
    with again.connect() as connection:
        assert _everything(connection) == before
    again.dispose()


def test_a_copy_of_the_same_is_kept_once(old: tuple[Settings, Engine]) -> None:
    """A server that cannot start is started again and again."""
    settings, engine = old
    folder = settings.data_dir / "backups"
    first = backup.before_upgrade(settings, engine, OLD)
    assert first is not None
    first = first.rename(folder / f"20261201T000000Z-{OLD}.tar.gz")
    killed, writing = (folder / f".2026120{n}T000000Z-{OLD}.tar.gz.{n}.partial" for n in (1, 2))
    killed.write_bytes(b"half")
    os.utime(killed, (0, 0))
    writing.write_bytes(b"by another server that starts at the same moment")
    assert backup.before_upgrade(settings, engine, OLD) == first
    assert sorted(folder.iterdir()) == sorted([first, writing])
    with engine.begin() as connection:
        connection.execute(text("UPDATE works SET title = '改过的'"))
    second = backup.before_upgrade(settings, engine, OLD)
    assert second is not None and second != first and first.exists()


def test_nobody_needs_a_copy_of_nothing(tmp_path: Path, new_database: NewDatabase) -> None:  # noqa: F811
    settings = _settings(tmp_path / "empty", new_database())
    settings.ensure_data_dir()
    engine = create_db_engine(settings.resolved_database_url)
    with engine.begin() as connection:
        migrate.create_schema(connection, OLD)
    assert backup.before_upgrade(settings, engine, OLD) is None
    assert backup.before_upgrade(settings, engine, backup.CLEARED_BY) is None, "that is behind it"
    engine.dispose()


def test_postgresql_is_backed_up_and_upgraded(old: tuple[Settings, Engine]) -> None:
    settings, engine = old
    if engine.dialect.name == "sqlite":
        pytest.skip("SQLite is copied as a file, see test_migrations.py")
    copy = backup.upgrade(settings, engine)
    assert copy is not None and backup.inspect_archive(Path(copy)).rows["works"] == 1
    with engine.connect() as connection:
        names = inspect(connection).get_table_names()
        assert "works" not in names and "not_ours" in names
        assert connection.execute(text("SELECT name FROM workspaces")).scalars().all() == ["原来的"]
    assert backup.upgrade(settings, engine) is None

    # And back, over what is there now: that goes into a backup first.
    report = backup.restore(settings, Path(copy), replace=True, no_upgrade=True)
    assert report.moved_aside is not None and report.moved_aside.name.startswith("before-restore-")
    assert backup.inspect_archive(report.moved_aside).rows["workspaces"] == 1
    with engine.connect() as connection:
        assert connection.execute(text("SELECT title FROM works")).scalars().all() == ["升级前的作品"]
        assert "not_ours" in inspect(connection).get_table_names()
    assert migrate.current_revision(engine) == OLD


@pytest.mark.skipif(os.name == "nt", reason="folders have no such permissions there")
def test_without_the_copy_nothing_is_upgraded(old: tuple[Settings, Engine]) -> None:
    settings, engine = old
    with engine.connect() as connection:
        before = _everything(connection)
    (settings.data_dir / "backups").write_text("a file where the folder should be")
    with pytest.raises(migrate.MigrationFailed) as stopped:
        backup.upgrade(settings, engine)
    said = str(stopped.value)
    assert "could not be backed up" in said and "Nothing was changed" in said and BUILD in said
    with engine.connect() as connection:
        assert _everything(connection) == before


def test_an_error_on_the_way_leaves_what_was_there(old: tuple[Settings, Engine]) -> None:
    settings, engine = old
    if engine.dialect.name == "sqlite":
        pytest.skip("SQLite is restored beside the database, see test_backup.py")
    copy = backup.before_upgrade(settings, engine, OLD)
    assert copy is not None
    broken = copy.with_name("broken.tar.gz")
    broken.write_bytes(copy.read_bytes()[: copy.stat().st_size * 2 // 3])
    with engine.connect() as connection:
        before = _everything(connection)
    with pytest.raises(backup.BackupError):
        backup.restore(settings, broken, replace=True, no_upgrade=True)
    with engine.connect() as connection:
        assert _everything(connection) == before
