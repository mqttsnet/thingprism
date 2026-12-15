"""Messages between the server and a runner. Versioned by ``PROTOCOL``; both sides refuse others.

The runner asks for work (``NextIn`` → ``NextOut``) and reports each step of a publish attempt
(``Report`` → ``Ack``). It may click the platform's final submit button only after the server has
acknowledged ``state=submitting`` (rule R4): that acknowledgement is committed first, so after any
interruption the server knows the attempt may have reached the platform.
"""

import enum
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field

PROTOCOL = 4
"""2: login checks (``session_kind="check"``) and what they found in ``SessionEnd``.
3: semi-automatic posts (``PostSpec.hold``): an older runner would publish them.
4: ``page_changed`` reports with the ``step`` that failed: an older server would refuse them."""


class MediaFile(BaseModel):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    name: str
    media_type: str


class ProxySettings(BaseModel):
    server: str
    """``scheme://host:port`` as the browser takes it."""
    username: str | None = None
    password: str | None = None
    url: str
    """The same proxy with credentials, for the exit check."""


class EnvironmentSpec(BaseModel):
    id: uuid.UUID
    locale: str
    timezone: str
    viewport_width: int
    viewport_height: int
    proxy: ProxySettings | None = None


class PostSpec(BaseModel):
    format: str
    title: str
    text: str
    tags: list[str]
    cover: MediaFile | None = None
    images: list[MediaFile] = Field(default_factory=list)
    video: MediaFile | None = None
    options: dict[str, str] = Field(default_factory=dict)
    """Post options other than ``default`` (visibility, download, declaration)."""
    price: str | None = None
    hold: bool = False
    """Semi-automatic: fill the post in, then stop before the final publish button and leave the page
    for a person (report ``needs_attention``). Never report ``submitting`` for such a post."""


class PublishTask(BaseModel):
    kind: Literal["publish"] = "publish"
    job_id: uuid.UUID
    attempt_id: uuid.UUID
    attempt_no: int
    platform: str
    account_id: uuid.UUID
    account_name: str
    environment: EnvironmentSpec
    post: PostSpec
    check_url: str


class SessionTask(BaseModel):
    kind: Literal["session"] = "session"
    session_id: uuid.UUID
    session_kind: str
    """``login``, ``takeover``, ``finish`` (complete a post by hand) or ``check`` (see whether the
    account is still signed in, with nobody watching, then end)."""
    platform: str
    account_id: uuid.UUID
    environment: EnvironmentSpec
    job_id: uuid.UUID | None = None
    check_url: str | None = None
    """For ``check``: where to look up the proxy exit first."""


Task = Annotated[PublishTask | SessionTask, Field(discriminator="kind")]


class Hello(BaseModel):
    protocol: int = PROTOCOL
    version: str
    platforms: list[str]
    browser: str | None
    """Browser name and version, or None when no browser is installed."""
    environments: list[uuid.UUID] = Field(default_factory=list, max_length=10_000)
    """Environment profiles present on this runner."""


class Welcome(BaseModel):
    runner_id: uuid.UUID
    name: str
    workspace_id: uuid.UUID
    forget: list[uuid.UUID]
    """Profiles whose environment no longer exists here: delete them."""
    check_url: str


class NextIn(BaseModel):
    wait_seconds: float = Field(default=20, ge=0, le=30)
    capacity: int = Field(default=1, ge=0, le=32)
    """How many more tasks the runner can start now. With 0 the call only reports liveness."""
    busy_environments: list[uuid.UUID] = Field(default_factory=list, max_length=1000)


class NextOut(BaseModel):
    task: Task | None = None


class ReportState(enum.StrEnum):
    CHECKING = "checking"
    """The proxy exit was checked (``exit_ip``); the server may stop the attempt."""
    RUNNING = "running"
    SUBMITTING = "submitting"
    """About to click the final submit button. Click only when the acknowledgement says ok."""
    SUCCEEDED = "succeeded"
    """The platform showed its receipt."""
    FAILED = "failed"
    """Stopped before submitting; safe to retry."""
    NEEDS_ATTENTION = "needs_attention"
    """A person has to look: the post was filled in but not submitted, or the result is unclear."""
    CHALLENGE = "challenge"
    """The platform asked for a check (captcha, slider, SMS). A person has to take over."""
    LOGGED_OUT = "logged_out"
    """The account is no longer signed in. Nothing was submitted."""
    PAGE_CHANGED = "page_changed"
    """The platform's publishing page loaded and the account was signed in, but a step the adapter
    takes was not there (an element missing or not unique, a state that never came): the platform
    has probably changed its page. ``step`` names it. Reported only before submitting; nothing was
    sent, so it is safe to retry once the adapter is updated."""


class Report(BaseModel):
    attempt_no: int
    state: ReportState
    message: str = Field(default="", max_length=500)
    receipt_url: str | None = Field(default=None, max_length=2048)
    post_id: str | None = Field(default=None, max_length=512)
    """The post's ID on the platform, when its official API returned one. Runners leave it empty."""
    step: str | None = Field(default=None, max_length=80)
    """For ``page_changed``: the step that failed (``上传入口``, ``发布按钮``…), no page content."""
    exit_ip: str | None = Field(default=None, max_length=64)
    exit_location: str | None = Field(default=None, max_length=120)


class Ack(BaseModel):
    ok: bool
    stop: bool = False
    """Stop this attempt now (it was cancelled, superseded or blocked)."""
    message: str = ""


class InputAction(BaseModel):
    type: Literal["click", "dblclick", "scroll", "text", "key", "back", "forward", "reload"]
    x: float | None = Field(default=None, ge=0, le=1)
    y: float | None = Field(default=None, ge=0, le=1)
    dx: float = Field(default=0, ge=-4000, le=4000)
    dy: float = Field(default=0, ge=-4000, le=4000)
    text: str | None = Field(default=None, max_length=4096)
    key: str | None = Field(default=None, max_length=32)


ALLOWED_KEYS = frozenset(
    {
        "Enter",
        "Tab",
        "Shift+Tab",
        "Escape",
        "Backspace",
        "Delete",
        "Space",
        "ArrowUp",
        "ArrowDown",
        "ArrowLeft",
        "ArrowRight",
        "Home",
        "End",
        "PageUp",
        "PageDown",
        "ControlOrMeta+A",
        "ControlOrMeta+C",
        "ControlOrMeta+V",
        "ControlOrMeta+X",
        "ControlOrMeta+Z",
    }
)


class FrameMeta(BaseModel):
    url: str = Field(default="", max_length=2048)
    title: str = Field(default="", max_length=300)
    logged_in: bool | None = None
    width: int = 0
    height: int = 0


class FrameAck(BaseModel):
    actions: list[InputAction] = Field(default_factory=list)
    closed: bool = False
    """The member finished (or the session was ended): close the page."""
    watching: bool = True
    """Someone is looking at the stream; when False the runner may send frames less often."""


class SessionEnd(BaseModel):
    reason: str = Field(default="", max_length=300)
    logged_in: bool | None = None
    failed: bool = False
    challenge: bool = False
    """A login check found the platform asking for a check (captcha, slider, SMS)."""
    exit_ip: str | None = Field(default=None, max_length=64)
    exit_location: str | None = Field(default=None, max_length=120)
    """The proxy exit a login check saw."""
