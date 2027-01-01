"""What is kept of a request: which application asked for which model, who answered, how many tokens.
Never what was said."""

import csv
import io
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.ids import uuid7
from thingprism.core.reasons import name_in
from thingprism.core.schemas import Reason, TokenCount
from thingprism.core.trace import LogLevel, event, new_trace_id
from thingprism.integrations.llm import Outcome, Protocol
from thingprism.modules.accounts import service as accounts
from thingprism.modules.notifications import service as notifications
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport
from thingprism.modules.workspace.service import WorkspaceContext

from . import apps
from .callers import Caller
from .models import GatewayApp, GatewayRequest
from .reasons import reason
from .routing import Route
from .schemas import (
    GatewayClientOrigin,
    GatewayRequestOriginFilter,
    GatewayRequestOut,
    GatewayRequestStats,
    GatewayRequestStatusFilter,
    GatewayRouteStep,
)

KEEP = timedelta(days=30)


@dataclass(slots=True)
class Step:
    """One account that was asked."""

    provider: str
    account_id: uuid.UUID
    account_name: str
    model: str = ""
    left_because: str | None = None
    """A registered reason; ``None``: it answered."""


@dataclass(slots=True)
class Story:
    """A request from its beginning to its end."""

    caller: Caller
    protocol: Protocol
    asked: str = ""
    model: str = ""
    conversation: str = ""
    streamed: bool = False
    at: datetime = field(default_factory=utcnow)
    began: float = field(default_factory=time.monotonic)
    """The same moment on a clock that nobody sets: how long it took is told from this one."""
    id: uuid.UUID = field(default_factory=uuid7)
    steps: list[Step] = field(default_factory=list)
    status: int = 200
    note: Reason | None = None
    outcome: Outcome | None = None
    shown: bool = False
    """Whether open pages see its steps (``telling``)."""
    ended: bool = False


def write(session: Session, story: Story) -> None:
    """Keep the request, count its tokens, and tell the log when something went wrong on the way."""
    now = utcnow()
    duration_ms = round((time.monotonic() - story.began) * 1000)
    outcome = story.outcome
    tokens = outcome.tokens if outcome is not None else None
    answered = next((step for step in story.steps if step.left_because is None), None)
    if story.note is None and answered is not None and answered is not story.steps[0]:
        if answered.model and story.model and answered.model != story.model:
            story.note = reason(
                "gateway_fell_back_model",
                first=story.model,
                model=answered.model,
                second=answered.account_name,
            )
        else:
            first = story.steps[0].account_name
            story.note = reason("gateway_fell_back", first=first, second=answered.account_name)
    trace_id = _log(story, story.note) if story.note is not None else None
    session.add(
        GatewayRequest(
            id=story.id,
            workspace_id=story.caller.workspace_id,
            app_id=story.caller.app_id,
            app_name=story.caller.name,
            at=story.at,
            protocol=story.protocol,
            model=(story.asked or "?")[:200],
            route=[
                {
                    "provider": s.provider,
                    "account_id": str(s.account_id),
                    **({"model": s.model} if s.model else {}),
                    "code": s.left_because,
                }
                for s in story.steps
            ],
            status=story.status,
            note=story.note,
            tokens=tokens.model_dump() if tokens is not None else None,
            streamed=story.streamed,
            first_output_ms=outcome.first_output_ms if outcome is not None else None,
            duration_ms=duration_ms,
            trace_id=trace_id,
            client_ip=story.caller.client_ip[:64] if story.caller.client_ip else None,
            client_scope=story.caller.client_scope,
        )
    )
    apps.count(session, story.caller.app_id, tokens.total if tokens is not None else 0, now)
    if answered is not None and outcome is not None:
        accounts.touch(session, answered.account_id, now)
        report = UsageReport(
            source="gateway",
            provider=answered.provider,
            external_id=str(story.id),
            response_id=outcome.response_id[:200] or None,
            account_id=answered.account_id,
            user_id=story.caller.user_id,
            instance_id=story.caller.window_id,
            model=(outcome.model or answered.model or story.model)[:120],
            conversation_id=story.conversation[:32],
            at=story.at,
            duration_ms=duration_ms,
            tokens=tokens,
            raw=outcome.usage,
        )
        usage.record(session, story.caller.workspace_id, [report])
    session.flush()


def count_probe(
    session: Session,
    workspace_id: uuid.UUID,
    route: Route,
    outcome: Outcome,
    *,
    by: uuid.UUID,
    at: datetime,
    took: int,
) -> None:
    """Somebody has tried a model on the page: no application asked, but the account paid for it."""
    report = UsageReport(
        source="gateway",
        provider=route.provider,
        external_id=str(uuid7()),
        response_id=outcome.response_id[:200] or None,
        account_id=route.account_id,
        user_id=by,
        model=(outcome.model or route.target.model)[:120],
        at=at,
        duration_ms=took,
        tokens=outcome.tokens,
        raw=outcome.usage,
    )
    usage.record(session, workspace_id, [report])


def _log(story: Story, note: Reason) -> str:
    """One trace per request that did not go straight: every account that was asked, and why it was
    left."""
    trace_id = new_trace_id()

    def tell(why: Reason, level: LogLevel, cause: str | None, **refs: uuid.UUID) -> None:
        event(
            why.code,  # as it is: the page says it in the reader's language by this code
            why.text,
            area="gateway",
            level=level,
            workspace_id=story.caller.workspace_id,
            refs={"app_id": story.caller.app_id, **refs},
            detail={"model": story.model, "status": story.status},
            params=why.params,
            reason=reason(cause) if cause else why,
            trace_id=trace_id,
        )

    for step in story.steps:
        done = step.left_because is None
        why = reason(
            "gateway_account_answered" if done else "gateway_account_failed", account=step.account_name
        )
        tell(why, "info" if done else "warn", step.left_because, account_id=step.account_id)
    if story.status >= 400:
        tell(reason("gateway_unanswered", app=story.caller.name), "error", None)
    tell(note, "error" if story.status >= 400 else "info", None)
    return trace_id


# ------------------------------------------------------------------ showing them


def list_requests(
    session: Session,
    ctx: WorkspaceContext,
    *,
    before: datetime | None,
    limit: int,
    app_id: uuid.UUID | None,
    status_filter: GatewayRequestStatusFilter = "all",
    model: str | None = None,
    origin: GatewayRequestOriginFilter = "all",
) -> list[GatewayRequestOut]:
    query = select(GatewayRequest).where(GatewayRequest.workspace_id == ctx.workspace_id)
    if not apps.manages(ctx):
        query = query.where(GatewayRequest.app_id.in_(apps.seen_by(ctx).with_only_columns(GatewayApp.id)))
    if before is not None:
        query = query.where(GatewayRequest.at < before)
    if app_id is not None:
        query = query.where(GatewayRequest.app_id == app_id)
    if model and (needle := model.strip()):
        query = query.where(GatewayRequest.model.ilike(f"%{needle}%"))
    if origin != "all":
        query = query.where(GatewayRequest.client_scope == origin)
    if status_filter == "ok":
        query = query.where(GatewayRequest.status < 400)
    elif status_filter == "error":
        query = query.where(GatewayRequest.status >= 400, GatewayRequest.status != 499)
    fetch_limit = limit * 4 if status_filter == "fallback" else limit
    rows = list(
        session.scalars(query.order_by(GatewayRequest.at.desc(), GatewayRequest.id.desc()).limit(fetch_limit))
    )
    if status_filter == "fallback":
        rows = [row for row in rows if len(row.route or []) > 1][:limit]
    return [_out(row) for row in rows]


def stats(
    session: Session,
    ctx: WorkspaceContext,
    *,
    hours: int = 24,
    app_id: uuid.UUID | None = None,
    tz: str | None = None,
) -> GatewayRequestStats:
    """Compact gateway health metrics over the last ``hours`` hours, separating 499 cancels from errors."""
    now = utcnow()
    r = GatewayRequest
    seen: list[ColumnElement[bool]] = [r.workspace_id == ctx.workspace_id]
    if not apps.manages(ctx):
        seen.append(r.app_id.in_(apps.seen_by(ctx).with_only_columns(GatewayApp.id)))
    if app_id is not None:
        seen.append(r.app_id == app_id)
    # Not the whole rows: a busy week has very many.
    query = select(r.status, r.route, r.duration_ms, r.first_output_ms)
    rows = session.execute(query.where(*seen, r.at >= now - timedelta(hours=hours))).all()
    succeeded = sum(1 for r in rows if r.status < 400)
    cancelled = sum(1 for r in rows if r.status == 499)
    failed = sum(1 for r in rows if r.status >= 400 and r.status != 499)
    fell_back = sum(1 for r in rows if len(r.route or []) > 1)
    durations = sorted(r.duration_ms for r in rows if r.status < 400 and r.duration_ms is not None)
    ttfts = [r.first_output_ms for r in rows if r.status < 400 and r.first_output_ms is not None]
    avg_dur = round(sum(durations) / len(durations)) if durations else None
    p95_dur = durations[min(len(durations) - 1, int(len(durations) * 0.95))] if durations else None
    avg_ttft = round(sum(ttfts) / len(ttfts)) if ttfts else None
    return GatewayRequestStats(
        hours=hours,
        total=len(rows),
        succeeded=succeeded,
        failed=failed,
        cancelled=cancelled,
        fell_back=fell_back,
        avg_duration_ms=avg_dur,
        p95_duration_ms=p95_dur,
        avg_ttft_ms=avg_ttft,
        today=today_by_hour(session, seen, now, tz) if tz else None,
    )


def today_by_hour(session: Session, seen: Sequence[ColumnElement[bool]], now: datetime, tz: str) -> list[int]:
    """By the hours that have really passed since midnight: a day on which the clocks change has 23 or 25."""
    start = usage.midnight(now, tz).astimezone(UTC)
    hour = timedelta(hours=1)
    counts = [0] * ((now - start) // hour + 1)
    for at in session.scalars(select(GatewayRequest.at).where(*seen, GatewayRequest.at >= start)):
        counts[min((at - start) // hour, len(counts) - 1)] += 1
    return counts


def _origin_scope(raw: str | None) -> GatewayClientOrigin | None:
    if raw == "local":
        return "local"
    if raw == "lan":
        return "lan"
    if raw == "remote":
        return "remote"
    return None


def _out(row: GatewayRequest) -> GatewayRequestOut:
    return GatewayRequestOut(
        id=row.id,
        at=row.at,
        app_id=row.app_id,
        app_name=row.app_name,
        model=row.model,
        route=_steps(row.route),
        note=row.note,
        status=row.status,
        tokens=TokenCount.model_validate(row.tokens) if row.tokens else None,
        duration_ms=row.duration_ms,
        first_output_ms=row.first_output_ms,
        trace_id=row.trace_id,
        client_ip=row.client_ip,
        client_scope=_origin_scope(row.client_scope),
    )


def _steps(route: Sequence[dict[str, str | None]]) -> list[GatewayRouteStep]:
    return [
        GatewayRouteStep(
            provider=step["provider"] or "",
            account_id=uuid.UUID(step["account_id"]) if step.get("account_id") else None,
            model=step.get("model") or None,
            reason=reason(code) if (code := step.get("code")) else None,
        )
        for step in route
    ]


def export_csv(
    session: Session,
    ctx: WorkspaceContext,
    *,
    app_id: uuid.UUID | None = None,
    status_filter: GatewayRequestStatusFilter = "all",
    model: str | None = None,
    origin: GatewayRequestOriginFilter = "all",
    limit: int = 2000,
) -> str:
    """Export filtered gateway request metadata (never conversation contents) as UTF-8 CSV."""
    rows = list_requests(
        session,
        ctx,
        before=None,
        limit=limit,
        app_id=app_id,
        status_filter=status_filter,
        model=model,
        origin=origin,
    )
    language = notifications.language_of(ctx.user.language)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "at",
            "app_name",
            "model",
            "status",
            "provider",
            "account_id",
            "fallback",
            "duration_ms",
            "first_output_ms",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "note",
            "client_scope",
            "client_ip",
        ]
    )
    for item in rows:
        answered = next((s for s in item.route if s.reason is None), item.route[-1] if item.route else None)
        writer.writerow(
            [
                item.at.isoformat(),
                usage.cell(name_in(item.app_name, language)),
                usage.cell(item.model),
                item.status,
                answered.provider if answered else "",
                str(answered.account_id) if answered and answered.account_id else "",
                "true" if len(item.route) > 1 else "false",
                "" if item.duration_ms is None else item.duration_ms,
                "" if item.first_output_ms is None else item.first_output_ms,
                "" if item.tokens is None else item.tokens.input,
                "" if item.tokens is None else item.tokens.output,
                "" if item.tokens is None else item.tokens.total,
                item.note.code if item.note else "",
                item.client_scope or "",
                item.client_ip or "",
            ]
        )
    return buf.getvalue()


def forget_old(session: Session, now: datetime) -> None:
    session.execute(delete(GatewayRequest).where(GatewayRequest.at < now - KEEP))
