"""The update policy, the checks, and what a super admin is shown about a newer release."""

import logging
import platform
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import httpx2
from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict
from thingprism.integrations.web import releases
from thingprism.integrations.web.releases import Release, ReleaseError
from thingprism.modules.identity.schemas import UserOut

from .models import UpdateState
from .schemas import (
    Deployment,
    InstallerKind,
    UpdateDownload,
    UpdateError,
    UpdateRelease,
    UpdateSettingsIn,
    UpdateStatus,
)

log = logging.getLogger("thingprism.updates")

RELEASE_PAGE = "https://github.com/mqttsnet/thingprism/releases"
INTERVALS = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}
RETRY = timedelta(hours=1)
"""After a failed automatic check, try again this soon instead of a whole interval later."""
LEASE = timedelta(minutes=5)
"""A process that claims the automatic check holds it this long."""
FIRST_CHECK = timedelta(minutes=1)
"""A new installation (or one that has never checked) looks one minute after it starts."""
MANUAL_GAP = timedelta(seconds=10)
"""检查更新 pressed again within this long returns the result just fetched."""

Announcer = Callable[[Session, UpdateRelease], None]
_announcers: list[Announcer] = []


def on_new_release(announcer: Announcer) -> None:
    """Call ``announcer`` once for each newer release a check finds, in the transaction that records
    it (the system notifications use this to tell the super admins). A release the super admins
    chose to skip is not announced; a still newer one is."""
    if announcer not in _announcers:
        _announcers.append(announcer)


@dataclass(frozen=True, slots=True)
class Context:
    """What this server is and where it looks for releases (from the settings)."""

    version: str
    deployment: Deployment
    database: str
    enabled: bool
    url: str
    transport: httpx2.BaseTransport | None = None
    count_remote: Callable[[Session], int] = lambda _session: 0
    """Computers that have to be updated as well. Handed in, because ``devices`` comes after this module."""
    system: str = field(default_factory=platform.system)
    machine: str = field(default_factory=platform.machine)

    @property
    def user_agent(self) -> str:
        return f"ThingPrism/{self.version} (+{RELEASE_PAGE.removesuffix('/releases')})"


# ---------------------------------------------------------------- the stored state


def _row(session: Session) -> UpdateState:
    row = session.get(UpdateState, 1)
    if row is not None:
        return row
    try:
        with session.begin_nested():
            row = UpdateState(id=1, interval="daily", channel="stable", updated_at=utcnow())
            session.add(row)
    except IntegrityError:  # another process made it first
        row = session.get_one(UpdateState, 1)
    return row


def looks_every(session: Session) -> timedelta | None:
    """How often the server may ask by itself whether there is something newer; ``None``: only when somebody
    wants to know. Whether it may at all is ``Context.enabled``."""
    row = session.get(UpdateState, 1)
    return INTERVALS.get(row.interval if row is not None else "daily")


def status(session: Session, ctx: Context) -> UpdateStatus:
    row = _row(session)
    latest = _release(row.latest)
    newer = latest is not None and releases.is_newer(latest.version, ctx.version)
    skipped = newer and latest is not None and latest.version == row.skipped_version
    automatic = ctx.enabled and row.interval != "off"
    return UpdateStatus(
        current_version=ctx.version,
        deployment=ctx.deployment,
        database=ctx.database,
        platform=f"{ctx.system} {ctx.machine}".strip(),
        enabled=ctx.enabled,
        interval=row.interval,  # type: ignore[arg-type]
        channel=row.channel,  # type: ignore[arg-type]
        skipped_version=row.skipped_version,
        checked_at=row.checked_at,
        next_check_at=row.next_check_at if automatic else None,
        error=UpdateError(code=row.error_code, message=row.error_message or "") if row.error_code else None,
        latest=latest,
        update_available=newer and not skipped,
        skipped=skipped,
        downloads=_downloads(row.latest, ctx) if newer and ctx.deployment == "desktop" else [],
        remote_computers=ctx.count_remote(session),
        release_page=RELEASE_PAGE,
    )


def save_settings(session: Session, actor: UserOut, data: UpdateSettingsIn, ctx: Context) -> UpdateStatus:
    row = _row(session)
    now = utcnow()
    if data.channel != row.channel:
        # The newest release depends on the channel: nothing has been checked on the new one yet.
        row.latest = row.checked_at = row.error_code = row.error_message = None
        row.next_check_at = _next_after(None, data.interval, now)
    elif data.interval != row.interval:
        row.next_check_at = _next_after(row.checked_at, data.interval, now)
    row.interval = data.interval
    row.channel = data.channel
    row.skipped_version = (data.skipped_version or "").strip() or None
    row.updated_at = utcnow()
    row.updated_by = actor.id
    session.flush()
    return status(session, ctx)


def _next_after(checked_at: datetime | None, interval: str, now: datetime) -> datetime | None:
    every = INTERVALS.get(interval)
    if every is None:
        return None
    if checked_at is None:
        return now + FIRST_CHECK
    return max(checked_at + every, now)


# ---------------------------------------------------------------- checking


def fetch(ctx: Context, channel: str) -> Release | ReleaseError | None:
    """The newest release on the channel (None when nothing is published yet), or why not.
    Makes the request; call it outside a transaction."""
    try:
        found = releases.list_releases(ctx.url, user_agent=ctx.user_agent, transport=ctx.transport)
    except ReleaseError as exc:
        log.warning("Update check failed (%s): %s %s", exc.code, exc.message, exc.detail)
        return exc
    return releases.newest(found, prerelease=channel == "preview")


def record(session: Session, result: Release | ReleaseError | None, now: datetime, ctx: Context) -> None:
    row = _row(session)
    row.checked_at = now
    if isinstance(result, ReleaseError):
        row.error_code = result.code
        row.error_message = result.message
        row.next_check_at = now + RETRY if row.interval in INTERVALS else None
        return
    row.error_code = row.error_message = None
    row.latest = _stored(result) if result is not None else None
    row.next_check_at = _next_after(now, row.interval, now)
    if result is not None:
        log.info("Update check: newest release on the %s channel is %s", row.channel, result.version)
        _announce(session, row, result, ctx)


def _announce(session: Session, row: UpdateState, found: Release, ctx: Context) -> None:
    if not releases.is_newer(found.version, ctx.version) or found.version == row.skipped_version:
        return
    if row.announced_version and not releases.is_newer(found.version, row.announced_version):
        return
    row.announced_version = found.version
    release = _release(row.latest)
    if release is None:
        return
    for announcer in _announcers:
        try:
            with session.begin_nested():
                announcer(session, release)
        except Exception:  # a failed notification must not lose the check
            log.exception("Announcing ThingPrism %s failed", release.version)


def check_now(session: Session, ctx: Context) -> UpdateStatus:
    """检查更新: ask GitHub now, whatever the interval."""
    if not ctx.enabled:
        raise Conflict(
            "这台服务器关闭了更新检查，请到发布页面看有没有新版本",
            code="update_check_disabled",
        )
    row = _row(session)
    now = utcnow()
    if row.checked_at is not None and now - row.checked_at < MANUAL_GAP:
        return status(session, ctx)
    channel = row.channel
    session.commit()  # no transaction stays open while GitHub answers
    result = fetch(ctx, channel)
    record(session, result, utcnow(), ctx)
    session.flush()
    return status(session, ctx)


def claim_due(session: Session, now: datetime) -> str | None:
    """Take the automatic check if it is due, so no other server process makes it too. Returns
    the channel to check, or None."""
    row = _row(session)
    if row.interval not in INTERVALS:
        return None
    if row.next_check_at is None:
        row.next_check_at = _next_after(row.checked_at, row.interval, now)
        return None
    if row.next_check_at > now:
        return None
    claimed = session.execute(
        update(UpdateState)
        .where(
            UpdateState.id == 1,
            UpdateState.interval.in_(list(INTERVALS)),
            or_(UpdateState.next_check_at.is_(None), UpdateState.next_check_at <= now),
        )
        .values(next_check_at=now + LEASE)
        .execution_options(synchronize_session=False)
    )
    return row.channel if claimed.rowcount == 1 else None  # type: ignore[attr-defined]


def run_due(factory: sessionmaker[Session], ctx: Context, now: datetime | None = None) -> bool:
    """Make the automatic check if it is due. Returns whether a check was made."""
    if not ctx.enabled:
        return False
    with factory.begin() as session:
        channel = claim_due(session, now or utcnow())
    if channel is None:
        return False
    result = fetch(ctx, channel)
    with factory.begin() as session:
        record(session, result, utcnow(), ctx)
    return True


# ---------------------------------------------------------------- releases and installers


def _stored(release: Release) -> dict:
    return {
        "version": release.version,
        "name": release.name,
        "notes": release.notes,
        "notes_by_language": release.notes_by_language,
        "url": release.url,
        "published_at": release.published_at.isoformat() if release.published_at else None,
        "prerelease": release.prerelease,
        "assets": [{"name": a.name, "url": a.url, "size": a.size} for a in release.assets],
    }


def _release(stored: dict | None) -> UpdateRelease | None:
    if not stored:
        return None
    return UpdateRelease.model_validate({k: v for k, v in stored.items() if k != "assets"})


# The desktop installers of a release (scripts/release/desktop-assets.mjs names them), per system
# and architecture as Python reports them, in the order they are offered.
_INSTALLERS: dict[tuple[str, str], list[tuple[str, InstallerKind]]] = {
    ("Darwin", "arm64"): [(r"_aarch64\.dmg$", "dmg")],
    ("Darwin", "x86_64"): [(r"_x64\.dmg$", "dmg")],
    ("Windows", "AMD64"): [(r"_x64-setup\.exe$", "setup-exe"), (r"_x64_[a-z]{2}-[A-Z]{2}\.msi$", "msi")],
    ("Linux", "x86_64"): [
        (r"_amd64\.AppImage$", "appimage"),
        (r"_amd64\.deb$", "deb"),
        (r"\.x86_64\.rpm$", "rpm"),
    ],
    ("Linux", "aarch64"): [
        (r"_aarch64\.AppImage$", "appimage"),
        (r"_arm64\.deb$", "deb"),
        (r"\.aarch64\.rpm$", "rpm"),
    ],
}


def _downloads(stored: dict | None, ctx: Context) -> list[UpdateDownload]:
    assets = (stored or {}).get("assets") or []
    found: list[UpdateDownload] = []
    for pattern, kind in _INSTALLERS.get((ctx.system, ctx.machine), []):
        for asset in assets:
            if re.search(pattern, asset["name"]):
                found.append(
                    UpdateDownload(name=asset["name"], kind=kind, url=asset["url"], size=asset["size"])
                )
                break
    return found
