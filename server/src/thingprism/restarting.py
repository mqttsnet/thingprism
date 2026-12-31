"""A restore that is asked for on the page: the server cannot take the database away under itself, so it
writes down what is wanted, ends, and does it at its next start, before anything opens the database.

::

    <data folder>/restore.json         what is wanted; there until it was done or given up
    <data folder>/restore-result.json  how the last one ended, for the page

It may be killed at any moment and is begun anew at the next start: nothing of the present data goes away
before the whole backup has been read into a new file. Then the present database is moved to
``backups/before-restore-<time>/`` and the new one takes its place. So at the next start it shows how far it
came: both files there means that it was finished. When it does not work the second time either, everything
is put back where it was and the server starts with the data it had.

On PostgreSQL the present data is written to ``backups/before-restore-<time>.tar.gz`` and the new data comes
in one transaction, which leaves a mark (``backup.came_in``). With the mark there it is never done again: the
copy would then be of the new data, and the old would be gone.
"""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url

from thingprism import backup
from thingprism.core.config import Settings
from thingprism.integrations.providers.common.files import read_json, write_json

log = logging.getLogger("thingprism.backup")

RESTART = 86
"""The exit code that means "start me again". The desktop shell knows it, too
(``apps/desktop/src-tauri/src/server.rs``); under Docker the restart policy starts it whatever it is."""
WANTED, RESULT = "restore.json", "restore-result.json"
TRIES = 2
SAY_EVERY = 5.0
"""Seconds between lines about the progress. The desktop shell waits for as long as there is news."""

_restart: Callable[[], None] | None = None
_asked = False


def on_restart(work: Callable[[], None] | None) -> None:
    """How this process ends itself, set by whoever runs it. Without it nothing can be restarted."""
    global _restart, _asked
    _restart, _asked = work, False


def can_restart() -> bool:
    return _restart is not None


def restart() -> None:
    global _asked
    if _restart is None:
        raise RuntimeError("nobody said how to restart")
    _asked = True
    _restart()


def asked() -> bool:
    """Whether the process shall end with ``RESTART``."""
    return _asked


# ---------------------------------------------------------------- asking for it


def want(settings: Settings, archive: Path, made_at: datetime) -> None:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    (settings.data_dir / RESULT).unlink(missing_ok=True)
    wanted = {"archive": str(archive), "made_at": made_at.isoformat(), "stamp": stamp, "tries": 0}
    write_json(settings.data_dir / WANTED, wanted, mode=0o600)


def result(settings: Settings) -> dict[str, Any] | None:
    """How the last one ended: ``{"ok", "at", "text", "made_at"}``."""
    found = read_json(settings.data_dir / RESULT)
    return found if isinstance(found, dict) else None


# ---------------------------------------------------------------- doing it


def restore_if_wanted(settings: Settings) -> None:
    """Called at the start, before the data folder is locked and the database is opened. Never raises: a
    server that does not start is worse than a restore that did not work."""
    path = settings.data_dir / WANTED
    if not path.is_file():
        return
    wanted = read_json(path)
    if not isinstance(wanted, dict) or not isinstance(wanted.get("archive"), str):
        path.unlink()
        return
    tries = int(wanted.get("tries") or 0) + 1
    stamp = str(wanted.get("stamp") or "")
    aside = settings.data_dir / "backups" / f"before-restore-{stamp}"
    made_at = str(wanted.get("made_at") or "")
    database = Path(make_url(settings.resolved_database_url).database or "")
    if settings.is_sqlite and (aside / database.name).is_file() and database.is_file():
        log.info("The restore was finished before the server was stopped")
        _finish(settings, ok=True, text="", made_at=made_at)
        return
    there = _came_in(settings, stamp)
    if there is None:
        return
    if there:
        _go_on(settings, Path(wanted["archive"]), stamp, made_at)
        return
    if tries > TRIES:
        _give_up(settings, aside, database, "恢复到一半两次都被中断了，数据没有变，还是原来的。")
        return
    write_json(path, {**wanted, "tries": tries}, mode=0o600)
    log.info("Restoring %s (try %d)", wanted["archive"], tries)
    try:
        report = backup.restore(
            settings,
            Path(wanted["archive"]),
            replace=True,
            stamp=stamp,
            progress=_Teller(),
        )
    except Exception as exc:
        log.exception("the restore did not work")
        there = _came_in(settings, stamp)
        if there is None:
            return
        if there:
            _go_on(settings, Path(wanted["archive"]), stamp, made_at)
            return
        text = str(exc) if isinstance(exc, backup.BackupError) else "恢复时出了意外错误，请看服务的日志。"
        _give_up(settings, aside, database, text)
        return
    log.info("Restored %d rows of %s", report.rows, report.created_at)
    _finish(settings, ok=True, text="", made_at=made_at)


def _came_in(settings: Settings, stamp: str) -> bool | None:
    """``None``: the database does not answer. Nothing can be said then, so it waits for the next start."""
    try:
        return backup.came_in(settings, stamp)
    except Exception:
        log.exception("the database does not answer, so the restore waits for the next start")
        return None


def _go_on(settings: Settings, archive: Path, stamp: str, made_at: str) -> None:
    """PostgreSQL: the data is there, the key may not be. Tried again at every start until it is."""
    try:
        backup.finish(settings, archive, stamp)
    except Exception:
        log.exception("the key of the restored data could not be put in its place")
        text = "数据已经恢复，但是打开其中 API Key 和密码的服务密钥没有写进数据目录。重新启动服务会再试一次。"
        _say(settings, ok=False, text=text, made_at=made_at)
        return
    log.info("The restored data is complete")
    _finish(settings, ok=True, text="", made_at=made_at)


class _Teller:
    """A line now and then, however fast the tables go."""

    def __init__(self) -> None:
        self._said = 0.0

    def __call__(self, line: str) -> None:
        if time.monotonic() - self._said >= SAY_EVERY:
            self._said = time.monotonic()
            log.info("Restoring: %s", line)


def _give_up(settings: Settings, aside: Path, database: Path, text: str) -> None:
    """Back to where it was, if anything was moved: the database, and the key that opens its secrets."""
    if settings.is_sqlite and aside.is_dir() and not database.exists():
        for file in sorted(aside.iterdir()):
            folder = database.parent if file.name.startswith(database.name) else settings.data_dir
            file.replace(folder / file.name)
    log.error("The restore was given up: %s", text)
    _finish(settings, ok=False, text=text, made_at=None)


def _finish(settings: Settings, *, ok: bool, text: str, made_at: str | None) -> None:
    _say(settings, ok=ok, text=text, made_at=made_at)
    (settings.data_dir / WANTED).unlink(missing_ok=True)


def _say(settings: Settings, *, ok: bool, text: str, made_at: str | None) -> None:
    now = datetime.now(UTC).isoformat()
    write_json(
        settings.data_dir / RESULT, {"ok": ok, "at": now, "text": text, "made_at": made_at}, mode=0o600
    )


__all__ = ["RESTART", "asked", "can_restart", "on_restart", "restart", "restore_if_wanted", "result", "want"]
