"""Schema migrations (Alembic) with a consistent SQLite backup before upgrading an existing database."""

import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, inspect, text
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
            _adopt_sign_in_preview(connection)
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


def _adopt_sign_in_preview(connection: Connection) -> None:
    """Bring a database made by the sign-in preview image onto this history.

    That image (0.0.1, December 2026) numbered its two migrations 0004 and 0005, which here mean
    other changes; its migrations are 0012 and 0013 here. Its databases are told apart by the
    ``user_identities`` table, which no other database has before 0012. They go back to 0003, the
    last revision the two histories share, so 0004-0011 run; 0012 and 0013 find their tables in place.
    """
    current = MigrationContext.configure(connection).get_current_revision()
    if current in {"0004", "0005"} and inspect(connection).has_table("user_identities"):
        log.warning(
            "Database from the sign-in preview (revision %s): applying the revisions it lacks", current
        )
        connection.execute(text("UPDATE alembic_version SET version_num = '0003'"))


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
