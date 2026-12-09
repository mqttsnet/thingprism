"""Schema migrations (Alembic) with a consistent SQLite backup before upgrading an existing database."""

import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine
from sqlalchemy.engine import make_url

log = logging.getLogger(__name__)


def alembic_config(database_url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", "thingprism:migrations")
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


def head_revision(database_url: str) -> str | None:
    return ScriptDirectory.from_config(alembic_config(database_url)).get_current_head()


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def upgrade(engine: Engine, backup_dir: Path | None = None) -> str | None:
    """Upgrade to head. Returns the backup path (as str) when one was taken."""
    url = engine.url.render_as_string(hide_password=False)
    current, head = current_revision(engine), head_revision(url)
    if current == head:
        return None
    backup: str | None = None
    if current is not None and engine.dialect.name == "sqlite" and backup_dir is not None:
        backup = str(_backup_sqlite(url, backup_dir, current))
        log.info("Backed up database before migration: %s", backup)
    log.info("Migrating schema %s -> %s", current or "(empty)", head)
    with engine.connect() as connection:
        sqlite = connection.dialect.name == "sqlite"
        if sqlite:
            # On SQLite a batch migration rebuilds the table (copy, drop, rename). With foreign keys
            # on, dropping the old table runs its ON DELETE actions and empties every child table, so
            # they stay off for the upgrade and are checked once it is done. The pragma has no effect
            # inside a transaction, so it is set before the first one begins.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
        try:
            config = alembic_config(url)
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            if sqlite:
                broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise RuntimeError(f"migration left {len(broken)} broken foreign keys, e.g. {broken[0]}")
            connection.commit()
        finally:
            if sqlite:
                connection.rollback()
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")
                connection.commit()
    return backup


def _backup_sqlite(url: str, backup_dir: Path, revision: str) -> Path:
    source_path = make_url(url).database
    if not source_path:
        raise RuntimeError("in-memory SQLite databases cannot be backed up")
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = backup_dir / f"{stamp}-{revision}.sqlite3"
    with sqlite3.connect(source_path) as source, sqlite3.connect(target) as dest:
        source.backup(dest)
    return target
