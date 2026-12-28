"""Who used what of the team, for how long and when last: the page and its table to take away."""

import csv
import io
import uuid
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.modules.accounts import service as accounts
from thingprism.modules.identity import service as identity
from thingprism.modules.sharing import service as sharing
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.service import Spent
from thingprism.modules.workspace.service import WorkspaceContext

from .schemas import TeamUsage, TeamUsageGroup, TeamUsageRow, UsageBy

MONTH = timedelta(days=30)
Spending = dict[tuple[uuid.UUID, uuid.UUID], Spent]


def _of_the_team(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, bool]:
    """Every account the team shares; ``True``: it is somebody's seat. These are the only ones that are
    ever asked about here."""
    out = {row.id: False for row in accounts.of_workspace(session, workspace_id)}
    return out | {
        s.account_id: True for s in sharing.seats(session, workspace_id) if s.account_id is not None
    }


def last_uses(session: Session, workspace_id: uuid.UUID, since: datetime) -> dict[uuid.UUID, datetime]:
    found = usage.spent(session, workspace_id, _of_the_team(session, workspace_id).keys(), since)
    out: dict[uuid.UUID, datetime] = {}
    for (user_id, _), one in found.items():
        if one.last_at is not None:
            out[user_id] = max(out.get(user_id, one.last_at), one.last_at)
    return out


def report(
    session: Session, ctx: WorkspaceContext, *, days: int, by: UsageBy, tz: str, now: datetime | None = None
) -> TeamUsage:
    since = usage.midnight(now or utcnow(), tz) - timedelta(days=days - 1)
    team = _of_the_team(session, ctx.workspace_id)
    found = usage.spent(session, ctx.workspace_id, team.keys(), since)
    rows = _rows(session, ctx, found, team)
    people = {user_id for user_id, _ in found}
    each = [usage.together(s for (u, _), s in found.items() if u == person).seconds() for person in people]
    known = [seconds for seconds in each if seconds is not None]
    return TeamUsage(
        since=since,
        tokens=sum(r.tokens for r in rows),
        seconds=sum(known) if known else None,
        people=len(people),
        groups=_groups(rows, found, by),
    )


def _rows(
    session: Session, ctx: WorkspaceContext, found: Spending, team: dict[uuid.UUID, bool]
) -> list[TeamUsageRow]:
    people = identity.display_names(session, list({user_id for user_id, _ in found}))
    known = accounts.names(session, ctx.workspace_id)
    seats = {s.account_id: s.seat_plan_id for s in sharing.seats(session, ctx.workspace_id)}
    plans = {p.id: p.name for p in sharing.seat_plans(session, ctx.workspace_id)}
    out: list[TeamUsageRow] = []
    for (user_id, account_id), one in found.items():
        name, provider = known.get(account_id, ("", ""))
        if team[account_id]:
            # What its holder calls it is their own business; the team knows it by the name of the seat.
            plan = seats.get(account_id)
            name = plans.get(plan, "") if plan is not None else ""
        out.append(
            TeamUsageRow(
                user_id=user_id,
                user_name=people.get(user_id, ""),
                account_id=account_id,
                account_name=name,
                provider=provider,
                seat=team[account_id],
                tokens=one.tokens,
                requests=one.requests,
                unknown_requests=one.unknown_requests,
                seconds=one.seconds(),
                untimed=one.untimed,
                last_at=one.last_at,
            )
        )
    return sorted(out, key=lambda r: (-r.tokens, r.user_name, r.account_name))


def _groups(rows: list[TeamUsageRow], found: Spending, by: UsageBy) -> list[TeamUsageGroup]:
    grouped: dict[uuid.UUID, list[TeamUsageRow]] = {}
    for row in rows:
        grouped.setdefault(row.user_id if by == "member" else row.account_id, []).append(row)
    out: list[TeamUsageGroup] = []
    for key, members in grouped.items():
        if by == "member":
            seconds = usage.together(s for (u, _), s in found.items() if u == key).seconds()
        else:  # two people at the same time are two people working
            known = [r.seconds for r in members if r.seconds is not None]
            seconds = sum(known) if known else None
        first = members[0]
        out.append(
            TeamUsageGroup(
                id=key,
                name=first.user_name if by == "member" else first.account_name,
                provider=None if by == "member" else first.provider,
                tokens=sum(r.tokens for r in members),
                seconds=seconds,
                last_at=max((r.last_at for r in members if r.last_at), default=None),
                rows=members,
            )
        )
    return sorted(out, key=lambda g: (-g.tokens, g.name))


COLUMNS = (
    "member",
    "account",
    "provider",
    "seat",
    "tokens",
    "requests",
    "unknown_requests",
    "seconds",
    "untimed",
    "last_at",
)


def table(session: Session, ctx: WorkspaceContext, *, days: int, tz: str) -> str:
    found = report(session, ctx, days=days, by="member", tz=tz)
    zone = usage.zone(tz)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for r in (row for group in found.groups for row in group.rows):
        last = r.last_at.astimezone(zone).isoformat(timespec="minutes") if r.last_at else ""
        seconds = "" if r.seconds is None else r.seconds
        who = (usage.cell(r.user_name), usage.cell(r.account_name), r.provider, "yes" if r.seat else "")
        writer.writerow((*who, r.tokens, r.requests, r.unknown_requests, seconds, r.untimed, last))
    return "\ufeff" + out.getvalue()
