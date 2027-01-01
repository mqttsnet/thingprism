"""Counting tokens: taking in reports without counting anything twice, and adding them up.

**Once.** A report is known by who reports it and its ID; the last report of the same answer wins. A
tool that runs through the gateway is seen by both: then the gateway's row counts, and takes from the
tool's row what only that knows (the project, the window).

**Whose day.** Rows carry the quarter of an hour they fall in. A day in any time zone is a run of
quarters, so the database adds up quarters and only the last step knows the reader's zone.
"""

import csv
import io
import threading
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from time import monotonic
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import ColumnElement, Select, and_, case, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session

from thingprism.core import live, live_rows
from thingprism.core.db import add_unless_there, utcnow
from thingprism.core.errors import AppError
from thingprism.core.schemas import TokenCount
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import service as devices
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext

from .limits import limits, save_settings, set_limit, settings_of, tell, used
from .limits import reached as limit_reached
from .models import UsageRecord
from .schemas import UsageBefore, UsageOut, UsagePoint, UsageReport, UsageRow
from .team import Spent, spent, together

QUARTER = 900
KEEP = timedelta(days=400)
TWINS_WITHIN = timedelta(hours=1)
"""Longer than any page looks back, so that a year can still be compared with the one before."""
HOURS_PER_BAR = 4
"""Today is shown in bars of four hours."""
MAX_ROWS = 200
"""Of each breakdown; the rest is still in the totals."""
CLASSES = ("input", "cache_read", "cache_write", "output", "reasoning", "total")
FILLED_FROM_TOOL = ("project", "conversation_id", "instance_id", "device_id", "user_id", "account_id")


# ---------------------------------------------------------------- taking in


def record(session: Session, workspace_id: uuid.UUID, reports: Iterable[UsageReport]) -> int:
    """Take in reports; sending the same ones again changes nothing. Returns how many were new."""
    latest = {(r.source, r.provider, r.external_id): r for r in reports}
    if not latest:
        return 0
    known = _known(session, workspace_id, list(latest.values()))
    # In one order: two who bring the same ones in another would wait for each other.
    rows = [(known.get(key), key, latest[key]) for key in sorted(latest)]
    try:
        with session.begin_nested():
            new = sum(_put(session, workspace_id, *each) for each in rows)
            session.flush()
    except IntegrityError:  # somebody else brings some of them at this moment: one by one then
        new = 0
        for _, key, report in rows:
            there = _known(session, workspace_id, [report]).get(key)
            row = there or _new(workspace_id, key, report)
            if there is None:
                again = lambda key=key, report=report: _known(session, workspace_id, [report]).get(key)  # noqa: E731
                row, is_new = add_unless_there(session, row, again)
                new += is_new
            _fill(row, report)
        session.flush()
    _merge(session, workspace_id, {r.response_id or r.external_id for r in latest.values()})
    return new


Key = tuple[str, str, str]
"""Source, provider and the source's own number."""


def _new(workspace_id: uuid.UUID, key: Key, report: UsageReport) -> UsageRecord:
    row = UsageRecord(workspace_id=workspace_id, source=key[0], provider=key[1], external_id=key[2])
    _fill(row, report)
    return row


def _put(
    session: Session, workspace_id: uuid.UUID, row: UsageRecord | None, key: Key, report: UsageReport
) -> bool:
    """Whether it is new."""
    if row is None:
        session.add(_new(workspace_id, key, report))
        return True
    _fill(row, report)
    return False


def _known(
    session: Session, workspace_id: uuid.UUID, reports: Sequence[UsageReport]
) -> dict[tuple[str, str, str], UsageRecord]:
    out: dict[tuple[str, str, str], UsageRecord] = {}
    ids = [r.external_id for r in reports]
    for start in range(0, len(ids), 500):  # SQLite allows only so many parameters
        for row in session.scalars(
            select(UsageRecord).where(
                UsageRecord.workspace_id == workspace_id,
                UsageRecord.external_id.in_(ids[start : start + 500]),
            )
        ):
            out[row.source, row.provider, row.external_id] = row
    return out


def _fill(row: UsageRecord, report: UsageReport) -> None:
    tokens = report.tokens
    row.response_id = report.response_id or report.external_id
    row.account_id = report.account_id
    row.user_id = report.user_id
    row.device_id = report.device_id
    row.instance_id = report.instance_id
    row.model = report.model[:120]
    row.project = report.project[:500]
    row.conversation_id = report.conversation_id[:200]
    row.at = report.at
    row.slot = int(report.at.timestamp()) // QUARTER
    row.duration_ms = report.duration_ms
    row.known = tokens is not None
    count = tokens or TokenCount()
    row.input, row.cache_read, row.cache_write = count.input, count.cache_read, count.cache_write
    row.output, row.reasoning = count.output, count.reasoning
    # Worked out here, not believed: a wrong total would never be noticed in a sum.
    row.total = count.input + count.cache_read + count.cache_write + count.output
    row.raw = report.raw
    row.superseded = bool(row.superseded) or report.by_gateway
    row.recorded_at = utcnow()


def _merge(session: Session, workspace_id: uuid.UUID, response_ids: set[str]) -> None:
    """Where the gateway and a tool report the same answer, the gateway's row counts."""
    ids = sorted(response_ids)
    for start in range(0, len(ids), 500):
        pairs: dict[str, dict[str, UsageRecord]] = {}
        for row in session.scalars(
            select(UsageRecord).where(
                UsageRecord.workspace_id == workspace_id,
                UsageRecord.response_id.in_(ids[start : start + 500]),
            )
        ):
            pairs.setdefault(row.response_id, {})[row.source] = row
        for pair in pairs.values():
            gateway, tool = pair.get("gateway"), pair.get("tool")
            if gateway is None or tool is None:
                continue
            tool.superseded = True
            for name in FILLED_FROM_TOOL:
                setattr(gateway, name, getattr(gateway, name) or getattr(tool, name))
    session.flush()


def settle_twins(session: Session, now: datetime) -> None:
    """The gateway and a tool may report the same answer at the same moment: neither sees the other's row
    then, and it would count twice. So the latest ones are looked at once more."""
    late = UsageRecord.recorded_at >= now - TWINS_WITHIN
    gateway = select(UsageRecord.workspace_id, UsageRecord.response_id).where(
        late, UsageRecord.source == "gateway"
    )
    tools = select(UsageRecord.workspace_id, UsageRecord.response_id).where(
        late, UsageRecord.source == "tool", UsageRecord.superseded.is_(False)
    )
    found: dict[uuid.UUID, set[str]] = {}
    for workspace_id, response_id in session.execute(tools.intersect(gateway)):
        found.setdefault(workspace_id, set()).add(response_id)
    for workspace_id, ids in found.items():
        _merge(session, workspace_id, ids)


def forget_old(session: Session, now: datetime) -> None:
    session.execute(delete(UsageRecord).where(UsageRecord.slot < int((now - KEEP).timestamp()) // QUARTER))


# ---------------------------------------------------------------- adding up


@dataclass(slots=True)
class _Sum:
    requests: int = 0
    unknown: int = 0
    input: int = 0
    cache_read: int = 0
    cache_write: int = 0
    output: int = 0
    reasoning: int | None = None

    def add(self, row: Any) -> None:
        self.requests += row.requests
        self.unknown += row.requests - row.known
        self.input += row.input
        self.cache_read += row.cache_read
        self.cache_write += row.cache_write
        self.output += row.output
        if row.reasoning is not None:
            self.reasoning = (self.reasoning or 0) + row.reasoning

    def tokens(self) -> TokenCount:
        return TokenCount.of(
            input=self.input,
            cache_read=self.cache_read,
            cache_write=self.cache_write,
            output=self.output,
            reasoning=self.reasoning,
        )


_SUMS = (
    func.count().label("requests"),
    func.sum(UsageRecord.known.cast(UsageRecord.slot.type)).label("known"),
    func.sum(UsageRecord.input).label("input"),
    func.sum(UsageRecord.cache_read).label("cache_read"),
    func.sum(UsageRecord.cache_write).label("cache_write"),
    func.sum(UsageRecord.output).label("output"),
    func.sum(UsageRecord.reasoning).label("reasoning"),
)


BREAKDOWNS = (UsageRecord.account_id, UsageRecord.model, UsageRecord.device_id)


@dataclass(frozen=True, slots=True)
class Hidden:
    """What a member is not to know of: accounts and computers that belong to somebody else."""

    accounts: frozenset[uuid.UUID] = frozenset()
    devices: frozenset[uuid.UUID] = frozenset()
    projects_but_of: uuid.UUID | None = None
    """Only this member's folders are named; what others did counts without one. ``None``: name all."""
    own_devices: frozenset[uuid.UUID] = frozenset()
    """What was done there without ThingPrism names nobody, and is this member's all the same."""

    def conditions(self) -> list[ColumnElement[bool]]:
        columns = (UsageRecord.account_id, self.accounts), (UsageRecord.device_id, self.devices)
        return [or_(column.is_(None), column.not_in(ids)) for column, ids in columns if ids]

    def project(self) -> ColumnElement[str]:
        if self.projects_but_of is None:
            return UsageRecord.project.label("project")
        nobody = and_(UsageRecord.user_id.is_(None), UsageRecord.device_id.in_(self.own_devices))
        own = or_(nobody, UsageRecord.user_id == self.projects_but_of)
        return case((own, UsageRecord.project), else_="").label("project")


def hidden_from(session: Session, ctx: WorkspaceContext) -> Hidden:
    """What this member is not to find in any sum or breakdown."""
    alone = len(workspace.member_ids(session, ctx.workspace_id)) == 1
    return Hidden(
        accounts=frozenset(accounts.hidden_from(session, ctx)),
        devices=frozenset(d.id for d in devices.listing(session, ctx) if not d.mine),
        projects_but_of=None if alone else ctx.user.id,
        own_devices=frozenset(devices.owned_by(session, ctx)),
    )


@dataclass(frozen=True, slots=True)
class Names:
    """What the breakdowns call their rows. The page's route collects them from the other modules."""

    accounts: dict[uuid.UUID, tuple[str, str]] = field(default_factory=dict)
    """Account -> (name, provider)."""
    devices: dict[uuid.UUID, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Since:
    tokens: int
    requests: int


def since(session: Session, ctx: WorkspaceContext, start: datetime, hidden: Hidden) -> Since:
    """Everything from ``start`` until now, in two numbers."""
    tokens, requests = session.execute(
        select(func.coalesce(func.sum(UsageRecord.total), 0), func.count()).where(*_from(ctx, start, hidden))
    ).one()
    return Since(tokens=int(tokens), requests=requests)


def answers_since(
    session: Session, ctx: WorkspaceContext, start: datetime, hidden: Hidden
) -> list[tuple[uuid.UUID | None, datetime, int]]:
    """Each answer since ``start``: its window, if it had one, its moment and its tokens."""
    rows = session.execute(
        select(UsageRecord.instance_id, UsageRecord.at, UsageRecord.total).where(*_from(ctx, start, hidden))
    )
    return [(window, at, int(tokens)) for window, at, tokens in rows]


def _from(ctx: WorkspaceContext, start: datetime, hidden: Hidden) -> list[ColumnElement[bool]]:
    return [
        UsageRecord.workspace_id == ctx.workspace_id,
        UsageRecord.superseded.is_(False),
        # The slot is what the index knows; the moment is what was asked for.
        UsageRecord.slot >= int(start.timestamp()) // QUARTER,
        UsageRecord.at >= start,
        *hidden.conditions(),
    ]


def midnight(now: datetime, tz: str) -> datetime:
    """When today began for somebody in this time zone."""
    place = zone(tz)
    return datetime.combine(now.astimezone(place).date(), time(), place)


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise AppError("没有这个时区", code="time_zone_unknown") from None


def report(
    session: Session,
    workspace_id: uuid.UUID,
    *,
    days: int,
    tz: ZoneInfo,
    names: Names,
    hidden: Hidden = Hidden(),
    account_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> UsageOut:
    """Usage of the last ``days`` days, today included, in the reader's days."""
    now = now or utcnow()
    bars = _bars(days, now.astimezone(tz).date(), tz)
    first = int(bars[0][0].timestamp()) // QUARTER

    counted = [
        UsageRecord.workspace_id == workspace_id,
        UsageRecord.superseded.is_(False),
        *hidden.conditions(),
    ]
    if account_id is not None:
        counted.append(UsageRecord.account_id == account_id)

    def query(*columns: Any) -> Select[*tuple[Any, ...]]:
        return select(*columns, *_SUMS).where(*counted, UsageRecord.slot >= first).group_by(*columns)

    # Two passes over the records, however many breakdowns there are: one by time, one by everything else.
    total = _Sum()
    newest: datetime | None = None
    series, hours = _Series(bars), _Series(_hours(now, tz) if days == 1 else [])
    by_time = query(UsageRecord.slot, UsageRecord.provider).order_by(UsageRecord.slot)
    for row in session.execute(by_time.add_columns(func.max(UsageRecord.recorded_at).label("newest"))):
        total.add(row)
        newest = max(newest, row.newest) if newest else row.newest
        series.add(row)
        hours.add(row)

    found = session.execute(query(*BREAKDOWNS, hidden.project(), UsageRecord.provider)).all()

    def rows(column: InstrumentedAttribute[Any], name: Any) -> list[UsageRow]:
        return _rows(found, column.key, name)

    return UsageOut(
        total=total.tokens(),
        requests=total.requests,
        unknown_requests=total.unknown,
        updated_at=newest,
        before=_before(session, counted, days, now.astimezone(tz), first),
        series=series.out(),
        hours=hours.out(),
        by_account=rows(UsageRecord.account_id, lambda key: names.accounts.get(key, ("", None))[0]),
        by_project=rows(UsageRecord.project, _folder),
        by_model=rows(UsageRecord.model, str),
        by_device=rows(UsageRecord.device_id, lambda key: names.devices.get(key, "")),
    )


class _Series:
    """Rows put into bars. They have to come in the order of their slots."""

    def __init__(self, bars: Sequence[tuple[datetime, str]]) -> None:
        self._bars = bars
        self._edges = [int(start.timestamp()) // QUARTER for start, _ in bars]
        self._sums = [_Sum() for _ in bars]
        self._providers: list[dict[str, int]] = [{} for _ in bars]
        self._at = 0

    def add(self, row: Any) -> None:
        if not self._bars:
            return
        while self._at + 1 < len(self._edges) and row.slot >= self._edges[self._at + 1]:
            self._at += 1
        self._sums[self._at].add(row)
        providers = self._providers[self._at]
        providers[row.provider] = providers.get(row.provider, 0) + _tokens(row)

    def out(self) -> list[UsagePoint]:
        return [
            UsagePoint(at=start.astimezone(UTC), label=label, total=s.tokens(), by_provider=providers)
            for (start, label), s, providers in zip(self._bars, self._sums, self._providers, strict=True)
        ]


def _before(
    session: Session, counted: Sequence[ColumnElement[bool]], days: int, now: datetime, first: int
) -> UsageBefore | None:
    """The period before, up to the same time on the clock. ``now`` is in the reader's zone, and ``first``
    the slot this period begins with."""
    start = datetime.combine(now.date() - timedelta(days=2 * days - 1), time(), now.tzinfo)
    until = now - timedelta(days=days)
    row = session.execute(
        select(*_SUMS).where(
            *counted,
            UsageRecord.slot >= int(start.timestamp()) // QUARTER,
            UsageRecord.slot < first,
            UsageRecord.at <= until.astimezone(UTC),
        )
    ).one()
    total = _Sum()
    if row.requests:  # without a single row there are no sums either
        total.add(row)
    else:
        older = select(UsageRecord.id).where(*counted, UsageRecord.slot < first).limit(1)
        if session.scalar(older) is None:
            return None
    return UsageBefore(total=total.tokens(), requests=total.requests, unknown_requests=total.unknown)


def _tokens(row: Any) -> int:
    return row.input + row.cache_read + row.cache_write + row.output


def _rows(found: Sequence[Any], column: str, name: Any) -> list[UsageRow]:
    """One line per key. A project or model used through several providers is one line without one."""
    sums: dict[Any, _Sum] = {}
    providers: dict[Any, set[str]] = {}
    for row in found:
        key = getattr(row, column) or None
        sums.setdefault(key, _Sum()).add(row)
        providers.setdefault(key, set()).add(row.provider)
    out = [
        UsageRow(
            id=str(key) if key is not None else None,
            name=name(key) if key is not None else "",
            provider=next(iter(providers[key])) if len(providers[key]) == 1 else None,
            total=s.tokens(),
            requests=s.requests,
        )
        for key, s in sums.items()
    ]
    return sorted(out, key=lambda r: (-r.total.total, -r.requests, r.name))[:MAX_ROWS]


def _folder(path: str) -> str:
    """``~/code/shop-api`` is called ``shop-api``."""
    return path.replace("\\", "/").rstrip("/").rpartition("/")[2] or path


def _bars(days: int, today: date, tz: ZoneInfo) -> list[tuple[datetime, str]]:
    """Where each bar begins, in the reader's zone, and what is written under it. Midnights are taken
    from the calendar, so a day with a clock change is as long as it really is."""

    def midnight(day: date) -> datetime:
        return datetime.combine(day, time(), tz)

    if days == 1:
        start = midnight(today)
        hours = [start + timedelta(hours=h) for h in range(0, 24, HOURS_PER_BAR)]
        return [(h, f"{h:%H:%M}") for h in hours]
    every = 1 if days <= 14 else 7
    first = [today - timedelta(days=d) for d in range(days - 1, -1, -every)]
    return [(midnight(day), f"{day:%m-%d}") for day in first]


def _hours(now: datetime, tz: ZoneInfo) -> list[tuple[datetime, str]]:
    """The hours of today that have begun."""
    start = datetime.combine(now.astimezone(tz).date(), time(), tz)
    hours = [start + timedelta(hours=h) for h in range(24)]
    return [(h, f"{h:%H:%M}") for h in hours if h.astimezone(UTC) <= now]


def export(
    session: Session,
    workspace_id: uuid.UUID,
    *,
    days: int,
    tz: ZoneInfo,
    names: Names,
    hidden: Hidden = Hidden(),
) -> str:
    """A CSV: one line per day, account, project and model, days in the reader's zone."""
    start = _bars(max(days, 2), utcnow().astimezone(tz).date(), tz)[0][0]
    columns = (
        UsageRecord.slot,
        UsageRecord.account_id,
        UsageRecord.provider,
        hidden.project(),
        UsageRecord.model,
    )
    found = session.execute(
        select(*columns, *_SUMS)
        .where(
            UsageRecord.workspace_id == workspace_id,
            UsageRecord.slot >= int(start.timestamp()) // QUARTER,
            UsageRecord.superseded.is_(False),
            *hidden.conditions(),
        )
        .group_by(*columns)
    )
    lines: dict[tuple[str, ...], _Sum] = {}
    for row in found:
        day = datetime.fromtimestamp(row.slot * QUARTER, tz).date().isoformat()
        account = names.accounts.get(row.account_id, ("", ""))[0] if row.account_id else ""
        lines.setdefault((day, account, row.provider, row.project, row.model), _Sum()).add(row)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(
        ("day", "account", "provider", "project", "model", "requests", "unknown_requests", *CLASSES)
    )
    for key, s in sorted(lines.items()):
        t = s.tokens()
        reasoning = "" if t.reasoning is None else t.reasoning
        counts = (t.input, t.cache_read, t.cache_write, t.output, reasoning, t.total)
        writer.writerow((*map(cell, key), s.requests, s.unknown, *counts))
    return "\ufeff" + out.getvalue()


def cell(text: str) -> str:
    return f"'{text}" if text.startswith(("=", "+", "-", "@")) else text


# ---------------------------------------------------------------- telling open pages

PACE = 5.0
"""Seconds. A busy gateway counts many answers a second; adding everything up again that often would be
the most expensive thing the server does. What is new in between is told at the end of that time."""


class _Pace:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._told: dict[uuid.UUID, float] = {}
        self._later: set[uuid.UUID] = set()

    def __call__(self, session: Session, row: UsageRecord) -> None:
        workspace_id, now = row.workspace_id, monotonic()
        with self._lock:
            wait = self._told.get(workspace_id, float("-inf")) + PACE - now
            if wait <= 0:
                self._told[workspace_id] = now
            elif workspace_id not in self._later:
                self._later.add(workspace_id)
                timer = threading.Timer(wait, self._late, [workspace_id])
                timer.daemon = True
                timer.start()
        if wait <= 0:
            live.changed(session, workspace_id, "usage", permission="usage.read")

    def _late(self, workspace_id: uuid.UUID) -> None:
        with self._lock:
            self._later.discard(workspace_id)
            self._told[workspace_id] = monotonic()
        live.tell_now(workspace_id, live.Changed(what="usage"), permission="usage.read")


live_rows.follow_with(UsageRecord, _Pace())


__all__ = [
    "Hidden",
    "Names",
    "Since",
    "Spent",
    "answers_since",
    "cell",
    "export",
    "forget_old",
    "hidden_from",
    "limit_reached",
    "limits",
    "midnight",
    "record",
    "report",
    "save_settings",
    "set_limit",
    "settings_of",
    "since",
    "spent",
    "tell",
    "together",
    "used",
    "zone",
]
