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


class AuditSource(enum.StrEnum):
    """Who an event came through (``thingprism.core.invocation``): a member on a page, or AI for them."""

    MEMBER = "member"
    AGENT = "agent"
    SCHEDULE = "schedule"
    MCP = "mcp"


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
    "content.ai_label_cleared": "去掉 AI 生成内容标记",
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
    via: str | None
    """``agent:<task>``, ``schedule:<schedule>`` or ``mcp:<token>``; empty when a member acted on a page."""
    via_label: str | None
    """「AI 助手 · 本周复盘」, 「MCP · Claude Desktop」…"""
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    total: int


# ---------------------------------------------------------------- the installation's security log


class SecurityGroup(enum.StrEnum):
    """Filters on the security log; an action's group is the part before the dot."""

    AUTH = "auth"
    ADMIN = "admin"
    SYSTEM = "system"


SECURITY_ACTION_LABELS: dict[str, str] = {
    "auth.login": "登录",
    "auth.login_failed": "登录失败",
    "auth.mfa_failed": "两步验证失败",
    "auth.recovery_code_used": "使用恢复码",
    "auth.password_changed": "修改密码",
    "auth.mfa_enabled": "开启两步验证",
    "auth.mfa_disabled": "关闭两步验证",
    "auth.recovery_codes_reset": "重新生成恢复码",
    "auth.session_revoked": "下线设备",
    "auth.identity_linked": "绑定登录方式",
    "auth.identity_unlinked": "解除登录方式",
    "auth.registered": "注册",
    "auth.pairing_code_created": "生成手机配对码",
    "auth.pairing_failed": "手机配对失败",
    "admin.user_created": "新建用户",
    "admin.user_updated": "修改用户",
    "admin.password_reset": "重置密码",
    "admin.mfa_reset": "重置两步验证",
    "admin.user_approved": "通过注册审核",
    "admin.user_rejected": "拒绝注册",
    "admin.workspace_created": "为用户新建工作区",
    "admin.registration_changed": "修改注册设置",
    "admin.signup_link_created": "新建注册链接",
    "admin.signup_link_revoked": "作废注册链接",
    "admin.workspace_plan_changed": "修改工作区功能与上限",
    "admin.workspace_defaults_changed": "修改新工作区默认设置",
    "admin.phone_access_changed": "修改手机连接",
    "system.setup": "首次初始化",
}

SECURITY_FAILURES = frozenset({"auth.login_failed", "auth.mfa_failed", "auth.pairing_failed"})


class SecurityEventOut(BaseModel):
    id: uuid.UUID
    action: str
    action_label: str
    failed: bool
    user_id: uuid.UUID | None
    email: str
    actor_id: uuid.UUID | None
    actor_name: str
    ip: str | None
    user_agent: str
    details: dict[str, Any]
    created_at: datetime


class SecurityEventPage(BaseModel):
    items: list[SecurityEventOut]
    total: int
