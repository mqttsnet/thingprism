import enum
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, BeforeValidator, Field

from thingprism.core.schemas import Reason

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
LINK_PATTERN = r"^(|/|/[^/\s]\S*|https?://\S+)$"
"""A path inside the app (``/w/…``) or an ``http(s)`` address; never ``//host`` or ``javascript:``."""


class Category(enum.StrEnum):
    WAITING = "waiting"
    """A window waits for its user to approve something."""
    FINISHED = "finished"
    """A window has done what it was asked, after more than a minute."""
    QUOTA_LOW = "quota_low"
    QUOTA_BACK = "quota_back"
    """An account that was used up can be used again."""
    ACCOUNT_SWITCHED = "account_switched"
    ALL_USED_UP = "all_used_up"
    SIGN_IN_NEEDED = "sign_in_needed"
    PROXY_PROBLEM = "proxy_problem"
    COMPUTER_LOST = "computer_lost"
    """A computer cannot be reached any more while windows were open on it."""
    TEMPORARY_WINDOW = "temporary_window"
    MEMBER_LIMIT = "member_limit"
    """A member has used most of the tokens they may use in a month."""
    ACCOUNTS_EXPORTED = "accounts_exported"
    """Somebody has written accounts with their keys into a file."""
    MEMBER_JOINED = "member_joined"
    MEMBERSHIP = "membership"
    YOUR_SIGN_IN = "your_sign_in"
    """An administrator has done something about how this person signs in."""
    ANNOUNCEMENT = "announcement"
    SYSTEM_UPDATE = "system_update"


Level = Literal["info", "success", "warning", "error"]
RoleName = Literal["owner", "admin", "member", "viewer"]
"""``workspace.schemas.Role`` by value: that module imports this one, so it cannot be imported here."""

CATEGORY_LABELS: dict[Category, tuple[str, str]] = {
    Category.WAITING: ("等你批准", "AI 停下来等你点头"),
    Category.FINISHED: ("做完了", "运行超过 1 分钟才提醒"),
    Category.QUOTA_LOW: ("额度快用完了", "某个账号低于号池设的门槛"),
    Category.QUOTA_BACK: ("额度恢复了", "之前用完的账号又能用了"),
    Category.ACCOUNT_SWITCHED: ("换了账号", "号池自动换号，或者等你决定要不要换"),
    Category.ALL_USED_UP: ("号池全部用完了", "附上最早什么时候恢复"),
    Category.SIGN_IN_NEEDED: ("账号需要重新登录", "官方登录失效，或者 API Key 不能用了"),
    Category.PROXY_PROBLEM: ("代理有问题", "代理连不上，或者出口换了国家"),
    Category.COMPUTER_LOST: ("电脑掉线", "上面还有窗口在运行时"),
    Category.TEMPORARY_WINDOW: ("临时窗口快到期了", "里面的文件一天后会删除，想留下就存到文件夹"),
    Category.MEMBER_LIMIT: ("用量快到上限了", "这个月的 Tokens 快用完了，发给本人和管理员"),
    Category.ACCOUNTS_EXPORTED: ("有人导出了账号", "带登录信息的加密文件，只发给其他所有者"),
    Category.MEMBER_JOINED: ("有人通过邀请加入", "只发给管理员和所有者"),
    Category.MEMBERSHIP: ("你的角色变化", "管理员修改了你在这个工作区的角色"),
    Category.YOUR_SIGN_IN: ("你的登录有变化", "管理员重置了你的密码或两步验证，或者发了设置密码的链接"),
    Category.ANNOUNCEMENT: ("新公告", "管理员发布了给你看的公告"),
    Category.SYSTEM_UPDATE: ("发现新版本", "这台服务器有新版本可以更新，只发给超级管理员"),
}

BY_MAIL = frozenset(Category) - {
    # A mail for every automatic switch, or for a notice already on every page, is only noise; and what
    # a window waits for is over before a digest goes out.
    Category.ACCOUNT_SWITCHED,
    Category.WAITING,
    Category.FINISHED,
    Category.QUOTA_BACK,
    Category.ANNOUNCEMENT,
    # Not about one workspace, so no workspace's mail server sends it.
    Category.SYSTEM_UPDATE,
    Category.YOUR_SIGN_IN,
}

FOLLOWS = {Category.ALL_USED_UP: Category.QUOTA_LOW}
"""These have no choice of their own: whoever wants to hear that a quota runs low wants to hear that
nothing is left."""

LOOKED_AFTER: dict[Category, str] = {
    Category.QUOTA_LOW: "accounts.manage",
    Category.QUOTA_BACK: "accounts.manage",
    Category.SIGN_IN_NEEDED: "accounts.manage",
    Category.WAITING: "pools.manage",
    Category.ACCOUNT_SWITCHED: "pools.manage",
    Category.ALL_USED_UP: "pools.manage",
    Category.PROXY_PROBLEM: "proxies.manage",
    Category.MEMBER_LIMIT: "team.manage",
    Category.MEMBER_JOINED: "workspace.members",
}
"""Who hears of what belongs to the workspace and not to one person: whoever has this right in it, whatever
their role is called."""

ONLY_WITH_THE_RIGHT = frozenset({Category.PROXY_PROBLEM, Category.MEMBER_JOINED})
"""Categories nobody else ever gets. All the others can concern every member: they have accounts, pools and
windows of their own."""

FOR_OWNERS = frozenset({Category.ACCOUNTS_EXPORTED})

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
    error: Reason | None
    created_at: datetime
    sent_at: datetime | None


class MailDelivery(BaseModel):
    """How an invitation mail is doing."""

    status: Literal["queued", "sending", "sent", "failed"]
    error: Reason | None
    sent_at: datetime | None


class CategoryPreference(BaseModel):
    key: Category
    label: str
    description: str
    banner: bool
    """Pops up: a system notification, or a card while ThingPrism is in front."""
    sound: bool
    email: bool | None
    """``None``: never sent by mail."""


class NotificationPreferences(BaseModel):
    email: str
    mail_enabled: bool
    """Whether this workspace sends mail at all."""
    categories: list[CategoryPreference]
    quiet_in_front: bool
    """Nothing pops up about a window the person is looking at."""
    everywhere: bool
    """Pops up on every open computer, not only on the one in use."""


class CategoryChoice(BaseModel):
    """Only what is given changes."""

    key: Category
    banner: bool | None = None
    sound: bool | None = None
    email: bool | None = None


class PreferencesUpdate(BaseModel):
    """Only what is given changes."""

    categories: list[CategoryChoice] = Field(default_factory=list, max_length=len(Category))
    quiet_in_front: bool | None = None
    everywhere: bool | None = None


# ---------------------------------------------------------------- inbox


def _cut(value: Any) -> Any:
    return value[:NAME_MOST] if isinstance(value, str) else value


NAME_MOST = 120
Name = Annotated[str, BeforeValidator(_cut), Field(max_length=NAME_MOST)]
"""What somebody has called something. A name that is too long is cut: it never keeps a notice away."""

CardKind = Literal[
    "window",
    "account",
    "pool",
    "switch",
    "proxy",
    "computer",
    "person",
    "group",
    "workspace",
    "usage",
    "sign_in",
    "release",
]
"""What it is about. ``switch``: a pool that has changed its account; ``usage`` and ``sign_in``: the reader's
own, which have no name."""

CardDo = Literal[
    "approve",
    "accept_switch",
    "decline_switch",
    "choose_account",
    "relogin",
    "replace_key",
    "change_proxy",
    "check_exit",
    "see_result",
    "keep_files",
    "change_limit",
    "see_log",
    "see_update",
    "open_page",
    "done",
    "finish_move",
    "look",
]


class CardAction(BaseModel):
    """A button: what one can do about it."""

    do: CardDo
    name: Name = ""
    """What it is done with, for its words: 「换成「个人」」."""


class Card(BaseModel):
    """What a person sees: who it is about, whose that is, one line that says what happened and what comes
    next, and at most two buttons. The names are those of the moment it happened: they still say what it was
    about when the thing itself has been renamed or is gone. Only what is known is in it."""

    kind: CardKind
    name: Name = ""
    """Who: the window, account, proxy… Empty for the reader's own things."""
    account: Name | None = None
    """The account a window works with, if the reader may know it."""
    provider: str | None = None
    """The tool or site, for its icon and name."""
    color: str | None = None
    """The colour of the account, as in ``AccountOut``."""
    left: int | None = Field(default=None, ge=0, le=100)
    """Percent left, where that is what it is about."""
    line: Reason
    actions: list[CardAction] = Field(default_factory=list, max_length=2)


class NotificationOut(BaseModel):
    id: uuid.UUID
    category: Category
    level: Level
    card: Card | None
    """How it is shown. ``None`` for one from an older version, which has only its sentence."""
    title: str
    title_reason: Reason | None
    """The title with its code and parameters, to translate; ``title`` is the Chinese fallback."""
    detail: str
    detail_reason: Reason | None
    link: str
    ref_id: uuid.UUID | None
    """The thing it is about: notices with the same one belong together."""
    matter: str | None
    """The id of the to-do it is about, if there is one."""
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


class ClearIn(BaseModel):
    up_to: uuid.UUID
    """The newest one the person has seen: what came in meanwhile stays."""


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


class PlaceIn(BaseModel):
    """An open page or app, and whether somebody is there."""

    id: uuid.UUID
    """Made once by the browser or app and kept there; its tabs share it."""
    kind: Literal["desktop", "browser", "phone"]
    idle_seconds: int = Field(ge=0, le=31_536_000)
    """How long nobody has touched the computer (or, in a browser, the page)."""
    in_front: bool
    """The page is what the person looks at, so a card in it will be seen."""
    can_show: bool
    """The system lets it show notifications."""


class PulseIn(BaseModel):
    after: uuid.UUID | None = None
    """``cursor`` of the first answer. Without it (the app has just opened) nothing pops up."""
    place: PlaceIn | None = None
    """Without it nothing pops up here."""


class PopUp(NotificationOut):
    """One to show now, here. Nobody else is asked to show it, unless the person wants it everywhere."""

    banner: bool
    sound: bool


class Pulse(BaseModel):
    """What the app asks for when the live channel says that something changed: enough to update the
    bell and pop up what is new."""

    unread: int
    pop_up: list[PopUp]
    """Oldest first (at most 10)."""
    settled: list[uuid.UUID]
    """What needs nobody any more since lately, because it was settled, read or put away, here or on another
    computer: a card or a system notification of it can go."""
    cursor: uuid.UUID | None
    """The newest notification's ID."""
    announcements: list[AnnouncementOut]
    """Announcements in effect for this member, pinned first, then newest first."""
