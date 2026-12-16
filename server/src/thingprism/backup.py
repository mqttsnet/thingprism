"""Backing up a whole installation, and restoring it (``thingprism backup`` / ``thingprism restore``).

A backup is one ``.tar.gz``. Its members come in this order:

    manifest.json           format, build, schema revision, migration history, tables and their
                            columns, and which secret key sealed the stored credentials
    secret-key              the secret key, when it was generated into the data folder
    database/<table>.jsonl  every row of the table, one JSON array per line
    blobs/ab/cd/<sha256>    every file the ``blobs`` table lists
    environments/<id>/…     browser profiles of this machine's runner, without their caches
    contents.json           how many rows, files and profiles the archive holds

The rows are written in a neutral form (UUIDs and times as text, JSON as stored), not as a SQLite or
PostgreSQL file, so a backup of either restores into either. They are read from one snapshot: a copy
made with SQLite's backup API, or a repeatable-read transaction on PostgreSQL, so the server can keep
running while a backup is taken.

A restore goes into an installation without data, or, with ``replace``, into one whose data is first
moved aside. It creates the schema as it was at the backup's revision, loads the rows, and migrates
to this build's head as any upgrade does. Nothing takes the place of the existing data before every
row and file has been read and checked; an archive cut short changes nothing.

The archive holds what opens the stored credentials and the accounts' logins: it needs the same care
as the data folder itself.
"""

import base64
import contextlib
import enum
import gzip
import hashlib
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
import uuid
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import IO, Any, BinaryIO

from alembic.script import ScriptDirectory
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    Connection,
    Engine,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    Uuid,
    bindparam,
    cast,
    func,
    inspect,
    literal,
    select,
    type_coerce,
)
from sqlalchemy import table as sql_table
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.types import DateTime, Enum, Integer, TypeDecorator, TypeEngine

from thingprism import __version__
from thingprism.core import datalock, migrate
from thingprism.core.config import Settings
from thingprism.core.crypto import SecretBox
from thingprism.core.db import UTCDateTime, create_db_engine
from thingprism.models import Base

log = logging.getLogger(__name__)

FORMAT = 1
KIND = "thingprism-backup"
MANIFEST = "manifest.json"
KEY_MEMBER = "secret-key"
CONTENTS = "contents.json"

BATCH = 1000
IN_MEMORY = 32 << 20
"""Files up to this size are read whole before they are added, so one a browser rewrites meanwhile
is copied as it was at one moment. Larger ones are streamed."""

CACHE_DIRS = frozenset(
    {
        "BrowserMetrics",
        "Cache",
        "CacheStorage",
        "Code Cache",
        "component_crx_cache",
        "Crashpad",
        "DawnCache",
        "DawnGraphiteCache",
        "DawnWebGPUCache",
        "GPUCache",
        "GrShaderCache",
        "GraphiteDawnCache",
        "ScriptCache",
        "ShaderCache",
    }
)
"""Folders in a browser profile that Chromium rebuilds by itself: left out of backups."""
LOCKS = frozenset({"SingletonLock", "SingletonCookie", "SingletonSocket"})
"""Chromium's markers of a profile in use (links and a socket): never copied."""

TRANSIENT_TABLES = frozenset({"server_leases", "rate_limit_hits", "browser_screens"})
"""Rows that only matter to the server processes running now (the scheduler lease, rate limit
counts, remote-takeover screens): left out of backups. The tables themselves are restored empty."""

_SHA256 = re.compile(r"[0-9a-f]{64}")
_TABLE_MEMBER = re.compile(r"database/([a-z0-9_]+)\.jsonl")
_BLOB_MEMBER = re.compile(r"blobs/([0-9a-f]{2})/([0-9a-f]{2})/([0-9a-f]{64})")


class BackupError(Exception):
    """A backup cannot be taken or restored; the message (Chinese) says why and what to do."""


# --- Column values -------------------------------------------------------------------------------

_KINDS: tuple[tuple[type[TypeEngine[Any]], str], ...] = (
    (DateTime, "datetime"),
    (Uuid, "uuid"),
    (JSON, "json"),
    (Boolean, "bool"),
    (Integer, "int"),  # BigInteger is an Integer
    (String, "str"),  # Text and Enum are Strings
    (LargeBinary, "bytes"),
)
_RESTORE_TYPES: dict[str, Callable[[], TypeEngine[Any]]] = {
    "datetime": UTCDateTime,
    "uuid": Uuid,
    "json": lambda: JSON(none_as_null=True),
    "bool": Boolean,
    "int": BigInteger,
    "str": String,
    "bytes": LargeBinary,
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
    if kind == "bytes":
        return base64.b64encode(value).decode()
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
    if kind == "json":
        parsed = json.loads(value)
        return JSON.NULL if parsed is None else parsed
    if kind == "bytes":
        return base64.b64decode(value)
    return value


# --- Backing up ----------------------------------------------------------------------------------


@dataclass
class BackupReport:
    path: Path | None
    """Where the archive was written; ``None`` when it went to a stream."""
    revision: str
    tables: int = 0
    rows: int = 0
    blobs: int = 0
    missing_blobs: list[str] = field(default_factory=list)
    environments: int = 0
    environments_in_use: int = 0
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
    environments: bool = True,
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
                _write(stream, connection, settings, report, key, environments)
            return report
        target = _output_path(settings, output, revision)
        partial = target.with_name(f".{target.name}.partial")
        try:
            fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as file, _snapshot(engine, settings.data_dir) as connection:
                _write(file, connection, settings, report, key, environments)
                file.flush()
                os.fsync(file.fileno())
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        report.path = target
        report.size = target.stat().st_size
        return report
    finally:
        engine.dispose()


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
    environments: bool,
) -> None:
    tables = Base.metadata.sorted_tables
    specs = [_spec(table) for table in tables]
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
    known = {table.name for table in tables} | {"alembic_version", migrate.HISTORY}
    report.unknown_tables = sorted(set(inspect(connection).get_table_names()) - known)
    rows: dict[str, int] = {}
    blob_digests: list[str] = []
    with tarfile.open(fileobj=out, mode="w|gz", compresslevel=6) as tar:
        _add_bytes(tar, MANIFEST, _json_bytes(manifest))
        if report.secret_key:
            _add_bytes(tar, KEY_MEMBER, key + b"\n")
        with tempfile.TemporaryDirectory(prefix=".backup-", dir=settings.data_dir) as work:
            for table, spec in zip(tables, specs, strict=True):
                dump = Path(work) / f"{table.name}.jsonl"
                if table.name in TRANSIENT_TABLES:
                    dump.write_text("")
                    rows[table.name] = 0
                else:
                    rows[table.name] = _dump_table(connection, table, spec, dump, blob_digests)
                _add_file(tar, f"database/{table.name}.jsonl", dump)
                dump.unlink()
        report.tables = len(tables)
        report.rows = sum(rows.values())
        blobs = settings.data_dir / "blobs"
        for digest in sorted(blob_digests):
            name = f"blobs/{digest[:2]}/{digest[2:4]}/{digest}"
            if _SHA256.fullmatch(digest) and _add_file(tar, name, blobs / digest[:2] / digest[2:4] / digest):
                report.blobs += 1
            else:
                report.missing_blobs.append(digest)
        files = 0
        if environments:
            for profile in _profiles(settings.data_dir):
                report.environments += 1
                if any(os.path.lexists(profile / lock) for lock in LOCKS):
                    report.environments_in_use += 1
                for path, relative in _profile_files(profile):
                    if _add_file(tar, f"environments/{profile.name}/{relative}", path):
                        files += 1
        contents = {
            "rows": rows,
            "blobs": report.blobs,
            "missing_blobs": report.missing_blobs,
            "environments": report.environments,
            "environment_files": files,
        }
        _add_bytes(tar, CONTENTS, _json_bytes(contents))


def _spec(table: Table) -> dict[str, Any]:
    columns = [[column.name, _kind(column)] for column in table.columns]
    self_references = sorted(
        {fk.parent.name for fk in table.foreign_keys if fk.column.table is table and fk.parent.nullable}
    )
    return {
        "name": table.name,
        "columns": columns,
        "primary_key": [column.name for column in table.primary_key.columns],
        "self_references": self_references,
    }


def _dump_table(
    connection: Connection, table: Table, spec: dict[str, Any], path: Path, blob_digests: list[str]
) -> int:
    kinds = [kind for _, kind in spec["columns"]]
    query = select(*(_read_expression(table.c[name], kind) for name, kind in spec["columns"])).order_by(
        *table.primary_key.columns
    )
    digest_at = [name for name, _ in spec["columns"]].index("sha256") if table.name == "blobs" else None
    count = 0
    with path.open("w", encoding="utf-8") as out:
        for row in connection.execute(query, execution_options={"yield_per": BATCH}):
            values = [_encode(kind, value) for kind, value in zip(kinds, row, strict=True)]
            out.write(json.dumps(values, ensure_ascii=False, separators=(",", ":")))
            out.write("\n")
            if digest_at is not None:
                blob_digests.append(values[digest_at])
            count += 1
    return count


def _profiles(data_dir: Path) -> list[Path]:
    root = data_dir / "environments"
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink() and _is_uuid(p.name))


def _profile_files(profile: Path) -> Iterator[tuple[Path, str]]:
    """Every regular file of a profile, with its path inside it, caches and links left out."""
    for folder, dirs, files in os.walk(profile):
        dirs[:] = sorted(d for d in dirs if d not in CACHE_DIRS and not (Path(folder) / d).is_symlink())
        for name in sorted(files):
            path = Path(folder) / name
            if name in LOCKS or path.is_symlink() or not path.is_file():
                continue
            yield path, path.relative_to(profile).as_posix()


def _is_uuid(name: str) -> bool:
    try:
        return str(uuid.UUID(name)) == name
    except ValueError:
        return False


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=1).encode()


def _add_bytes(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = 0o600
    info.mtime = int(datetime.now(UTC).timestamp())
    tar.addfile(info, io.BytesIO(data))


def _add_file(tar: tarfile.TarFile, name: str, path: Path) -> bool:
    """Add a file; ``False`` when it is gone (a browser deleted it, a blob was removed)."""
    try:
        file = path.open("rb")
    except (FileNotFoundError, IsADirectoryError):
        return False
    with file:
        stat = os.fstat(file.fileno())
        info = tarfile.TarInfo(name)
        info.mode = 0o600
        info.mtime = int(stat.st_mtime)
        if stat.st_size <= IN_MEMORY:
            data = file.read()
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        else:
            info.size = stat.st_size
            tar.addfile(info, _Exactly(file, stat.st_size))
    return True


class _Exactly(io.RawIOBase):
    """``size`` bytes of a file, padded with zeros if it shrinks while being read (only a profile
    file the browser is rewriting can; blobs never change)."""

    def __init__(self, file: IO[bytes], size: int) -> None:
        self._file = file
        self._left = size

    def readable(self) -> bool:
        return True

    def read(self, n: int = -1) -> bytes:
        n = self._left if n < 0 else min(n, self._left)
        data = self._file.read(n) or b""
        if len(data) < n:
            data += b"\0" * (n - len(data))
        self._left -= len(data)
        return data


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
    blobs: int = 0
    missing_blobs: list[str] = field(default_factory=list)
    environments: int = 0
    key: KeyOutcome | None = None
    """What happened to the secret key."""
    moved_aside: Path | None = None
    migrated_to: str | None = None


def restore(
    settings: Settings,
    source: Path | BinaryIO,
    *,
    replace: bool = False,
    ignore_secret_key: bool = False,
) -> RestoreReport:
    """Restore ``source`` (an archive file or a stream) into this installation."""
    settings.ensure_data_dir()
    try:
        with datalock.exclusive(settings.data_dir):
            if isinstance(source, Path):
                if not source.is_file():
                    raise BackupError(f"找不到备份文件 {source}。")
                with source.open("rb") as file:
                    return _Restore(settings, replace, ignore_secret_key).run(file)
            return _Restore(settings, replace, ignore_secret_key).run(source)
    except datalock.DataInUse:
        raise BackupError(
            f"ThingPrism 正在使用数据目录 {settings.data_dir}。先停止服务（桌面版先退出应用），再恢复。"
        ) from None


class _Restore:
    def __init__(self, settings: Settings, replace: bool, ignore_secret_key: bool) -> None:
        self.settings = settings
        self.data_dir = settings.data_dir
        self.url = settings.resolved_database_url
        self.sqlite = make_url(self.url).get_backend_name() == "sqlite"
        self.replace = replace
        self.ignore_secret_key = ignore_secret_key
        self.stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.staging = self.data_dir / f".restore-{self.stamp}"
        self.key: bytes | None = None
        self.report: RestoreReport

    # The steps, in the order the archive's members arrive.

    def run(self, file: BinaryIO) -> RestoreReport:
        database_has_data, files_present = self._target()
        if database_has_data and not self.sqlite:
            raise BackupError(
                "目标数据库里已经有数据。PostgreSQL 上只能恢复到没有数据的数据库：新建一个数据库，"
                "把 THINGPRISM_DATABASE_URL 指向它再恢复。要换掉现有数据，先用 thingprism backup 备份它。"
            )
        if (database_has_data or files_present) and not self.replace:
            aside = self.data_dir / "backups" / f"before-restore-{self.stamp}"
            raise BackupError(
                f"数据目录 {self.data_dir} 里已经有数据。加 --replace 会先把现有的"
                f"{'数据库、' if database_has_data else ''}素材文件和浏览器环境"
                f"挪到 {aside}（不删除），再恢复。"
            )
        try:
            with tarfile.open(fileobj=file, mode="r|gz") as tar:
                members = (m for m in tar if not m.isdir())
                manifest = self._manifest(tar, next(members, None))
                self.report = RestoreReport(
                    revision=manifest["revision"],
                    version=manifest["version"],
                    created_at=manifest["created_at"],
                )
                member = next(members, None)
                if manifest["secret_key"]["included"]:
                    if member is None or member.name != KEY_MEMBER:
                        raise BackupError("备份里应有服务密钥，却没有找到：备份文件不完整或被改过。")
                    self.key = _read_member(tar, member).strip()
                    member = next(members, None)
                self._check_key(manifest["secret_key"]["id"])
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
                    finish(database_has_data, files_present)
        except (tarfile.TarError, EOFError, zlib.error, gzip.BadGzipFile) as exc:
            raise BackupError(
                f"读取备份文件失败（{exc}）。文件可能不完整（没有下载或复制完）或已损坏。没有改动现有数据。"
            ) from exc
        finally:
            shutil.rmtree(self.staging, ignore_errors=True)
        return self.report

    def _target(self) -> tuple[bool, bool]:
        """Whether the database holds data (any user or workspace, or tables that are not
        ThingPrism's), and whether files are in place."""
        files = any((self.data_dir / "blobs").glob("??/??/*")) or bool(_profiles(self.data_dir))
        if self.sqlite and not self._sqlite_path().exists():
            return False, files
        engine = create_db_engine(self.url)
        try:
            with engine.connect() as connection:
                names = set(inspect(connection).get_table_names())
                if not names:
                    return False, files
                if not {"users", "workspaces"} <= names:
                    return True, files
                used = any(
                    connection.execute(select(literal(1)).select_from(sql_table(name)).limit(1)).first()
                    for name in ("users", "workspaces")
                )
                return used, files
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
            f"{reason}用别的密钥恢复的话，保存的模型和搜索服务 Key、平台授权、代理和邮件密码、"
            "两步验证都打不开，要重新填写。确定要这样恢复，加 --ignore-secret-key。"
        )

    @contextlib.contextmanager
    def _database(self, has_data: bool) -> Iterator[tuple[Connection, Callable[[bool, bool], None]]]:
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

        def finish(database_has_data: bool, files_present: bool) -> None:
            if not self.sqlite:
                connection.commit()
                self._put_files_in_place(files_present)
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
            self._put_files_in_place(files_present)
            work.replace(target)

        try:
            if not self.sqlite and not has_data:
                # A fresh installation (schema, no users): its tables are recreated as the backup's.
                existing = MetaData()
                existing.reflect(connection)
                existing.drop_all(connection)
            yield connection, finish
        finally:
            connection.close()
            engine.dispose()
            if work is not None:
                _remove_sqlite(work)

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
        files = 0
        while member is not None:
            name = member.name
            if not member.isfile():
                raise BackupError(f"备份里有不该有的内容：{name}")
            if name == CONTENTS:
                contents = json.loads(_read_member(tar, member))
                contents["_restored"] = {"rows": rows, "environment_files": files}
                if next(members, None) is not None:
                    raise BackupError("备份文件在 contents.json 之后还有内容：备份文件被改过。")
                return contents
            if match := _TABLE_MEMBER.fullmatch(name):
                table_name = match.group(1)
                if table_name not in specs or table_name in rows:
                    raise BackupError(f"备份里有不该有的内容：{name}")
                rows[table_name] = self._load_table(
                    tar, member, connection, specs[table_name], tables[table_name]
                )
            elif match := _BLOB_MEMBER.fullmatch(name):
                self._stage_blob(tar, member, match.group(3))
            elif name.startswith("environments/"):
                self._stage_environment_file(tar, member)
                files += 1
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
    ) -> int:
        names = [name for name, _ in spec["columns"]]
        kinds = [kind for _, kind in spec["columns"]]
        later: list[dict[str, Any]] = []
        later_columns = spec["self_references"]
        pk = spec["primary_key"]
        if later_columns and len(pk) != 1:
            raise BackupError(f"表 {table.name} 引用自己却没有单列主键，备份格式不支持。")
        stream = tar.extractfile(member)
        if stream is None:
            raise BackupError(f"读不出 {member.name}。")
        count = 0
        batch: list[dict[str, Any]] = []
        for line in stream:  # bytes; a tar stream cannot back a TextIOWrapper (it does not seek)
            values = json.loads(line)
            if len(values) != len(names):
                raise BackupError(f"{member.name} 第 {count + 1} 行的列数不对：备份文件已损坏。")
            row = {name: _decode(kind, value) for name, kind, value in zip(names, kinds, values, strict=True)}
            if later_columns and any(row[c] is not None for c in later_columns):
                # A row may point at a later row of its own table: the links are set once all are in.
                later.append({"_pk": row[pk[0]], **{f"_{c}": row[c] for c in later_columns}})
                row.update(dict.fromkeys(later_columns))
            batch.append(row)
            count += 1
            if len(batch) >= BATCH:
                connection.execute(table.insert(), batch)
                batch = []
        if batch:
            connection.execute(table.insert(), batch)
        if later:
            update = (
                table.update()
                .where(table.c[pk[0]] == bindparam("_pk"))
                .values({c: bindparam(f"_{c}") for c in later_columns})
            )
            for start in range(0, len(later), BATCH):
                connection.execute(update, later[start : start + BATCH])
        self.report.rows += count
        log.debug("Restored %s: %d rows", table.name, count)
        return count

    def _stage_blob(self, tar: tarfile.TarFile, member: tarfile.TarInfo, digest: str) -> None:
        target = self.staging / "blobs" / digest[:2] / digest[2:4] / digest
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        stream = tar.extractfile(member)
        if stream is None:
            raise BackupError(f"读不出 {member.name}。")
        hasher = hashlib.sha256()
        with target.open("wb") as out:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                hasher.update(chunk)
                out.write(chunk)
        if hasher.hexdigest() != digest:
            raise BackupError(f"素材文件 {digest} 的内容和名字对不上：备份文件已损坏。没有改动现有数据。")
        os.chmod(target, 0o600)
        self.report.blobs += 1

    def _stage_environment_file(self, tar: tarfile.TarFile, member: tarfile.TarInfo) -> None:
        path = PurePosixPath(member.name)
        parts = path.parts
        if (
            len(parts) < 3
            or path.is_absolute()
            or "\\" in member.name
            or not _is_uuid(parts[1])
            or any(part in {"", ".", ".."} for part in parts)
        ):
            raise BackupError(f"备份里有不该有的路径：{member.name}")
        target = self.staging.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        stream = tar.extractfile(member)
        if stream is None:
            raise BackupError(f"读不出 {member.name}。")
        with target.open("wb") as out:
            shutil.copyfileobj(stream, out, 1 << 20)
        os.chmod(target, 0o600)

    def _verify(self, contents: dict[str, Any], specs: dict[str, dict[str, Any]]) -> None:
        restored = contents["_restored"]
        if set(restored["rows"]) != set(specs) or restored["rows"] != contents.get("rows"):
            raise BackupError("备份里的数据表和记录的数量不一致：备份文件不完整或已损坏。没有改动现有数据。")
        if self.report.blobs != contents.get("blobs") or restored["environment_files"] != contents.get(
            "environment_files"
        ):
            raise BackupError("备份里的文件和记录的数量不一致：备份文件不完整或已损坏。没有改动现有数据。")
        self.report.missing_blobs = list(contents.get("missing_blobs", []))
        environments = self.staging / "environments"
        self.report.environments = len(list(environments.iterdir())) if environments.is_dir() else 0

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
        if self.report.revision == head:
            return None
        migrate.upgrade(engine, None, build=self.settings.build)
        return head

    def _put_files_in_place(self, files_present: bool) -> None:
        if files_present:
            self._move_aside([self.data_dir / "blobs", self.data_dir / "environments"])
        staged_blobs = self.staging / "blobs"
        if staged_blobs.is_dir():
            blobs = self.data_dir / "blobs"
            for folder in sorted(staged_blobs.glob("??/??")):
                destination = blobs / folder.relative_to(staged_blobs)
                destination.mkdir(parents=True, exist_ok=True, mode=0o700)
                for blob in folder.iterdir():
                    blob.replace(destination / blob.name)
        staged_profiles = self.staging / "environments"
        if staged_profiles.is_dir():
            profiles = self.data_dir / "environments"
            profiles.mkdir(parents=True, exist_ok=True, mode=0o700)
            for profile in sorted(staged_profiles.iterdir()):
                profile.replace(profiles / profile.name)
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
    return stream.read()


def _remove_sqlite(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
