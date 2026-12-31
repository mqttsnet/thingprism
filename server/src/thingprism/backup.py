"""Backing up a whole installation, and restoring it (``thingprism backup`` / ``thingprism restore``).

A backup is one ``.tar.gz``. Its members come in this order:

    manifest.json           format, build, schema revision, migration history, tables and their
                            columns, and which secret key sealed the stored credentials
    secret-key              the secret key, when it was generated into the data folder
    database/<table>.jsonl  every row of the table, one JSON array per line
    contents.json           how many rows the archive holds, and a digest over all of them

The rows are written in a neutral form (UUIDs and times as text, JSON as stored), not as a SQLite or
PostgreSQL file, so a backup of either restores into either. They are read from one snapshot: a copy
made with SQLite's backup API, or a repeatable-read transaction on PostgreSQL, so the server can keep
running while a backup is taken.

A restore goes into an installation without data, or, with ``replace``, into one whose data is first
moved aside. It creates the schema as it was at the backup's revision, loads the rows, and migrates
to this build's head as any upgrade does. Nothing takes the place of the existing data before every
row has been read and checked; an archive cut short changes nothing.

``before_upgrade`` writes one of a PostgreSQL database that is older than this build, with the tables as
they are in it, because an upgrade from before migration 0025 clears what is no longer used. SQLite
is copied as a file there (``core.migrate``). ``restore`` with ``no_upgrade`` puts such a backup back for
the version it came from.

What is not in it: the accounts' own directories on each computer, where the official programs keep
their sign-ins. A sign-in has one home; a copy of it, renewed in two places, would sign both out.
Subscription accounts are signed in again after moving to another computer.

The archive holds what opens the stored API keys and passwords: it needs the same care as the data
folder itself.
"""

import contextlib
import enum
import functools
import gzip
import hashlib
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import tarfile
import tempfile
import time
import uuid
import zlib
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import IO, Any, BinaryIO

from alembic.script import ScriptDirectory
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    Connection,
    Engine,
    MetaData,
    String,
    Table,
    Text,
    Uuid,
    bindparam,
    cast,
    delete,
    func,
    inspect,
    literal,
    select,
    type_coerce,
)
from sqlalchemy import table as sql_table
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.schema import SetTableComment
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.types import Date, DateTime, Enum, Float, Integer, TypeDecorator, TypeEngine

from thingprism import __version__
from thingprism.core import datalock, migrate
from thingprism.core.config import Settings
from thingprism.core.crypto import SecretBox
from thingprism.core.db import UTCDateTime, create_db_engine
from thingprism.models import Base

log = logging.getLogger(__name__)

FORMAT = 2
"""1: ThingPrism before 0.1, with media files and browser profiles."""
KIND = "thingprism-backup"
MANIFEST = "manifest.json"
CLEARED_BY = "0025"
"""The migration that clears what earlier versions kept and this one does not use."""
RESET_ON_RESTORE = ("auth_sessions", "server_leases", "gateway_in_flight")
"""Login sessions, scheduler leases and active gateway requests start afresh after restore."""
KEY_MEMBER = "secret-key"
MAX_MEMBER = 16 * 2**20
"""What is read whole: the description, the key and the counts. They are a few kilobytes."""
CONTENTS = "contents.json"

BATCH = 1000
_TABLE_MEMBER = re.compile(r"database/([a-z0-9_]+)\.jsonl")


class BackupError(Exception):
    """A backup cannot be taken or restored; the message (Chinese) says why and what to do."""


# --- Column values -------------------------------------------------------------------------------

_KINDS: tuple[tuple[type[TypeEngine[Any]], str], ...] = (
    (DateTime, "datetime"),
    (Date, "date"),
    (Uuid, "uuid"),
    (JSON, "json"),
    (Boolean, "bool"),
    (Integer, "int"),  # BigInteger is an Integer
    (Float, "float"),
    (String, "str"),  # Text and Enum are Strings
)
_RESTORE_TYPES: dict[str, Callable[[], TypeEngine[Any]]] = {
    "datetime": UTCDateTime,
    "date": Date,
    "uuid": Uuid,
    "json": lambda: JSON(none_as_null=True),
    "bool": Boolean,
    "int": BigInteger,
    "float": Float,
    "str": String,
}


def _kind(column: Column[Any]) -> str:
    column_type: TypeEngine[Any] = column.type
    if isinstance(column_type, TypeDecorator):
        column_type = column_type.impl_instance
    for base, kind in _KINDS:
        if isinstance(column_type, base):
            return kind
    raise TypeError(f"{column.table.name}.{column.name}: backups do not know the type {column_type!r}")


def _read_expression(column: Column[Any], kind: str) -> ColumnElement[Any]:
    """What to select: JSON as the text stored (so SQL NULL and JSON null stay apart), enums as the
    stored string (a value the enum no longer has is kept, not refused)."""
    if kind == "json":
        return cast(column, Text)
    if isinstance(column.type, Enum):
        return type_coerce(column, String())
    return column


def _encode(kind: str, value: Any) -> Any:
    if value is None:
        return None
    if kind == "uuid":
        return str(value)
    if kind == "datetime":
        return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()
    if kind == "date":
        return value.isoformat()
    if isinstance(value, enum.Enum):
        return value.value
    return value


def _decode(kind: str, value: Any) -> Any:
    if value is None:
        return None
    if kind == "uuid":
        return uuid.UUID(value)
    if kind == "datetime":
        return datetime.fromisoformat(value)
    if kind == "date":
        return date.fromisoformat(value)
    if kind == "json":
        parsed = json.loads(value)
        return JSON.NULL if parsed is None else parsed
    return value


# --- Backing up ----------------------------------------------------------------------------------


@dataclass
class BackupReport:
    path: Path | None
    """Where the archive was written; ``None`` when it went to a stream."""
    revision: str
    tables: int = 0
    rows: int = 0
    secret_key: bool = False
    unknown_tables: list[str] = field(default_factory=list)
    size: int = 0


def default_name(revision: str, now: datetime | None = None) -> str:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    return f"thingprism-{stamp}-{revision}.tar.gz"


def create(
    settings: Settings,
    output: Path | None = None,
    *,
    stream: BinaryIO | None = None,
    secret_key: bool = True,
) -> BackupReport:
    """Write a backup to ``stream``, or to the file ``output`` (a folder gets a file named by
    ``default_name``; unset, ``<data folder>/backups/``)."""
    settings.ensure_data_dir()
    url = settings.resolved_database_url
    engine = create_db_engine(url)
    try:
        revision = _revision_to_back_up(engine, url)
        report = BackupReport(path=None, revision=revision)
        key_in_data = settings.secret_key is None and settings.secret_key_file is None
        key = settings.load_secret_key()
        report.secret_key = secret_key and key_in_data
        if stream is not None:
            with _snapshot(engine, settings.data_dir) as connection:
                _write(stream, connection, settings, report, key)
            return report
        _write_file(_output_path(settings, output, revision), engine, settings, report, key)
        return report
    finally:
        engine.dispose()


def upgrade(settings: Settings, engine: Engine) -> str | None:
    """Upgrade the schema of this installation, after a backup where there is something to lose. Returns the
    path of the backup. Raises what ``core.migrate.upgrade`` raises."""
    return migrate.upgrade(
        engine,
        settings.data_dir / "backups",
        build=settings.build,
        dump=functools.partial(before_upgrade, settings),
    )


def before_upgrade(settings: Settings, engine: Engine, revision: str) -> Path | None:
    """A copy of a database that ``CLEARED_BY`` is about to change, for ``core.migrate.upgrade``. ``None``
    when that is behind it, or when nobody has used it yet. The newest one is kept when nothing has changed
    since, so a server that is started again and again does not fill the disk."""
    if revision >= CLEARED_BY:
        return None
    with engine.connect() as connection:
        if not _in_use(connection):
            return None
    folder = settings.data_dir / "backups"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    for left in folder.glob(f".*-{revision}.tar.gz.*.partial"):  # by a process killed while writing
        with contextlib.suppress(FileNotFoundError):  # another server that starts now writes one, too
            if left.stat().st_mtime < time.time() - 3600:
                left.unlink()
    earlier = sorted(folder.glob(f"[0-9]*Z-{revision}.tar.gz"))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = _dump_as_it_is(settings, engine, revision, folder / f"{stamp}-{revision}.tar.gz")
    if earlier and earlier[-1] != target:
        with contextlib.suppress(BackupError):
            if inspect_archive(earlier[-1]).digest == inspect_archive(target).digest:
                target.unlink()
                return earlier[-1]
    return target


def _dump_as_it_is(settings: Settings, engine: Engine, revision: str, target: Path) -> Path:
    """A backup of a database at any revision this build knows, whose models it may no longer have."""
    key_in_data = settings.secret_key is None and settings.secret_key_file is None
    report = BackupReport(path=None, revision=revision, secret_key=key_in_data)
    names = _tables_at(revision)
    _write_file(target, engine, settings, report, settings.load_secret_key(), only=names)
    if report.unknown_tables:
        log.warning("Not in the backup, not known to this schema: %s", ", ".join(report.unknown_tables))
    return target


def _tables_at(revision: str) -> set[str]:
    """ThingPrism's own tables at this revision; whatever else is in the database is not ours."""
    engine = create_db_engine("sqlite://")
    steps = logging.getLogger("alembic.runtime.migration")
    before = steps.disabled
    steps.disabled = (
        True  # they are of an empty database in memory, and would read like those of the real one
    )
    try:
        with engine.connect() as connection:
            migrate.create_schema(connection, revision)
            return set(inspect(connection).get_table_names()) - {"alembic_version", migrate.HISTORY}
    finally:
        steps.disabled = before
        engine.dispose()


def _write_file(
    target: Path,
    engine: Engine,
    settings: Settings,
    report: BackupReport,
    key: bytes,
    *,
    only: Collection[str] | None = None,
) -> None:
    """Complete or not at all. ``only``: see ``_write``."""
    partial = target.with_name(f".{target.name}.{secrets.token_hex(4)}.partial")
    try:
        fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as file, _snapshot(engine, settings.data_dir) as connection:
            _write(file, connection, settings, report, key, only=only)
            file.flush()
            os.fsync(file.fileno())
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    report.path = target
    report.size = target.stat().st_size


def _in_use(connection: Connection) -> bool:
    """Whether there is any user or workspace."""
    names = set(inspect(connection).get_table_names())
    return any(
        connection.execute(select(literal(1)).select_from(sql_table(name)).limit(1)).first()
        for name in ("users", "workspaces")
        if name in names
    )


def _revision_to_back_up(engine: Engine, url: str) -> str:
    current = migrate.current_revision(engine)
    head = migrate.head_revision(url)
    if current is None:
        raise BackupError("数据库是空的，没有可以备份的内容。")
    if current != head:
        raise BackupError(
            f"数据库的结构版本是 {current}，这个 ThingPrism（{__version__}）的是 {head}。"
            "备份要用和数据库同一版本的 ThingPrism，也就是正在运行的那个。"
        )
    return current


def _output_path(settings: Settings, output: Path | None, revision: str) -> Path:
    if output is None:
        folder = settings.data_dir / "backups"
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        return folder / default_name(revision)
    if output.is_dir():
        return output / default_name(revision)
    if not output.parent.is_dir():
        raise BackupError(f"文件夹 {output.parent} 不存在。")
    return output


@contextlib.contextmanager
def _snapshot(engine: Engine, data_dir: Path) -> Iterator[Connection]:
    """A connection that sees the database as it was at one moment."""
    if engine.dialect.name != "sqlite":
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            try:
                yield connection
            finally:
                connection.rollback()
        return
    source = make_url(engine.url.render_as_string(hide_password=False)).database
    if not source:
        raise BackupError("内存里的 SQLite 数据库不能备份。")
    with tempfile.TemporaryDirectory(prefix=".backup-", dir=data_dir) as work:
        copy = Path(work) / "snapshot.db"
        with (
            contextlib.closing(sqlite3.connect(source, timeout=30)) as live,
            contextlib.closing(sqlite3.connect(copy)) as dest,
        ):
            live.backup(dest)
        snapshot = create_db_engine(f"sqlite:///{copy}")
        try:
            with snapshot.connect() as connection:
                yield connection
        finally:
            snapshot.dispose()


def _write(
    out: BinaryIO,
    connection: Connection,
    settings: Settings,
    report: BackupReport,
    key: bytes,
    *,
    only: Collection[str] | None = None,
) -> None:
    """``only``: the names of the tables to take, as they are in the database. By default those of this
    build's models."""
    tables: Sequence[Table] = Base.metadata.sorted_tables
    links: dict[str, list[str]] = {}
    if only is not None:
        tables, links = _in_database(connection, only)
    specs = [_spec(table, links.get(table.name, [])) for table in tables]
    manifest = {
        "kind": KIND,
        "format": FORMAT,
        "created_at": datetime.now(UTC).isoformat(),
        "version": __version__,
        "build": settings.build,
        "database": connection.dialect.name,
        "revision": report.revision,
        "history": [
            {key: _encode("datetime" if key == "recorded_at" else "str", value) for key, value in row.items()}
            for row in migrate.read_history(connection)
        ],
        "tables": specs,
        "secret_key": {"id": SecretBox(key).key_id.hex(), "included": report.secret_key},
    }
    known = {table.name for table in tables} | set(only or ()) | {"alembic_version", migrate.HISTORY}
    report.unknown_tables = sorted(set(inspect(connection).get_table_names()) - known)
    rows: dict[str, int] = {}
    digest = hashlib.sha256()
    with tarfile.open(fileobj=out, mode="w|gz", compresslevel=6) as tar:
        _add_bytes(tar, MANIFEST, _json_bytes(manifest))
        if report.secret_key:
            _add_bytes(tar, KEY_MEMBER, key + b"\n")
        with tempfile.TemporaryDirectory(prefix=".backup-", dir=settings.data_dir) as work:
            for table, spec in zip(tables, specs, strict=True):
                dump = Path(work) / f"{table.name}.jsonl"
                rows[table.name] = _dump_table(connection, table, spec, dump, digest.update)
                _add_file(tar, f"database/{table.name}.jsonl", dump)
                dump.unlink()
        report.tables = len(tables)
        report.rows = sum(rows.values())
        _add_bytes(tar, CONTENTS, _json_bytes({"rows": rows, "digest": digest.hexdigest()}))


def _in_database(connection: Connection, names: Collection[str]) -> tuple[list[Table], dict[str, list[str]]]:
    """These tables as they are in the database, each after those it needs, and the columns that point to
    a later one all the same: two tables may point at each other. Such a column can be empty at first."""
    found = MetaData()
    found.reflect(connection, only=lambda name, _metadata: name in names)
    waiting = {name: found.tables[name] for name in sorted(found.tables)}
    ordered: list[Table] = []
    links: dict[str, list[str]] = {}

    def points_to(table: Table, *, needed: bool) -> set[str]:
        return {
            fk.column.table.name
            for fk in table.foreign_keys
            if fk.column.table is not table and not (needed and fk.parent.nullable)
        } & waiting.keys()

    while waiting:
        free = [t for t in waiting.values() if not points_to(t, needed=False)]
        table = (free or [t for t in waiting.values() if not points_to(t, needed=True)])[0]
        if later := points_to(table, needed=False):
            links[table.name] = sorted(
                {fk.parent.name for fk in table.foreign_keys if fk.column.table.name in later}
            )
        ordered.append(waiting.pop(table.name))
    return ordered, links


def _spec(table: Table, links: Sequence[str] = ()) -> dict[str, Any]:
    columns = [[column.name, _kind(column)] for column in table.columns]
    self_references = sorted(
        {fk.parent.name for fk in table.foreign_keys if fk.column.table is table and fk.parent.nullable}
    )
    return {
        "name": table.name,
        "columns": columns,
        "primary_key": [column.name for column in table.primary_key.columns],
        "self_references": self_references,
        # Point to tables that come later: set when all are there.
        "links": list(links),
    }


def _dump_table(
    connection: Connection, table: Table, spec: dict[str, Any], path: Path, hears: Callable[[bytes], None]
) -> int:
    """``hears``: every byte that is written, for a digest."""
    kinds = [kind for _, kind in spec["columns"]]
    query = select(*(_read_expression(table.c[name], kind) for name, kind in spec["columns"])).order_by(
        *table.primary_key.columns
    )
    count = 0
    hears(f"{table.name}\n".encode())
    with path.open("wb") as out:
        for row in connection.execute(query, execution_options={"yield_per": BATCH}):
            values = [_encode(kind, value) for kind, value in zip(kinds, row, strict=True)]
            line = json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
            out.write(line)
            hears(line)
            count += 1
    return count


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=1).encode()


def _add_bytes(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o600
    info.mtime = int(datetime.now(UTC).timestamp())
    tar.addfile(info, io.BytesIO(data))


def _add_file(tar: tarfile.TarFile, name: str, path: Path) -> None:
    info = tarfile.TarInfo(name)
    info.mode = 0o600
    info.mtime = int(datetime.now(UTC).timestamp())
    info.size = path.stat().st_size
    with path.open("rb") as file:
        tar.addfile(info, file)


# --- Looking into one ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Superadmin:
    id: str
    email: str
    since: str
    """When this person was added."""


@dataclass(frozen=True, slots=True)
class Contents:
    """What an archive holds, read from its beginning to its end."""

    version: str
    revision: str
    created_at: datetime
    rows: dict[str, int]
    digest: str | None = None
    """The same for the same rows, whenever it was written."""
    superadmins: tuple[Superadmin, ...] = ()
    """Who may do everything once it is restored."""


def inspect_archive(path: Path) -> Contents:
    """Read a whole archive without restoring it. Raises ``BackupError`` when it is no backup, was cut
    short or cannot be read, so whoever gets an answer can rely on the file."""
    rows: dict[str, int] = {}
    superadmins: list[Superadmin] = []
    try:
        with tarfile.open(path, mode="r|gz") as tar:
            manifest: dict[str, Any] | None = None
            for member in tar:
                if manifest is None:
                    manifest = _read_manifest(tar, member)
                elif match := _TABLE_MEMBER.fullmatch(member.name):
                    stream = tar.extractfile(member)
                    if match.group(1) == "users" and stream is not None:
                        rows["users"] = _read_users(stream, manifest, superadmins)
                        continue
                    rows[match.group(1)] = sum(1 for _ in stream) if stream is not None else 0
                elif member.name == CONTENTS:
                    contents = json.loads(_read_member(tar, member))
                    if contents.get("rows") != rows:
                        break
                    return Contents(
                        version=str(manifest["version"]),
                        revision=str(manifest["revision"]),
                        created_at=datetime.fromisoformat(manifest["created_at"]),
                        rows=rows,
                        digest=contents.get("digest"),
                        superadmins=tuple(superadmins),
                    )
    except (OSError, tarfile.TarError, EOFError, zlib.error, KeyError, TypeError, ValueError) as exc:
        raise BackupError(f"读取备份文件失败（{exc}）。文件可能不完整或已损坏。") from exc
    raise BackupError("备份文件不完整或已损坏。")


def _read_users(stream: IO[bytes], manifest: dict[str, Any], superadmins: list[Superadmin]) -> int:
    """Counts them, and notes who may do everything."""
    [columns] = [[name for name, _ in t["columns"]] for t in manifest["tables"] if t["name"] == "users"]
    count = 0
    for line in stream:
        count += 1
        row = dict(zip(columns, json.loads(line), strict=True))
        if row.get("platform_role") == "superadmin":
            superadmins.append(Superadmin(str(row["id"]), str(row["email"]), str(row["created_at"])))
    return count


def check_restorable(settings: Settings, path: Path) -> None:
    """Raises ``BackupError`` when a restore of this archive would be refused: another version, another
    secret key. Reads only its beginning and changes nothing."""
    task = _Restore(settings, replace=True, ignore_secret_key=False)
    with tarfile.open(path, mode="r|gz") as tar:
        task.read_beginning(tar)


def _read_manifest(tar: tarfile.TarFile, member: tarfile.TarInfo) -> dict[str, Any]:
    manifest = json.loads(_read_member(tar, member)) if member.name == MANIFEST else None
    if not isinstance(manifest, dict) or manifest.get("kind") != KIND:
        raise BackupError("这不是 ThingPrism 的备份文件。")
    return manifest


def database_size(engine: Engine) -> int:
    """Bytes the database takes now, to see beforehand whether a copy has room."""
    if engine.dialect.name != "sqlite":
        with engine.connect() as connection:
            return int(
                connection.execute(select(func.pg_database_size(func.current_database()))).scalar_one()
            )
    path = Path(engine.url.database or "")
    files = (Path(f"{path}{suffix}") for suffix in ("", "-wal"))
    return sum(f.stat().st_size for f in files if f.is_file())


# --- Restoring -----------------------------------------------------------------------------------


class KeyOutcome(enum.StrEnum):
    RESTORED = "restored"
    """Written from the archive into the data folder."""
    MATCHES = "matches"
    """The key in place is the one the backup was sealed with."""
    IGNORED = "ignored"
    """Another key: stored credentials must be entered again."""


@dataclass
class RestoreReport:
    revision: str
    """Schema revision of the backup; the database is at this build's head afterwards."""
    version: str
    """ThingPrism version that took the backup."""
    created_at: str
    tables: int = 0
    rows: int = 0
    key: KeyOutcome | None = None
    """What happened to the secret key."""
    moved_aside: Path | None = None
    """Where the data is that was there before: a folder, on PostgreSQL a backup."""
    migrated_to: str | None = None
    belongs_to: str | None = None
    """The build that made this schema, ``"0.0.9, commit 1a2b3c4"``: the one that can go on with it."""


Progress = Callable[[str], None]
"""Hears one line about every table and every step that may take long."""


def restore(
    settings: Settings,
    source: Path | BinaryIO,
    *,
    replace: bool = False,
    ignore_secret_key: bool = False,
    no_upgrade: bool = False,
    stamp: str | None = None,
    progress: Progress | None = None,
) -> RestoreReport:
    """Restore ``source`` (an archive file or a stream) into this installation. ``stamp`` names the folder
    the present data is moved to; by default it is the time. Everybody signs in again: else sessions
    that were ended after the backup was taken would be alive again. ``no_upgrade``: the database stays at
    the revision of the backup, for the version of ThingPrism it came from."""
    settings.ensure_data_dir()
    try:
        with datalock.exclusive(settings.data_dir):
            work = _Restore(settings, replace, ignore_secret_key, stamp, progress, no_upgrade)
            if isinstance(source, Path):
                if not source.is_file():
                    raise BackupError(f"找不到备份文件 {source}。")
                with source.open("rb") as file:
                    return work.run(file)
            return work.run(source)
    except datalock.DataInUse:
        raise BackupError(
            f"ThingPrism 正在使用数据目录 {settings.data_dir}。先停止服务（桌面版先退出应用），再恢复。"
        ) from None


def came_in(settings: Settings, stamp: str) -> bool:
    """PostgreSQL: whether the data of the restore ``stamp`` is what the database holds. It came in one
    transaction and took the mark along (``_mark``). SQLite is told by its files, see ``restarting``."""
    if settings.is_sqlite:
        return False
    engine = create_db_engine(settings.resolved_database_url)
    try:
        with engine.connect() as connection:
            if not inspect(connection).has_table(_MARKED):
                return False
            return inspect(connection).get_table_comment(_MARKED)["text"] == _mark(stamp)
    finally:
        engine.dispose()


def finish(settings: Settings, source: Path, stamp: str) -> None:
    """What was left when a restore on PostgreSQL ended after its data had come in: the key that opens it.
    The start that follows brings the database to this version. Doing it again changes nothing."""
    work = _Restore(settings, replace=True, ignore_secret_key=False, stamp=stamp)
    with datalock.exclusive(settings.data_dir), tarfile.open(source, mode="r|gz") as tar:
        work.read_beginning(tar)
        work._put_key_in_place()


_MARKED = "alembic_version"


def _mark(stamp: str) -> str:
    return f"restored {stamp}"


def _set_links(connection: Connection, table: Table, pk: str, targets: list[dict[str, Any]]) -> None:
    """``targets``: ``{"_pk": …, "_<column>": …}`` for each row that points somewhere."""
    columns = [name.removeprefix("_") for name in targets[0] if name != "_pk"]
    update = (
        table.update().where(table.c[pk] == bindparam("_pk")).values({c: bindparam(f"_{c}") for c in columns})
    )
    for start in range(0, len(targets), BATCH):
        connection.execute(update, targets[start : start + BATCH])


class _Restore:
    def __init__(
        self,
        settings: Settings,
        replace: bool,
        ignore_secret_key: bool,
        stamp: str | None = None,
        progress: Progress | None = None,
        no_upgrade: bool = False,
    ) -> None:
        self.settings = settings
        self.data_dir = settings.data_dir
        self.url = settings.resolved_database_url
        self.sqlite = make_url(self.url).get_backend_name() == "sqlite"
        self.replace = replace
        self.ignore_secret_key = ignore_secret_key
        self.no_upgrade = no_upgrade
        self.stamp = stamp or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.progress: Progress = progress or (lambda _line: None)
        self.key: bytes | None = None
        self.report: RestoreReport

    # The steps, in the order the archive's members arrive.

    def run(self, file: BinaryIO) -> RestoreReport:
        database_has_data = self._has_data()
        if database_has_data and not self.replace and not self.sqlite:
            raise BackupError(
                f"目标数据库里已经有数据。加 --replace 会先把它备份到 {self._aside_file()}，再恢复。"
                "也可以新建一个数据库，把 THINGPRISM_DATABASE_URL 指向它。"
            )
        if database_has_data and not self.replace:
            aside = self.data_dir / "backups" / f"before-restore-{self.stamp}"
            raise BackupError(
                f"数据目录 {self.data_dir} 里已经有数据。加 --replace 会先把现有的数据库"
                f"挪到 {aside}（不删除），再恢复。"
            )
        try:
            with tarfile.open(fileobj=file, mode="r|gz") as tar:
                manifest, member, members = self.read_beginning(tar)
                with self._database(database_has_data) as (connection, finish):
                    specs = {spec["name"]: spec for spec in manifest["tables"]}
                    tables = self._schema(connection, manifest, specs)
                    try:
                        contents = self._members(tar, member, members, connection, specs, tables)
                    except (ValueError, SQLAlchemyError) as exc:
                        detail = str(getattr(exc, "orig", None) or exc).splitlines()[0][:300]
                        raise BackupError(
                            f"备份里的数据写不进数据库（{detail}），备份文件可能已损坏。没有改动现有数据。"
                        ) from exc
                    self._verify(contents, specs)
                    self._fix_sequences(connection, specs, tables)
                    for name in RESET_ON_RESTORE:
                        if name in tables:
                            connection.execute(delete(tables[name]))
                    finish(database_has_data)
        except (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile) as exc:
            raise BackupError(
                f"读取备份文件失败（{exc}）。文件可能不完整（没有下载或复制完）或已损坏。没有改动现有数据。"
            ) from exc
        return self.report

    def read_beginning(
        self, tar: tarfile.TarFile
    ) -> tuple[dict[str, Any], tarfile.TarInfo | None, Iterator[tarfile.TarInfo]]:
        """The manifest and the key, both checked against this installation; the first table; the rest."""
        members = (m for m in tar if not m.isdir())
        manifest = self._manifest(tar, next(members, None))
        self.report = RestoreReport(
            revision=manifest["revision"],
            version=manifest["version"],
            created_at=manifest["created_at"],
            belongs_to=max(manifest["history"], key=lambda row: row["revision"], default={}).get(
                "recorded_by"
            ),
        )
        member = next(members, None)
        if manifest["secret_key"]["included"]:
            if member is None or member.name != KEY_MEMBER:
                raise BackupError("备份里应有服务密钥，却没有找到：备份文件不完整或被改过。")
            self.key = _read_member(tar, member).strip()
            member = next(members, None)
        self._check_key(manifest["secret_key"]["id"])
        return manifest, member, members

    def _has_data(self) -> bool:
        """Whether the database holds data: any user or workspace, or tables that are not ThingPrism's."""
        if self.sqlite and not self._sqlite_path().exists():
            return False
        engine = create_db_engine(self.url)
        try:
            with engine.connect() as connection:
                names = set(inspect(connection).get_table_names())
                if not names:
                    return False
                if not {"users", "workspaces"} <= names:
                    return True
                return _in_use(connection)
        finally:
            engine.dispose()

    def _manifest(self, tar: tarfile.TarFile, member: tarfile.TarInfo | None) -> dict[str, Any]:
        if member is None or member.name != MANIFEST:
            raise BackupError("这不是 ThingPrism 的备份文件（开头没有 manifest.json）。")
        try:
            manifest = json.loads(_read_member(tar, member))
        except ValueError:
            raise BackupError("备份文件的 manifest.json 已损坏。") from None
        if not isinstance(manifest, dict) or manifest.get("kind") != KIND:
            raise BackupError("这不是 ThingPrism 的备份文件。")
        if manifest.get("format") != FORMAT:
            if manifest.get("format") == 1:
                raise BackupError(
                    f"这是旧版 ThingPrism（{manifest.get('version')}）的备份，"
                    "里面的作品和素材在新版里没有对应的功能。"
                    f"请用 ThingPrism {manifest.get('version')} 恢复。"
                )
            raise BackupError(
                f"备份格式是 {manifest.get('format')}，这个 ThingPrism（{__version__}）只认识 {FORMAT}。"
                f"请用 ThingPrism {manifest.get('version')} 或更新的版本恢复。"
            )
        scripts = ScriptDirectory.from_config(migrate.alembic_config(self.url))
        ours = migrate.migrations(scripts)
        revision, version = manifest["revision"], manifest["version"]
        for row in manifest["history"]:
            mine = ours.get(row["revision"])
            if mine is not None and (row["name"], row["sha256"]) != (mine.name, mine.sha256):
                raise BackupError(
                    f"备份的数据库结构 {row['revision']} 是「{row['name']}」，和这个 ThingPrism 的不同："
                    f"备份来自另一条开发线的版本（{version}）。请用 ThingPrism {version} 恢复。"
                )
        if revision not in ours:
            raise BackupError(
                f"这个备份由 ThingPrism {version} 生成，它的数据库结构版本 {revision} 比这个 ThingPrism"
                f"（{__version__}）新。请用 ThingPrism {version} 或更新的版本恢复。"
            )
        return manifest

    def _check_key(self, wanted: str) -> None:
        settings = self.settings
        configured = settings.secret_key is not None or settings.secret_key_file is not None
        if self.key is not None and (len(self.key) < 16 or SecretBox(self.key).key_id.hex() != wanted):
            raise BackupError("备份里的服务密钥和备份记录的不一致：备份文件被改过或已损坏。")
        if configured:
            current: bytes | None = settings.load_secret_key()
        else:
            path = self.data_dir / "secret-key"
            current = path.read_text().strip().encode() if path.is_file() else None
        if current is not None and SecretBox(current).key_id.hex() == wanted:
            self.report.key = KeyOutcome.MATCHES
            self.key = None
            return
        if not configured and self.key is not None:
            self.report.key = KeyOutcome.RESTORED
            return
        if self.ignore_secret_key:
            self.report.key = KeyOutcome.IGNORED
            self.key = None
            return
        if configured:
            hint = (
                "备份里带着原来的密钥：去掉 THINGPRISM_SECRET_KEY / THINGPRISM_SECRET_KEY_FILE 就会用它。"
                if self.key is not None
                else "把它改成备份时用的密钥再恢复。"
            )
            reason = f"当前配置的服务密钥不是备份时用的那个。{hint}"
        else:
            reason = (
                "备份里没有服务密钥（备份时密钥由 THINGPRISM_SECRET_KEY 或密钥文件提供，"
                "或者备份时选了不带密钥）。把 THINGPRISM_SECRET_KEY 设成备份时的密钥再恢复。"
            )
        raise BackupError(
            f"{reason}用别的密钥恢复的话，保存的 API Key、代理和邮件密码、"
            "两步验证都打不开，要重新填写。确定要这样恢复，加 --ignore-secret-key。"
        )

    @contextlib.contextmanager
    def _database(self, has_data: bool) -> Iterator[tuple[Connection, Callable[[bool], None]]]:
        """A connection to load the rows into, and the step that puts everything in place.

        SQLite is restored into a new file next to the database, which takes the database's place
        at the end. PostgreSQL is restored in one transaction, which commits at the end.
        """
        if self.sqlite:
            target = self._sqlite_path()
            work = target.with_name(f"{target.name}.restoring")
            _remove_sqlite(work)
            engine = create_db_engine(f"sqlite:///{work}")
        else:
            target = work = None
            engine = create_db_engine(self.url)
        connection = engine.connect()
        connection.begin()  # the schema and every row in one transaction (migrations included)

        def finish(database_has_data: bool) -> None:
            if not self.sqlite:
                marked = Table(_MARKED, MetaData(), comment=_mark(self.stamp))
                connection.execute(SetTableComment(marked))
                connection.commit()
                self._put_key_in_place()
                self.report.migrated_to = self._upgrade(engine)
                return
            assert target is not None and work is not None  # noqa: S101 - set above for SQLite
            if connection.exec_driver_sql("PRAGMA foreign_key_check").first() is not None:
                raise BackupError("恢复出的数据库外键不一致，备份可能已损坏。没有改动现有数据。")
            connection.commit()
            connection.close()
            self.report.migrated_to = self._upgrade(engine)
            with engine.connect() as checkpoint:
                checkpoint.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
            engine.dispose()
            wal = Path(f"{work}-wal")
            if wal.exists() and wal.stat().st_size:
                raise BackupError(f"恢复出的数据库没有写完（{wal}）。没有改动现有数据。")
            wal.unlink(missing_ok=True)
            Path(f"{work}-shm").unlink(missing_ok=True)  # an index of the log, nothing to keep
            if database_has_data:
                self._move_aside([target, Path(f"{target}-wal"), Path(f"{target}-shm")])
            else:
                _remove_sqlite(target)
            self._put_key_in_place()
            work.replace(target)

        try:
            if not self.sqlite:
                self._clear(engine, connection, has_data)
            yield connection, finish
        finally:
            connection.close()
            engine.dispose()
            if work is not None:
                _remove_sqlite(work)

    def _clear(self, engine: Engine, connection: Connection, has_data: bool) -> None:
        """PostgreSQL: the tables go in the transaction that brings those of the backup, so they are still
        there when anything goes wrong. What holds data is backed up first."""
        ours: set[str] | None = None  # a fresh installation: whatever is there
        if has_data:
            current = migrate.current_revision(engine)
            if current is None:
                raise BackupError("目标数据库里的不是 ThingPrism 的数据，不会动它。请换一个数据库。")
            aside = self._aside_file()
            self.progress(str(aside))
            try:
                aside.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                self.report.moved_aside = _dump_as_it_is(self.settings, engine, current, aside)
            except OSError as exc:
                raise BackupError(f"现有的数据备份不了（{exc}），所以没有恢复，什么都没有改动。") from exc
            ours = _tables_at(current) | {"alembic_version", migrate.HISTORY}
        existing = MetaData()
        existing.reflect(connection, only=None if ours is None else lambda name, _metadata: name in ours)
        existing.drop_all(connection)

    def _aside_file(self) -> Path:
        return self.data_dir / "backups" / f"before-restore-{self.stamp}.tar.gz"

    def _schema(
        self, connection: Connection, manifest: dict[str, Any], specs: dict[str, dict[str, Any]]
    ) -> dict[str, Table]:
        migrate.create_schema(connection, manifest["revision"])
        migrate.write_history(
            connection,
            [
                {**row, "recorded_at": datetime.fromisoformat(row["recorded_at"])}
                for row in manifest["history"]
            ],
        )
        existing = inspect(connection)
        tables: dict[str, Table] = {}
        for name, spec in specs.items():
            if not existing.has_table(name):
                raise BackupError(f"备份里的表 {name} 在它的数据库结构版本里不存在：备份文件被改过或已损坏。")
            have = {column["name"] for column in existing.get_columns(name)}
            columns = [Column(column, _RESTORE_TYPES[kind]()) for column, kind in spec["columns"]]
            if missing := [c.name for c in columns if c.name not in have]:
                raise BackupError(f"备份里的表 {name} 有数据库里没有的列 {missing}：备份文件被改过或已损坏。")
            tables[name] = Table(name, MetaData(), *columns)
        self.report.tables = len(tables)
        return tables

    def _members(
        self,
        tar: tarfile.TarFile,
        member: tarfile.TarInfo | None,
        members: Iterator[tarfile.TarInfo],
        connection: Connection,
        specs: dict[str, dict[str, Any]],
        tables: dict[str, Table],
    ) -> dict[str, Any]:
        rows: dict[str, int] = {}
        links: list[tuple[Table, str, list[dict[str, Any]]]] = []
        while member is not None:
            name = member.name
            if not member.isfile():
                raise BackupError(f"备份里有不该有的内容：{name}")
            if name == CONTENTS:
                contents = json.loads(_read_member(tar, member))
                contents["_restored"] = rows
                for table, pk, targets in links:
                    _set_links(connection, table, pk, targets)
                if next(members, None) is not None:
                    raise BackupError("备份文件在 contents.json 之后还有内容：备份文件被改过。")
                return contents
            if match := _TABLE_MEMBER.fullmatch(name):
                table_name = match.group(1)
                if table_name not in specs or table_name in rows:
                    raise BackupError(f"备份里有不该有的内容：{name}")
                rows[table_name], targets = self._load_table(
                    tar, member, connection, specs[table_name], tables[table_name]
                )
                if targets:
                    links.append((tables[table_name], specs[table_name]["primary_key"][0], targets))
            else:
                raise BackupError(f"备份里有不认识的内容：{name}")
            member = next(members, None)
        raise BackupError(
            "备份文件不完整（结尾的 contents.json 没有找到），可能没有下载或复制完。没有改动现有数据。"
        )

    def _load_table(
        self,
        tar: tarfile.TarFile,
        member: tarfile.TarInfo,
        connection: Connection,
        spec: dict[str, Any],
        table: Table,
    ) -> tuple[int, list[dict[str, Any]]]:
        """How many rows, and where those point that need a table which is not there yet."""
        names = [name for name, _ in spec["columns"]]
        kinds = [kind for _, kind in spec["columns"]]
        later: list[dict[str, Any]] = []
        links: list[dict[str, Any]] = []
        own, to_others = spec["self_references"], spec.get("links", [])
        pk = spec["primary_key"]
        if (own or to_others) and len(pk) != 1:
            raise BackupError(f"表 {table.name} 引用自己却没有单列主键，备份格式不支持。")
        stream = tar.extractfile(member)
        if stream is None:
            raise BackupError(f"读不出 {member.name}。")
        count = 0
        batch: list[dict[str, Any]] = []
        self.progress(table.name)
        for line in stream:  # bytes; a tar stream cannot back a TextIOWrapper (it does not seek)
            values = json.loads(line)
            if len(values) != len(names):
                raise BackupError(f"{member.name} 第 {count + 1} 行的列数不对：备份文件已损坏。")
            row = {name: _decode(kind, value) for name, kind, value in zip(names, kinds, values, strict=True)}
            # A row may point at a later row of its own table: the links are set once all are in.
            for columns, targets in ((own, later), (to_others, links)):
                if any(row[c] is not None for c in columns):
                    targets.append({"_pk": row[pk[0]], **{f"_{c}": row[c] for c in columns}})
                    row.update(dict.fromkeys(columns))
            batch.append(row)
            count += 1
            if len(batch) >= BATCH:
                connection.execute(table.insert(), batch)
                batch = []
                self.progress(f"{table.name}: {count}")
        if batch:
            connection.execute(table.insert(), batch)
        if later:
            _set_links(connection, table, pk[0], later)
        self.report.rows += count
        log.debug("Restored %s: %d rows", table.name, count)
        return count, links

    def _verify(self, contents: dict[str, Any], specs: dict[str, dict[str, Any]]) -> None:
        restored = contents["_restored"]
        if set(restored) != set(specs) or restored != contents.get("rows"):
            raise BackupError("备份里的数据表和记录的数量不一致：备份文件不完整或已损坏。没有改动现有数据。")

    def _fix_sequences(
        self, connection: Connection, specs: dict[str, dict[str, Any]], tables: dict[str, Table]
    ) -> None:
        """PostgreSQL: integer keys from a sequence continue after the restored rows."""
        if self.sqlite:
            return
        for name, spec in specs.items():
            pk = spec["primary_key"]
            if len(pk) != 1 or dict(spec["columns"])[pk[0]] != "int":
                continue
            sequence = connection.execute(select(func.pg_get_serial_sequence(name, pk[0]))).scalar()
            if sequence is None:
                continue
            column = tables[name].c[pk[0]]
            highest = connection.execute(select(func.max(column))).scalar()
            connection.execute(select(func.setval(sequence, highest or 1, highest is not None)))

    def _upgrade(self, engine: Engine) -> str | None:
        head = migrate.head_revision(self.url)
        if self.report.revision == head or self.no_upgrade:
            return None
        self.progress(f"schema {self.report.revision} -> {head}")
        migrate.upgrade(engine, None, build=self.settings.build)
        return head

    def _put_key_in_place(self) -> None:
        if self.report.key is KeyOutcome.RESTORED and self.key is not None:
            path = self.data_dir / "secret-key"
            if path.exists():
                self._move_aside([path])
            partial = path.with_name(".secret-key.partial")
            fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(self.key + b"\n")
            partial.replace(path)
        (self.data_dir / "setup-token").unlink(missing_ok=True)

    def _move_aside(self, paths: list[Path]) -> None:
        aside = self.data_dir / "backups" / f"before-restore-{self.stamp}"
        for path in paths:
            if not path.exists():
                continue
            aside.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.replace(aside / path.name)
            self.report.moved_aside = aside

    def _sqlite_path(self) -> Path:
        database = make_url(self.url).database
        if not database:
            raise BackupError("内存里的 SQLite 数据库不能恢复。")
        return Path(database)


def _read_member(tar: tarfile.TarFile, member: tarfile.TarInfo) -> bytes:
    stream = tar.extractfile(member)
    if stream is None:
        raise BackupError(f"读不出 {member.name}。")
    if member.size > MAX_MEMBER:
        raise BackupError(f"{member.name} 大得不正常：备份文件已损坏，或者被改过。")
    return stream.read()


def _remove_sqlite(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
