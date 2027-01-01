"""Messages between the server and a runner. Versioned by ``PROTOCOL``; both sides refuse others.

The server decides, the runner acts. It asks for commands (``Ask`` -> ``Work``), answers each one
with one or more ``CommandResult`` (a sign-in reports every step; the last has ``final``), and sends
``Happened`` for what nobody asked about: a window was closed, a conversation went idle, a line for
the log. Commands may be delivered twice when an answer is lost, so each has an id and the runner
does nothing twice. No token of a sign-in is ever part of a message;
when its owner moves a sign-in to another computer, it passes through here sealed (``moving``).
"""

import enum
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from thingprism.core.schemas import Reason
from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.providers.base import Activity, OpenMode, ShareGroup
from thingprism.integrations.proxies import ProxyEndpoint

PROTOCOL = 6
"""6: installing, upgrading and switching tools. Every new kind of command needs a new number: a computer
that does not know it cannot do what the page offers."""
PACKAGE_SECONDS = 600.0
"""How long the installer of a tool may take: people have slow lines."""


class Kind(enum.StrEnum):
    """What a runner can be asked to do."""

    DETECT = "detect"
    CANDIDATES = "candidates"
    TOOL_INSTALL = "tool_install"
    TOOL_UPGRADE = "tool_upgrade"
    TOOL_APPLY_ACCOUNT = "tool_apply_account"
    TOOL_REVERT_ACCOUNT = "tool_revert_account"
    SIGN_IN = "sign_in"
    SIGN_IN_PASTE = "sign_in_paste"
    SIGN_IN_CANCEL = "sign_in_cancel"
    SIGN_IN_PACK = "sign_in_pack"
    SIGN_IN_DROP = "sign_in_drop"
    SIGN_IN_BACK = "sign_in_back"
    SIGN_IN_KEY = "sign_in_key"
    SIGN_IN_UNPACK = "sign_in_unpack"
    LAUNCH = "launch"
    SWITCH = "switch"
    STOP = "stop"
    FOCUS = "focus"
    VERIFY = "verify"
    QUOTA = "quota"
    """With ``reset``, the number of an attempt: use a reset first. A computer from before 0.2.0 passes over
    it and only reads, which its answer shows."""
    USAGE_READ = "usage_read"
    CONVERSATIONS = "conversations"
    ACTION = "action"
    FORGET_ACCOUNT = "forget_account"
    FORGET_WINDOW = "forget_window"
    KEEP_FOLDER = "keep_folder"
    """Move a temporary window's folder to where the user wants it."""
    FORGET_FOLDER = "forget_folder"
    TOOLKIT_SCAN = "toolkit_scan"
    TOOLKIT_APPLY = "toolkit_apply"
    PROXY_CHECK = "proxy_check"
    CONVERSATION_EXPECT = "conversation_expect"
    CONVERSATION_PACK = "conversation_pack"
    CONVERSATION_PLACE = "conversation_place"
    CONVERSATION_AWAY = "conversation_away"
    """Taking one to another computer, see ``carrying``."""
    SCREEN_OPEN = "screen_open"
    LAST_WORDS = "last_words"
    """What a program said that ended right at its start, see ``screens.last_words``."""
    """Somebody wants to see a window: connect its screen to the server under the given number."""
    CUSTOM_CHECK = "custom_check"
    """Look for the program of a tool the user wants to add."""
    PAGE_OPEN = "page_open"
    PAGE_ACT = "page_act"
    PAGE_CHECK = "page_check"
    PAGE_FORGET = "page_forget"


_KINDS = frozenset(Kind)


class ProxySpec(BaseModel):
    kind: Literal["http", "https", "socks5"]
    host: str
    port: int
    username: str | None = None
    password: str | None = Field(default=None, repr=False)

    def endpoint(self) -> ProxyEndpoint:
        return ProxyEndpoint(self.kind, self.host, self.port, self.username, self.password)


class AccountSpec(BaseModel):
    """An account as a runner needs it. Its sign-in is in the directory made from ``id``."""

    id: uuid.UUID
    provider: str
    email: str | None = None
    """Who is expected to be signed in, as far as the server knows."""
    identity: str | None = None
    """The key of that person and their workspace at the vendor (``providers/common/who.py``)."""
    existing: bool = False
    """The sign-in that was already on the computer, used in the tool's original directory."""
    share: list[ShareGroup] = Field(default_factory=lambda: ["history", "skills", "mcp", "settings"])
    timezone: str | None = None
    locale: str | None = None
    cli_timezone: bool = False
    api_key: str | None = Field(default=None, repr=False)
    base_url: str | None = None
    options: dict[str, Any] = Field(default_factory=dict)


class ToolSpec(BaseModel):
    """What every command about an account carries."""

    account: AccountSpec
    proxy: ProxySpec | None = None
    tool_paths: dict[str, str] = Field(default_factory=dict)
    """``<provider>:<mode>`` -> the program the user chose, where it was not found by itself."""


class GatewayAt(BaseModel):
    """The gateway of the server this computer works for."""

    path: str = Field(pattern=r"^(/v1)?$")
    only_there: bool
    """It answers only programs on the server's own computer."""


class ServiceSpec(BaseModel):
    """What a window works with instead of a sign-in: an API key, or the gateway."""

    protocol: GatewayProtocol
    base_url: str = ""
    gateway: GatewayAt | None = None
    """Instead of an address: the computer knows where it reaches its server."""
    api_key: str = Field(default="", repr=False)
    model: str = ""
    small_model: str = ""


class LaunchSpec(ToolSpec):
    instance_id: uuid.UUID
    run_id: uuid.UUID
    name: str
    open_mode: OpenMode
    space: Literal["new", "copy", "original"] = "new"
    copy_from: str | None = None
    """``<instance id>/<account id>`` of the window whose settings are copied; None: the original's."""
    working_dir: str
    """Empty for a temporary window: the computer makes the folder and tells where it is."""
    temporary: bool = False
    args: str = ""
    terminal: str | None = None
    share: bool = True
    resume: str | None = None
    service: ServiceSpec | None = None
    """``account`` names the tool then and whose key it is. Nobody signs in to it, and its directory is the
    one that all such windows of this tool have."""


class SwitchSpec(BaseModel):
    to: LaunchSpec
    back: LaunchSpec
    """The start to go back to when the new account does not work out."""
    keep_conversation: bool = True
    wait_seconds: float = 600.0
    """How long to wait for the step the tool is in the middle of."""


class RunState(BaseModel):
    """One window as the runner sees it."""

    instance_id: uuid.UUID
    run_id: uuid.UUID
    account_id: uuid.UUID
    state: Literal["running", "ended", "unknown"]
    pid: int | None = None
    process_started_at: float | None = None
    started_at: datetime
    ended_at: datetime | None = None
    exit_code: int | None = None
    working_dir: str | None = None
    screen: bool = False
    conversation_id: str | None = None
    activity: Activity = Activity.UNKNOWN
    verified: bool = False
    reason: Reason | None = None


# ------------------------------------------------------------------ the conversation


class Command(BaseModel):
    id: uuid.UUID
    kind: Kind
    ref: str | None = None
    trace_id: str | None = None
    workspace_id: uuid.UUID | None = None
    """Whose log the steps belong to."""
    payload: dict[str, Any] = Field(default_factory=dict, repr=False)


class CommandResult(BaseModel):
    id: uuid.UUID
    final: bool = True
    ok: bool = True
    result: dict[str, Any] = Field(default_factory=dict)
    reason: Reason | None = None


class Hello(BaseModel):
    protocol: int = PROTOCOL
    version: str
    name: str = Field(max_length=80)
    os: str = Field(max_length=80)
    session_id: uuid.UUID
    """New with every start of the runner."""
    clock: datetime | None = None
    """What time it is there. Nothing here depends on it being right, see ``modules/devices/clocks.py``."""
    addresses: list[dict[str, str]] = Field(default_factory=list, max_length=32)
    runs: list[RunState] = Field(default_factory=list)
    """Windows found again after a restart."""


class Welcome(BaseModel):
    device_id: uuid.UUID
    workspace_id: uuid.UUID
    name: str


class Ask(BaseModel):
    wait_seconds: float = Field(default=20, ge=0, le=30)
    working: list[uuid.UUID] = Field(default_factory=list, max_length=1000)
    """Commands it has and has not finished telling about. Others it was given are given again."""
    awake: str | None = Field(default=None, max_length=16)
    """Whether it is being kept awake for a window, see ``awake.py``."""


class Work(BaseModel):
    commands: list[Command] = Field(default_factory=list)
    not_understood: list[uuid.UUID] = Field(default_factory=list)
    """Commands of a newer server. They are answered as that, and do not hold up the others."""
    keep_awake: bool | None = None
    """Whether it may be kept awake while a window works, as its owner has set. ``None``: not told."""

    @model_validator(mode="before")
    @classmethod
    def _sort_out(cls, data: Any) -> Any:
        commands = data.get("commands") if isinstance(data, dict) else None
        if not isinstance(commands, list):
            return data
        new = [c for c in commands if isinstance(c, dict) and c.get("kind") not in _KINDS]
        known = [c for c in commands if c not in new]
        return {**data, "commands": known, "not_understood": [c.get("id") for c in new]} if new else data


class WindowHere(BaseModel):
    """A window of this computer, as its owner may see it from a terminal there (``at_terminal.py``)."""

    id: uuid.UUID
    name: str
    tool: str
    state: str
    """``InstanceState`` of the server: ``stopped``, ``launching``, ``running``, ``failed`` …"""
    screen: bool = False
    """It is open in a terminal of ours, which can be looked at from anywhere."""
    run_id: uuid.UUID | None = None
    reason: Reason | None = None
    """Why it is in this state, when that has to be said."""


class WindowsHere(BaseModel):
    workspace: str
    windows: list[WindowHere] = Field(default_factory=list)


class OpenHere(BaseModel):
    window_id: uuid.UUID


class Happened(BaseModel):
    """Things nobody asked about, in the order they happened."""

    runs: list[RunState] = Field(default_factory=list)
    log: list[dict[str, Any]] = Field(default_factory=list)
    """``core.trace.LogEvent`` as JSON, redacted before it was written down."""
