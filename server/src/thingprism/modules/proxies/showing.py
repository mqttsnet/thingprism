"""Between the row in the database, the rules in ``state`` and what the API answers."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import timedelta
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason
from thingprism.integrations.ip_quality import SOURCES, answering, page_url
from thingprism.integrations.proxies import ProxyKind

from .models import IpQuality, Proxy, ProxyCheck
from .reasons import reason
from .schemas import ProxyExit, ProxyOut, ProxyQuality, ProxyReach, ProxySettingsIO, ProxyState
from .state import Exit, State, Status

HISTORY = 24
HISTORY_SPAN = timedelta(hours=13)
"""Enough for 24 checks at the longest interval; keeps the query small."""


def kind(row: Proxy) -> ProxyKind:
    return cast(ProxyKind, row.kind)


def status(row: Proxy) -> Status:
    exit = (
        Exit(row.exit_ip, row.exit_country, row.exit_city, row.exit_isp, row.exit_timezone, row.exit_locale)
        if row.exit_ip
        else None
    )
    pending = Exit(**row.pending_exit) if row.pending_exit else None
    return Status(cast(State, row.state), row.failures, exit, pending)


def store(row: Proxy, new: Status) -> None:
    row.state, row.failures = new.state, new.failures
    row.pending_exit = asdict(new.pending) if new.pending else None
    if new.exit is not None:
        row.exit_ip, row.exit_country, row.exit_city = new.exit.ip, new.exit.country, new.exit.city
        row.exit_isp, row.exit_timezone = new.exit.isp, new.exit.timezone
        row.exit_locale = new.exit.locale


def name_after_place(session: Session, row: Proxy) -> None:
    """``Los Angeles 2``: the city, else the country, and a number when there are several."""
    place = row.exit_city or row.exit_country
    if place is None:
        return
    taken = set(
        session.scalars(select(Proxy.name).where(Proxy.workspace_id == row.workspace_id, Proxy.id != row.id))
    )
    stem = row.name.rsplit(" ", 1)[0] if row.name.rsplit(" ", 1)[-1].isdigit() else row.name
    if stem == place and row.name not in taken:
        return  # it has such a name already; numbers do not move up when another one goes
    number = 1
    while f"{place[:70]} {number}" in taken:
        number += 1
    row.name = f"{place[:70]} {number}"


# ------------------------------------------------------------------ answers


def proxies(
    session: Session,
    workspace_id: uuid.UUID,
    rows: Sequence[Proxy],
    count: Mapping[uuid.UUID, int],
    settings: ProxySettingsIO,
) -> list[ProxyOut]:
    if not rows:
        return []
    history = _history(session, [row.id for row in rows])
    first = _first_with_exit(session, workspace_id)
    quality = known_quality(session, {row.exit_ip for row in rows if row.exit_ip})
    out = []
    for row in rows:
        found = status(row)
        twin = first.get(row.exit_ip) if row.exit_ip else None
        source = row.quality_source or settings.quality_source
        out.append(
            ProxyOut(
                id=row.id,
                name=row.name,
                kind=kind(row),
                host=row.host,
                port=row.port,
                username=row.username,
                password_hint=row.password_hint,
                device_id=row.device_id,
                state=cast(ProxyState, row.state),
                error=reason(row.error_code) if row.error_code else None,
                exit=_exit(found.exit),
                pending_exit=_exit(found.pending),
                latency_ms=row.latency_ms,
                history=history.get(row.id, []),
                checked_at=row.checked_at,
                quality=show_quality(source, row.exit_ip, quality) if row.exit_ip else None,
                quality_source=row.quality_source,
                same_exit_as=twin if twin != row.id else None,
                accounts=count.get(row.id, 0),
                expires_on=row.expires_on,
                on_down="backup" if row.on_down == "backup" else "pause",
                backup_id=row.backup_id,
                hold_on_country_change=row.hold_on_country_change,
                reach=[ProxyReach(vendor_id=v, latency_ms=ms) for v, ms in (row.reach or {}).items()],
                created_at=row.created_at,
            )
        )
    return out


def _exit(found: Exit | None) -> ProxyExit | None:
    return ProxyExit(**asdict(found)) if found is not None else None


def _history(session: Session, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[int]]:
    out: dict[uuid.UUID, list[int]] = {}
    checks = session.execute(
        select(ProxyCheck.proxy_id, ProxyCheck.latency_ms)
        .where(ProxyCheck.proxy_id.in_(ids), ProxyCheck.at > utcnow() - HISTORY_SPAN)
        .order_by(ProxyCheck.at.desc(), ProxyCheck.id.desc())
    )
    for proxy_id, latency in checks:
        line = out.setdefault(proxy_id, [])
        if len(line) < HISTORY:
            line.append(latency or 0)
    return {proxy_id: line[::-1] for proxy_id, line in out.items()}


def _first_with_exit(session: Session, workspace_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """The oldest proxy of every exit address."""
    rows = session.execute(
        select(Proxy.exit_ip, Proxy.id)
        .where(Proxy.workspace_id == workspace_id, Proxy.exit_ip.is_not(None))
        .order_by(Proxy.created_at, Proxy.id)
    )
    first: dict[str, uuid.UUID] = {}
    for ip, proxy_id in rows:
        first.setdefault(str(ip), proxy_id)
    return first


# ------------------------------------------------------------------ quality

Known = Mapping[tuple[str, str], IpQuality]


def known_quality(session: Session, addresses: set[str]) -> Known:
    if not addresses:
        return {}
    rows = session.scalars(select(IpQuality).where(IpQuality.ip.in_(addresses)))
    return {(row.ip, row.source): row for row in rows}


def show_quality(source_id: str, ip: str, known: Known) -> ProxyQuality:
    """What is known when this source is chosen. A source that only has a page leaves the score to one
    that answers programs, whose name and page the answer then carries."""
    chosen = SOURCES.get(source_id)
    asked = answering(source_id)
    if asked is None:  # pragma: no cover - there is always one
        raise LookupError("no quality source answers programs")
    row = known.get((ip, asked.id))
    if row is None or row.result is None:
        shown = chosen or asked
        why: Reason | None = reason(row.error_code) if row is not None and row.error_code else None
        return ProxyQuality(source=shown.id, url=page_url(shown, ip), reason=why)
    return from_row(row)


def from_row(row: IpQuality) -> ProxyQuality:
    source = SOURCES[row.source]
    result: dict[str, Any] = row.result or {}
    why = reason(row.error_code) if row.error_code else None
    return ProxyQuality(
        source=row.source, url=page_url(source, row.ip), checked_at=row.checked_at, reason=why, **result
    )
