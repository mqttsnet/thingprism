import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, SecretStr

from thingprism.core.schemas import Reason
from thingprism.integrations.bundle import MAX_FILE
from thingprism.integrations.providers.base import Use
from thingprism.modules.proxies.schemas import ProxyExit

from .content import MAX_ACCOUNTS, Key

IfHere = Literal["skip", "replace", "both"]


class TransferExport(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_ACCOUNTS)
    """Any login of an account stands for the whole account."""
    password: SecretStr = Field(max_length=1024)
    """Locks the file. Nobody can open it without."""
    my_password: SecretStr = Field(max_length=256)
    """The member's own password: keys, proxy passwords and sign-ins leave only when they are really there."""


class TransferMove(TransferExport):
    """As an export, and the sign-ins go along: afterwards this computer has none of them."""


class MoveItemOut(BaseModel):
    account_id: uuid.UUID | None
    name: str
    provider: str
    state: Literal["waiting", "packed", "failed"]
    """``failed``: it stays where it is, and is signed in once over there."""
    reason: Reason | None
    taken: bool
    """It works on another computer of this server already."""


class MoveOut(BaseModel):
    id: uuid.UUID
    state: Literal["packing", "ready", "away", "arrived", "back", "failed"]
    """``ready``: fetch the file. ``away``: it was fetched; say later whether it works over there."""
    started_at: datetime
    use_until: datetime
    """The other computer takes the sign-ins in until then."""
    may_come_back: bool
    """The sign-ins can return to where they were: before the file was fetched, and once it is too old."""
    items: list[MoveItemOut]
    waiting: bool
    """It was decided, and the computer the sign-ins are on has not said yet that it is done. A live event
    ``moves`` tells when it has."""
    trace_id: str | None


class LockedFile(BaseModel):
    """An export file and its password. Both are used for this one request and kept nowhere."""

    file: str = Field(max_length=(MAX_FILE + 2) // 3 * 4 + 4)
    """The ``.tpx`` file in base64."""
    password: SecretStr = Field(max_length=1024)


class TransferLogin(BaseModel):
    provider: str
    use: Use | None
    """``None``: this version does not know the provider."""
    email: str | None
    plan: str | None
    sign_in: Literal["carried", "key", "needed", "used"]
    """``used``: it came along, and this server has taken it in before."""
    """``carried``: works at once. ``key``: its API key comes along. ``needed``: sign in once here."""


class TransferProxy(BaseModel):
    key: str
    name: str
    exit: ProxyExit | None
    """Where it came out when the file was written."""
    here: uuid.UUID | None
    """The same proxy in this workspace."""


class TransferAccount(BaseModel):
    key: str
    """Names the account in the requests that follow."""
    name: str
    color: str | None
    vendor_id: str
    provider: str
    logins: list[TransferLogin]
    proxy: TransferProxy | None
    """``None``: it goes out directly."""
    timezone: str | None
    """What a website was told: the chosen one, or that of the exit."""
    locale: str | None
    here: uuid.UUID | None
    """The same account in this workspace: ask what to do."""
    here_name: str | None
    problem: Reason | None
    """Why it cannot be imported at all."""


class TransferPreview(BaseModel):
    made_at: datetime
    version: str
    computer: str
    system: str
    accounts: list[TransferAccount]
    pools: list[str]
    sign_ins_until: datetime | None
    """The file has sign-ins in it, and they can be used until then."""


class TransferCheck(LockedFile):
    accounts: list[Key] = Field(min_length=1, max_length=MAX_ACCOUNTS)
    proxy: Literal["own"] | uuid.UUID = "own"
    """``own``: each account keeps the one it had. Else a proxy of this workspace, for all of them."""
    device_id: uuid.UUID | None = None
    """The computer the accounts will be on. ``None``: this server's own."""


class CheckRow(BaseModel):
    item: Literal["timezone", "locale", "system", "browser", "webgl", "canvas"]
    before: str | None
    """At the export; ``None``: not known."""
    here: str | None
    verdict: Literal["same", "changed", "different", "unknown"]
    """``changed`` follows from the chosen proxy; ``different`` belongs to the computer and stays so."""


class AccountCheck(BaseModel):
    """What a website would see of the account here, next to what it saw before."""

    key: str
    direct: bool
    """It goes out through the computer's own network."""
    exit_before: ProxyExit | None
    exit_here: ProxyExit | None
    latency_ms: int | None
    exit_verdict: Literal["same", "changed", "unknown"]
    country_changed: bool
    problem: Reason | None
    """Why the exit is not known: the proxy does not work from here."""
    rows: list[CheckRow]


class ImportChoice(BaseModel):
    key: Key
    if_here: IfHere = "skip"
    """When the account is here already: leave it, bring it up to date (its sign-in stays), or add a
    second one."""


class TransferImport(LockedFile):
    accounts: list[ImportChoice] = Field(min_length=1, max_length=MAX_ACCOUNTS)
    proxy: Literal["own"] | uuid.UUID = "own"
    device_id: uuid.UUID | None = None


class TransferSkipped(BaseModel):
    key: str
    name: str
    reason: Reason


class TransferImported(BaseModel):
    added: list[uuid.UUID]
    updated: list[uuid.UUID]
    skipped: list[TransferSkipped]
    to_sign_in: list[uuid.UUID]
    """Logins that have to be signed in once here."""
    arriving: list[uuid.UUID]
    """Logins whose sign-in came along: in a moment they work, or say why not."""
    not_in_pool: list[str]
    """Names of accounts that could not go into their pool."""
    proxies_added: int
    trace_id: str
