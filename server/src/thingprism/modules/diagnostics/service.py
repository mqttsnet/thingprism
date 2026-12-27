import io
import json
import os
import platform
import re
import shutil
import uuid
import zipfile
from datetime import datetime
from typing import Any

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from thingprism import __version__
from thingprism.core.config import Settings
from thingprism.core.db import Base, utcnow
from thingprism.core.logbuffer import recent
from thingprism.core.migrate import current_revision, head_revision
from thingprism.core.redact import redact
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import service as devices
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace.service import WorkspaceContext

README = """ThingPrism 诊断包

用途：排查问题时发给维护者。可以用任何解压工具打开，所有文件都是文本。

包含
- summary.json      版本、运行环境、数据库和数据结构版本、影响行为的设置
- workspace.json    本工作区各类数据的条数（不含内容）
- tools.json        你能用的电脑（系统、版本、装了哪些官方工具），各家账号的状态和个数，没能加载的供应商
- logs.txt          服务最近的警告和错误（已去掉网址、邮箱、IP、令牌和密钥）；只有管理这台服务器的人导出时才有

不包含
- Cookie、登录状态和账号自己的目录
- API Key、代理密码、电脑之间的配对密钥、服务密钥
- 账号和电脑的名称、对话内容、成员姓名和邮箱
"""

_ADDRESSES = [
    (re.compile(r"[a-z][a-z0-9+.\-]*://[^\s\"'<>]+", re.IGNORECASE), "<网址>"),
    (re.compile(r"[\w.+\-]+@[\w\-]+(\.[\w\-]+)+"), "<邮箱>"),
    (re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b"), "<IP>"),
    (re.compile(r"(?<![\w/])(/Users|/home)/[^/\s]+"), r"\1/<用户>"),
]


def scrub(text: str) -> str:
    """Remove what may identify a person or let someone in. Secrets go the way they do for the log
    (``core.redact``); here addresses go as well, because the package leaves the house. They go first,
    while an address is still in one piece."""
    for pattern, replacement in _ADDRESSES:
        text = pattern.sub(replacement, text)
    return redact(text)


def export(
    session: Session, ctx: WorkspaceContext, *, settings: Settings, engine: Engine
) -> tuple[str, bytes]:
    """The diagnostics package of this workspace: a file name and the zip's bytes."""
    now = utcnow()
    files = {
        "README.txt": README,
        "summary.json": _json(_summary(settings, engine, now)),
        "workspace.json": _json(_counts(session, ctx.workspace_id)),
        "tools.json": _json(_tools(session, ctx)),
    }
    if identity.runs_the_server(session, ctx.user.id):  # they tell of every workspace on this server
        files["logs.txt"] = "\n".join(scrub(line) for line in recent.lines()) + "\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return f"thingprism-diagnostics-{now:%Y%m%d-%H%M}.zip", buffer.getvalue()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n"


def _summary(settings: Settings, engine: Engine, now: datetime) -> dict[str, Any]:
    url = engine.url.render_as_string(hide_password=False)
    disk: dict[str, float] | None = None
    try:
        usage = shutil.disk_usage(settings.data_dir)
        disk = {"total_gb": round(usage.total / 2**30, 1), "free_gb": round(usage.free / 2**30, 1)}
    except OSError:
        pass
    return {
        "generated_at": now.isoformat(),
        "version": __version__,
        "commit": settings.commit,
        "python": platform.python_version(),
        "os": platform.platform(terse=True),
        "machine": platform.machine(),
        "cpus": os.cpu_count(),
        "database": engine.dialect.name,
        "schema_revision": current_revision(engine),
        "schema_head": head_revision(url),
        "data_disk": disk,
        "settings": {
            "embedded_runner": settings.embedded_runner,
            "auto_migrate": settings.auto_migrate,
            "cookie_secure": settings.cookie_secure,
            "session_days": settings.session_days,
            "secret_key_from": "environment"
            if settings.secret_key
            else "file"
            if settings.secret_key_file
            else "data volume",
        },
    }


def _tools(session: Session, ctx: WorkspaceContext) -> dict[str, Any]:
    """The official tools as far as they explain a problem. No names: a computer is its position here."""
    return {
        "computers": [
            {
                "kind": d.kind,
                "online": d.online,
                "os": d.os,
                "version": d.version,
                "tools": [
                    t.model_dump(mode="json", include={"provider", "mode", "version"}) for t in d.tools
                ],
            }
            for d in devices.listing(session, ctx)
            if d.mine
        ],
        "accounts": accounts.statuses(session, ctx.workspace_id),
        "providers": [p.id for p in registry.all()],
        "providers_not_loaded": registry.problems(),
    }


def _counts(session: Session, workspace_id: uuid.UUID) -> dict[str, int]:
    """Rows per table that belongs to a workspace. New modules are counted without changes here."""
    counts: dict[str, int] = {}
    for table in Base.metadata.sorted_tables:
        if "workspace_id" in table.c:
            counts[table.name] = (
                session.scalar(
                    select(func.count()).select_from(table).where(table.c.workspace_id == workspace_id)
                )
                or 0
            )
    return dict(sorted(counts.items()))
