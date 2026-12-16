import enum
import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
LINK_PATTERN = r"^(|/|/[^/\s]\S*|https?://\S+)$"
"""A path inside the app (``/w/…``) or an ``http(s)`` address; never ``//host`` or ``javascript:``."""


class Category(enum.StrEnum):
    PUBLISH_PROBLEM = "publish_problem"
    PUBLISH_READY = "publish_ready"
    PUBLISH_DONE = "publish_done"
    ACCOUNT_PROBLEM = "account_problem"
    RUNNER_OFFLINE = "runner_offline"
    PLATFORM_PAUSED = "platform_paused"
    MEMBER_JOINED = "member_joined"
    MEMBERSHIP = "membership"
    AGENT_APPROVAL = "agent_approval"
    AGENT_REPORT = "agent_report"
    ANNOUNCEMENT = "announcement"
    SYSTEM_UPDATE = "system_update"


class NotificationChannel(enum.StrEnum):
    """How a notification reaches someone besides their inbox, which always gets it."""

    PUSH = "push"
    """Pops up: a message in the page, a system notification when the window is in the background."""
    EMAIL = "email"


Level = Literal["info", "success", "warning", "error"]
RoleName = Literal["owner", "admin", "operator", "editor", "viewer"]
"""``workspace.schemas.Role`` by value: that module imports this one, so it cannot be imported here."""

CATEGORY_LABELS: dict[Category, tuple[str, str]] = {
    Category.PUBLISH_PROBLEM: ("发布失败或结果待确认", "你创建的发布、你负责的账号；管理员收到全部"),
    Category.PUBLISH_READY: ("半自动发布已填好，等你发布", "你创建的发布、你负责的账号；管理员收到全部"),
    Category.PUBLISH_DONE: ("发布成功", "你创建的发布、你负责的账号发出去了"),
    Category.ACCOUNT_PROBLEM: ("账号需要登录或验证", "你负责的账号；管理员收到全部"),
    Category.RUNNER_OFFLINE: ("执行节点离线", "只发给管理员和所有者"),
    Category.PLATFORM_PAUSED: ("平台的发布队列暂停了", "平台页面变了等原因，只发给管理员和所有者"),
    Category.MEMBER_JOINED: ("有人通过邀请加入", "只发给管理员和所有者"),
    Category.MEMBERSHIP: ("你的角色变化", "管理员修改了你在这个工作区的角色"),
    Category.AGENT_APPROVAL: ("AI 任务等你确认", "你发起的 AI 任务要发布或修改时"),
    Category.AGENT_REPORT: ("定时 AI 任务的结果", "你设置的定时任务完成或出错时，附上报告摘要"),
    Category.ANNOUNCEMENT: ("新公告", "管理员发布了给你看的公告"),
    Category.SYSTEM_UPDATE: ("发现新版本", "这台服务器有新版本可以更新，只发给超级管理员"),
}

CHANNELS: dict[Category, frozenset[NotificationChannel]] = {
    c: frozenset({NotificationChannel.PUSH, NotificationChannel.EMAIL}) for c in Category
} | {
    # A mail for every post that went out, or for a notice already on every page, is only noise.
    Category.PUBLISH_DONE: frozenset({NotificationChannel.PUSH}),
    Category.ANNOUNCEMENT: frozenset({NotificationChannel.PUSH}),
    # Not about one workspace, so no workspace's mail server sends it.
    Category.SYSTEM_UPDATE: frozenset({NotificationChannel.PUSH}),
}

FOR_EVERYONE = frozenset(
    {
        Category.PUBLISH_PROBLEM,
        Category.PUBLISH_READY,
        Category.PUBLISH_DONE,
        Category.ACCOUNT_PROBLEM,
        Category.MEMBERSHIP,
        Category.AGENT_APPROVAL,
        Category.AGENT_REPORT,
        Category.ANNOUNCEMENT,
    }
)
"""Categories every member can get; the rest go to admins and owners only."""

FOR_SUPERADMINS = frozenset({Category.SYSTEM_UPDATE})
"""About the whole server: super admins only, whatever their role in the workspace."""


class MailSettingsIn(BaseModel):
    enabled: bool = True
    host: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9.\-\[\]:]+$")
    port: int = Field(ge=1, le=65535)
    security: Literal["none", "starttls", "ssl"]
    username: str = Field(default="", max_length=254)
    password: str | None = Field(default=None, max_length=500)
    """``None`` keeps the saved password; an empty string removes it."""
    from_address: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    from_name: str = Field(default="", max_length=80)
    site_url: str = Field(max_length=255, pattern=r"^https?://[^\s/]+(/[^\s]*)?$")
    """Where members open ThingPrism, such as ``https://thingprism.example.com``."""


class MailSettingsOut(BaseModel):
    configured: bool
    enabled: bool
    host: str
    port: int
    security: Literal["none", "starttls", "ssl"]
    username: str
    password_set: bool
    from_address: str
    from_name: str
    site_url: str
    updated_at: datetime | None
    updated_by_name: str | None


class MailTest(BaseModel):
    settings: MailSettingsIn
    """The form as it is, so it can be tried before saving."""
    to: str = Field(max_length=254, pattern=EMAIL_PATTERN)


class MailTestResult(BaseModel):
    sent_to: str


class OutboundMailOut(BaseModel):
    id: uuid.UUID
    to_address: str
    kind: str
    subject: str
    status: Literal["queued", "sending", "sent", "failed"]
    attempts: int
    last_error: str | None
    created_at: datetime
    sent_at: datetime | None


class MailDelivery(BaseModel):
    """How an invitation mail is doing."""

    status: Literal["queued", "sending", "sent", "failed"]
    error: str | None
    sent_at: datetime | None


class CategoryPreference(BaseModel):
    key: Category
    label: str
    description: str
    channels: list[NotificationChannel]
    """The channels this category can use; the others are not offered."""
    push: bool
    email: bool


class NotificationPreferences(BaseModel):
    email: str
    mail_enabled: bool
    """Whether this workspace sends mail at all."""
    categories: list[CategoryPreference]


class PreferencesUpdate(BaseModel):
    muted: list[Category] | None = Field(default=None, max_length=len(Category))
    """Categories not sent by mail; ``None`` keeps the saved choice."""
    muted_push: list[Category] | None = Field(default=None, max_length=len(Category))
    """Categories that do not pop up; ``None`` keeps the saved choice."""


# ---------------------------------------------------------------- inbox


class NotificationOut(BaseModel):
    id: uuid.UUID
    category: Category
    level: Level
    title: str
    detail: str
    link: str
    read: bool
    created_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    has_more: bool
    unread: int
    """Unread notifications in this workspace, whatever the filter."""


class MarkRead(BaseModel):
    ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    all: bool = False
    """Every unread notification in this workspace (``ids`` is ignored)."""


class UnreadCount(BaseModel):
    unread: int


# ---------------------------------------------------------------- announcements

Display = Literal["panel", "banner", "popup"]


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(default="", max_length=5000)
    level: Level = "info"
    display: Display = "panel"
    link: str = Field(default="", max_length=300, pattern=LINK_PATTERN)
    link_label: str = Field(default="", max_length=40)
    pinned: bool = False
    starts_at: AwareDatetime | None = None
    """``None`` publishes now (or keeps the start of one already shown)."""
    ends_at: AwareDatetime | None = None
    min_role: RoleName | None = None
    """Workspace announcements: only members with at least this role see it."""
    user_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=200)
    """Workspace announcements: only these members see it."""


class AnnouncementOut(BaseModel):
    """An announcement as its readers see it."""

    id: uuid.UUID
    scope: Literal["system", "workspace"]
    title: str
    body: str
    level: Level
    display: Display
    link: str
    link_label: str
    pinned: bool
    starts_at: datetime
    ends_at: datetime | None
    author_name: str
    read: bool


class AnnouncementAdminOut(AnnouncementOut):
    """An announcement as the people who manage it see it."""

    status: Literal["scheduled", "active", "ended"]
    min_role: RoleName | None
    user_ids: list[uuid.UUID] | None
    audience_label: str
    read_count: int
    created_at: datetime
    updated_at: datetime


class Pulse(BaseModel):
    """What the app polls for: enough to update the bell and pop up what is new."""

    unread: int
    latest: list[NotificationOut]
    """Notifications newer than ``after``, newest first (at most 10)."""
    cursor: uuid.UUID | None
    """The newest notification's ID, to pass as ``after`` next time."""
    announcements: list[AnnouncementOut]
    """Announcements in effect for this member, pinned first, then newest first."""
