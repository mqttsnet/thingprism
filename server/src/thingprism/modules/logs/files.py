"""The technical log: what the programs say to themselves, for whoever looks into a problem.

One file per process under ``<data>/logs/``, one JSON object per line, redacted like everything else.
Files are small and few: at most 50 MB per process, and nothing older than a week.
"""

import itertools
import json
import logging
import time
import traceback
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from thingprism.core.redact import redact
from thingprism.core.trace import current_trace_id

from .schemas import TechnicalLine, TechnicalPage

FOLDER = "logs"
FILE_BYTES = 10 * 1024 * 1024
FILES = 5
KEEP_SECONDS = 7 * 24 * 3600
READ_BYTES = 2 * 1024 * 1024
"""How far back in each file one page looks for matching lines."""
QUIET = ("sqlalchemy", "httpx2", "httpcore2", "alembic", "asyncio", "watchfiles")
"""Libraries that say too much; their warnings are kept."""


class JsonLines(logging.Formatter):
    """``n`` tells lines of the same moment apart and in order. It goes on from the clock at the start, so
    it also grows from one run of the program to the next."""

    def __init__(self) -> None:
        super().__init__()
        self._count = itertools.count(time.time_ns())

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="microseconds"),
            "n": next(self._count),
            "level": record.levelname.lower(),
            "logger": record.name,
            "text": redact(record.getMessage()),
        }
        trace_id = getattr(record, "trace_id", None) or current_trace_id()
        if trace_id:
            line["trace_id"] = trace_id
        if record.exc_info and record.exc_info[1] is not None:
            # Without the values of local variables: those may hold anything.
            line["error"] = redact("".join(traceback.format_exception(record.exc_info[1])))
        return json.dumps(line, ensure_ascii=False)


def install(data_dir: Path, process: str) -> logging.Handler:
    """Write this process's log to its file. Returns the handler, for ``remove`` at the end."""
    folder = data_dir / FOLDER
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    handler = RotatingFileHandler(
        folder / f"{process}.jsonl", maxBytes=FILE_BYTES, backupCount=FILES - 1, encoding="utf-8", delay=True
    )
    handler.setFormatter(JsonLines())
    root = logging.getLogger()
    root.addHandler(handler)
    if root.level == logging.NOTSET or root.level > logging.INFO:
        root.setLevel(logging.INFO)
    for name in QUIET:
        logging.getLogger(name).setLevel(logging.WARNING)
    return handler


def remove(handler: logging.Handler) -> None:
    logging.getLogger().removeHandler(handler)
    handler.close()


def set_detailed(on: bool) -> None:
    logging.getLogger("thingprism").setLevel(logging.DEBUG if on else logging.NOTSET)


def prune(data_dir: Path) -> None:
    """Forget what is older than a week, but not the file this process writes to: after a quiet week, or when
    the clock jumps, its lines would go into a deleted file until the next start."""
    oldest = time.time() - KEEP_SECONDS
    handlers = [h for h in logging.getLogger().handlers if isinstance(h, logging.FileHandler)]
    ours = {Path(h.baseFilename).resolve() for h in handlers}
    for path in (data_dir / FOLDER).glob("*.jsonl*"):
        if path.resolve() not in ours and path.stat().st_mtime < oldest:
            path.unlink(missing_ok=True)


def newest(data_dir: Path, process: str | None = None) -> list[Path]:
    """The log files, last written first."""
    pattern = f"{process}.jsonl*" if process else "*.jsonl*"
    return sorted((data_dir / FOLDER).glob(pattern), key=lambda p: (-p.stat().st_mtime, p.name))


Place = tuple[str, str, int]
"""Where a line stands among all others: its time, the process, its number there. The page's cursor."""


def read(data_dir: Path, *, process: str | None, query: str, before: str | None, limit: int) -> TechnicalPage:
    """Lines containing ``query``, newest first. ``before``: the cursor of the page before this one."""
    wanted = query.casefold()
    end = _place(before) if before else None
    found: list[tuple[Place, TechnicalLine]] = []
    for path in newest(data_dir, process):
        for number, text in enumerate(_tail(path)):
            entry = _parse(text, path.name.partition(".")[0], number)
            if entry is None or (end is not None and entry[0] >= end):
                continue
            line = entry[1]
            if wanted and wanted not in f"{line.text} {line.logger} {line.trace_id}".casefold():
                continue
            found.append(entry)
    found.sort(key=lambda e: e[0], reverse=True)
    page = found[:limit]
    more = len(found) > limit
    return TechnicalPage(lines=[line for _, line in page], before=_cursor(page[-1][0]) if more else None)


def _cursor(place: Place) -> str:
    return "~".join(map(str, place))


def _place(cursor: str) -> Place | None:
    parts = cursor.split("~")
    return (parts[0], parts[1], int(parts[2])) if len(parts) == 3 and parts[2].isdigit() else None


def _tail(path: Path) -> list[str]:
    with path.open("rb") as file:
        size = file.seek(0, 2)
        file.seek(max(0, size - READ_BYTES))
        lines = file.read().decode("utf-8", "replace").splitlines()
    return lines if size <= READ_BYTES else lines[1:]


def _parse(text: str, process: str, number: int) -> tuple[Place, TechnicalLine] | None:
    try:
        data = json.loads(text)
        at = datetime.fromisoformat(data["at"])
        place = (at.astimezone(UTC).isoformat(timespec="microseconds"), process, int(data.get("n", number)))
        said, error = str(data.get("text", "")), data.get("error")
        return place, TechnicalLine(
            at=at,
            level=str(data.get("level", "")),
            process=process,
            logger=str(data.get("logger", "")),
            text=f"{said}\n{error}" if error else said,
            trace_id=data.get("trace_id"),
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        return None  # a line cut off by a crash
