import enum
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from thingprism.runner.protocol import InputAction


class AccountStatus(enum.StrEnum):
    LOGGED_OUT = "logged_out"
    ACTIVE = "active"
    NEEDS_VERIFICATION = "needs_verification"
    DISABLED = "disabled"


ACCOUNT_STATUS_LABELS = {
    AccountStatus.LOGGED_OUT: "未登录",
    AccountStatus.ACTIVE: "正常",
    AccountStatus.NEEDS_VERIFICATION: "需要验证",
    AccountStatus.DISABLED: "已停用",
}


class ProxyKind(enum.StrEnum):
    HTTP = "http"
    HTTPS = "https"
    SOCKS5 = "socks5"


class RunnerKind(enum.StrEnum):
    EMBEDDED = "embedded"
    REMOTE = "remote"


class LeaseHolder(enum.StrEnum):
    JOB = "job"
    LOGIN = "login"
    TAKEOVER = "takeover"
    CHECK = "check"


class SessionKind(enum.StrEnum):
    LOGIN = "login"
    TAKEOVER = "takeover"
    FINISH = "finish"
    """Finish a post by hand after the runner filled it in (e.g. 闲鱼 listings)."""
    CHECK = "check"
    """Open the platform in the background and see whether the account is still signed in. Nobody
    watches; the runner ends it on its own."""


class SessionStatus(enum.StrEnum):
    REQUESTED = "requested"
    OPEN = "open"
    CLOSED = "closed"
    FAILED = "failed"


# ---------------------------------------------------------------- proxies


class ProxyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: ProxyKind = ProxyKind.HTTP
    host: str = Field(min_length=1, max_length=253, pattern=r"^[A-Za-z0-9.\-:\[\]]+$")
    port: int = Field(ge=1, le=65535)
    username: str | None = Field(default=None, max_length=128)
    password: str | None = Field(default=None, max_length=256)
    """``None`` keeps the stored password; an empty string removes it."""
    tags: list[str] = Field(default_factory=list, max_length=20)


class ProxyCheck(BaseModel):
    ip: str | None
    location: str | None
    latency_ms: int | None
    error: str | None
    checked_at: datetime | None


class ProxyOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: ProxyKind
    host: str
    port: int
    username: str | None
    password_hint: str | None
    tags: list[str]
    check: ProxyCheck
    accounts: int
    """Environments that use it."""
    created_at: datetime


# ---------------------------------------------------------------- runners


class RunnerIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class RunnerOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: RunnerKind
    online: bool
    last_seen_at: datetime | None
    version: str
    platforms: list[str]
    browser: str | None
    environments: int


class RunnerCreated(RunnerOut):
    token: str
    """Shown once; the runner presents it as ``Authorization: Bearer <token>``."""


# ---------------------------------------------------------------- accounts


class EnvironmentOut(BaseModel):
    id: uuid.UUID
    runner_id: uuid.UUID | None
    runner_name: str | None
    runner_online: bool
    proxy_id: uuid.UUID | None
    proxy_name: str | None
    locale: str
    timezone: str
    viewport_width: int
    viewport_height: int
    block_on_exit_change: bool
    exit_ip: str | None
    exit_location: str | None
    exit_checked_at: datetime | None
    exit_changed: bool
    previous_exit_ip: str | None
    last_started_at: datetime | None


class EnvironmentUpdate(BaseModel):
    runner_id: uuid.UUID | None = None
    proxy_id: uuid.UUID | None = None
    locale: str = Field(default="zh-CN", min_length=2, max_length=16)
    timezone: str = Field(default="Asia/Shanghai", min_length=1, max_length=64)
    viewport_width: int = Field(default=1280, ge=800, le=2560)
    viewport_height: int = Field(default=800, ge=600, le=1600)
    block_on_exit_change: bool = False


class LeaseOut(BaseModel):
    holder_kind: LeaseHolder
    holder_id: uuid.UUID
    holder_user_name: str | None
    acquired_at: datetime
    expires_at: datetime | None


class AccountIn(BaseModel):
    platform: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=80)
    platform_uid: str | None = Field(default=None, max_length=128)
    tags: list[str] = Field(default_factory=list, max_length=20)
    owner_id: uuid.UUID | None = None
    notes: str = Field(default="", max_length=500)
    proxy_id: uuid.UUID | None = None
    runner_id: uuid.UUID | None = None


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    platform_uid: str | None = Field(default=None, max_length=128)
    tags: list[str] | None = Field(default=None, max_length=20)
    owner_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=500)
    disabled: bool | None = None


class AccountOut(BaseModel):
    id: uuid.UUID
    platform: str
    name: str
    platform_uid: str | None
    official: bool
    """Published through the platform's official API: authorized instead of logged in, no browser."""
    status: AccountStatus
    status_label: str
    status_reason: str | None
    tags: list[str]
    owner_id: uuid.UUID | None
    owner_name: str | None
    notes: str
    paused: bool
    paused_reason: str | None
    last_login_at: datetime | None
    last_checked_at: datetime | None
    """When a login check last finished (whatever it found)."""
    checking: bool
    """A login check is waiting for its runner or running."""
    environment: EnvironmentOut
    lease: LeaseOut | None
    can_use: bool
    """The member may publish, log in and take over with it."""
    grants: list[uuid.UUID] | None
    """Members allowed to use it; only shown to admins."""
    created_at: datetime


class AccountImportRow(AccountIn):
    row: int | None = Field(default=None, ge=1)
    """Where the account was in the pasted table or file, as a spreadsheet numbers rows. Only echoed
    back on a skipped row, so the person can find and fix it."""


class AccountImport(BaseModel):
    accounts: list[AccountImportRow] = Field(min_length=1, max_length=200)


class AccountSkip(BaseModel):
    platform: str
    name: str
    reason: str
    row: int | None = None
    """The row number sent with the account, if any."""


class AccountImportResult(BaseModel):
    created: list[AccountOut]
    skipped: list[AccountSkip]
    """Rows for accounts already there (same platform and name, or same platform ID), repeated in
    the list, or refused, each with the reason."""


class GrantsUpdate(BaseModel):
    user_ids: list[uuid.UUID] = Field(max_length=500)


class PauseIn(BaseModel):
    reason: str = Field(default="", max_length=300)


# ---------------------------------------------------------------- batch changes


class BatchPause(BaseModel):
    action: Literal["pause"]
    reason: str = Field(default="", max_length=300)


class BatchResume(BaseModel):
    action: Literal["resume"]


class BatchTags(BaseModel):
    action: Literal["add_tags", "remove_tags"]
    tags: list[str] = Field(min_length=1, max_length=20)


class BatchOwner(BaseModel):
    action: Literal["set_owner"]
    owner_id: uuid.UUID | None
    """``null`` clears the owner."""


class BatchProxy(BaseModel):
    action: Literal["set_proxy"]
    proxy_id: uuid.UUID | None
    """``null`` connects directly from the runner's network."""


class BatchRunner(BaseModel):
    action: Literal["set_runner"]
    runner_id: uuid.UUID


class BatchGrants(BaseModel):
    action: Literal["grant", "revoke"]
    user_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class BatchDelete(BaseModel):
    action: Literal["delete"]


class BatchCheck(BaseModel):
    action: Literal["check_login"]
    """Start a login check on each account; the results arrive in the accounts' status."""


BatchChange = Annotated[
    BatchPause
    | BatchResume
    | BatchTags
    | BatchOwner
    | BatchProxy
    | BatchRunner
    | BatchGrants
    | BatchDelete
    | BatchCheck,
    Field(discriminator="action"),
]

OPERATOR_BATCH_ACTIONS = frozenset({"pause", "resume", "check_login"})
"""What an operator may do to several accounts at once; everything else needs an admin."""


class AccountBatch(BaseModel):
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    change: BatchChange


class BatchSkip(BaseModel):
    account_id: uuid.UUID
    name: str
    reason: str


class AccountBatchResult(BaseModel):
    done: list[uuid.UUID]
    skipped: list[BatchSkip]
    """Accounts left as they were, each with the reason (busy, not granted, a job waiting for review…)."""


class ProxyImport(BaseModel):
    proxies: list[ProxyIn] = Field(min_length=1, max_length=200)


class ProxySkip(BaseModel):
    address: str
    reason: str


class ProxyImportResult(BaseModel):
    created: list[ProxyOut]
    skipped: list[ProxySkip]
    """Lines already saved (same type, address and user) or refused, each with the reason."""


# ---------------------------------------------------------------- browser sessions


class SessionStart(BaseModel):
    kind: SessionKind = SessionKind.LOGIN


class BrowserSessionOut(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    kind: SessionKind
    status: SessionStatus
    url: str | None
    started_by_name: str | None
    created_at: datetime
    opened_at: datetime | None
    ended_at: datetime | None
    end_reason: str | None
    logged_in: bool | None
    page_title: str | None = None
    """What the runner's page shows now (from the latest frame)."""
    frame_seq: int = 0


class InputBatch(BaseModel):
    actions: list[InputAction] = Field(min_length=1, max_length=50)
