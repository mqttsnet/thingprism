from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

UpdateInterval = Literal["daily", "weekly", "off"]
UpdateChannel = Literal["stable", "preview"]
Deployment = Literal["docker", "desktop", "source"]


class UpdateSettingsIn(BaseModel):
    interval: UpdateInterval
    """How often the server looks for a new release by itself; ``off`` leaves only the button."""
    channel: UpdateChannel
    """``stable``: released versions only. ``preview``: release candidates (X.Y.Z-rc.N) too."""
    skipped_version: str | None = Field(default=None, max_length=64)
    """Do not remind about this version. A newer one reminds again; null reminds about every one."""


class UpdateRelease(BaseModel):
    version: str
    name: str
    notes: str
    """The release notes (Markdown) without the install steps, every language part included."""
    notes_by_language: dict[str, str] = Field(default_factory=dict)
    """The notes for each language they are written in, by BCP 47 tag (``zh-CN``, ``en`` …): the text
    for every language plus that language's parts. Empty when the notes have no language parts; then
    ``notes`` is for everyone."""
    url: str
    """The release page."""
    published_at: datetime | None
    prerelease: bool


InstallerKind = Literal["dmg", "setup-exe", "msi", "appimage", "deb", "rpm"]


class UpdateDownload(BaseModel):
    """An installer of the release for the system this desktop app runs on."""

    name: str
    kind: InstallerKind
    """The package type; the client names it in the reader's language."""
    url: str
    size: int


class UpdateError(BaseModel):
    code: str
    """``timeout``, ``unreachable``, ``rate_limited``, ``unavailable`` or ``bad_response``; the client
    says it in the reader's language."""
    message: str
    """The reason in Chinese, for clients that do not know the code."""


class UpdateStatus(BaseModel):
    current_version: str
    deployment: Deployment
    database: str
    """``sqlite`` (a backup is made before migrating) or ``postgresql`` (back up with pg_dump first)."""
    platform: str
    """System and architecture of the server, e.g. ``Linux x86_64``."""
    enabled: bool
    """False when the deployer turned checking off (``THINGPRISM_UPDATE_CHECK=false``)."""
    interval: UpdateInterval
    channel: UpdateChannel
    skipped_version: str | None
    checked_at: datetime | None
    next_check_at: datetime | None
    """When the next automatic check runs; null when automatic checks are off."""
    error: UpdateError | None
    """Why the last check failed."""
    latest: UpdateRelease | None
    """The newest release on the channel, from the last check that worked; it may be this version."""
    update_available: bool
    """``latest`` is newer than this version and not skipped."""
    skipped: bool
    """``latest`` is newer, but super admins chose to skip it."""
    downloads: list[UpdateDownload]
    """Desktop app only: the installers of ``latest`` for this system."""
    remote_runners: int
    """Runners on other computers. They have to be updated too when a release changes the runner
    protocol, and the release notes say so."""
    release_page: str
