"""Hands work to runners and takes their reports: browser sessions first, then due publish jobs.

Used by the runner HTTP API (remote runners) and by the runner embedded in the server process.
"""

import uuid

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import SessionHub
from thingprism.modules.publishing import service as publishing
from thingprism.runner.protocol import (
    FrameAck,
    FrameMeta,
    Hello,
    NextIn,
    PublishTask,
    SessionEnd,
    SessionTask,
    Welcome,
)


def hello(session: Session, runner_id: uuid.UUID, data: Hello, check_url: str) -> Welcome:
    accounts.runner_seen(
        session,
        runner_id,
        version=data.version,
        capabilities={"platforms": data.platforms, "browser": data.browser},
    )
    runner = accounts.get_runner(session, runner_id)
    known = accounts.environments_on(session, runner_id)
    return Welcome(
        runner_id=runner.id,
        name=runner.name,
        workspace_id=runner.workspace_id,
        forget=[env_id for env_id in data.environments if env_id not in known],
        check_url=check_url,
    )


def next_task(
    session: Session, runner_id: uuid.UUID, data: NextIn, *, box: SecretBox, check_url: str
) -> PublishTask | SessionTask | None:
    accounts.runner_seen(session, runner_id)
    if data.capacity <= 0:
        return None
    busy = set(data.busy_environments)
    for row in accounts.requested_sessions(session, runner_id):
        spec = publishing.environment_spec(session, row.account_id, box)
        if spec.id in busy:
            continue
        account = accounts.account_row(session, row.account_id)
        if account is None:
            continue
        accounts.session_opened(session, row, None)
        return SessionTask(
            session_id=row.id,
            session_kind=row.kind,
            platform=account.platform,
            account_id=account.id,
            environment=spec,
            job_id=row.job_id,
        )
    return publishing.claim(session, runner_id, box=box, check_url=check_url, busy_environments=busy)


def frame(
    session: Session,
    hub: SessionHub,
    runner_id: uuid.UUID,
    session_id: uuid.UUID,
    jpeg: bytes,
    meta: FrameMeta,
) -> FrameAck:
    row = accounts.session_row(session, session_id)
    if row is None or row.runner_id != runner_id:
        # Not this runner's session: tell it to stop, and leave the session alone.
        return FrameAck(closed=True, watching=False)
    if row.status not in ("requested", "open"):
        hub.forget(session_id)
        return FrameAck(closed=True, watching=False)
    accounts.runner_seen(session, runner_id)
    accounts.session_opened(session, row, meta.url or None)
    if meta.logged_in is not None:
        accounts.session_logged_in(session, row, meta.logged_in)
    actions, closed, watching = hub.push_frame(session_id, jpeg, meta)
    return FrameAck(actions=actions, closed=closed, watching=watching)


def end_session(
    session: Session, hub: SessionHub, runner_id: uuid.UUID, session_id: uuid.UUID, data: SessionEnd
) -> None:
    row = accounts.session_row(session, session_id)
    if row is None or row.runner_id != runner_id:
        return
    if data.logged_in is not None:
        accounts.session_logged_in(session, row, data.logged_in)
    if data.failed:
        accounts.session_failed(session, row, data.reason or "浏览器会话异常结束")
    else:
        accounts.end_session(session, None, session_id, data.reason or "已关闭")
    hub.forget(session_id)


def sweep(session: Session, hub: SessionHub) -> None:
    """Periodic housekeeping: jobs whose runner went silent, sessions nobody serves any more."""
    publishing.sweep_lost(session)
    for session_id in accounts.sweep_sessions(session):
        hub.forget(session_id)
