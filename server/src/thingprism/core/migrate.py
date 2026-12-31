"""Schema migrations (Alembic).

Before touching a database, ``upgrade`` checks that this build knows it: its revision must be one of
this build's migrations, and every migration recorded in it must be the one this build has under that
number, file for file. A database from another line of development or a newer build is refused with a
message that says what to do, before anything is written or backed up. SQLite is backed up before it
is upgraded; an unchanged database is not backed up twice. For PostgreSQL the caller brings what writes
the copy (``thingprism.backup.before_upgrade``).

Which migration each revision was is recorded in ``thingprism_migrations`` (revision, file name, the
file's SHA-256, the build that recorded it). Alembic itself keeps only the current revision number,
which two branches can both use for different changes.
"""

import contextlib
import hashlib
import logging
import sqlite3
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import Script, ScriptDirectory
from sqlalchemy import Column, Connection, DateTime, Engine, MetaData, String, Table, inspect, select, text
from sqlalchemy.engine import make_url

log = logging.getLogger(__name__)

HISTORY = "thingprism_migrations"

_history = Table(
    HISTORY,
    MetaData(),
    Column("revision", String(32), primary_key=True),
    Column("name", String(200), nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    Column("recorded_by", String(200), nullable=True),
)


class SchemaMismatch(RuntimeError):
    """The database was migrated by a build whose migration history this build does not share."""


class MigrationFailed(RuntimeError):
    """A migration could not be carried out. Nothing of it stayed: the database is as it was before."""


class Migration(NamedTuple):
    name: str  # file name without ``.py``: ``0008_login_checks``
    sha256: str  # of the file, as ``migrations/released.txt`` lists it


class _Applied(NamedTuple):
    migration: Migration
    by: str | None  # the build that recorded it: ``"0.0.2, commit 1a2b3c4"``


def alembic_config(database_url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", "thingprism:migrations")
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


def include_name(name: str | None, type_: str, _parent_names: object) -> bool:
    """Autogenerate filter: the migration history table is ours, not a model's."""
    return not (type_ == "table" and name == HISTORY)


def head_revision(database_url: str) -> str | None:
    return ScriptDirectory.from_config(alembic_config(database_url)).get_current_head()


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def migrations(scripts: ScriptDirectory) -> dict[str, Migration]:
    """This build's migrations by revision."""
    return {script.revision: _migration(script) for script in scripts.walk_revisions()}


def _migration(script: Script) -> Migration:
    path = Path(script.path)
    # CRLF is read as LF, so a Windows checkout (desktop build) records the digest released.txt lists.
    return Migration(path.stem, hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest())


Dump = Callable[[Engine, str], Path | None]
"""Copies the database, which is at this revision, and says where to; ``None``: there is no need."""


MIGRATION_LOCK = 0x74706D6967726174  # "tpmigrat"
"""The PostgreSQL advisory lock key taken while migrating."""


@contextlib.contextmanager
def _exclusive(engine: Engine) -> Iterator[None]:
    if engine.dialect.name != "postgresql":
        yield
        return
    with engine.connect() as lock:
        lock.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK})
        lock.commit()
        try:
            yield
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK})
            lock.commit()


def upgrade(
    engine: Engine, backup_dir: Path | None = None, *, build: str | None = None, dump: Dump | None = None
) -> str | None:
    """Upgrade to head. Returns the path of the backup taken before upgrading, if any: SQLite into
    ``backup_dir``, any other database by ``dump``. Without the backup there is no upgrade.

    ``build`` (``"<version>, commit <sha>"``) is recorded with the revisions, so a later build that
    cannot read the database can say which image migrated it. All migrations are one transaction: when
    one fails, or the process is killed, none has happened. On PostgreSQL the whole check and upgrade
    holds an advisory lock, so two that start at the same moment go one after the other. Raises
    ``SchemaMismatch`` or ``MigrationFailed``.
    """
    with _exclusive(engine):
        return _upgrade(engine, backup_dir, build=build, dump=dump)


def _upgrade(
    engine: Engine, backup_dir: Path | None = None, *, build: str | None = None, dump: Dump | None = None
) -> str | None:
    url = engine.url.render_as_string(hide_password=False)
    scripts = ScriptDirectory.from_config(alembic_config(url))
    ours = migrations(scripts)
    head = scripts.get_current_head()
    with engine.connect() as connection:
        current = MigrationContext.configure(connection).get_current_revision()
        recorded = _recorded(connection)
    _check(engine, current, recorded, ours, head, backup_dir)
    if current == head:
        if ours.keys() - recorded.keys():
            with engine.begin() as connection:
                _record(connection, scripts, ours, recorded, build)
        return None
    try:
        backup = _back_up(engine, url, current, backup_dir, dump)
    except Exception as exc:
        raise MigrationFailed(_no_backup(exc, current, head, recorded, backup_dir)) from exc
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
            # Python's driver begins a transaction only before it changes rows. Without one, every
            # change of the schema up to the first of those would stay when a later step fails, under
            # the old revision number: the next start would trip over it, for good.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            _adopt_sign_in_preview(connection)
            config = alembic_config(url)
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            if sqlite:
                broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise RuntimeError(f"migration left {len(broken)} broken foreign keys, e.g. {broken[0]}")
            _record(connection, scripts, ours, recorded, build)
            connection.commit()
        except Exception as exc:
            connection.rollback()
            raise MigrationFailed(_failure(exc, current, head, recorded, backup)) from exc
        finally:
            if sqlite:
                connection.rollback()
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")
                connection.commit()
    return backup


def _back_up(
    engine: Engine, url: str, current: str | None, backup_dir: Path | None, dump: Dump | None
) -> str | None:
    if current is None:
        return None
    if engine.dialect.name == "sqlite":
        return str(_backup_sqlite(url, backup_dir, current)) if backup_dir is not None else None
    copy = dump(engine, current) if dump is not None else None
    if copy is None:
        return None
    log.info("Database backed up before the upgrade: %s", copy)
    return str(copy)


def _no_backup(
    exc: Exception,
    current: str | None,
    head: str | None,
    recorded: dict[str, _Applied],
    backup_dir: Path | None,
) -> str:
    cause = str(exc).strip().splitlines()
    where = f" ({backup_dir})" if backup_dir is not None else ""
    return "\n".join(
        [
            f"The database could not be backed up, so it is not upgraded from schema {current} to {head}: "
            f"{cause[0] if cause else type(exc).__name__}",
            "Nothing was changed. ThingPrism is not starting. Either:",
            f"  - make room for the backup and its folder writable{where}, and start it again; or",
            f"  - go on with {_before(recorded)}, which still reads the database.",
        ]
    )


def _before(recorded: dict[str, _Applied]) -> str:
    last = recorded[max(recorded)].by if recorded else None
    return f"ThingPrism {last}" if last else "the version you had before"


def _failure(
    exc: Exception, current: str | None, head: str | None, recorded: dict[str, _Applied], backup: str | None
) -> str:
    cause = str(getattr(exc, "orig", None) or exc).strip().splitlines()
    lines = [
        f"The database could not be upgraded from schema {current or '(empty)'} to {head}: "
        f"{cause[0] if cause else type(exc).__name__}",
        "The database is as it was before. ThingPrism is not starting. Either:",
        "  - remove the cause, such as a full disk, and start it again; or",
    ]
    lines.append(f"  - go on with {_before(recorded)}, which still reads it.")
    if backup:
        lines.append(f"A copy from before the upgrade is in {backup}.")
    lines.append("If it happens again, please report it: https://github.com/mqttsnet/thingprism/issues")
    return "\n".join(lines)


def create_schema(connection: Connection, revision: str) -> None:
    """Create the tables of an empty database as they were at ``revision`` (restoring a backup).

    Runs in the connection's transaction, which the caller commits.
    """
    config = alembic_config(connection.engine.url.render_as_string(hide_password=False))
    config.attributes["connection"] = connection
    command.upgrade(config, revision)


def read_history(connection: Connection) -> list[dict[str, object]]:
    """The migration history table's rows, oldest revision first."""
    if not inspect(connection).has_table(HISTORY):
        return []
    rows = connection.execute(select(_history).order_by(_history.c.revision)).mappings()
    return [dict(row) for row in rows]


def write_history(connection: Connection, rows: list[dict[str, object]]) -> None:
    """Put back the history rows of a restored database."""
    _history.create(connection, checkfirst=True)
    if rows:
        connection.execute(_history.insert(), rows)


def _recorded(connection: Connection) -> dict[str, _Applied]:
    """The history table by revision, empty when there is none yet."""
    if not inspect(connection).has_table(HISTORY):
        return {}
    h = _history.c
    rows = connection.execute(select(h.revision, h.name, h.sha256, h.recorded_by))
    return {revision: _Applied(Migration(name, digest), by) for revision, name, digest, by in rows}


def _record(
    connection: Connection,
    scripts: ScriptDirectory,
    ours: dict[str, Migration],
    recorded: dict[str, _Applied],
    build: str | None,
) -> None:
    """Record every migration up to the database's revision that is not recorded yet.

    A database migrated before the table existed gets this build's migrations for its revisions:
    until then only the sign-in preview reused numbers, and ``_adopt_sign_in_preview`` moves it
    onto these.
    """
    _history.create(connection, checkfirst=True)
    current = MigrationContext.configure(connection).get_current_revision()
    if current is None:
        return
    now = datetime.now(UTC)
    rows = [
        {
            "revision": script.revision,
            "name": ours[script.revision].name,
            "sha256": ours[script.revision].sha256,
            "recorded_at": now,
            "recorded_by": build,
        }
        for script in scripts.walk_revisions("base", current)
        if script.revision not in recorded
    ]
    if rows:
        connection.execute(_history.insert(), rows)


def _check(
    engine: Engine,
    current: str | None,
    recorded: dict[str, _Applied],
    ours: dict[str, Migration],
    head: str | None,
    backup_dir: Path | None,
) -> None:
    clashes = [
        (rev, applied.migration)
        for rev, applied in sorted(recorded.items())
        if rev in ours and applied.migration != ours[rev]
    ]
    if clashes:
        revision, theirs = clashes[0]
        if theirs.name != ours[revision].name:
            problem = (
                f"Database schema revision {revision} was applied as '{theirs.name}', "
                f"but this build's {revision} is '{ours[revision].name}'."
            )
            origin = "a build from another line of development"
        else:
            problem = (
                f"Database schema revision {revision} was applied from a different '{theirs.name}' "
                "than this build's: the migration files differ."
            )
            origin = "a build with another version of that migration (another branch, or it was edited)"
    elif current is not None and current not in ours:
        problem = (
            f"Database schema revision '{current}' is not part of this build's migration history "
            f"(head {head})."
        )
        known = {rev: applied.migration for rev, applied in recorded.items()}
        if known and all(known.get(rev) == migration for rev, migration in ours.items()):
            origin = "a newer build"
        elif known:
            origin = "a build from another line of development"
        else:
            origin = "a different or newer build"
    else:
        return
    location = engine.url.render_as_string(hide_password=True)
    last = recorded[max(recorded)].by if recorded else None
    run = (
        f"ThingPrism {last} (the build that last migrated this database)"
        if last
        else "the image that migrated this database"
    )
    raise SchemaMismatch(
        "\n".join(
            [
                problem,
                f"The database ({location}) was migrated by {origin}.",
                "ThingPrism is not starting, to protect your data. Downgrades are not supported. Either:",
                f"  - run {run}; or",
                f"  - restore a backup from before that build migrated it: {_backups(backup_dir)}",
            ]
        )
    )


def _backups(backup_dir: Path | None) -> str:
    found = (
        sorted(backup_dir.glob("*.sqlite3"), key=lambda p: p.stat().st_mtime)
        if backup_dir is not None and backup_dir.is_dir()
        else []
    )
    if not found:
        return "your own backup of the data volume (no automatic backups found)."
    return f"{found[-1]} (newest of {len(found)} in {backup_dir})."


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
    """Copy the database with SQLite's backup API to ``<backup_dir>/<time>-<revision>.sqlite3``.

    When the newest backup of the same revision holds the same bytes, that one is returned and no
    copy is kept: a server whose migration fails restarts in a loop, and would fill the disk.
    """
    source_path = make_url(url).database
    if not source_path:
        raise RuntimeError("in-memory SQLite databases cannot be backed up")
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    for stale in backup_dir.glob(".*.partial"):  # left by a process killed while copying
        stale.unlink(missing_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = backup_dir / f"{stamp}-{revision}.sqlite3"
    for n in range(2, 1000):  # two backups within one second keep both
        if not target.exists():
            break
        target = backup_dir / f"{stamp}.{n}-{revision}.sqlite3"
    partial = backup_dir / f".{stamp}-{revision}.partial"
    with (
        contextlib.closing(sqlite3.connect(source_path)) as source,
        contextlib.closing(sqlite3.connect(partial)) as dest,
    ):
        source.backup(dest)
    previous = max(backup_dir.glob(f"*-{revision}.sqlite3"), key=lambda p: p.stat().st_mtime, default=None)
    if previous is not None and _sha256(previous) == _sha256(partial):
        partial.unlink()
        log.info("Database unchanged since the backup taken before an earlier attempt: %s", previous)
        return previous
    partial.replace(target)
    log.info("Backed up database before migration: %s", target)
    return target


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
