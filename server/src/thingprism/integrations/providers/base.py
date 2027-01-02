"""What a vendor can do: the contract between a vendor's folder and everything else.

A ``Provider`` is a set of optional abilities. An ability that is ``None`` does not exist for that
vendor, and the interface leaves it out; no caller ever asks "is this vendor X?".

Two rules shape the types here:

- **Nothing finds the user's computer by itself.** Every function takes a ``Machine`` (system, home
  directory, environment, how to find a command) and explicit directories, so tests run against a
  temporary home and can never touch a real sign-in.
- **No token ever passes through.** Signing in, renewing and reading quotas are done by the
  official programs. What comes back is who is signed in (``Identity``) and numbers.

Changing this file affects every vendor: add fields with defaults, do not change existing ones.
"""

from __future__ import annotations

import enum
import fnmatch
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol, get_args
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from thingprism.core.reasons import reason
from thingprism.core.schemas import Reason, TokenCount
from thingprism.integrations.toolkit import editing

from .vendors import vendor

if TYPE_CHECKING:
    from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
    from thingprism.integrations.llm.upstream import Upstream
    from thingprism.integrations.toolkit.base import ToolFiles

# ------------------------------------------------------------------ what a vendor is


class ProviderKind(enum.StrEnum):
    TOOL = "tool"
    """An official program on the user's computer (command line, desktop app or both)."""
    API = "api"
    """An address and an API key."""
    WEB = "web"
    """An official web site, opened in a page of its own per account."""


class LoginMethod(enum.StrEnum):
    BROWSER = "browser"
    """The official page opens in the browser and sign-in continues by itself."""
    LINK = "link"
    """The user opens the link in any window and pastes back what the page shows."""
    DEVICE_CODE = "device_code"
    API_KEY = "api_key"
    EXISTING = "existing"
    """The sign-in that is already on this computer, used where it is."""
    APP = "app"
    """In the tool's own window, after it has opened."""
    WINDOW = "window"
    """On the official page, in this account's own web view."""


class Use(enum.StrEnum):
    """What people do with it. An account at one vendor may have a login for each."""

    WORK = "work"
    """A tool that works on files and folders, in its own window."""
    CHAT = "chat"
    GATEWAY = "gateway"
    """An interface other programs use with a key."""


class OpenMode(enum.StrEnum):
    DESKTOP = "desktop"
    CLI = "cli"


class ProviderOut(BaseModel):
    """What the interface knows about a vendor (``GET /providers``)."""

    id: str
    name: str
    vendor: str
    """The vendor's name; ``vendor_id`` is what vendors are grouped by."""
    vendor_id: str
    icon: str
    kind: ProviderKind
    use: Use
    personal_only: bool
    """The vendor allows one person only: never shared with members, never behind the gateway."""
    login_methods: list[LoginMethod]
    open_modes: list[OpenMode]
    unproven: dict[OpenMode, Reason] = Field(default_factory=dict)
    proven_on: dict[OpenMode, list[str]] = Field(default_factory=dict)
    """Of those in ``unproven``: the systems on which it may be opened all the same."""
    """Ways to open it that are not offered yet, and why."""
    needs_base_url: bool
    default_base_url: str | None = None
    """Of a service with an API key: its own address, as an account has it that was given no other."""
    supports: list[str]
    """``quota``, ``use_reset`` (a reset of it can be used from here), ``usage``, ``switch``, ``resume``,
    ``copy_space``, ``sign_in_per_space``, ``skills``, ``move``, ``mcp``, ``rules``, ``models``, ``proxy``
    (an account with a proxy can use it)."""
    panels: list[str] = Field(default_factory=list)
    options_schema: dict[str, Any] | None = None
    cli_install: dict[str, str] = Field(default_factory=dict)
    """System -> displayable official install command for this CLI."""
    cli_upgrade: dict[str, str] = Field(default_factory=dict)
    """System -> displayable official upgrade command for this CLI."""
    homepage: str = ""
    """Official docs or download page for installing this CLI."""
    desktop_name: str = ""
    """What its desktop app is called, where that is not the name of the tool."""
    cli_switch_protocols: list[str] = Field(default_factory=list)
    cli_switch_small_model: bool = False
    """It asks a second model for small tasks (titles, looking something up), which can be chosen too."""
    cli_switch_in_window: bool = False
    """One window alone can work with an API key or the gateway, without a change to the tool's settings."""
    cli_switch_needs_model: bool = False
    """Gateway protocols this CLI accepts directly via one-click account switch."""
    gateway_protocols: list[str] = Field(default_factory=list)
    """Gateway protocols this API vendor speaks (empty for non-API providers)."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Descriptor:
    id: str
    name: str
    vendor_id: str
    """A vendor of ``vendors.py``."""
    kind: ProviderKind
    use: Use
    personal_only: bool = False
    icon: str = ""
    """Icon id of the web app; the vendor's own id when empty."""
    login_methods: tuple[LoginMethod, ...] = ()
    """In the order they are offered; the first is the default."""
    needs_base_url: bool = False
    order: int = 100
    """Position in lists; vendors with the same number are sorted by name."""


# ------------------------------------------------------------------ the computer


System = Literal["macos", "windows", "linux"]
TRY_DESKTOP = "THINGPRISM_TRY_DESKTOP"
"""A variable with provider ids, for whoever tries a desktop app for real before it is switched on for all."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Machine:
    """The computer a vendor's program runs on. Always passed in, never looked up."""

    system: System
    home: Path
    environ: Mapping[str, str] = field(default_factory=dict, repr=False)
    """The environment of the user's login shell, not of this process."""
    find_command: Callable[[str], Path | None] = lambda _name: None
    app_dirs: tuple[Path, ...] = ()
    """Where desktop apps are installed (``/Applications``, ``%LOCALAPPDATA%\\Programs`` …)."""


class CliActiveConfig(BaseModel):
    """Non-secret summary of what a local CLI's configuration currently points to."""

    base_url: str | None = None
    model: str | None = None
    small_model: str | None = None
    """For small tasks, where that is another one."""
    managed: bool = False
    config_path: str = ""


class ApplyBothModels(Protocol):
    def __call__(
        self,
        machine: Machine,
        protocol: GatewayProtocol,
        base_url: str,
        api_key: str,
        model: str | None,
        backups: Path,
        small_model: str | None,
    ) -> Path: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class CliApiSwitch:
    """Points the user's own copy of this tool at an API key, and back. Only our entries change, after a
    backup; what stood in their place comes back with ``revert``. The files are those the vendor documents,
    and a sign-in of a subscription is neither read nor sent to the other service."""

    protocols: tuple[GatewayProtocol, ...]
    """Gateway protocols this CLI speaks natively, preferred first."""
    apply: Callable[[Machine, GatewayProtocol, str, str, str | None, Path], Path]
    """(machine, protocol, base_url, api_key, model, backups) -> primary config file written."""
    inspect: Callable[[Machine, Path], CliActiveConfig | None] | None = None
    """(machine, backups): where it points now and whether that is ours. Never a key."""
    revert: Callable[[Machine, Path], Path | None] | None = None
    """(machine, backups) -> the file, or None when nothing of ours was there any more."""
    needs_model: bool = False
    """The tool has to be told a model of the other service by name; there is no default."""
    apply_both: ApplyBothModels | None = None
    """For a tool that asks a second model for small tasks: ``apply`` with that one as well. ``None`` for it:
    the same as for everything else, never one that only the vendor itself has."""
    in_window: bool = False
    """One window alone can be started with it (``LaunchRequest.service``), by arguments and variables, with
    these files left as they are."""

    def point(
        self,
        machine: Machine,
        protocol: GatewayProtocol,
        base_url: str,
        api_key: str,
        model: str | None,
        backups: Path,
        small_model: str | None = None,
    ) -> Path:
        with editing.putting(api_key):
            if self.apply_both is None:
                return self.apply(machine, protocol, base_url, api_key, model, backups)
            return self.apply_both(machine, protocol, base_url, api_key, model, backups, small_model)


@dataclass(frozen=True, slots=True, kw_only=True)
class CliProgram:
    """An official command line program and where it hides when it is not on the path."""

    command: str
    folders: tuple[str, ...] = ()
    """Vendor-specific folders, ``~/…`` for the home directory. Common ones are searched anyway."""
    version_args: tuple[str, ...] = ("--version",)
    says: str = ""
    """A word its version output contains, to tell it from another program of the same name."""
    install: Mapping[System, tuple[str, ...]] = field(default_factory=dict)
    """Fixed official argv per OS to install this CLI. Never executed through a shell."""
    upgrade: Mapping[System, tuple[str, ...]] = field(default_factory=dict)
    """Fixed official argv per OS to upgrade this CLI."""
    homepage: str = ""
    """Official installation or documentation link."""
    package_before: str = ""
    """What its npm package was called before. The new one brings the same command, and npm puts it in the
    place of the old one only when it is told to (``npm.in_place_of``)."""
    api_switch: CliApiSwitch | None = None
    """Optional one-click writer for switching this CLI onto an API key / custom gateway account."""


@dataclass(frozen=True, slots=True)
class StoreApp:
    """An app from the Microsoft Store. Its folder changes with every update and its program must not be run
    by its path, so it is looked up and started in a way of its own (``runner/instances/store.py``)."""

    package: str
    """The name of its package, e.g. ``Maker.Example``."""
    programs: tuple[str, ...] = ()
    """Relative to the package, the newest name first. Empty: that it is there is known, but not how to start
    it."""
    app: str = "App"
    """Which app of the package: ``Application Id`` in its manifest."""


@dataclass(frozen=True, slots=True, kw_only=True)
class DesktopProgram:
    """An official desktop app on each system. An empty field: not available there."""

    name: str = ""
    """What the app is called, where that is not the name of the tool."""
    macos: tuple[str, ...] = ()
    """Bundle names in the applications folders, e.g. ``Example.app``. Of several the first is preferred."""
    macos_ids: Mapping[str, str] = field(default_factory=dict)
    """Bundle name -> the bundle identifier it must have, where another app has the same name."""
    windows: tuple[str, ...] = ()
    """Executables relative to an applications folder, e.g. ``Example\\Example.exe``."""
    windows_store: StoreApp | None = None
    """The same app from the Microsoft Store."""
    linux: tuple[str, ...] = ()
    """Commands or absolute paths."""
    user_data_flag: str = "--user-data-dir={path}"
    copyable: tuple[str, ...] = ()
    """What "copy an existing space" takes along from the window data: settings, extensions, window
    layout. Everything else stays behind, so a sign-in or a cookie can never be copied by accident."""
    default_data: Mapping[str, str] = field(default_factory=dict)
    """System -> folder of the window data the app uses by itself (``~``, ``%APPDATA%``)."""
    bundled_cli: Mapping[str, str | tuple[str, ...]] = field(default_factory=dict)
    """System -> the command line tool inside the app, relative to it; several places where versions of the
    app differ. Used to ask who is signed in when the user has only the app."""
    sign_in_in_window_data: bool = False
    """The sign-in lives in the window data and not in the account's directory: a new space has to be
    signed in once, and the original space uses whoever is signed in there."""
    sign_in_alone: bool = False
    """Its sign-in returns through a link that any open window of the app may catch. So while a new space
    is signed in, no other window of the app may be open; afterwards several can run."""
    window_identity: Callable[[Path], Identity | None] | None = None
    """Who is signed in in this window data, from something that is no secret. None: cannot be told."""
    unproven: str = ""
    """A reason code: built, but not yet tried with the real app. The interface shows the mode greyed out
    with this reason, and starting it is refused. Removing this line switches it on."""
    proven_on: frozenset[System] = frozenset()
    """Where it was tried with the real app, while ``unproven`` stands for the other systems."""
    sign_in_hint: str = ""
    """A reason code: how to sign in in a new window, where that takes more than being told to."""


# ------------------------------------------------------------------ an account's directory

ShareGroup = Literal["history", "skills", "mcp", "settings"]
ALL_GROUPS: frozenset[ShareGroup] = frozenset({"history", "skills", "mcp", "settings"})


@dataclass(frozen=True, slots=True, kw_only=True)
class Shared:
    """Something every account sees the same copy of, linked to the tool's original directory."""

    name: str
    group: ShareGroup
    """What it belongs to; an account may turn a group off."""
    kind: Literal["dir", "file"] = "dir"
    copy_fallback: bool = True
    """Files only: where the system refuses links (Windows without developer mode), keep a copy that
    is reconciled before each start. False for files that are only appended to: two copies would
    drift apart, so there the account keeps its own."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Homes:
    """The directories one launch or command works with."""

    account: Path | None
    """This account's directory. None: the tool's original directory, used where it is."""
    original: Path
    """The directory the tool uses by itself, e.g. ``~/.example``."""
    share: frozenset[ShareGroup] = ALL_GROUPS
    """The groups of ``Shared`` this account takes part in."""
    one_way: bool = False
    """Settings come from the original and never go back. For windows with another service (``Service``): what
    is chosen in one of them, such as a model, is known to that service alone."""

    @property
    def used(self) -> Path:
        return self.account or self.original


class Identity(BaseModel):
    """Who is signed in. Never a token."""

    email: str | None = None
    plan: str | None = None
    """As the vendor calls it, e.g. ``Pro``."""
    key: str | None = Field(default=None, max_length=64)
    """A fingerprint of the vendor's account id, to tell two accounts apart. Not reversible. Compared only
    with ``common/who.py``: it may have a second part, for the workspace at the vendor."""
    workspace: str | None = Field(default=None, max_length=120)
    """What the vendor calls the workspace or organisation this sign-in is for, where one person may be in
    several. ``None``: not told, or the person's own."""
    hint: str | None = Field(default=None, max_length=32)
    """The masked installation id the official program made for itself, to show it is its own."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Movable:
    """The account's sign-in can be taken to another computer of the same person: it is no more than these
    files. A vendor says so only when its program keeps the sign-in nowhere else and accepts the files on
    another computer. An id the program made for this computer is not among them."""

    files: tuple[str, ...]
    """Names in the account's directory, all of them ``private``."""


class Isolation(Protocol):
    """How one account is kept apart from another."""

    @property
    def private(self) -> tuple[str, ...]:
        """Names (``fnmatch`` patterns) that hold the sign-in, the identity or running state. Never
        linked, never copied, never sent anywhere."""
        ...

    @property
    def shared(self) -> tuple[Shared, ...]: ...

    @property
    def scrub(self) -> tuple[str, ...]:
        """Environment variables (patterns) that would point the tool at another sign-in or service.
        Removed before every start, on top of the general ones."""
        ...

    def original(self, machine: Machine) -> Path: ...

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        """The variables that make the tool use this directory; empty for the original one."""
        ...

    def prepare(self, homes: Homes, machine: Machine) -> None:
        """Before every start, after the links are in place: what linking cannot do."""
        ...

    def identity(self, call: ToolCall) -> Identity | None:
        """Who is signed in in this directory, or None. Raises ``ToolFailed`` when that cannot be
        told: not knowing is different from nobody being signed in."""
        ...


# ------------------------------------------------------------------ calling the official program


class ToolFailed(Exception):
    """The official program could not be run or gave no usable answer."""

    def __init__(self, reason: Reason) -> None:
        super().__init__(reason.text)
        self.reason = reason


@dataclass(frozen=True, slots=True, kw_only=True)
class ToolCall:
    """Everything needed to run the official program for one account, already isolated."""

    program: Path
    tool: str
    """The tool's name, for messages."""
    homes: Homes
    env: Mapping[str, str] = field(repr=False)
    """The complete environment: cleaned, pointed at the account's directory, with its proxy."""
    machine: Machine = field(repr=False)
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None
    timeout: float = 45.0
    asked: bool = False
    """A person has just asked for this, for this one account. Only then may a quota be read in a way the
    tool does not document for it: never in the background, for a pool, or because a page is opened."""


# ------------------------------------------------------------------ signing in


class SignInState(enum.StrEnum):
    STARTING = "starting"
    WAITING_BROWSER = "waiting_browser"
    WAITING_PASTE = "waiting_paste"
    WAITING_CODE = "waiting_code"
    CHECKING = "checking"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SignInProgress(BaseModel):
    """Where a sign-in is. Holds the link and the device code, which are for the user to see."""

    state: SignInState = SignInState.STARTING
    url: str | None = None
    user_code: str | None = None
    reason: Reason | None = None
    identity: Identity | None = None
    expires_at: datetime | None = None

    @property
    def over(self) -> bool:
        return self.state in (SignInState.DONE, SignInState.FAILED, SignInState.CANCELLED)


class SignInRun(Protocol):
    """One sign-in in progress. ``run`` blocks until it is over; the others come from other threads."""

    def run(self) -> SignInProgress: ...

    def paste(self, text: str) -> Reason | None:
        """Hand over what the user pasted. A reason: it was not accepted, and why."""
        ...

    def cancel(self) -> None: ...

    @property
    def output(self) -> list[str]:
        """The last lines the official program printed, for the log. Not redacted yet."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class SignInRequest:
    method: LoginMethod
    call: ToolCall
    report: Callable[[SignInProgress], None]
    """Called on every change."""
    open_url: Callable[[str], None]
    """Opens the browser on this computer."""
    timeout: float = 600.0


class SignIn(Protocol):
    @property
    def exclusive(self) -> str:
        """Sign-ins that share a name run one after another: the official program listens on one
        fixed port. Empty: any number at the same time."""
        ...

    def start(self, request: SignInRequest) -> SignInRun: ...


# ------------------------------------------------------------------ starting


@dataclass(frozen=True, slots=True, kw_only=True)
class Service:
    """What one window works with instead of the vendor's own service: an API key, or our gateway."""

    protocol: GatewayProtocol
    base_url: str
    api_key: str = field(repr=False)
    """Goes into a variable of the window. Arguments can be read by every program of the computer."""
    model: str = ""
    small_model: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class LaunchRequest:
    mode: OpenMode
    program: Path
    homes: Homes
    machine: Machine = field(repr=False)
    working_dir: Path
    env: Mapping[str, str] = field(repr=False)
    """The complete environment, as in ``ToolCall``."""
    user_data: Path | None = None
    """The window data of this start; None: the app's own default."""
    resume: str | None = None
    args: tuple[str, ...] = ()
    """What the user typed under "start arguments"."""
    proxy: str | None = None
    """Local relay as ``http://127.0.0.1:port`` without credentials, for a browser engine's switch."""
    locale: str | None = None
    timezone: str | None = None
    options: BaseModel | None = None
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None
    service: Service | None = None
    """Only for a tool that says it can (``CliApiSwitch.in_window``). Then nobody is signed in there."""
    version: Callable[[], tuple[int, ...]] = tuple
    """Asks the program for its version, e.g. ``(1, 20, 3)``: for an argument that older ones refuse. Empty
    when it does not say. It takes a moment, so only whoever needs it asks."""
    own_file: Path | None = None
    """Where ``LaunchPlan.own_file`` will be, to name it in an argument. None: this start has none."""


@dataclass(frozen=True, slots=True, kw_only=True)
class LaunchPlan:
    """The arguments and extra variables of one start. How the program is started (in a terminal,
    through ``open``, directly) is the runner's business."""

    args: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=dict, repr=False)
    own_file: str | None = field(default=None, repr=False)
    """A text for this window alone that is not for an argument, because others can read those. Only the user
    can read the file, and it goes with the window."""


class Launch(Protocol):
    def plan(self, request: LaunchRequest) -> LaunchPlan: ...


class Conversation(BaseModel):
    """An earlier conversation, from the tool's own files: its title, never its content."""

    id: str = Field(max_length=128)
    title: str = Field(default="", max_length=200)
    project: str = ""
    began_at: datetime | None = None
    """By its own file. It decides whose it is: one from before the window it goes on in was not made there.
    None, not told, counts as before."""
    updated_at: datetime


class Activity(enum.StrEnum):
    BUSY = "busy"
    IDLE = "idle"
    WAITING = "waiting"
    """The tool asks the user to approve something."""
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True, kw_only=True)
class Doing:
    """What a running tool is at."""

    conversation_id: str | None = None
    activity: Activity = Activity.UNKNOWN


class Carried(Protocol):
    """How a conversation is taken to another computer: which files are its own, and where they go."""

    def find(self, home: Path, conversation: str) -> dict[str, Path]:
        """Its files by names that mean the same on every computer. Empty: it is not here."""
        ...

    def place(self, home: Path, conversation: str, files: Mapping[str, bytes], working_dir: Path) -> None:
        """Write them where the tool finds them from ``working_dir``. Raises ``ToolFailed`` rather than
        replacing anything. Names and contents come from another computer."""
        ...

    def put_away(self, home: Path, conversation: str) -> None:
        """The tool shall not find it here any more. It can be brought back by renaming it."""
        ...


class Conversations(Protocol):
    @property
    def tells(self) -> frozenset[Activity]:
        """What ``current`` can say of this tool. The interface promises no more than that."""
        ...

    def recent(self, call: ToolCall, limit: int) -> list[Conversation]:
        """Newest first. Raises ``ToolFailed`` when the tool cannot tell."""
        ...

    def current(
        self, homes: Homes, *, pid: int, working_dir: Path, since: datetime, resumed: str | None
    ) -> Doing:
        """The conversation of the process ``pid`` and whether it is in the middle of a step.
        Everything that cannot be told for certain stays unknown."""
        ...


# ------------------------------------------------------------------ quota and usage


class QuotaWindow(BaseModel):
    kind: Literal["five_hour", "day", "week", "month", "credits"]
    scope: str = Field(default="", max_length=64)
    """Empty for the account as a whole, else the model group the limit is for."""
    remaining: int | None = Field(default=None, ge=0, le=100)
    """Percent left. None: unknown, which is never shown as 0."""
    amount: str | None = Field(default=None, max_length=64)
    resets_at: datetime | None = None


class Resets(BaseModel):
    """How often the quota can be filled up at once: something vendors give now and then, and that lapses."""

    count: int = Field(ge=0)
    until: list[datetime] = Field(default_factory=list)
    """When they lapse, as far as the vendor says: there may be fewer moments than resets."""


class QuotaReading(BaseModel):
    windows: list[QuotaWindow] = Field(default_factory=list)
    resets: Resets | None = None
    """``None``: the vendor does not say. Never a part of what is left."""
    workspace: str | None = Field(default=None, max_length=32)
    """Whose numbers they are, where one person may be in several workspaces: the second part of
    ``Identity.key``."""
    source: str = Field(max_length=48)
    observed_at: datetime
    plan: str | None = None
    error: Reason | None = None
    balance: float | None = None
    """An amount that is left, as a number in the service's own currency: only to tell whether it is below
    what the user has set. What is shown is ``QuotaWindow.amount``."""
    asked_a_model: bool = False
    """Reading it has used some of the plan, by the tool's own answer. With this version of the tool that
    way is not taken again (``runner/instances/costly.py``)."""


class ResetOutcome(enum.StrEnum):
    """How an attempt to use a reset has ended, as the vendor says."""

    DONE = "done"
    BEFORE = "before"
    """This same attempt had worked already; only its answer was lost."""
    NOTHING = "nothing"
    """No limit could be filled up now. The reset is still there."""
    NONE_LEFT = "none_left"


class ResetUnsure(ToolFailed):
    """It was asked for and nobody knows whether it was done. A plain ``ToolFailed``: it was not."""


class UseReset(Protocol):
    def __call__(
        self, call: ToolCall, attempt: str, check: Callable[[Identity | None], None], now: datetime
    ) -> tuple[ResetOutcome, QuotaReading | None]:
        """Have the vendor fill up the quota, which uses one of the resets and cannot be undone. ``attempt``:
        the same text is the same attempt, which never uses a second one. ``check`` gets who is signed in
        before anything is sent, and raises when that is not who it is for. Comes back with what is left
        afterwards, where that could be read."""
        ...


class Quota(Protocol):
    def read(self, call: ToolCall, now: datetime) -> QuotaReading:
        """Remaining quota as the official program reports it: by a documented way, or from what it notes
        down by itself. Any other way only when ``call.asked``. A failure is a reading with ``error``,
        never zeros."""
        ...


class AskService(Protocol):
    def __call__(self, path: str, *, signed: bool = True) -> dict[str, Any]:
        """GET from the service's own address, with the account's key unless it is not ``signed``."""
        ...


class Balance(Protocol):
    """What is left of an API key, asked of the service by a way its vendor documents. Whatever goes wrong on
    the way is not its business; an answer that does not look as documented may fail with a ``KeyError``,
    ``TypeError`` or ``ValueError``."""

    @property
    def hosts(self) -> tuple[str, ...]:
        """The vendor's own addresses it is documented for, the usual one first. An account with another
        address, such as a relay, is not asked: nobody knows what it would do with such a request."""
        ...

    def read(self, host: str, ask: AskService, now: datetime) -> QuotaReading: ...


class UsageRecord(BaseModel):
    """One answer of a model, as the tool noted it down. Counts and names only, never content."""

    external_id: str = Field(max_length=200)
    """The vendor's message or response id. The same id is the same answer, wherever it turns up."""
    at: datetime
    model: str | None = Field(default=None, max_length=120)
    conversation_id: str | None = Field(default=None, max_length=128)
    project: str | None = Field(default=None, max_length=1024)
    tokens: TokenCount
    raw: dict[str, Any] = Field(default_factory=dict)
    """The vendor's own usage object, so a wrong rule can be corrected by counting again."""


class UsageBatch(BaseModel):
    records: list[UsageRecord] = Field(default_factory=list)
    cursor: dict[str, Any] = Field(default_factory=dict)
    """Where to go on next time. Opaque to everyone but the vendor's reader."""
    more: bool = False
    """There was more than one batch holds: ask again at once."""


class Usage(Protocol):
    def read(self, home: Path, cursor: Mapping[str, Any], limit: int) -> UsageBatch: ...


# ------------------------------------------------------------------ official pages


class PageReading(BaseModel):
    """What an official page showed at one moment, noted by the shell or the remote browser with one
    fixed script for all sites. The page is not trusted: everything here is text it could make up."""

    url: str = Field(default="", max_length=2048)
    """Without its query, which may hold a sign-in code."""
    sign_in_shown: bool = False
    """A visible button or link says "sign in"."""
    composer_shown: bool = False
    """There is a field to write a message in."""
    lines: list[str] = Field(default_factory=list, max_length=60)
    """Visible lines around a match of ``WebPage.quota_near``; nothing else of the page is read."""


@dataclass(frozen=True, slots=True, kw_only=True)
class WebPage:
    """An official site, shown in a view of its own for every account.

    The site is a stranger: it gets no access to ThingPrism, and may only go to the hosts named here.
    Who is signed in is told from what it shows, never from a cookie."""

    url: str
    hosts: tuple[str, ...]
    """Hosts of the site. Those and everything below them open in the view."""
    sign_in_hosts: tuple[str, ...] = ()
    """Where its sign-in happens (its own account service, Google, Apple …). Allowed as well."""
    signed_out: tuple[str, ...] = ()
    """Patterns (``fnmatch``) of ``host/path`` that only somebody who is signed out sees."""
    quota_near: str = ""
    """A regular expression for a line of the quota. Empty: the site shows none."""
    parse_quota: Callable[[list[str], datetime], QuotaReading | None] | None = None
    """Reads the lines around it. None: not recognised, which is unknown and not zero."""

    def signed_in(self, seen: PageReading) -> bool | None:
        """None: cannot be told from this moment of the page (loading, a dialog, a changed design)."""
        parts = urlsplit(seen.url)
        host, address = parts.hostname or "", f"{parts.hostname or ''}{parts.path}"
        if any(fnmatch.fnmatch(address, p) for p in self.signed_out) or within(host, self.sign_in_hosts):
            return False
        if not within(host, self.hosts):
            return None
        if seen.sign_in_shown:
            return False
        return True if seen.composer_shown else None


def within(host: str, hosts: tuple[str, ...]) -> bool:
    return any(host == h or host.endswith(f".{h}") for h in hosts)


# ------------------------------------------------------------------ a vendor's own extras


@dataclass(frozen=True, slots=True, kw_only=True)
class ActionContext:
    options: BaseModel | None = None
    call: ToolCall | None = None
    """For ``where="device"``."""


class ActionResult(BaseModel):
    ok: bool
    message: str | None = Field(default=None, max_length=300)
    reason: Reason | None = None
    data: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Action:
    """Something only this vendor can do, offered under the account's menu."""

    name: str
    label: str
    run: Callable[[ActionContext], ActionResult]
    risk: Literal["low", "high"] = "low"
    """``high`` is confirmed by the user first."""
    where: Literal["server", "device"] = "device"


# ------------------------------------------------------------------ the vendor


@dataclass(frozen=True, slots=True, kw_only=True)
class Provider:
    descriptor: Descriptor
    cli: CliProgram | None = None
    desktop: DesktopProgram | None = None
    isolation: Isolation | None = None
    tells_identity: bool = True
    """Whether ``isolation.identity`` can say who is signed in. If not, nothing is compared before a start,
    and the window does not claim to be verified."""
    keeps_to_proxy: bool = True
    """Whether everything it sends goes through ``HTTPS_PROXY``. If that is not so, or known not to be so
    reliably, an account with a proxy is never started with it: it would show the computer's own address."""
    sign_in: SignIn | None = None
    movable: Movable | None = None
    launch: Launch | None = None
    conversations: Conversations | None = None
    carried: Carried | None = None
    """None: its conversations stay on the computer they were led on."""
    opens_earlier: frozenset[str] = frozenset()
    """The start arguments with which the tool goes on with an earlier conversation, the short ones too."""
    quota: Quota | None = None
    balance: Balance | None = None
    use_reset: UseReset | None = None
    """None: a reset the vendor has given is used on its own page. Called for a person who has just said so,
    from one place only (``runner/resets.py``): never by a rule, a pool or a clock."""
    usage: Usage | None = None
    toolkit: ToolFiles | None = None
    gateway: Upstream | None = None
    web: WebPage | None = None
    hosts: tuple[str, ...] = ()
    """Official hosts, to see whether a proxy reaches the vendor (a TLS connection, nothing more)."""
    options_model: type[BaseModel] | None = None
    actions: tuple[Action, ...] = ()
    panels: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return self.descriptor.id

    @property
    def desktop_on(self) -> frozenset[System]:
        """The systems on which its desktop app may be opened."""
        if self.desktop is None:
            return frozenset()
        if not self.desktop.unproven or self.id in os.environ.get(TRY_DESKTOP, "").split(","):
            return frozenset(get_args(System))
        return self.desktop.proven_on

    def opens_on(self, system: System) -> tuple[OpenMode, ...]:
        return tuple(m for m in self.open_modes if m is not OpenMode.DESKTOP or system in self.desktop_on)

    @property
    def open_modes(self) -> tuple[OpenMode, ...]:
        if self.launch is None:
            return ()
        modes: list[OpenMode] = []
        if self.desktop is not None and self.desktop_on:
            modes.append(OpenMode.DESKTOP)
        if self.cli is not None:
            modes.append(OpenMode.CLI)
        return tuple(modes)

    @property
    def supports(self) -> tuple[str, ...]:
        """What the interface may offer, derived from the abilities so the two cannot disagree."""
        can = {
            "quota": self.quota is not None or bool(self.web and self.web.parse_quota),
            "balance": self.balance is not None,
            "use_reset": self.use_reset is not None,
            "usage": self.usage is not None,
            "switch": self.launch is not None and self.isolation is not None,
            "resume": self.launch is not None and self.conversations is not None,
            "copy_space": OpenMode.DESKTOP in self.open_modes
            and bool(self.desktop and self.desktop.copyable),
            "sign_in_per_space": OpenMode.DESKTOP in self.open_modes
            and bool(self.desktop and self.desktop.sign_in_in_window_data),
            "move": self.movable is not None,
            "models": self.gateway is not None,
            "proxy": self.keeps_to_proxy,
            "move_conversation": self.carried is not None,
            "waiting": self.conversations is not None and Activity.WAITING in self.conversations.tells,
            "finished": self.conversations is not None
            and {Activity.BUSY, Activity.IDLE} <= self.conversations.tells,
        }
        return tuple(name for name, value in can.items() if value) + tuple(
            getattr(self.toolkit, "supports", ())
        )

    def describe(self) -> ProviderOut:
        d = self.descriptor
        return ProviderOut(
            id=d.id,
            name=d.name,
            vendor=vendor(d.vendor_id).name,
            vendor_id=d.vendor_id,
            icon=d.icon or d.id,
            kind=d.kind,
            use=d.use,
            personal_only=d.personal_only,
            login_methods=list(d.login_methods),
            open_modes=list(self.open_modes),
            proven_on={OpenMode.DESKTOP: sorted(self.desktop_on)}
            if self.desktop is not None and self.desktop.unproven and self.desktop_on
            else {},
            unproven={OpenMode.DESKTOP: reason(self.desktop.unproven)}
            if self.launch is not None and self.desktop is not None and self.desktop.unproven
            else {},
            needs_base_url=d.needs_base_url,
            default_base_url=next(filter(None, self.gateway.addresses.values()), None)
            if self.gateway
            else None,
            supports=list(self.supports),
            panels=list(self.panels),
            options_schema=self.options_model.model_json_schema() if self.options_model else None,
            cli_install={sys: " ".join(argv) for sys, argv in self.cli.install.items()} if self.cli else {},
            cli_upgrade={sys: " ".join(argv) for sys, argv in self.cli.upgrade.items()} if self.cli else {},
            homepage=self.cli.homepage if self.cli else "",
            desktop_name=self.desktop.name if self.desktop else "",
            cli_switch_protocols=list(self.cli.api_switch.protocols)
            if self.cli and self.cli.api_switch
            else [],
            cli_switch_small_model=bool(self.cli and self.cli.api_switch and self.cli.api_switch.apply_both),
            cli_switch_in_window=bool(self.cli and self.cli.api_switch and self.cli.api_switch.in_window),
            cli_switch_needs_model=bool(self.cli and self.cli.api_switch and self.cli.api_switch.needs_model),
            gateway_protocols=list(self.gateway.addresses) if self.gateway else [],
        )

    def action(self, name: str) -> Action | None:
        return next((a for a in self.actions if a.name == name), None)
