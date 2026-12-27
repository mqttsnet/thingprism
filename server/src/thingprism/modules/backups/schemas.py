from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, SecretStr

from thingprism.core.schemas import Reason

BackupKind = Literal["daily", "manual", "uploaded", "before_upgrade"]


class BackupItem(BaseModel):
    name: str
    kind: BackupKind
    """``before_upgrade``: made by an upgrade in the database's own format; it is put back by hand."""
    at: datetime
    size: int


class LastRestore(BaseModel):
    ok: bool
    at: datetime
    made_at: datetime | None
    """When the backup was made that was restored."""
    text: str
    """Why it did not work, in Chinese; empty when it did."""


class BackupsOut(BaseModel):
    automatic: bool
    hour: str
    """When the daily one is made, in the server's own time zone: ``03:30``."""
    keep_days: int
    folder: str
    items: list[BackupItem]
    """Newest first."""
    problem: Reason | None
    """Why the last automatic one did not work."""
    can_restore: bool
    """The page can do it. Otherwise ``restore_problem`` says how it is done."""
    restore_problem: Reason | None
    restore_by_command: list[str]
    """What to type on the server where the page cannot restore, with ``{file}`` for the backup. Empty where
    the page does it."""
    last_restore: LastRestore | None


class BackupSettingsIn(BaseModel):
    automatic: bool


class BackupSuperadmin(BaseModel):
    email: str
    since: datetime
    here: bool
    """The same person is a super admin here now. ``False`` also for the same address on another account."""


class BackupContents(BaseModel):
    name: str
    made_at: datetime
    version: str
    users: int
    workspaces: int
    accounts: int
    proxies: int
    superadmins: list[BackupSuperadmin]
    """Who may do everything once this is restored, with the passwords of that time."""


class BackupUpload(BaseModel):
    name: str
    locked: bool
    """It has a password: ask for it with ``…/unlock`` first."""


class BackupUnlock(BaseModel):
    password: SecretStr = Field(max_length=1024)


class BackupDownload(BaseModel):
    my_password: SecretStr = Field(max_length=256)
    """The super admin's own: a backup opens every API key and password in it."""
    password: SecretStr = Field(max_length=1024)
    """Locks the file."""


class BackupRestore(BaseModel):
    my_password: SecretStr = Field(max_length=256)


class EarlierVersion(BaseModel):
    """This installation was ThingPrism 0.0.x, another product, until the upgrade at ``upgraded_at``."""

    upgraded_at: datetime
    backup: str
    """The whole path of the database as it was before."""
    deployment: Literal["docker", "desktop", "source"]
    """Going back is another way for each."""
