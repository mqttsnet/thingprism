"""The backups of this installation as files in a folder::

    <data folder>/backups/
        daily/thingprism-<time>-<schema>.tar.gz      made by itself; the last two weeks
        thingprism-<time>-<schema>.tar.gz            made by hand, here or on the command line
        uploaded/<time>.tar.gz, .tpb                 brought from elsewhere
        <time>-<schema>.sqlite3                      made by an upgrade, in SQLite's own format
        <time>-<schema>.tar.gz                       made by an upgrade on PostgreSQL
        before-restore-<time>/                       the data a restore has moved aside

A new one is read from its beginning to its end before it counts, and only then older ones go.
"""

import contextlib
import logging
import os
import re
import shutil
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from thingprism import backup, restarting
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine, utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.core.schemas import Reason
from thingprism.integrations.bundle import BundleError, stream
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import UserOut

from .models import BackupState, EarlierVersionTold
from .reasons import reason
from .schemas import (
    BackupContents,
    BackupItem,
    BackupKind,
    BackupsOut,
    BackupSuperadmin,
    BackupUpload,
    EarlierVersion,
    LastRestore,
)

log = logging.getLogger("thingprism.backup")

AT = time(3, 30)
KEEP = timedelta(days=14)
ROOM = 3
"""Times the size of the database: the snapshot, the rows written out, and some air."""
AGAIN = timedelta(hours=1)
"""After a try that did not work."""
KEEP_UPLOADS = timedelta(days=2)
_NAME = re.compile(r"thingprism-(\d{8}T\d{6}Z)-[0-9a-z]{1,32}\.tar\.gz")
_UPLOAD = re.compile(r"(\d{8}T\d{6}Z)\.(tar\.gz|tpb)")
_BY_UPGRADE = re.compile(r"(\d{8}T\d{6}Z)-[0-9a-z]{1,32}\.(sqlite3|tar\.gz)")
_one_at_a_time = threading.Lock()


class BackupNotFound(NotFound):
    code = "backup_gone"


# ---------------------------------------------------------------- the list


def folder(settings: Settings) -> Path:
    return settings.data_dir / "backups"


def _places(settings: Settings) -> tuple[tuple[BackupKind, Path, re.Pattern[str]], ...]:
    here = folder(settings)
    return (
        ("daily", here / "daily", _NAME),
        ("manual", here, _NAME),
        ("uploaded", here / "uploaded", _UPLOAD),
        ("before_upgrade", here, _BY_UPGRADE),
    )


def _files(settings: Settings) -> Iterator[tuple[BackupItem, Path]]:
    for kind, place, pattern in _places(settings):
        with contextlib.suppress(OSError):
            for path in place.iterdir():
                match = pattern.fullmatch(path.name)
                if match is None or not path.is_file() or path.is_symlink():
                    continue
                at = datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
                yield BackupItem(name=path.name, kind=kind, at=at, size=path.stat().st_size), path


def _find(settings: Settings, name: str) -> tuple[BackupItem, Path]:
    """By its name in the list: what a request says never becomes a path."""
    for item, path in _files(settings):
        if item.name == name:
            return item, path
    raise BackupNotFound("这个备份不在了")


def show(session: Session, settings: Settings) -> BackupsOut:
    state = _state(session)
    problem = _why_not_here(settings)
    last = restarting.result(settings)
    return BackupsOut(
        automatic=state.automatic,
        hour=f"{AT:%H:%M}",
        keep_days=KEEP.days,
        folder=str(folder(settings)),
        items=sorted((item for item, _ in _files(settings)), key=lambda i: i.at, reverse=True),
        problem=state.problem,
        can_restore=problem is None,
        restore_problem=problem,
        restore_by_command=_by_command(settings),
        last_restore=LastRestore.model_validate(last) if last else None,
    )


def _by_command(settings: Settings) -> list[str]:
    """How somebody restores on the server itself, line by line; ``{file}`` is the backup. The page cannot
    do it on PostgreSQL: the server would have to take its own tables away while it runs."""
    if settings.is_sqlite:
        return []
    restore = "thingprism restore --replace {file}"
    if settings.deployment != "docker":
        return [restore]
    compose = "docker compose -f compose.team.yaml"
    return [f"{compose} stop thingprism", f"{compose} run --rm thingprism {restore}", f"{compose} up -d"]


def _why_not_here(settings: Settings) -> Reason | None:
    """Both SQLite and PostgreSQL can restore from the page whenever the runner can restart the server
    so ``restarting.restore_if_wanted`` runs before anything opens the database."""
    return None if restarting.can_restart() else reason("restore_cannot_restart")


def _state(session: Session) -> BackupState:
    row = session.get(BackupState, 1)
    if row is None:
        row = BackupState(id=1, automatic=True)
        session.add(row)
        session.flush()
    return row


def set_automatic(session: Session, settings: Settings, actor: UserOut, automatic: bool) -> BackupsOut:
    row = _state(session)
    if row.automatic != automatic:
        row.automatic = automatic
        _record(session, "system.backup_settings", actor, automatic=automatic)
        session.flush()
    return show(session, settings)


def _record(session: Session, action: str, actor: UserOut, **details: str | int | bool) -> None:
    audit.record_security(
        session,
        action,
        user_id=actor.id,
        email=actor.email,
        actor_id=actor.id,
        actor_name=actor.display_name,
        details=details,
    )


# ---------------------------------------------------------------- making one


def make(settings: Settings, engine: Engine, *, daily: bool = False) -> BackupItem:
    """Write a backup and read it again. Raises ``AppError`` with the reason; then nothing is left of it,
    and every earlier one is still there."""
    if not _one_at_a_time.acquire(blocking=False):
        raise Conflict.because(reason("backup_running"))
    try:
        place = folder(settings) / "daily" if daily else folder(settings)
        place.mkdir(parents=True, exist_ok=True, mode=0o700)
        _check_room(place, engine)
        name = backup.default_name(_revision(engine, settings))
        path = place / name
        try:
            backup.create(settings, path)
            backup.inspect_archive(path)
        except (backup.BackupError, OSError) as exc:
            path.unlink(missing_ok=True)
            log.exception("the backup did not work")
            raise AppError.because(reason("backup_failed", why=str(exc)[:200])) from exc
        return _find(settings, name)[0]
    finally:
        _one_at_a_time.release()


def _revision(engine: Engine, settings: Settings) -> str:
    from thingprism.core.migrate import current_revision

    return current_revision(engine) or "empty"


def _check_room(place: Path, engine: Engine) -> None:
    needed = backup.database_size(engine) * ROOM
    free = shutil.disk_usage(place).free
    if free < needed:
        megabytes = 1024 * 1024
        raise AppError.because(
            reason("backup_no_room", needed=-(-needed // megabytes), free=free // megabytes)
        )


def make_by_hand(session: Session, settings: Settings, engine: Engine, actor: UserOut) -> BackupItem:
    item = make(settings, engine)
    _state(session).problem = None
    _record(session, "system.backup_made", actor, name=item.name)
    return item


def due(session: Session, settings: Settings, now: datetime) -> bool:
    """Whether today's is still missing: from half past three on, or from the first start after it."""
    row = _state(session)
    if not row.automatic or (row.problem and row.tried_at and now - row.tried_at < AGAIN):
        return False
    here = now.astimezone()
    since = datetime.combine(here.date(), AT, here.tzinfo)
    if here < since:
        since -= timedelta(days=1)
    newest = max((i.at for i, _ in _files(settings) if i.kind == "daily"), default=None)
    return newest is None or newest < since


def try_daily(settings: Settings, engine: Engine, now: datetime) -> Reason | None:
    """Make today's. Returns why it did not work, for the page."""
    try:
        item = make(settings, engine, daily=True)
    except AppError as exc:
        log.warning("no backup today: %s", exc.message)
        return Reason(code=exc.code, text=exc.message, params=exc.params)
    log.info("backed up to %s (%d bytes)", item.name, item.size)
    tidy(settings, now)
    return None


def remember(session: Session, now: datetime, problem: Reason | None) -> None:
    row = _state(session)
    row.tried_at, row.problem = now, problem


def tidy(settings: Settings, now: datetime) -> None:
    """Daily ones of more than two weeks ago go, and what was brought here for a restore. The newest daily
    one stays whatever its age: a switched-off computer must not come back to none."""
    files = list(_files(settings))
    newest = max((i.at for i, _ in files if i.kind == "daily"), default=now)
    for item, path in files:
        old = (item.kind == "daily" and item.at < now - KEEP and item.at != newest) or (
            item.kind == "uploaded" and item.at < now - KEEP_UPLOADS
        )
        if old:
            path.unlink(missing_ok=True)


def delete(session: Session, settings: Settings, actor: UserOut, name: str) -> None:
    item, path = _find(settings, name)
    path.unlink()
    _record(session, "system.backup_deleted", actor, name=item.name)


# ---------------------------------------------------------------- looking into one, and bringing one


def look_into(session: Session, settings: Settings, name: str) -> BackupContents:
    item, path = _find(settings, name)
    if item.kind == "before_upgrade" or path.name.endswith(stream.SUFFIX):
        raise Conflict.because(reason("backup_not_readable"))
    try:
        found = backup.inspect_archive(path)
    except backup.BackupError as exc:
        raise AppError.because(reason("backup_unreadable", why=str(exc)[:200])) from None
    if found.revision < backup.CLEARED_BY:
        # Restored here it would be upgraded at once, which removes what somebody wants back.
        raise Conflict.because(reason("backup_before_the_hub"))
    now = identity.users_by_id(session, identity.superadmin_ids(session)).values()
    here = {(str(u.id), u.email) for u in now}
    rows = found.rows
    return BackupContents(
        name=item.name,
        made_at=found.created_at,
        version=found.version,
        users=rows.get("users", 0),
        workspaces=rows.get("workspaces", 0),
        accounts=rows.get("accounts", 0),
        proxies=rows.get("proxies", 0),
        superadmins=[
            BackupSuperadmin(
                email=a.email, since=datetime.fromisoformat(a.since), here=(a.id, a.email) in here
            )
            for a in found.superadmins
        ],
    )


def new_upload(settings: Settings) -> tuple[Path, BinaryIO]:
    """A file to write what arrives into. The request ends it with ``uploaded``."""
    place = folder(settings) / "uploaded"
    place.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = place / ".arriving"
    return path, os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb")


def uploaded(settings: Settings, path: Path) -> BackupUpload:
    with path.open("rb") as file:
        start = file.read(8)
    locked = start == stream.MAGIC
    if not locked and start[:2] != b"\x1f\x8b":
        path.unlink()
        raise AppError.because(reason("backup_not_ours"))
    name = f"{utcnow():%Y%m%dT%H%M%SZ}{stream.SUFFIX if locked else '.tar.gz'}"
    path.replace(path.with_name(name))
    return BackupUpload(name=name, locked=locked)


def unlock(settings: Settings, name: str, password: str) -> BackupUpload:
    """Open a locked one that was brought here. The archive in it then stands beside the other backups."""
    _, path = _find(settings, name)
    if not name.endswith(stream.SUFFIX):
        return BackupUpload(name=name, locked=False)
    opened, out = new_upload(settings)
    try:
        with path.open("rb") as source, out:
            stream.unlock(source, out, password)
    except BundleError as exc:
        opened.unlink(missing_ok=True)
        raise AppError.because(exc.reason) from None
    path.unlink()
    target = path.with_name(name.removesuffix(stream.SUFFIX) + ".tar.gz")
    opened.replace(target)
    return BackupUpload(name=target.name, locked=False)


# ---------------------------------------------------------------- taking one away, putting one back


def take_away(
    session: Session, settings: Settings, actor: UserOut, name: str, my_password: str, password: str
) -> tuple[str, Iterator[bytes]]:
    """The file's name, and the file, locked while it is read. A wrong password is said before that."""
    identity.confirm_password(session, actor.id, my_password)
    item, path = _find(settings, name)
    if item.kind == "before_upgrade" or name.endswith(stream.SUFFIX):
        raise Conflict.because(reason("backup_not_readable"))
    pieces = _locked(path, password)
    try:
        first = next(pieces)
    except BundleError as exc:
        raise AppError.because(exc.reason) from None
    _record(session, "system.backup_downloaded", actor, name=name)

    def whole() -> Iterator[bytes]:
        yield first
        yield from pieces

    return name.removesuffix(".tar.gz") + stream.SUFFIX, whole()


def _locked(path: Path, password: str) -> Iterator[bytes]:
    with path.open("rb") as source:
        yield from stream.lock(source, password)


def put_back(
    session: Session, settings: Settings, actor: UserOut, name: str, my_password: str
) -> tuple[Path, datetime]:
    """Whether it can be restored, as far as that can be told now. Returns the file and when it was made;
    the caller writes down that it is wanted and restarts the server."""
    identity.confirm_password(session, actor.id, my_password)
    if (problem := _why_not_here(settings)) is not None:
        raise Conflict.because(problem)
    found = look_into(session, settings, name)
    _, path = _find(settings, name)
    _check_versions(settings, path)
    engine = create_db_engine(settings.resolved_database_url)
    try:
        _check_room(folder(settings), engine)
    finally:
        engine.dispose()
    _record(session, "system.backup_restored", actor, name=name)
    return path, found.made_at


def _check_versions(settings: Settings, path: Path) -> None:
    """What a restore would refuse is said now, while the page is still there."""
    try:
        backup.check_restorable(settings, path)
    except backup.BackupError as exc:
        raise Conflict.because(reason("backup_unreadable", why=str(exc)[:200])) from None


# ---------------------------------------------------------------- from 0.0.x, another product


def _of_earlier_version(settings: Settings) -> tuple[BackupItem, Path] | None:
    """The copy the upgrade from 0.0.x left. The first tries may have left one each; the newest counts."""
    found = [
        (item, path)
        for item, path in _files(settings)
        if item.kind == "before_upgrade" and item.name.split("-")[1].split(".")[0] < backup.CLEARED_BY
    ]
    return max(found, key=lambda one: one[0].at, default=None)


def earlier_version(session: Session, settings: Settings, user: UserOut) -> EarlierVersion | None:
    """For an administrator who knew this installation before and has not been told yet."""
    found = _of_earlier_version(settings)
    if found is None or identity.member_since(session, user.id) > found[0].at:
        return None
    told = session.get(EarlierVersionTold, user.id)
    if told is not None and told.backup == found[0].name:
        return None
    return EarlierVersion(
        upgraded_at=found[0].at, backup=str(found[1].absolute()), deployment=settings.deployment
    )


def earlier_version_told(session: Session, settings: Settings, user: UserOut) -> None:
    found = _of_earlier_version(settings)
    if found is None:
        return
    row = session.get(EarlierVersionTold, user.id)
    if row is None:
        session.add(EarlierVersionTold(user_id=user.id, backup=found[0].name))
    else:
        row.backup, row.at = found[0].name, utcnow()
