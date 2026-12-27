"""Reading the log: the list, one action from beginning to end, what is new, and a package to send."""

import io
import json
import uuid
import zipfile
from collections.abc import Collection
from datetime import timedelta
from pathlib import Path

from sqlalchemy import ColumnElement, String, cast, delete, or_, select
from sqlalchemy.orm import Session

from thingprism import __version__
from thingprism.core.db import utcnow
from thingprism.core.errors import Forbidden
from thingprism.core.redact import redact
from thingprism.core.trace import LogArea, LogLevel
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace.service import WorkspaceContext

from . import files
from .keeper import DEFAULTS
from .models import LogEventRow, LogRef, LogSettings
from .schemas import LogEventOut, LogPage, LogSettingsIO

DETAILED_FOR = timedelta(hours=24)
TRACE_MAX = 1000
EXPORT_EVENTS = 5000
EXPORT_LOG_BYTES = 5 * 1024 * 1024
AND_WORSE: dict[LogLevel, list[str]] = {
    "info": ["info", "warn", "error"],
    "warn": ["warn", "error"],
    "error": ["error"],
}

EXPORT_README = """ThingPrism 日志

用途：排查问题时发给维护者。

- events.jsonl   这个工作区的运行日志，每行一条，最新的在前
- technical/     程序自己的日志；它属于整台服务器，只有管理这台服务器的人导出时才有

密钥、令牌、Cookie、代理密码、验证码都已经去掉，邮箱只留开头两个字母。对话内容从来不会写进日志。
"""


def _visible(ctx: WorkspaceContext, hidden: Collection[uuid.UUID]) -> list[ColumnElement[bool]]:
    """This workspace's events, without those about computers the member may not look into."""
    conditions: list[ColumnElement[bool]] = [LogEventRow.workspace_id == ctx.workspace_id]
    if hidden:
        about = select(LogRef.event_id).where(LogRef.ref_id.in_(hidden))
        conditions.append(LogEventRow.id.not_in(about))
    return conditions


def list_events(
    session: Session,
    ctx: WorkspaceContext,
    *,
    hidden: Collection[uuid.UUID],
    level: LogLevel = "info",
    area: LogArea | None = None,
    ref: uuid.UUID | None = None,
    query: str = "",
    before: uuid.UUID | None = None,
    limit: int = 50,
) -> LogPage:
    """Newest first. ``level``: this one and worse. ``ref``: about one account, pool, window, proxy…"""
    chosen = select(LogEventRow).where(*_visible(ctx, hidden), LogEventRow.level.in_(AND_WORSE[level]))
    if area is not None:
        chosen = chosen.where(LogEventRow.area == area)
    if ref is not None:
        chosen = chosen.where(LogEventRow.id.in_(select(LogRef.event_id).where(LogRef.ref_id == ref)))
    if query:
        pattern = f"%{_escape(query)}%"
        chosen = chosen.where(
            or_(
                LogEventRow.trace_id == query,
                LogEventRow.text.ilike(pattern, escape="\\"),
                LogEventRow.code.ilike(pattern, escape="\\"),
                cast(LogEventRow.reason, String).ilike(pattern, escape="\\"),
            )
        )
    if before is not None:
        chosen = chosen.where(LogEventRow.id < before)
    rows = list(session.scalars(chosen.order_by(LogEventRow.id.desc()).limit(limit + 1)))
    page = rows[:limit]
    return LogPage(items=[out(r) for r in page], before=page[-1].id if len(rows) > limit else None)


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def read_trace(
    session: Session, ctx: WorkspaceContext, trace_id: str, *, hidden: Collection[uuid.UUID]
) -> list[LogEventOut]:
    """Everything of one action, in the order it happened."""
    rows = session.scalars(
        select(LogEventRow)
        .where(*_visible(ctx, hidden), LogEventRow.trace_id == trace_id)
        .order_by(LogEventRow.at, LogEventRow.id)
        .limit(TRACE_MAX)
    )
    return [out(r) for r in rows]


def newest_id(session: Session, workspace_id: uuid.UUID) -> uuid.UUID | None:
    return session.scalar(
        select(LogEventRow.id)
        .where(LogEventRow.workspace_id == workspace_id)
        .order_by(LogEventRow.id.desc())
        .limit(1)
    )


def after(
    session: Session, ctx: WorkspaceContext, last: uuid.UUID | None, *, hidden: Collection[uuid.UUID]
) -> list[LogEventOut]:
    """What has come in since ``last``, oldest first (for the live stream)."""
    chosen = select(LogEventRow).where(*_visible(ctx, hidden))
    if last is not None:
        chosen = chosen.where(LogEventRow.id > last)
    return [out(r) for r in session.scalars(chosen.order_by(LogEventRow.id).limit(200))]


def out(row: LogEventRow) -> LogEventOut:
    return LogEventOut(
        id=row.id,
        at=row.at,
        trace_id=row.trace_id,
        level=row.level,  # type: ignore[arg-type]
        area=row.area,  # type: ignore[arg-type]
        code=row.code,
        text=row.text,
        params=row.params,
        step=row.step,
        state=row.state,  # type: ignore[arg-type]
        reason=row.reason,
        duration_ms=row.duration_ms,
        refs=row.refs,
        detail=row.detail,
        hint=row.hint,
        action=row.action,
        count=row.count,
    )


def clear(session: Session, ctx: WorkspaceContext) -> None:
    """Forget the workspace's events. The record of who did what (操作记录) is not touched."""
    session.execute(delete(LogEventRow).where(LogEventRow.workspace_id == ctx.workspace_id))


# ---------------------------------------------------------------- settings


def get_settings(session: Session, ctx: WorkspaceContext) -> LogSettingsIO:
    row = session.get(LogSettings, ctx.workspace_id)
    if row is None:
        return DEFAULTS
    on = row.detailed_until is not None and row.detailed_until > utcnow()
    return LogSettingsIO(keep_days=row.keep_days, technical="detailed" if on else "normal")


def save_settings(session: Session, ctx: WorkspaceContext, data: LogSettingsIO) -> LogSettingsIO:
    row = session.get(LogSettings, ctx.workspace_id)
    if row is None:
        row = LogSettings(workspace_id=ctx.workspace_id, keep_days=data.keep_days)
        session.add(row)
    now = utcnow()
    on = data.technical == "detailed"
    changed = data.technical != get_settings(session, ctx).technical
    if changed and not identity.runs_the_server(session, ctx.user.id):
        raise Forbidden(
            "程序自己的日志属于整台服务器，只有管理这台服务器的人能改", code="technical_log_not_yours"
        )
    row.keep_days = data.keep_days
    if not on:
        row.detailed_until = None
    elif row.detailed_until is None or row.detailed_until <= now:
        row.detailed_until = now + DETAILED_FOR
    row.updated_at = now
    session.flush()
    files.set_detailed(on)
    return get_settings(session, ctx)


# ---------------------------------------------------------------- a package to send


def export(
    session: Session, ctx: WorkspaceContext, data_dir: Path, *, hidden: Collection[uuid.UUID]
) -> tuple[str, bytes]:
    """A zip for whoever helps. Everything in it was redacted when it was written; it goes through
    redaction once more, because this is where it leaves the computer. The programs' own log tells of every
    workspace here, so it goes along only for whoever runs the server."""
    now = utcnow()
    rows = session.scalars(
        select(LogEventRow).where(*_visible(ctx, hidden)).order_by(LogEventRow.id.desc()).limit(EXPORT_EVENTS)
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        made = now.isoformat(timespec="seconds")
        archive.writestr("README.txt", f"{EXPORT_README}\nThingPrism {__version__} · {made}\n")
        archive.writestr("events.jsonl", "".join(_again(out(r).model_dump_json()) for r in rows))
        for path in files.newest(data_dir) if identity.runs_the_server(session, ctx.user.id) else ():
            archive.writestr(f"technical/{path.name}", "".join(_again(line) for line in _tail(path)))
    return f"thingprism-logs-{now:%Y%m%d-%H%M}.zip", buffer.getvalue()


def _tail(path: Path) -> list[str]:
    with path.open("rb") as file:
        size = file.seek(0, 2)
        file.seek(max(0, size - EXPORT_LOG_BYTES))
        lines = file.read().decode("utf-8", "replace").splitlines()
    return lines if size <= EXPORT_LOG_BYTES else lines[1:]


def _again(line: str) -> str:
    """One line of JSON, redacted value by value so that it stays JSON."""
    try:
        data = json.loads(line)
    except ValueError:
        return redact(line) + "\n"
    return json.dumps(_clean(data), ensure_ascii=False) + "\n"


def _clean(value: object) -> object:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value
