"""Phones: pairing codes that sign a phone in, and 允许手机连接 on desktop and source installs.

A signed-in member makes a one-time pairing code (10 minutes, only its digest stored) and shows it
as a QR code ``thingprism://pair?server=<address>&code=<code>``. The phone app opens
``<address>/m/pair?code=<code>``, which exchanges the code for an ordinary login session (method
``pairing``): no password or second factor, since the member who made the code had signed in. Paired
phones are login sessions like any other: listed under 登录设备 and signed out there.
"""

import logging
import math
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core import lan
from thingprism.core.config import Settings
from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict, TooManyRequests, Unauthorized
from thingprism.core.security import current_client, token_digest
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import PlatformRole, UserOut

from .models import PairingCode, PhoneSettings
from .schemas import (
    AddressKind,
    PairingCodeOut,
    PhoneAccessIn,
    PhoneAccessOut,
    PhoneAddress,
    PhoneInfo,
)

log = logging.getLogger("thingprism")

CODE_TTL = timedelta(minutes=10)
CODE_WINDOW = timedelta(hours=1)
CODES_PER_USER = 10
CODES_PER_IP = 30
PAIR_WINDOW = timedelta(minutes=15)
PAIR_FAILURES_PER_IP = 10
KEEP_CODES = timedelta(days=1)
METHOD = "pairing"
"""``auth_sessions.method`` of a paired phone."""


def _digest(code: str) -> str:
    return token_digest(f"pairing:{code.strip()}")


def _wait(oldest_counted: datetime, window: timedelta) -> int:
    return max(1, math.ceil((oldest_counted + window - utcnow()).total_seconds()))


# ---------------------------------------------------------------- pairing codes


def create_code(session: Session, user: UserOut) -> PairingCodeOut:
    """A new pairing code for ``user``. Earlier codes of theirs that were not used stop working."""
    now = utcnow()
    made = audit.failure_times(
        session, "auth.pairing_code_created", since=now - CODE_WINDOW, user_id=user.id, limit=CODES_PER_USER
    )
    ip = current_client().ip
    by_ip = (
        audit.failure_times(
            session, "auth.pairing_code_created", since=now - CODE_WINDOW, ip=ip, limit=CODES_PER_IP
        )
        if ip
        else []
    )
    for times, limit in ((made, CODES_PER_USER), (by_ip, CODES_PER_IP)):
        if len(times) >= limit:
            wait = _wait(times[-1], CODE_WINDOW)
            raise TooManyRequests(
                f"生成配对码太频繁，请 {math.ceil(wait / 60)} 分钟后再试",
                code="pairing_code_limit",
                details={"retry_after": wait},
            )
    session.execute(
        update(PairingCode)
        .where(PairingCode.user_id == user.id, PairingCode.used_at.is_(None), PairingCode.expires_at > now)
        .values(expires_at=now)
    )
    session.execute(delete(PairingCode).where(PairingCode.created_at < now - KEEP_CODES))
    code = secrets.token_urlsafe(18)
    expires_at = now + CODE_TTL
    session.add(PairingCode(user_id=user.id, code_digest=_digest(code), expires_at=expires_at, ip=ip))
    audit.record_security(
        session,
        "auth.pairing_code_created",
        user_id=user.id,
        email=user.email,
        actor_id=user.id,
        actor_name=user.display_name,
        details={"minutes": int(CODE_TTL.total_seconds() // 60)},
    )
    session.flush()
    return PairingCodeOut(code=code, expires_at=expires_at)


def pair(session: Session, code: str, days: int) -> tuple[UserOut, str]:
    """Sign a phone in with a pairing code: the user and the new session's token.

    A code works once and for 10 minutes. Ten failures from one address in 15 minutes answer 429
    until the window passes; failures are recorded in the security log, which is what is counted.
    """
    now = utcnow()
    ip = current_client().ip
    if ip:
        failures = audit.failure_times(
            session, "auth.pairing_failed", since=now - PAIR_WINDOW, ip=ip, limit=PAIR_FAILURES_PER_IP
        )
        if len(failures) >= PAIR_FAILURES_PER_IP:
            wait = _wait(failures[-1], PAIR_WINDOW)
            raise TooManyRequests(
                f"配对失败次数太多，请 {math.ceil(wait / 60)} 分钟后再试",
                code="pairing_locked",
                details={"retry_after": wait},
            )
    row = session.scalar(select(PairingCode).where(PairingCode.code_digest == _digest(code)))
    user = identity.active_user(session, row.user_id) if row is not None else None
    reason: str | None = None
    if row is None:
        reason = "unknown"
    elif row.used_at is not None:
        reason = "used"
    elif row.expires_at <= now:
        reason = "expired"
    elif user is None:
        reason = "disabled"
    else:
        # Two phones with the same code: the guard lets only one of them take it.
        claimed = session.execute(
            update(PairingCode)
            .where(PairingCode.id == row.id, PairingCode.used_at.is_(None), PairingCode.expires_at > now)
            .values(used_at=now)
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount != 1:  # type: ignore[attr-defined]
            reason = "used"
    if reason is not None or user is None:
        audit.record_security(
            session,
            "auth.pairing_failed",
            user_id=row.user_id if row is not None else None,
            email=user.email if user is not None else "",
            details={"reason": reason or "unknown"},
        )
        # The request fails, which rolls the session back: commit first so the failure counts.
        session.commit()
        raise Unauthorized("配对码无效或已过期，请在电脑上重新生成二维码", code="pairing_code_invalid")
    token = identity.start_session(session, user, days, method=METHOD)
    return user, token


# ---------------------------------------------------------------- 允许手机连接


def available(settings: Settings) -> bool:
    """Docker installs are reached through the container's port mapping or a domain instead."""
    return settings.deployment != "docker"


def access_settings(session: Session) -> PhoneAccessIn:
    row = session.get(PhoneSettings, 1)
    if row is None:
        return PhoneAccessIn(enabled=False)
    return PhoneAccessIn(enabled=row.enabled, port=row.port)


def access_out(settings: Settings, listener: lan.PhoneListener, saved: PhoneAccessIn) -> PhoneAccessOut:
    on = available(settings) and saved.enabled
    return PhoneAccessOut(
        available=available(settings),
        enabled=on,
        port=saved.port,
        running=listener.running,
        error=listener.error if on and not listener.running else None,
    )


PORT_MESSAGES = {
    "port_in_use": "端口 {port} 已被其他程序占用，换一个端口再试",
    "port_forbidden": "没有权限打开端口 {port}，换一个 1024 以上的端口再试",
    "start_failed": "端口 {port} 没有打开，请查看服务日志",
}


def set_access(
    session: Session, settings: Settings, listener: lan.PhoneListener, actor: UserOut, data: PhoneAccessIn
) -> PhoneAccessOut:
    """Turn 允许手机连接 on (open the port now) or off (close it now), and remember it."""
    if not available(settings):
        raise Conflict(
            "Docker 部署由容器的端口映射或域名决定手机能否连接，这里不能开关",
            code="phone_access_unavailable",
        )
    if data.enabled:
        try:
            listener.start(data.port)
        except lan.PortUnavailable as exc:
            raise Conflict(
                PORT_MESSAGES.get(exc.reason, PORT_MESSAGES["start_failed"]).format(port=data.port),
                code=exc.reason,
                details={"port": data.port},
            ) from None
    else:
        listener.stop()
    row = session.get(PhoneSettings, 1)
    if row is None:
        row = PhoneSettings(id=1, updated_at=utcnow())
        session.add(row)
    row.enabled = data.enabled
    row.port = data.port
    row.updated_at = utcnow()
    row.updated_by = actor.id
    audit.record_security(
        session,
        "admin.phone_access_changed",
        actor_id=actor.id,
        actor_name=actor.display_name,
        details={"enabled": data.enabled, "port": data.port},
    )
    session.flush()
    return access_out(settings, listener, data)


def restore(session_factory: sessionmaker[Session], settings: Settings, listener: lan.PhoneListener) -> None:
    """At startup: open the phone port again if 允许手机连接 was left on."""
    if not available(settings):
        return
    with session_factory() as session:
        saved = access_settings(session)
    if not saved.enabled:
        return
    try:
        listener.start(saved.port)
    except lan.PortUnavailable as exc:
        log.warning("Phone access is on, but port %s could not be opened (%s)", saved.port, exc.reason)


# ---------------------------------------------------------------- addresses


def _loopback(host: str | None) -> bool:
    return host in {None, "", "localhost", "::1"} or (host or "").startswith("127.")


def phone_info(
    session: Session, settings: Settings, listener: lan.PhoneListener, origin: str, user: UserOut
) -> PhoneInfo:
    """The addresses a phone could open this server at, best first.

    ``THINGPRISM_PUBLIC_URL`` (a domain, usually HTTPS behind a proxy); on desktop and source
    installs with 允许手机连接 on, this machine's LAN and Tailscale addresses with the phone port; and
    the address this page was opened at, unless it is this computer's own.
    """
    addresses: list[PhoneAddress] = []
    if settings.public_url:
        addresses.append(PhoneAddress(url=settings.public_url, kind=AddressKind.PUBLIC))
    access: PhoneAccessOut | None = None
    if available(settings):
        access = access_out(settings, listener, access_settings(session))
        port = listener.port
        if port is not None:
            for found in lan.local_addresses():
                addresses.append(
                    PhoneAddress(
                        url=f"http://{found.ip}:{port}",
                        kind=AddressKind(found.kind),
                        interface=found.interface,
                    )
                )
    if not _loopback(urlsplit(origin).hostname) and all(a.url != origin for a in addresses):
        addresses.append(PhoneAddress(url=origin, kind=AddressKind.CURRENT))
    warning: str | None = None
    if not addresses:
        warning = "phone_access_off" if available(settings) else "loopback"
    return PhoneInfo(
        deployment=settings.deployment,
        addresses=addresses,
        warning=warning,
        access=access,
        manage=identity.at_least(user, PlatformRole.SUPERADMIN),
    )
