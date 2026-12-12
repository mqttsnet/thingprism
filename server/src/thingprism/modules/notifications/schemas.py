import enum
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class Category(enum.StrEnum):
    PUBLISH_PROBLEM = "publish_problem"
    PUBLISH_READY = "publish_ready"
    ACCOUNT_PROBLEM = "account_problem"
    RUNNER_OFFLINE = "runner_offline"
    MEMBER_JOINED = "member_joined"
    AGENT_APPROVAL = "agent_approval"
    AGENT_REPORT = "agent_report"


CATEGORY_LABELS: dict[Category, tuple[str, str]] = {
    Category.PUBLISH_PROBLEM: ("发布失败或结果待确认", "你创建的发布、你负责的账号；管理员收到全部"),
    Category.PUBLISH_READY: ("半自动发布已填好，等你发布", "你创建的发布、你负责的账号；管理员收到全部"),
    Category.ACCOUNT_PROBLEM: ("账号需要登录或验证", "你负责的账号；管理员收到全部"),
    Category.RUNNER_OFFLINE: ("执行节点离线", "只发给管理员和所有者"),
    Category.MEMBER_JOINED: ("有人通过邀请加入", "只发给管理员和所有者"),
    Category.AGENT_APPROVAL: ("AI 任务等你确认", "你发起的 AI 任务要发布或修改时"),
    Category.AGENT_REPORT: ("定时 AI 任务的结果", "你设置的定时任务完成或出错时，附上报告摘要"),
}

FOR_EVERYONE = frozenset(
    {
        Category.PUBLISH_PROBLEM,
        Category.PUBLISH_READY,
        Category.ACCOUNT_PROBLEM,
        Category.AGENT_APPROVAL,
        Category.AGENT_REPORT,
    }
)
"""Categories every member can get; the rest go to admins and owners only."""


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
    enabled: bool


class NotificationPreferences(BaseModel):
    email: str
    mail_enabled: bool
    """Whether this workspace sends mail at all."""
    categories: list[CategoryPreference]


class PreferencesUpdate(BaseModel):
    muted: list[Category] = Field(max_length=len(Category))
