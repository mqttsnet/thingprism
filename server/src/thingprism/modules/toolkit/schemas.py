"""What the toolkit API takes and gives."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from thingprism.core.schemas import Reason

ToolkitKind = Literal["skill", "mcp", "rule"]
ToolkitStatus = Literal["ok", "needs_login", "failed", "differs"]


class ToolkitOrigin(BaseModel):
    """Where something comes from."""

    code: str
    """``own``, ``github``, ``team``, ``cc_switch``, ``shared`` or the id of a tool."""
    text: str


class ToolkitTool(BaseModel):
    """One tool of an MCP server."""

    name: str
    description: str = ""
    enabled: bool = True


class ToolkitItemOut(BaseModel):
    id: uuid.UUID
    kind: ToolkitKind
    name: str
    description: str
    source: ToolkitOrigin
    managed_by: ToolkitOrigin | None
    """Another program owns it: it can be switched on and off here, but not changed or removed."""
    version: str | None
    update_to: str | None
    enabled_for: list[str]
    """Providers that have it switched on."""
    fixed_for: list[str]
    """Those that have it through a folder they share, and cannot switch it off alone."""
    status: ToolkitStatus
    status_reason: Reason | None
    differs_in: str | None
    """A provider that has it in another form than the rest."""
    tools: list[ToolkitTool]
    tokens: int | None
    scripts: int
    public: bool
    builtin: bool
    signed_in: bool
    """ThingPrism itself is signed in there, for reading its tools and for the gateway. The official
    tools sign in themselves."""
    on_device: bool
    """It is on this computer. Otherwise it is the workspace's, and switching it on puts it there."""


class ToolkitUpdate(BaseModel):
    """What an update has changed in a skill, by the names of its files."""

    version_before: str | None
    version: str | None
    at: datetime
    added: list[str]
    changed: list[str]
    removed: list[str]
    scripts: list[str]
    """Of those added: what can run."""
    backup: str | None
    """Where the files from before are, on the computer."""


class ToolkitRenewed(ToolkitItemOut):
    last_update: ToolkitUpdate | None


class ToolkitRenewIn(BaseModel):
    replace: bool = False
    """Also what somebody has changed since. It stays in the backups."""


class ToolkitItemDetail(ToolkitItemOut):
    transport: Literal["remote", "local", "builtin"] | None
    address: str | None
    """An address or a command line, without anything secret."""
    secret_label: str | None
    """The name of the header or variable whose value is kept secret."""
    content: str | None
    files: list[str]
    script_files: list[str]
    last_update: ToolkitUpdate | None


class ToolkitCheckIn(BaseModel):
    kind: ToolkitKind
    text: str = Field(min_length=1, max_length=100_000)
    """An address, a command, a piece of configuration, a GitHub address or a folder."""


class ToolkitChoice(BaseModel):
    """One of several things found; its ``text`` can be checked and added by itself."""

    name: str
    description: str
    text: str


class ToolkitPreview(BaseModel):
    kind: ToolkitKind
    name: str
    description: str
    tools: list[ToolkitTool]
    tokens: int | None
    scripts: int
    problem: Reason | None
    """Why it does not work. A server can be added all the same, for example to sign in later."""
    choices: list[ToolkitChoice]


class ToolkitItemIn(BaseModel):
    kind: ToolkitKind
    text: str = Field(min_length=1, max_length=100_000)
    name: str | None = Field(default=None, max_length=80)
    enabled_for: list[str] = Field(default_factory=list, max_length=50)
    tools: list[ToolkitTool] | None = Field(default=None, max_length=500)
    share: bool = False
    """For everybody in the workspace, not only on this computer."""


class ToolkitItemUpdate(BaseModel):
    """Only the fields that are sent change."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    content: str | None = Field(default=None, max_length=100_000)
    public: bool | None = None
    tools: list[ToolkitTool] | None = Field(default=None, max_length=500)


class ToolkitSwitch(BaseModel):
    provider: str
    enabled: bool


class ToolkitColumn(ToolkitSwitch):
    kind: ToolkitKind


class ToolkitSignInOut(BaseModel):
    url: str
    """The page to open in the user's browser. When the sign-in is done there, the item changes by
    itself (``list.changed`` of ``toolkit``)."""


class ToolkitFailure(BaseModel):
    id: uuid.UUID
    reason: Reason


class ToolkitColumnResult(BaseModel):
    changed: list[uuid.UUID]
    """What was switched; switching these back undoes it."""
    failed: list[ToolkitFailure]


class ToolkitUnify(BaseModel):
    provider: str | None = None
    """Whose form everybody gets; empty: the one most of them have."""


class ToolkitSourceOut(BaseModel):
    id: str
    name: str
    path: str
    count: int
    present: bool
    enabled: bool
    problem: Reason | None


class ToolkitSourceIn(BaseModel):
    id: str
    enabled: bool


class ToolkitSynced(BaseModel):
    added: list[ToolkitItemOut]
    changed: int
    synced_at: datetime
