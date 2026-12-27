"""``GET /activity``. This module knows no sources itself: each module that has some hands them in, and
comes after this one."""

import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.modules.usage import service as usage
from thingprism.modules.workspace.service import WorkspaceContext

from .schemas import ActivityOut, ActivitySource, ActivityToday, Spent

MINUTE = timedelta(minutes=1)
SourcesOf = Callable[[Session, WorkspaceContext], Iterable[ActivitySource]]
_sources: list[SourcesOf] = []


def provide(sources: SourcesOf) -> SourcesOf:
    """``sources(session, ctx)``: what is in use now, as far as this member may know of it. Idle ones too
    while they are open; closed ones not."""
    _sources.append(sources)
    return sources


def activity(session: Session, ctx: WorkspaceContext, tz: str, now: datetime | None = None) -> ActivityOut:
    now = now or utcnow()
    hidden = usage.hidden_from(session, ctx)
    minute = usage.answers_since(session, ctx, now - MINUTE, hidden)
    today = usage.since(session, ctx, usage.midnight(now, tz), hidden)
    return ActivityOut(
        sources=[one for sources in _sources for one in sources(session, ctx)],
        minute=by_second((at, tokens) for _, at, tokens in minute),
        today=ActivityToday(tokens=today.tokens, requests=today.requests),
    )


def minute_of_windows(session: Session, ctx: WorkspaceContext) -> dict[uuid.UUID, list[Spent]]:
    """Window -> what it used in the last minute."""
    hidden, found = usage.hidden_from(session, ctx), defaultdict[uuid.UUID, list[tuple[datetime, int]]](list)
    for window, at, tokens in usage.answers_since(session, ctx, utcnow() - MINUTE, hidden):
        if window is not None:
            found[window].append((at, tokens))
    return {window: by_second(answers) for window, answers in found.items()}


def by_second(answers: Iterable[tuple[datetime, int]]) -> list[Spent]:
    """However many there were, a minute has sixty of them."""
    now, sums = utcnow(), Counter[int]()
    for at, tokens in answers:
        sums[max(0, int((now - at).total_seconds()))] += tokens
    return [Spent(ago=ago, tokens=tokens) for ago, tokens in sorted(sums.items(), reverse=True)]
