import enum
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AuditGroup(enum.StrEnum):
    """Filters on the audit page; an action's group is the part before the dot."""

    MEMBER = "member"
    TEAM = "team"
    ACCOUNT = "account"
    POOL = "pool"
    INSTANCE = "instance"
    DEVICE = "device"
    PROXY = "proxy"
    TOOLKIT = "toolkit"
    GATEWAY = "gateway"
    SETTINGS = "settings"


class AuditSource(enum.StrEnum):
    """Who an event came through (``thingprism.core.invocation``): a member on a page, or an
    application that asks over MCP."""

    MEMBER = "member"
    MCP = "mcp"


ACTION_LABELS: dict[str, str] = {
    "member.invited": "邀请成员",
    "member.invitation_revoked": "撤销邀请",
    "member.joined": "加入工作区",
    "member.role_changed": "修改角色",
    "member.removed": "移出成员",
    "member.left": "离开工作区",
    "team.shared": "共享给成员",
    "team.unshared": "收回共享",
    "team.limit_changed": "修改成员用量上限",
    "team.seats_changed": "修改席位",
    "team.seat_removed": "在厂商后台移除了席位",
    "team.group_created": "新建部门分组",
    "team.group_updated": "修改部门分组",
    "team.group_deleted": "删除部门分组",
    "team.group_shared": "向部门分组共享资源",
    "team.group_unshared": "收回部门分组共享",
    "team.role_created": "新建自定义角色",
    "team.role_updated": "修改自定义角色",
    "team.role_deleted": "删除自定义角色",
    "account.created": "添加账号",
    "account.updated": "修改账号",
    "account.deleted": "删除账号",
    "account.imported": "导入账号",
    "account.exported": "导出账号",
    "account.moved": "登录搬到另一台电脑",
    "settings.sync_started": "开始同步",
    "settings.sync_stopped": "停止同步",
    "settings.sync_computer_out": "从同步里移除电脑",
    "settings.sync_secrets_on": "也同步 API Key 和两步验证密钥",
    "settings.sync_secrets_off": "不再同步 API Key 和两步验证密钥",
    "settings.sync_recovery": "重新生成恢复码",
    "account.signed_in": "登录账号",
    "account.reset_used": "用一次额度重置",
    "account.login_lost": "登录失效",
    "account.paused": "停用账号",
    "account.resumed": "启用账号",
    "account.default_changed": "设为默认账号",
    "account.otp_saved": "保存两步验证密钥",
    "account.otp_removed": "移除两步验证密钥",
    "account.action_run": "执行账号操作",
    "pool.created": "新建号池",
    "pool.updated": "修改号池",
    "pool.deleted": "删除号池",
    "pool.members_changed": "修改号池成员",
    "pool.pinned": "固定账号",
    "pool.unpinned": "取消固定账号",
    "pool.switched": "换号",
    "instance.created": "新建窗口",
    "instance.updated": "修改窗口",
    "instance.deleted": "删除窗口",
    "instance.started": "启动窗口",
    "instance.stopped": "停止窗口",
    "instance.switched": "窗口换号",
    "instance.kept": "保留临时文件夹",
    "instance.typed": "在窗口里输入",
    "conversation.moved": "把对话移到另一台电脑",
    "device.paired": "添加电脑",
    "device.updated": "修改电脑",
    "device.removed": "断开电脑",
    "device.tool_saved": "保存自定义工具",
    "device.tool_removed": "删除自定义工具",
    "device.tool_installed": "安装官方 CLI 工具",
    "device.tool_upgraded": "升级官方 CLI 工具",
    "device.tool_account_applied": "一键切换 CLI 账号配置",
    "device.tool_account_reverted": "还原 CLI 默认登录配置",
    "proxy.created": "添加代理",
    "proxy.updated": "修改代理",
    "proxy.deleted": "删除代理",
    "proxy.imported": "导入代理",
    "proxy.checked": "检测代理",
    "proxy.exit_changed": "代理出口变化",
    "proxy.exit_accepted": "确认新的代理出口",
    "toolkit.installed": "安装技能、MCP 或指令",
    "toolkit.updated": "修改技能、MCP 或指令",
    "toolkit.removed": "移除技能、MCP 或指令",
    "gateway.settings_changed": "修改网关设置",
    "gateway.app_created": "添加网关应用",
    "gateway.app_updated": "修改网关应用",
    "gateway.app_deleted": "删除网关应用",
    "gateway.key_rotated": "更换网关密钥",
    "gateway.models_changed": "修改网关模型",
    "settings.mail_changed": "修改邮件服务",
    "announcement.published": "发布公告",
    "announcement.updated": "修改公告",
    "announcement.withdrawn": "撤回公告",
}


def action_label(action: str) -> str:
    """What the log shows for ``action``. The log is never rewritten, so it may hold events of features that
    are gone; they show as such, with their code."""
    return ACTION_LABELS.get(action) or f"旧版操作（{action}）"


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
    """``mcp:<application>``; empty when a member acted on a page."""
    via_label: str | None
    """「MCP · 我的电脑」…"""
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
    "auth.password_chosen": "用邮件里的链接设置密码",
    "auth.app_start_asks": "打开应用时要登录",
    "auth.app_start_open": "打开应用时不再要登录",
    "auth.mfa_enabled": "开启两步验证",
    "auth.mfa_disabled": "关闭两步验证",
    "auth.recovery_codes_reset": "重新生成恢复码",
    "auth.session_revoked": "下线设备",
    "auth.identity_linked": "绑定登录方式",
    "auth.identity_unlinked": "解除登录方式",
    "auth.registered": "注册",
    "admin.user_created": "新建用户",
    "admin.user_updated": "修改用户",
    "admin.password_reset": "重置密码",
    "admin.password_link_sent": "发送设置密码的链接",
    "admin.mfa_reset": "重置两步验证",
    "admin.user_approved": "通过注册审核",
    "admin.user_rejected": "拒绝注册",
    "admin.workspace_created": "为用户新建工作区",
    "admin.registration_changed": "修改注册设置",
    "admin.signup_link_created": "新建注册链接",
    "admin.signup_link_revoked": "作废注册链接",
    "admin.workspace_plan_changed": "修改工作区功能与上限",
    "admin.workspace_defaults_changed": "修改新工作区默认设置",
    "admin.sync_allowed": "开放同步",
    "admin.sync_stopped": "关闭同步",
    "sync.computer_added": "一台电脑开始同步",
    "sync.computer_removed": "一台电脑不再同步",
    "sync.erased": "删除服务器上同步的内容",
    "system.setup": "首次初始化",
    "system.backup_settings": "修改自动备份",
    "system.backup_made": "备份",
    "system.backup_downloaded": "下载备份",
    "system.backup_restored": "用备份恢复",
    "system.backup_deleted": "删除备份",
}

SECURITY_FAILURES = frozenset({"auth.login_failed", "auth.mfa_failed"})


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
