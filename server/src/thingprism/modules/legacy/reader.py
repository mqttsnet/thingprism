"""Reading the old app's data folder, without changing it.

Layout: ``studio.sqlite3`` holds ``records(kind, id, data)`` with JSON data for ``accounts``,
``assets``, ``drafts`` and ``jobs``; files are ``media/<asset id><extension>``. The old app
repaired some records when it started; the same repairs are applied here in memory only.
"""

import json
import os
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from thingprism.core.errors import AppError

KINDS = ("assets", "accounts", "drafts", "jobs")
_ASSET_ID = re.compile(r"[a-f0-9]{32}")

Record = dict[str, Any]


class LegacyError(AppError):
    code = "legacy_unreadable"


@dataclass
class LegacyData:
    root: Path
    records: dict[str, list[Record]] = field(default_factory=dict)
    unreadable: int = 0
    """Records whose JSON could not be read."""
    left_behind: dict[str, int] = field(default_factory=dict)
    """What exists in the old folder but is not imported, by label."""
    running: bool = False
    """The old app is still open on this folder."""

    def media_path(self, asset: Record) -> Path | None:
        asset_id = str(asset.get("id", ""))
        if not _ASSET_ID.fullmatch(asset_id):
            return None
        return self.root / "media" / (asset_id + Path(str(asset.get("name", ""))).suffix.lower())


def default_dir() -> Path:
    """Where the old app kept its data unless it was started with another folder."""
    if os.environ.get("STUDIO_DATA_DIR"):
        return Path(os.environ["STUDIO_DATA_DIR"]).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ContentStudio"
    return Path.home() / ".local" / "share" / "content-studio"


def read(root: Path) -> LegacyData:
    root = root.expanduser().resolve()
    database = root / "studio.sqlite3"
    if not database.is_file():
        raise LegacyError(f"{root} 里没有找到旧版的数据文件 studio.sqlite3")
    data = LegacyData(root=root, records={kind: [] for kind in KINDS})
    try:
        conn = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
        try:
            rows = conn.execute("SELECT kind, data FROM records ORDER BY rowid").fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise LegacyError(f"旧版数据文件读不出来：{exc}") from exc
    for kind, raw in rows:
        if kind not in data.records:
            continue
        try:
            record = json.loads(raw)
        except (TypeError, ValueError):
            data.unreadable += 1
            continue
        if isinstance(record, dict) and record.get("id"):
            data.records[kind].append(record)
        else:
            data.unreadable += 1
    for job in data.records["jobs"]:
        _repair_job(job)
    data.left_behind = _left_behind(root)
    data.running = _in_use(root / ".server.lock")
    return data


def _in_use(lock: Path) -> bool:
    """The old app holds an exclusive lock on this file while it runs; the file stays afterwards."""
    if sys.platform == "win32" or not lock.is_file():
        return False
    import fcntl

    with lock.open("rb") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(file, fcntl.LOCK_UN)
    return False


def _repair_job(job: Record) -> None:
    """What the old app did on start: an interrupted job waits for a person to check the platform."""
    status = job.get("status")
    if "submissionPhase" not in job:
        uncertain = status in {"running", "awaiting_confirmation"} or (
            status in {"cancelled", "queued"} and int(job.get("attempts") or 0) > 0
        )
        job["submissionPhase"] = "unknown" if uncertain else "ready"
        if status == "queued" and uncertain:
            job["status"] = "awaiting_confirmation"
            job["message"] = "旧版重试任务已有执行记录，请先核对平台作品列表。"
    if job.get("status") == "running":
        if job["submissionPhase"] == "ready":
            job["submissionPhase"] = "unknown"
        job["status"] = "awaiting_confirmation"
        job["message"] = "旧版执行时被关闭，请检查平台内容管理中的实际结果。"


def _count_rows(path: Path, table: str) -> int:
    if not path.is_file():
        return 0
    try:
        conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        try:
            return int(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # noqa: S608
        finally:
            conn.close()
    except sqlite3.Error:
        return 0


def _left_behind(root: Path) -> dict[str, int]:
    profiles = root / "browser-profiles"
    found = {
        "账号登录状态（浏览器资料）": sum(1 for p in profiles.iterdir() if p.is_dir())
        if profiles.is_dir()
        else 0,
        "AI 对话": _count_rows(root / "assistant.sqlite3", "chats"),
        "AI 模型设置（含 API Key）": _count_rows(root / "ai-models.sqlite3", "models"),
    }
    return {label: n for label, n in found.items() if n}
