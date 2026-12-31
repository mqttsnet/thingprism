"""Checking proxies: what is asked, what the answers change, and how clean the exits are.

Nothing here keeps a database session open while it waits for the network. A check has three parts:
``plan`` reads what to ask, the worker (or a user's computer) asks, ``record`` stores the answer.
"""

import logging
import uuid
from collections.abc import Collection
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.core.schemas import Reason
from thingprism.core.trace import LogLevel, event
from thingprism.integrations.ip_quality import SOURCES, Quality, QualityError, answering
from thingprism.integrations.providers.base import Use
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.proxies import ProxyEndpoint, ProxyError
from thingprism.integrations.proxies.device import CheckResult
from thingprism.integrations.proxies.exit import ExitInfo
from thingprism.modules.devices import service as devices
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Card, CardAction, Category

from . import cards, service, showing
from .models import IpQuality, Proxy, ProxyCheck
from .reasons import reason
from .state import Change, Exit, judge

log = logging.getLogger("thingprism.proxies")

EXIT_EVERY = timedelta(hours=1)
KEEP_CHECKS = timedelta(days=2)
QUALITY_EVERY = timedelta(days=1)
QUALITY_AGAIN = timedelta(hours=1)
"""After a question that got no answer."""
QUALITY_PAUSE = timedelta(hours=6)
"""After the daily limit was reached: no question about any address."""
TELL_AGAIN = timedelta(hours=12)
"""About an address with a poor reputation, which does not change by the hour."""
FLAPPING = timedelta(hours=1)
"""A proxy that comes and goes is told about once in this time; it stands in the to-dos anyway."""


CLOCK_SET = timedelta(minutes=1)
"""Something noted that far ahead of now was noted before the clock was set back."""


@dataclass(frozen=True, slots=True)
class Task:
    """One check to make."""

    proxy_id: uuid.UUID
    endpoint: ProxyEndpoint = field(repr=False)
    device_id: uuid.UUID | None
    """The computer that has to make it; ``None``: this server."""
    look_up_exit: bool


def targets() -> dict[str, str]:
    """Vendor -> its official host, for the vendors of the tools people work with."""
    found: dict[str, str] = {}
    for provider in registry.all():
        if provider.hosts and provider.descriptor.use is Use.WORK:
            found.setdefault(provider.descriptor.vendor_id, provider.hosts[0])
    return found


def plan(
    session: Session, box: SecretBox, proxy_ids: Collection[uuid.UUID], *, look_up_exit: bool | None = None
) -> list[Task]:
    """``look_up_exit``: ``None`` lets the age of what is known decide."""
    now = utcnow()
    tasks = []
    for row in session.scalars(select(Proxy).where(Proxy.id.in_(proxy_ids))):
        try:
            endpoint = service.endpoint_of(row, box)
        except AppError as exc:  # its password cannot be opened any more
            row.error_code, row.checked_at = exc.code, now
            continue
        stale = _longer_ago(row.exit_checked_at, EXIT_EVERY, now) or row.state != "ok"
        wanted = stale if look_up_exit is None else look_up_exit
        tasks.append(Task(row.id, endpoint, _elsewhere(session, row), wanted))
    return tasks


def _longer_ago(at: datetime | None, wait: timedelta, now: datetime) -> bool:
    """Also when it lies ahead: until the clock gets there again, nobody would notice a proxy that fails or
    comes out somewhere else."""
    return at is None or at <= now - wait or at > now + CLOCK_SET


def _elsewhere(session: Session, row: Proxy) -> uuid.UUID | None:
    if row.device_id is None:
        return None
    here = devices.local(session, row.workspace_id)
    return None if here is not None and here.id == row.device_id else row.device_id


def due(session: Session, now: datetime) -> list[uuid.UUID]:
    """Proxies whose workspace wants them checked again, the longest waiting first."""
    wait: dict[uuid.UUID, int] = {}
    rows = session.execute(
        select(Proxy.id, Proxy.workspace_id, Proxy.checked_at).order_by(Proxy.checked_at.asc().nulls_first())
    )
    out = []
    for proxy_id, workspace_id, checked_at in rows:
        if workspace_id not in wait:
            wait[workspace_id] = service.settings_of(session, workspace_id).interval_minutes
        minutes = wait[workspace_id]
        if minutes and _longer_ago(checked_at, timedelta(minutes=minutes), now):
            out.append(proxy_id)
    return out


# ------------------------------------------------------------------ the answer


def record(session: Session, proxy_id: uuid.UUID, result: CheckResult, *, looked_up: bool) -> None:
    """Store a check and tell those concerned when it changes something."""
    row = session.get(Proxy, proxy_id)
    if row is None:
        return  # deleted meanwhile
    now = utcnow()
    before = showing.status(row)
    found = Exit(**asdict(result.exit)) if result.exit is not None else None
    verdict = judge(before, failed=result.error is not None, exit=found, hold=row.hold_on_country_change)
    showing.store(row, verdict.status)
    if row.state == "ok":
        _settle(session, row.workspace_id, row.id)
    row.checked_at = now
    row.latency_ms = result.latency_ms
    if result.error is not None:
        row.error_code = result.error.code
    else:
        row.error_code = "exit_unknown" if looked_up and found is None and row.exit_ip is None else None
        hosts = {host: vendor for vendor, host in targets().items()}
        row.reach = {hosts[host]: ms for host, ms in result.reach.items() if host in hosts}
        if looked_up:
            row.exit_checked_at = now
    if row.auto_named and row.exit_ip:
        showing.name_after_place(session, row)
    latency = result.latency_ms or (1 if result.error is None else None)
    session.add(ProxyCheck(workspace_id=row.workspace_id, proxy_id=row.id, at=now, latency_ms=latency))
    for change in verdict.changes:
        _tell(session, row, change, before.exit.country if before.exit else None)
    session.flush()


def _tell(session: Session, row: Proxy, change: Change, country_before: str | None) -> None:
    """Write it down, tell whoever uses the proxy, and tell the admins what needs them."""
    count = _accounts(session, row)
    title: Reason | None = None
    detail: Reason | None = None
    card: Card | None = None
    level: LogLevel = "info"
    match change:
        case "went_down":
            what, level = reason("proxy_down", name=row.name), "error"
            title = reason("note_proxy_down", name=row.name)
            detail = reason("note_proxy_down_detail", count=count) if count else None
            card = cards.down(row, count, service.stand_in(session, row))
        case "exit_moved":
            after = str((row.pending_exit or {}).get("country") or "?")
            before = country_before or "?"
            what, level = reason("proxy_exit_moved", name=row.name, before=before, after=after), "warn"
            title = reason("note_proxy_moved", name=row.name)
            detail = reason("note_proxy_moved_detail", before=before, after=after, count=count)
            card = cards.moved(row, count, country_before)
        case "came_back" | "exit_returned":
            what = reason("proxy_back", name=row.name)
        case "address_changed":
            what = reason("proxy_new_address", name=row.name)
    event(
        what.code,
        what.text,
        area="proxy",
        level=level,
        workspace_id=row.workspace_id,
        refs={"proxy_id": row.id},
        detail={"cause": row.error_code} if row.error_code else None,
        reason=what,
        params=what.params,
    )
    if change == "address_changed":
        service.exit_changed(session, row)
    else:
        service.tell(session, row)
    if title is not None:
        _notify(session, row, title, detail, card, matter=f"proxy:{row.id}", quiet_for=FLAPPING)


@service.on_change
def _settle(session: Session, workspace_id: uuid.UUID, proxy_id: uuid.UUID) -> None:
    """It works again, or its new exit was accepted: nobody has to do anything about it any more."""
    row = session.get(Proxy, proxy_id)
    if row is not None and row.state == "ok":
        notifications.settle(session, workspace_id, f"proxy:{proxy_id}")


def _accounts(session: Session, row: Proxy) -> int:
    users = service.users()
    return users.count(session, row.workspace_id).get(row.id, 0) if users is not None else 0


def _notify(
    session: Session,
    row: Proxy,
    title: Reason,
    detail: Reason | None,
    card: Card | None,
    *,
    matter: str | None = None,
    quiet_for: timedelta = TELL_AGAIN,
) -> None:
    notifications.notify_admins(
        session,
        row.workspace_id,
        Category.PROXY_PROBLEM,
        title=title,
        detail=detail,
        link=f"/w/{row.workspace_id}/proxies?id={row.id}",
        ref_id=row.id,
        level="warning",
        matter=matter,
        quiet_for=quiet_for,
        card=card,
    )


# ------------------------------------------------------------------ on a user's computer


def ask_device(session: Session, task: Task, check_url: str) -> None:
    """Let the user's computer make the check. The answer comes through ``_from_device``."""
    endpoint = task.endpoint
    payload = {
        "endpoint": {
            "kind": endpoint.kind,
            "host": endpoint.host,
            "port": endpoint.port,
            "username": endpoint.username,
            "password": endpoint.password,
        },
        "hosts": list(targets().values()),
        "exit": task.look_up_exit,
        "check_url": check_url,
    }
    assert task.device_id is not None  # noqa: S101 - only called for tasks with a computer
    devices.send(session, task.device_id, "proxy_check", payload, str(task.proxy_id))


@devices.on_result("proxy_check")
def _from_device(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    try:
        proxy_id = uuid.UUID(ref or "")
    except ValueError:
        return
    row = session.get(Proxy, proxy_id)
    if row is None:
        return
    if "reach" not in result:  # the computer is off: that says nothing about the proxy
        row.error_code, row.checked_at = "proxy_check_silent", utcnow()
        return
    error = result.get("error")
    exit = result.get("exit")
    record(
        session,
        proxy_id,
        CheckResult(
            result.get("latency_ms"),
            ProxyError(error["code"], error["text"]) if error else None,
            dict(result["reach"]),
            ExitInfo(**exit) if exit else None,
            result.get("exit_error"),
        ),
        looked_up=exit is not None or result.get("exit_error") is not None,
    )


# ------------------------------------------------------------------ how clean the exits are


def quality_wanted(
    session: Session, proxy_ids: Collection[uuid.UUID], now: datetime
) -> list[tuple[str, str]]:
    """Which addresses to ask which website about. One question for several proxies with the same exit,
    at most one a day, and none while the website has enough of us."""
    wanted: dict[tuple[str, str], None] = {}
    settings: dict[uuid.UUID, str] = {}
    for row in session.scalars(select(Proxy).where(Proxy.id.in_(proxy_ids), Proxy.exit_ip.is_not(None))):
        if row.workspace_id not in settings:
            settings[row.workspace_id] = service.settings_of(session, row.workspace_id).quality_source
        source = answering(row.quality_source or settings[row.workspace_id])
        if source is not None and row.exit_ip:
            wanted[(row.exit_ip, source.id)] = None
    return [key for key in wanted if may_ask(session, *key, now)]


def may_ask(session: Session, ip: str, source_id: str, now: datetime) -> bool:
    """Whether it is time for a question to this website."""
    refused = session.scalar(
        select(IpQuality.ip).where(
            IpQuality.source == source_id,
            IpQuality.error_code == "quality_limit",
            IpQuality.tried_at > now - QUALITY_PAUSE,
        )
    )
    if refused is not None:
        return False
    row = session.get(IpQuality, (ip, source_id))
    if row is None:
        return True
    return row.tried_at <= now - (QUALITY_AGAIN if row.error_code else QUALITY_EVERY)


def look_up_quality(ip: str, source_id: str, transport: Any = None) -> Quality | QualityError:
    """Ask the website. Only the address goes out."""
    try:
        return SOURCES[source_id].look_up(ip, transport=transport)
    except QualityError as exc:
        return exc


def record_quality(session: Session, ip: str, source_id: str, answer: Quality | QualityError) -> None:
    """A refusal keeps the last useful answer, with its time."""
    now = utcnow()
    row = session.get(IpQuality, (ip, source_id))
    if row is None:
        row = IpQuality(ip=ip, source=source_id)
        session.add(row)
    row.tried_at = now
    if isinstance(answer, QualityError):
        row.error_code = answer.code
        log.info("quality of an exit is unknown: %s says %s", source_id, answer.code)
    else:
        row.error_code, row.result, row.checked_at = None, asdict(answer), now
        _warn(session, ip, source_id, answer.score)
    session.flush()


def _warn(session: Session, ip: str, source_id: str, score: int | None) -> None:
    if score is None:
        return
    for row in session.scalars(select(Proxy).where(Proxy.exit_ip == ip)):
        limit = service.settings_of(session, row.workspace_id).warn_below
        if limit is not None and score < limit:
            params = {"source": SOURCES[source_id].name, "score": score, "limit": limit}
            detail = reason("note_proxy_unclean_detail", **params)
            card = cards.card(row, reason("line_proxy_unclean", **params), CardAction(do="look"))
            _notify(session, row, reason("note_proxy_unclean", name=row.name), detail, card)


def prune(session: Session, now: datetime) -> None:
    session.execute(delete(ProxyCheck).where(ProxyCheck.at < now - KEEP_CHECKS))
    session.execute(delete(IpQuality).where(IpQuality.tried_at < now - timedelta(days=60)))
