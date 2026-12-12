import enum
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AuditGroup(enum.StrEnum):
    """Filters on the audit page; an action's group is the part before the dot."""

    MEMBER = "member"
    ACCOUNT = "account"
    PROXY = "proxy"
    RUNNER = "runner"
    PUBLISH = "publish"
    SETTINGS = "settings"


ACTION_LABELS: dict[str, str] = {
    "member.invited": "邀请成员",
    "member.invitation_revoked": "撤销邀请",
    "member.joined": "加入工作区",
    "member.role_changed": "修改角色",
    "member.removed": "移出成员",
    "account.created": "添加账号",
    "account.updated": "修改账号",
    "account.deleted": "删除账号",
    "account.granted": "授权账号",
    "account.revoked": "取消授权",
    "account.paused": "暂停账号",
    "account.resumed": "恢复账号",
    "account.login_started": "开始登录",
    "account.login_finished": "登录结束",
    "account.takeover_started": "开始接管",
    "account.takeover_finished": "结束接管",
    "account.environment_changed": "修改运行环境",
    "account.exit_changed": "代理出口变化",
    "account.exit_confirmed": "确认新的代理出口",
    "account.verification_needed": "平台要求验证",
    "account.login_lost": "登录失效",
    "account.checked": "检查登录",
    "account.connected": "授权连接",
    "account.disconnected": "断开授权",
    "proxy.created": "添加代理",
    "proxy.updated": "修改代理",
    "proxy.deleted": "删除代理",
    "proxy.checked": "检测代理",
    "runner.created": "添加执行节点",
    "runner.token_reset": "重置节点令牌",
    "runner.deleted": "删除执行节点",
    "publish.enqueued": "加入发布队列",
    "legacy.imported": "从旧版导入",
    "publish.cancelled": "取消发布",
    "publish.retried": "重试发布",
    "publish.rescheduled": "修改发布时间",
    "publish.submitting": "提交到平台",
    "publish.succeeded": "发布成功",
    "publish.failed": "发布失败",
    "publish.unknown": "结果未知，待核对",
    "publish.ready": "已填好，等成员发布",
    "publish.confirmed": "人工核对",
    "publish.metrics_entered": "手填平台数据",
    "publish.metrics_imported": "导入平台数据",
    "settings.models_changed": "修改模型配置",
    "settings.mail_changed": "修改邮件服务",
    "settings.official_apps_changed": "修改海外平台接入",
    "mcp.token_created": "创建 MCP 令牌",
    "mcp.token_revoked": "撤销 MCP 令牌",
    "announcement.published": "发布公告",
    "announcement.updated": "修改公告",
    "announcement.withdrawn": "撤回公告",
}


@dataclass(frozen=True)
class Recorded:
    """An event as subscribers see it (``service.subscribe``)."""

    workspace_id: uuid.UUID
    action: str
    actor_id: uuid.UUID | None
    actor_name: str
    target_type: str | None
    target_id: uuid.UUID | None
    target_label: str
    account_id: uuid.UUID | None
    details: dict[str, Any]


class AuditEventOut(BaseModel):
    id: uuid.UUID
    action: str
    action_label: str
    actor_name: str
    target_type: str | None
    target_id: uuid.UUID | None
    target_label: str
    account_id: uuid.UUID | None
    proxy_id: uuid.UUID | None
    details: dict[str, Any]
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    total: int
