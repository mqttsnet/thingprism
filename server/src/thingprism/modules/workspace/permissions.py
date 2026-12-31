"""The permission catalogue: what each workspace role may do, as named permissions.

A permission is ``<domain>.<action>``. Its domain decides which workspace feature it belongs to
(``FEATURE_OF_DOMAIN``); a permission of a feature the workspace has not been given is never held,
whatever the role. The four roles are fixed presets over this catalogue; a custom role of the workspace is a
choice of its own, without what only owners have (``ASSIGNABLE_CUSTOM_PERMISSIONS``).

Routes check a key with ``workspace.service.require_permission``; the older ones still name the least
role with ``require_role``, and the presets here describe the same rules. The members page shows them.
"""

import enum
from collections.abc import Collection
from dataclasses import dataclass

from .schemas import ROLE_RANK, Feature, Role


class Risk(enum.StrEnum):
    READ = "read"
    WRITE = "write"
    ADMIN = "admin"
    """Changes who may do what, what everybody shares, or the workspace's own settings."""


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
    "accounts": Feature.ACCOUNTS,
    "pools": Feature.ACCOUNTS,
    "instances": Feature.ACCOUNTS,
    "devices": Feature.ACCOUNTS,
    "proxies": Feature.ACCOUNTS,
    "team": Feature.ACCOUNTS,
    "usage": Feature.ACCOUNTS,
    "toolkit": Feature.ACCOUNTS,
    "gateway": Feature.GATEWAY,
    "workspace": None,
    "audit": None,
    "logs": None,
}
"""Which feature a domain belongs to; ``None`` for what every workspace has."""

PERMISSIONS: tuple[Permission, ...] = (
    Permission("accounts.read", "查看账号和剩余额度", Risk.READ, Role.VIEWER),
    Permission("accounts.use", "登录、刷新和使用账号，查看两步验证码", Risk.WRITE, Role.MEMBER),
    Permission("accounts.manage", "添加、修改、导入和删除账号", Risk.ADMIN, Role.ADMIN),
    # The one way to read an API key back: whoever may export chooses the password of the file.
    Permission("accounts.export", "把账号连同 API Key 和代理密码导出成加密文件", Risk.ADMIN, Role.OWNER),
    Permission("pools.read", "查看号池和换号记录", Risk.READ, Role.VIEWER),
    Permission("pools.manage", "新建和修改号池，固定账号，换回上一个账号", Risk.ADMIN, Role.ADMIN),
    Permission("instances.read", "查看工作窗口", Risk.READ, Role.VIEWER),
    Permission("instances.use", "在自己能用的电脑上打开、启动和停止窗口，换号", Risk.WRITE, Role.MEMBER),
    Permission("devices.read", "查看电脑", Risk.READ, Role.VIEWER),
    Permission("devices.manage", "配对、断开电脑，设置允许做什么", Risk.ADMIN, Role.ADMIN),
    Permission("proxies.read", "查看代理和检测结果", Risk.READ, Role.VIEWER),
    Permission("proxies.manage", "添加、修改、检测和删除代理", Risk.ADMIN, Role.ADMIN),
    Permission("team.read", "查看团队共享了什么、每人用了多少", Risk.READ, Role.VIEWER),
    Permission("team.manage", "共享给成员、收回，修改用量上限和席位", Risk.ADMIN, Role.ADMIN),
    Permission("usage.read", "查看用量", Risk.READ, Role.VIEWER),
    Permission("toolkit.read", "查看技能、MCP 和指令", Risk.READ, Role.VIEWER),
    Permission("toolkit.manage", "在自己的电脑上启用或停用技能、MCP 和指令", Risk.WRITE, Role.MEMBER),
    Permission("toolkit.share", "为整个工作区添加和修改技能、MCP 和指令", Risk.ADMIN, Role.ADMIN),
    Permission("gateway.read", "查看网关、应用和请求记录", Risk.READ, Role.VIEWER),
    Permission("gateway.connect", "把自己的应用连到共享给自己的号池", Risk.WRITE, Role.MEMBER),
    Permission("gateway.manage", "开关网关，管理应用密钥和模型", Risk.ADMIN, Role.ADMIN),
    Permission("workspace.read", "查看工作区和成员", Risk.READ, Role.VIEWER),
    Permission("workspace.members", "邀请和移出普通成员、只读成员", Risk.ADMIN, Role.ADMIN),
    Permission("workspace.settings", "邮件服务、公告和诊断导出", Risk.ADMIN, Role.ADMIN),
    Permission("audit.read", "查看操作记录", Risk.ADMIN, Role.ADMIN),
    Permission("logs.read", "查看运行日志", Risk.READ, Role.MEMBER),
    Permission("logs.manage", "查看技术日志，导出和清空日志", Risk.ADMIN, Role.ADMIN),
    Permission("workspace.owner", "设置管理员和所有者", Risk.ADMIN, Role.OWNER),
)

BY_KEY = {p.key: p for p in PERMISSIONS}
ASSIGNABLE_CUSTOM_PERMISSIONS: frozenset[str] = frozenset(
    p.key for p in PERMISSIONS if p.minimum != Role.OWNER
)
"""What a custom role may hold. What only owners have stays with them: who owns the workspace, and taking the
accounts away with their keys."""

ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    role: frozenset(p.key for p in PERMISSIONS if ROLE_RANK[role] >= ROLE_RANK[p.minimum]) for role in Role
}
"""Each role's preset."""


def feature_of(key: str) -> Feature | None:
    return BY_KEY[key].feature


def filter_for_features(keys: Collection[str], features: frozenset[Feature]) -> frozenset[str]:
    """Known permissions from ``keys`` that belong to ``features`` (or every workspace)."""
    return frozenset(
        key for key in keys if key in BY_KEY and ((feature := feature_of(key)) is None or feature in features)
    )


def permissions_for(role: Role, features: frozenset[Feature]) -> frozenset[str]:
    """What ``role`` may do in a workspace that has ``features``."""
    return filter_for_features(ROLE_PERMISSIONS[role], features)
