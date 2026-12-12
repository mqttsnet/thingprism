"""What every capability is made of: its declaration (``Tool``), the context a call runs in, argument
parsing, and the small helpers the domain files share.

A capability declares the permission a member must hold, a key of the workspace permission catalogue
(``workspace.service.permission``). Which roles may call it and which workspace feature it needs both
come from that key, so a capability can never be offered more widely than the pages allow. Its risk
level, which decides whether a call waits for a member, is the permission's too, unless the
capability declares a lower one (``lower_risk``): listing execution nodes reads, though the permission
it needs (``accounts.use``) also covers changes.
"""

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.integrations.llm.tools import ToolSpec
from thingprism.integrations.web import Outbound
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import FEATURE_LABELS, ROLE_LABELS, Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext

from ..schemas import Risk

MAX_TEXT = 6_000
"""Longest text a tool hands back (a work's body, a source); the rest is cut."""
MAX_PUBLISH_TARGETS = 20
"""Accounts one agent task may publish to, over all its calls."""

RISK_RANK = {"read": 0, "write": 1, "publish": 2, "admin": 3}
"""Risk levels of the permission catalogue, least first. A tool's level is one of the first three."""


@dataclass
class Budget:
    """What an agent task has used so far (``None`` outside a task)."""

    published: int = 0


@dataclass
class ToolContext:
    session: Session
    ctx: WorkspaceContext
    box: SecretBox
    outbound: Outbound
    embedded: bool
    """This server runs the built-in runner (personal mode)."""
    timezone: str = "Asia/Shanghai"
    key: str = ""
    """Unique per call; makes publishing idempotent."""
    budget: Budget | None = None
    origin: str = "AI 任务"
    """Who wrote suggestions, as shown in the editor."""

    @property
    def ws(self) -> uuid.UUID:
        return self.ctx.workspace_id

    def link(self, path: str) -> str:
        return f"/w/{self.ws}/{path.lstrip('/')}"


class InvalidInput(AppError):
    status = 422
    code = "tool_arguments_invalid"


class Args(BaseModel):
    model_config = ConfigDict(extra="ignore")


class NoArgs(Args):
    pass


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    permission: str
    """The catalogue key a member must hold to call it, here and over MCP."""
    args: type[Args]
    run: Callable[[ToolContext, Any], dict[str, Any]]
    summarize: Callable[[ToolContext, Any], str] | None = None
    limit: int = 8_000
    """Longest result text the model gets back from one call."""
    lower_risk: Risk | None = None
    """Only for a tool that changes less than its permission allows; otherwise its risk is the
    permission's. Never higher (``test_capabilities``)."""

    @property
    def risk(self) -> Risk:
        """How much a call changes: ``read`` nothing, ``write`` something inside ThingPrism,
        ``publish`` something on a platform. Decides whether a call waits for a member."""
        return self.lower_risk or Risk(workspace.permission(self.permission).risk.value)

    @property
    def min_role(self) -> Role:
        """The least role whose preset holds the permission."""
        return workspace.permission(self.permission).minimum

    @property
    def feature(self) -> Feature | None:
        """The workspace feature the permission belongs to; ``None`` for what every workspace has."""
        return workspace.permission(self.permission).feature

    def schema(self) -> dict[str, Any]:
        return _clean(self.args.model_json_schema())

    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description, parameters=self.schema())

    def allowed(self, ctx: WorkspaceContext) -> bool:
        return self.permission in workspace.permissions_of(ctx)

    def refusal(self, ctx: WorkspaceContext) -> str | None:
        """Why ``ctx`` may not use the tool, or None."""
        if self.allowed(ctx):
            return None
        feature = self.feature
        if feature is not None and feature not in ctx.features:
            return f"这个工作区没有开通「{FEATURE_LABELS[feature]}」"
        return f"「{self.title}」需要{ROLE_LABELS[self.min_role]}及以上角色"


def _clean(schema: Any) -> Any:
    """Drop pydantic's ``title`` keywords (not properties named title): shorter prompts, same meaning."""
    if isinstance(schema, dict):
        return {k: _clean(v) for k, v in schema.items() if not (k == "title" and isinstance(v, str))}
    if isinstance(schema, list):
        return [_clean(v) for v in schema]
    return schema


def parse(tool: Tool, raw: dict[str, Any] | None) -> Any:
    """Validate the model's arguments; raises ``InvalidInput`` with a message the model can act on."""
    if raw is None:
        raise InvalidInput("参数不是有效的 JSON 对象", code="tool_arguments_invalid")
    try:
        return tool.args.model_validate(raw)
    except ValidationError as exc:
        problems = "；".join(
            f"{'.'.join(str(p) for p in error['loc']) or '参数'}：{error['msg']}"
            for error in exc.errors()[:5]
        )
        raise InvalidInput(f"参数有误：{problems}", code="tool_arguments_invalid") from None


def summarize(tool: Tool, t: ToolContext, args: Any) -> str:
    """What a call will do, in words. Falls back to the tool's title when the details cannot be read."""
    if tool.summarize is None:
        return tool.title
    try:
        with t.session.begin_nested():
            return tool.summarize(t, args)[:500]
    except AppError as exc:
        return f"{tool.title}（{exc.message}）"


def as_text(output: dict[str, Any], limit: int = 8_000) -> str:
    text = json.dumps(output, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + "…（已截断）"


def cut(text: str, limit: int = MAX_TEXT) -> str:
    return text if len(text) <= limit else text[:limit] + "…（后面还有，已截断）"


def when(value: datetime | None) -> str | None:
    return value.isoformat(timespec="minutes") if value else None


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def parse_time(t: ToolContext, value: str) -> datetime | None:
    """An ISO 8601 time from the model; without an offset it is read in the task's time zone."""
    if not value.strip():
        return None
    try:
        at = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise InvalidInput(
            "时间格式不对，请用 ISO 8601，例如 2026-12-10T10:00:00+08:00", code="bad_time"
        ) from None
    if at.tzinfo is None:
        at = at.replace(tzinfo=zone(t.timezone))
    if at < utcnow() - timedelta(minutes=1):
        raise InvalidInput("时间已经过去了，请换一个将来的时间", code="time_in_past")
    return at
