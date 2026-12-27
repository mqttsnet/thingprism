"""What a team used of what it shares: per person and account the tokens, how long something was working
for them, and when last. Only the accounts named by the caller are read, so nothing about anybody's own
accounts can turn up here.

*Time worked* is the time an answer was being made, not how long a window was open. Two at the same time
count once for the person.
"""

import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import UsageRecord

Span = tuple[int, int]
"""From and to, in milliseconds since 1970."""


@dataclass(slots=True)
class Spent:
    tokens: int = 0
    requests: int = 0
    unknown_requests: int = 0
    """Answers the vendor gave no numbers for: their tokens are missing in ``tokens``."""
    last_at: datetime | None = None
    spans: list[Span] = field(default_factory=list)
    untimed: int = 0
    """Answers of which nobody knows how long they took."""

    def seconds(self) -> int | None:
        """``None`` when not one duration is known: that is not the same as no time at all."""
        return covered(self.spans) // 1000 if self.spans else None


def covered(spans: Iterable[Span]) -> int:
    """How much time the spans cover together."""
    total = 0
    end: int | None = None
    for start, stop in sorted(spans):
        if end is None or start > end:
            total, end = total + stop - start, stop
        elif stop > end:
            total, end = total + stop - end, stop
    return total


Key = tuple[uuid.UUID, uuid.UUID]
"""A member and an account."""


def spent(
    session: Session, workspace_id: uuid.UUID, account_ids: Collection[uuid.UUID], since: datetime
) -> dict[Key, Spent]:
    out: dict[Key, Spent] = {}
    if not account_ids:
        return out
    rows = session.execute(
        select(
            UsageRecord.user_id,
            UsageRecord.account_id,
            UsageRecord.source,
            UsageRecord.at,
            UsageRecord.duration_ms,
            UsageRecord.total,
            UsageRecord.known,
        )
        .where(
            UsageRecord.workspace_id == workspace_id,
            UsageRecord.slot >= int(since.timestamp()) // 900,
            UsageRecord.at >= since,
            UsageRecord.superseded.is_(False),
            UsageRecord.account_id.in_(set(account_ids)),
            UsageRecord.user_id.is_not(None),
        )
        .execution_options(yield_per=5000)
    )
    for user_id, account_id, source, at, duration, total, known in rows:
        if user_id is None or account_id is None:
            continue
        entry = out.setdefault((user_id, account_id), Spent())
        entry.tokens += int(total)
        entry.requests += 1
        entry.unknown_requests += not known
        entry.last_at = max(entry.last_at, at) if entry.last_at else at
        if duration is None:
            entry.untimed += 1
        else:
            entry.spans.append(_span(source, at, duration))
    return out


def _span(source: str, at: datetime, duration: int) -> Span:
    moment = round(at.timestamp() * 1000)
    return (moment, moment + duration) if source == "gateway" else (moment - duration, moment)


def together(entries: Iterable[Spent]) -> Spent:
    """Several accounts of one person as one: what ran at the same time counts once."""
    out = Spent()
    for e in entries:
        out.tokens += e.tokens
        out.requests += e.requests
        out.unknown_requests += e.unknown_requests
        out.untimed += e.untimed
        out.spans += e.spans
        if e.last_at is not None:
            out.last_at = max(out.last_at, e.last_at) if out.last_at else e.last_at
    return out
