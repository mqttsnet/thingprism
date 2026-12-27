"""``GET /activity``. This module knows no sources itself: each module that has some hands them in, and
comes after this one."""

import uuid
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.modules.usage import service as usage
from thingprism.modules.workspace.service import WorkspaceContext

from .schemas import ActivityOut, ActivitySource, ActivityToday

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
    minute = usage.since(session, ctx, now - timedelta(minutes=1), hidden)
    today = usage.since(session, ctx, usage.midnight(now, tz), hidden)
    return ActivityOut(
        sources=[one for sources in _sources for one in sources(session, ctx)],
        minute_tokens=minute.tokens,
        today=ActivityToday(tokens=today.tokens, requests=today.requests),
    )


def minute_tokens(session: Session, ctx: WorkspaceContext) -> dict[uuid.UUID, int]:
    """Window -> its tokens of the last minute."""
    return usage.by_window(session, ctx, utcnow() - timedelta(minutes=1), usage.hidden_from(session, ctx))
