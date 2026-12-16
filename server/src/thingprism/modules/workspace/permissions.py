"""The permission catalogue: what each workspace role may do, as named permissions.

A permission is ``<domain>.<action>``. Its domain decides which workspace feature it belongs to
(``FEATURE_OF_DOMAIN``); a permission of a feature the workspace has not been given is never held,
whatever the role. The five roles are fixed presets over this catalogue.

Routes still check roles with ``require_role``; the presets here describe the same rules and are
what the members page shows. ``workspace.service.require`` and ``require_permission`` check a key;
moving routes, AI capabilities and the web app's ``minRole`` over to them is the
next step, after which this catalogue is the single source.
"""

import enum
from dataclasses import dataclass

from .schemas import ROLE_RANK, Feature, Role


class Risk(enum.StrEnum):
    READ = "read"
    WRITE = "write"
    PUBLISH = "publish"
    """Acts on a platform under an account: a person confirms each time when AI asks for it."""
    ADMIN = "admin"
    """Changes who may do what, or the workspace's own settings."""


@dataclass(frozen=True, slots=True)
class Permission:
    key: str
    label: str
    risk: Risk
    minimum: Role
    """The least role whose preset holds it; every higher role holds it too."""

    @property
    def domain(self) -> str:
        return self.key.partition(".")[0]

    @property
    def feature(self) -> Feature | None:
        """The workspace feature it belongs to; ``None`` for what every workspace has."""
        return FEATURE_OF_DOMAIN[self.domain]


FEATURE_OF_DOMAIN: dict[str, Feature | None] = {
    "content": Feature.CONTENT,
    "variants": Feature.CONTENT,
    "media": Feature.CONTENT,
    "research": Feature.CONTENT,
    "ai": Feature.AI,
    "agent": Feature.AI,
    "mcp": Feature.AI,
    "accounts": Feature.ACCOUNTS,
    "channels": Feature.ACCOUNTS,
    "publishing": Feature.PUBLISHING,
    "insights": Feature.PUBLISHING,
    "metrics": Feature.PUBLISHING,
    "workspace": None,
    "audit": None,
}
"""Which feature a domain belongs to; ``None`` for what every workspace has."""

PERMISSIONS: tuple[Permission, ...] = (
    Permission("content.read", "查看作品、平台稿、素材和资料", Risk.READ, Role.VIEWER),
    Permission("content.write", "创作和修改作品", Risk.WRITE, Role.EDITOR),
    Permission("variants.write", "派生和修改平台稿", Risk.WRITE, Role.EDITOR),
    Permission("media.write", "上传和整理素材", Risk.WRITE, Role.EDITOR),
    Permission("research.write", "保存资料、联网搜索", Risk.WRITE, Role.EDITOR),
    Permission("research.configure", "配置联网搜索服务", Risk.ADMIN, Role.ADMIN),
    Permission("ai.read", "查看 AI 任务和定时任务", Risk.READ, Role.VIEWER),
    Permission("ai.use", "使用写作助手、发起 AI 任务", Risk.WRITE, Role.EDITOR),
    Permission("agent.schedule", "设置定时任务", Risk.WRITE, Role.EDITOR),
    Permission("ai.configure", "配置 AI 模型", Risk.ADMIN, Role.ADMIN),
    Permission("mcp.connect", "创建自己的 MCP 访问令牌（不超过自己的角色）", Risk.WRITE, Role.VIEWER),
    Permission("accounts.read", "查看平台账号和授权状态", Risk.READ, Role.VIEWER),
    Permission("accounts.use", "登录、接管、检查、暂停授权给自己的账号", Risk.WRITE, Role.OPERATOR),
    Permission(
        "accounts.manage",
        "新增、导入、删除账号，账号授权、代理、执行节点和海外平台应用",
        Risk.ADMIN,
        Role.ADMIN,
    ),
    Permission("publishing.read", "查看发布任务和排期", Risk.READ, Role.VIEWER),
    Permission("publishing.publish", "在授权给自己的账号上发布", Risk.PUBLISH, Role.OPERATOR),
    Permission("publishing.manage", "重试、取消、改时间、确认发布结果", Risk.PUBLISH, Role.OPERATOR),
    Permission("publishing.queues", "暂停和恢复某个平台的发布队列", Risk.ADMIN, Role.ADMIN),
    Permission("insights.read", "查看复盘和帖子数据", Risk.READ, Role.VIEWER),
    Permission("metrics.write", "手填、导入和更新帖子数据", Risk.WRITE, Role.OPERATOR),
    Permission("workspace.read", "查看工作区和成员", Risk.READ, Role.VIEWER),
    Permission("workspace.members", "邀请和移出运营、编辑、只读成员", Risk.ADMIN, Role.ADMIN),
    Permission("workspace.settings", "邮件服务和诊断导出", Risk.ADMIN, Role.ADMIN),
    Permission("audit.read", "查看操作记录", Risk.ADMIN, Role.ADMIN),
    Permission("workspace.owner", "设置管理员和所有者", Risk.ADMIN, Role.OWNER),
)

BY_KEY = {p.key: p for p in PERMISSIONS}

ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    role: frozenset(p.key for p in PERMISSIONS if ROLE_RANK[role] >= ROLE_RANK[p.minimum]) for role in Role
}
"""Each role's preset."""


def feature_of(key: str) -> Feature | None:
    return BY_KEY[key].feature


def permissions_for(role: Role, features: frozenset[Feature]) -> frozenset[str]:
    """What ``role`` may do in a workspace that has ``features``."""
    return frozenset(
        key for key in ROLE_PERMISSIONS[role] if (feature := feature_of(key)) is None or feature in features
    )
