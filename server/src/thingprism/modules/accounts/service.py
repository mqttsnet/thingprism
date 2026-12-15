"""Platform accounts and what they run on: environments, proxies, runners, grants and leases.

Rule R1 lives here: every operation on an account (a publish job, a login, a takeover) first takes
the account's lease, a row keyed by the account. A second operation finds the row and waits or is
refused. A job whose result is unknown keeps its lease until a member has checked it.
"""

import hashlib
import secrets
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import quote

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable, key_hint
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound
from thingprism.integrations.proxies import ProxyCheckResult
from thingprism.modules.audit import service as audit
from thingprism.modules.audit.schemas import AuditPage
from thingprism.modules.identity import service as identity
from thingprism.modules.platforms import service as platforms
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_RANK, Role
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import SessionEnd

from .hub import SessionHub as SessionHub
from .hub import new_session_hub as new_session_hub
from .models import (
    AccountGrant,
    AccountLease,
    BrowserSession,
    Environment,
    PlatformAccount,
    Proxy,
    Runner,
)
from .schemas import (
    ACCOUNT_STATUS_LABELS,
    AccountImportResult,
    AccountImportRow,
    AccountIn,
    AccountOut,
    AccountSkip,
    AccountStatus,
    AccountUpdate,
    BrowserSessionOut,
    EnvironmentOut,
    EnvironmentUpdate,
    LeaseHolder,
    LeaseOut,
    ProxyCheck,
    ProxyImportResult,
    ProxyIn,
    ProxyKind,
    ProxyOut,
    ProxySkip,
    RunnerCreated,
    RunnerIn,
    RunnerKind,
    RunnerOut,
    SessionKind,
    SessionStatus,
)

ONLINE_SECONDS = 45
"""A runner that has not called in for this long is shown as offline."""
SESSION_IDLE_SECONDS = 60
"""A browser session whose runner stopped sending frames for this long is closed."""
CHECK_RUN_SECONDS = 180
"""A login check sends no frames; one that started and has not reported after this long is closed."""
CHECK_QUEUE_SECONDS = 1800
"""A login check still waiting for its runner after this long is dropped."""
CHECK_RECENT = timedelta(hours=6)
"""Before a scheduled post, accounts checked or logged in this recently are not checked again."""
AUTO_CHECKS_PER_SWEEP = 10
FAILURES_BEFORE_PAUSE = 3
"""Consecutive failed jobs after which an account's queue is paused (a platform may be limiting it)."""
EMBEDDED_RUNNER_NAME = "本机"


class AccountBusy(Conflict):
    def __init__(self, message: str = "这个账号正在执行其他操作，请稍后再试", **details: object) -> None:
        super().__init__(message, code="account_busy", details=details or None)


# ---------------------------------------------------------------- helpers


def _account(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> PlatformAccount:
    account = session.get(PlatformAccount, account_id)
    if account is None or account.workspace_id != ctx.workspace_id:
        raise NotFound("账号不存在")
    return account


def _environment(session: Session, account_id: uuid.UUID) -> Environment:
    return session.execute(select(Environment).where(Environment.account_id == account_id)).scalar_one()


def _proxy(session: Session, ctx: WorkspaceContext, proxy_id: uuid.UUID) -> Proxy:
    proxy = session.get(Proxy, proxy_id)
    if proxy is None or proxy.workspace_id != ctx.workspace_id:
        raise NotFound("代理不存在")
    return proxy


def _runner(session: Session, ctx: WorkspaceContext, runner_id: uuid.UUID) -> Runner:
    runner = session.get(Runner, runner_id)
    if runner is None or runner.workspace_id != ctx.workspace_id:
        raise NotFound("执行节点不存在")
    return runner


def account_owner(session: Session, account_id: uuid.UUID) -> uuid.UUID | None:
    """The member responsible for an account (负责人), if any."""
    return session.scalar(select(PlatformAccount.owner_id).where(PlatformAccount.id == account_id))


def offline_runners(
    session: Session, workspace_id: uuid.UUID, now: datetime
) -> list[tuple[uuid.UUID, str, datetime]]:
    """Remote runners that have been seen before and are offline now: ID, name, last seen."""
    rows = session.scalars(
        select(Runner).where(
            Runner.workspace_id == workspace_id,
            Runner.kind == RunnerKind.REMOTE.value,
            Runner.last_seen_at.is_not(None),
        )
    ).all()
    return [(r.id, r.name, r.last_seen_at) for r in rows if r.last_seen_at and not runner_online(r, now)]


def count_remote_runners(session: Session) -> int:
    """Remote runners that have connected at least once, in every workspace. They are updated
    separately from the server (see the update check)."""
    return (
        session.scalar(
            select(func.count())
            .select_from(Runner)
            .where(Runner.kind == RunnerKind.REMOTE.value, Runner.last_seen_at.is_not(None))
        )
        or 0
    )


def runner_online(runner: Runner, now: datetime | None = None) -> bool:
    if runner.last_seen_at is None:
        return False
    return (now or utcnow()) - runner.last_seen_at < timedelta(seconds=ONLINE_SECONDS)


def _is_admin(ctx: WorkspaceContext) -> bool:
    return ROLE_RANK[ctx.role] >= ROLE_RANK[Role.ADMIN]


def granted_ids(session: Session, ctx: WorkspaceContext) -> set[uuid.UUID] | None:
    """Accounts the member may use; ``None`` means all of them (owners and admins)."""
    if _is_admin(ctx):
        return None
    if ROLE_RANK[ctx.role] < ROLE_RANK[Role.OPERATOR]:
        return set()
    return set(
        session.scalars(
            select(AccountGrant.account_id).where(
                AccountGrant.workspace_id == ctx.workspace_id, AccountGrant.user_id == ctx.user.id
            )
        ).all()
    )


def can_use(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> bool:
    allowed = granted_ids(session, ctx)
    return allowed is None or account_id in allowed


def require_use(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> PlatformAccount:
    """The account, if the member may publish with it, log in to it or take it over (rule R6)."""
    account = _account(session, ctx, account_id)
    if not can_use(session, ctx, account_id):
        raise Forbidden("你没有使用这个账号的权限，请联系管理员授权", code="account_not_granted")
    return account


# ---------------------------------------------------------------- proxies


def _proxy_out(proxy: Proxy, used: int) -> ProxyOut:
    return ProxyOut(
        id=proxy.id,
        name=proxy.name,
        kind=ProxyKind(proxy.kind),
        host=proxy.host,
        port=proxy.port,
        username=proxy.username,
        password_hint=proxy.password_hint,
        tags=list(proxy.tags or []),
        check=ProxyCheck(
            ip=proxy.check_ip,
            location=proxy.check_location,
            latency_ms=proxy.check_latency_ms,
            error=proxy.check_error,
            checked_at=proxy.checked_at,
        ),
        accounts=used,
        created_at=proxy.created_at,
    )


def _proxy_usage(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = session.execute(
        select(Environment.proxy_id, func.count())
        .where(Environment.workspace_id == workspace_id, Environment.proxy_id.is_not(None))
        .group_by(Environment.proxy_id)
    ).all()
    return {proxy_id: count for proxy_id, count in rows if proxy_id is not None}


def list_proxies(session: Session, ctx: WorkspaceContext) -> list[ProxyOut]:
    usage = _proxy_usage(session, ctx.workspace_id)
    proxies = session.scalars(
        select(Proxy).where(Proxy.workspace_id == ctx.workspace_id).order_by(Proxy.created_at)
    ).all()
    return [_proxy_out(p, usage.get(p.id, 0)) for p in proxies]


def _seal_password(proxy: Proxy, password: str | None, box: SecretBox) -> None:
    if password is None:
        return
    if password == "":
        proxy.password_sealed = None
        proxy.password_hint = None
        return
    proxy.password_sealed = box.seal(password, context=f"proxy:{proxy.id}")
    proxy.password_hint = key_hint(password)


def create_proxy(session: Session, ctx: WorkspaceContext, data: ProxyIn, box: SecretBox) -> ProxyOut:
    proxy = Proxy(
        workspace_id=ctx.workspace_id,
        name=data.name.strip(),
        kind=data.kind.value,
        host=data.host.strip(),
        port=data.port,
        username=data.username or None,
        tags=_clean_tags(data.tags),
    )
    session.add(proxy)
    session.flush()
    _seal_password(proxy, data.password, box)
    audit.record(
        session,
        ctx,
        "proxy.created",
        target_type="proxy",
        target_id=proxy.id,
        target_label=proxy.name,
        proxy_id=proxy.id,
    )
    session.flush()
    return _proxy_out(proxy, 0)


def _proxy_key(kind: str, host: str, port: int, username: str | None) -> tuple[str, str, int, str]:
    return (kind, host.strip().lower(), port, (username or "").strip())


def import_proxies(
    session: Session, ctx: WorkspaceContext, items: list[ProxyIn], box: SecretBox
) -> ProxyImportResult:
    """Save a pasted list of proxies. One already saved with the same type, address and user, or
    repeated in the list, is skipped, as is one the rules refuse; the others are saved."""
    rows = session.execute(
        select(Proxy.kind, Proxy.host, Proxy.port, Proxy.username).where(
            Proxy.workspace_id == ctx.workspace_id
        )
    )
    seen = {_proxy_key(*row) for row in rows}
    created: list[ProxyOut] = []
    skipped: list[ProxySkip] = []
    for item in items:
        address = f"{item.host.strip()}:{item.port}"
        key = _proxy_key(item.kind.value, item.host, item.port, item.username)
        if key in seen:
            skipped.append(ProxySkip(address=address, reason="已经有这个代理"))
            continue
        try:
            with session.begin_nested():
                created.append(create_proxy(session, ctx, item, box))
        except AppError as exc:
            skipped.append(ProxySkip(address=address, reason=exc.message))
            continue
        seen.add(key)
    return ProxyImportResult(created=created, skipped=skipped)


def update_proxy(
    session: Session, ctx: WorkspaceContext, proxy_id: uuid.UUID, data: ProxyIn, box: SecretBox
) -> ProxyOut:
    proxy = _proxy(session, ctx, proxy_id)
    address_changed = (proxy.kind, proxy.host, proxy.port) != (data.kind.value, data.host.strip(), data.port)
    proxy.name = data.name.strip()
    proxy.kind = data.kind.value
    proxy.host = data.host.strip()
    proxy.port = data.port
    proxy.username = data.username or None
    proxy.tags = _clean_tags(data.tags)
    _seal_password(proxy, data.password, box)
    if address_changed:
        proxy.check_ip = proxy.check_location = proxy.check_error = None
        proxy.check_latency_ms = None
        proxy.checked_at = None
    proxy.updated_at = utcnow()
    audit.record(
        session,
        ctx,
        "proxy.updated",
        target_type="proxy",
        target_id=proxy.id,
        target_label=proxy.name,
        proxy_id=proxy.id,
        details={"address_changed": address_changed},
    )
    session.flush()
    return _proxy_out(proxy, _proxy_usage(session, ctx.workspace_id).get(proxy.id, 0))


def delete_proxy(session: Session, ctx: WorkspaceContext, proxy_id: uuid.UUID) -> None:
    proxy = _proxy(session, ctx, proxy_id)
    used = _proxy_usage(session, ctx.workspace_id).get(proxy.id, 0)
    if used:
        raise Conflict(
            f"有 {used} 个账号的运行环境正在使用这个代理，先为它们换一个代理",
            code="proxy_in_use",
            details={"accounts": used},
        )
    audit.record(
        session,
        ctx,
        "proxy.deleted",
        target_type="proxy",
        target_id=proxy.id,
        target_label=proxy.name,
        proxy_id=proxy.id,
    )
    session.delete(proxy)
    session.flush()


def proxy_url(proxy: Proxy, box: SecretBox, *, with_credentials: bool = True) -> str:
    """``scheme://[user:password@]host:port`` for a client going through the proxy."""
    host = f"[{proxy.host}]" if ":" in proxy.host and not proxy.host.startswith("[") else proxy.host
    auth = ""
    if with_credentials and proxy.username:
        password = ""
        if proxy.password_sealed:
            try:
                password = box.open(proxy.password_sealed, context=f"proxy:{proxy.id}")
            except SecretUnreadable:
                raise AppError(
                    "代理密码无法解密（密钥已更换），请重新填写代理密码", code="proxy_password_unreadable"
                ) from None
        auth = f"{quote(proxy.username, safe='')}:{quote(password, safe='')}@"
    return f"{proxy.kind}://{auth}{host}:{proxy.port}"


def proxy_for_runner(session: Session, proxy_id: uuid.UUID | None, box: SecretBox) -> dict[str, str] | None:
    """The proxy as a browser takes it (server, username, password)."""
    if proxy_id is None:
        return None
    proxy = session.get(Proxy, proxy_id)
    if proxy is None:
        return None
    password = ""
    if proxy.password_sealed:
        try:
            password = box.open(proxy.password_sealed, context=f"proxy:{proxy.id}")
        except SecretUnreadable:
            raise AppError(
                "代理密码无法解密（密钥已更换），请重新填写代理密码", code="proxy_password_unreadable"
            ) from None
    out = {"server": proxy_url(proxy, box, with_credentials=False), "url": proxy_url(proxy, box)}
    if proxy.username:
        out |= {"username": proxy.username, "password": password}
    return out


def record_proxy_check(
    session: Session, ctx: WorkspaceContext, proxy_id: uuid.UUID, result: ProxyCheckResult
) -> ProxyOut:
    proxy = _proxy(session, ctx, proxy_id)
    proxy.check_ip = result.ip
    proxy.check_location = result.location
    proxy.check_latency_ms = result.latency_ms
    proxy.check_error = result.error
    proxy.checked_at = utcnow()
    audit.record(
        session,
        ctx,
        "proxy.checked",
        target_type="proxy",
        target_id=proxy.id,
        target_label=proxy.name,
        proxy_id=proxy.id,
        details={"ip": result.ip, "location": result.location, "error": result.error},
    )
    session.flush()
    return _proxy_out(proxy, _proxy_usage(session, ctx.workspace_id).get(proxy.id, 0))


def proxy_check_url(session: Session, ctx: WorkspaceContext, proxy_id: uuid.UUID, box: SecretBox) -> str:
    return proxy_url(_proxy(session, ctx, proxy_id), box)


def _clean_tags(tags: Collection[str]) -> list[str]:
    out: list[str] = []
    for tag in tags:
        tag = " ".join(tag.split())[:20]
        if tag and tag not in out:
            out.append(tag)
    return out


# ---------------------------------------------------------------- runners


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _runner_out(runner: Runner, environments: int, now: datetime) -> RunnerOut:
    caps = runner.capabilities or {}
    return RunnerOut(
        id=runner.id,
        name=runner.name,
        kind=RunnerKind(runner.kind),
        online=runner_online(runner, now),
        last_seen_at=runner.last_seen_at,
        version=runner.version,
        platforms=list(caps.get("platforms") or []),
        browser=caps.get("browser"),
        environments=environments,
    )


def _runner_usage(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, int]:
    rows = session.execute(
        select(Environment.runner_id, func.count())
        .where(Environment.workspace_id == workspace_id, Environment.runner_id.is_not(None))
        .group_by(Environment.runner_id)
    ).all()
    return {runner_id: count for runner_id, count in rows if runner_id is not None}


def list_runners(session: Session, ctx: WorkspaceContext, *, embedded: bool) -> list[RunnerOut]:
    if embedded:
        embedded_runner(session, ctx.workspace_id)
    usage = _runner_usage(session, ctx.workspace_id)
    now = utcnow()
    runners = session.scalars(
        select(Runner).where(Runner.workspace_id == ctx.workspace_id).order_by(Runner.created_at)
    ).all()
    return [_runner_out(r, usage.get(r.id, 0), now) for r in runners]


def embedded_runner(session: Session, workspace_id: uuid.UUID) -> Runner:
    """The runner inside this server process (personal mode). Created on first use."""
    query = select(Runner).where(
        Runner.workspace_id == workspace_id, Runner.kind == RunnerKind.EMBEDDED.value
    )
    runner = session.scalar(query)
    if runner is not None:
        return runner
    try:
        with session.begin_nested():
            runner = Runner(
                workspace_id=workspace_id, name=EMBEDDED_RUNNER_NAME, kind=RunnerKind.EMBEDDED.value
            )
            session.add(runner)
    except IntegrityError:
        # Another request or the embedded watcher made it first (uq_runners_embedded_workspace_id).
        return session.scalars(query).one()
    return runner


def embedded_runner_ids(session: Session) -> list[uuid.UUID]:
    """The runners that run inside the server (one per workspace)."""
    return list(session.scalars(select(Runner.id).where(Runner.kind == RunnerKind.EMBEDDED.value)))


def ensure_embedded_runners(session: Session) -> list[uuid.UUID]:
    """The embedded runner of every workspace, made for workspaces that have none yet.

    The server's watcher calls this, so a new workspace's runner is online before its first
    account is added and that account can log in right away.
    """
    rows = session.execute(
        select(Runner.workspace_id, Runner.id).where(Runner.kind == RunnerKind.EMBEDDED.value)
    ).all()
    have = {workspace_id: runner_id for workspace_id, runner_id in rows}
    for workspace_id in workspace.workspace_ids(session):
        if workspace_id not in have:
            have[workspace_id] = embedded_runner(session, workspace_id).id
    return list(have.values())


def create_runner(session: Session, ctx: WorkspaceContext, data: RunnerIn) -> RunnerCreated:
    token = "tpr_" + secrets.token_urlsafe(32)
    runner = Runner(
        workspace_id=ctx.workspace_id,
        name=data.name.strip(),
        kind=RunnerKind.REMOTE.value,
        token_digest=_digest(token),
    )
    session.add(runner)
    session.flush()
    audit.record(
        session, ctx, "runner.created", target_type="runner", target_id=runner.id, target_label=runner.name
    )
    out = _runner_out(runner, 0, utcnow())
    return RunnerCreated(**out.model_dump(), token=token)


def reset_runner_token(session: Session, ctx: WorkspaceContext, runner_id: uuid.UUID) -> RunnerCreated:
    runner = _runner(session, ctx, runner_id)
    if runner.kind != RunnerKind.REMOTE.value:
        raise Conflict("本机执行节点不使用令牌", code="runner_embedded")
    token = "tpr_" + secrets.token_urlsafe(32)
    runner.token_digest = _digest(token)
    runner.last_seen_at = None
    audit.record(
        session,
        ctx,
        "runner.token_reset",
        target_type="runner",
        target_id=runner.id,
        target_label=runner.name,
    )
    session.flush()
    out = _runner_out(runner, _runner_usage(session, ctx.workspace_id).get(runner.id, 0), utcnow())
    return RunnerCreated(**out.model_dump(), token=token)


def rename_runner(session: Session, ctx: WorkspaceContext, runner_id: uuid.UUID, data: RunnerIn) -> RunnerOut:
    runner = _runner(session, ctx, runner_id)
    runner.name = data.name.strip()
    session.flush()
    return _runner_out(runner, _runner_usage(session, ctx.workspace_id).get(runner.id, 0), utcnow())


def delete_runner(session: Session, ctx: WorkspaceContext, runner_id: uuid.UUID) -> None:
    runner = _runner(session, ctx, runner_id)
    if runner.kind == RunnerKind.EMBEDDED.value:
        raise Conflict("本机执行节点随服务运行，不能删除", code="runner_embedded")
    if session.scalar(
        select(func.count()).select_from(AccountLease).where(AccountLease.runner_id == runner.id)
    ):
        raise Conflict("这个执行节点上还有进行中的操作，先等它们结束或处理完待核对的任务", code="runner_busy")
    used = _runner_usage(session, ctx.workspace_id).get(runner.id, 0)
    if used:
        for env in session.scalars(select(Environment).where(Environment.runner_id == runner.id)):
            env.runner_id = None
            _logged_out(session, env.account_id, "执行节点已删除，换到新节点后需要重新登录")
    audit.record(
        session, ctx, "runner.deleted", target_type="runner", target_id=runner.id, target_label=runner.name
    )
    session.delete(runner)
    session.flush()


def authenticate_runner(session: Session, token: str) -> uuid.UUID | None:
    """The remote runner this token belongs to."""
    if not token.startswith("tpr_"):
        return None
    return session.scalar(
        select(Runner.id).where(Runner.token_digest == _digest(token), Runner.kind == RunnerKind.REMOTE.value)
    )


def runner_seen(
    session: Session,
    runner_id: uuid.UUID,
    *,
    version: str | None = None,
    capabilities: dict[str, object] | None = None,
) -> None:
    values: dict[str, object] = {"last_seen_at": utcnow()}
    if version is not None:
        values["version"] = version[:32]
    if capabilities is not None:
        values["capabilities"] = capabilities
    session.execute(update(Runner).where(Runner.id == runner_id).values(**values))


def get_runner(session: Session, runner_id: uuid.UUID) -> Runner:
    return session.get_one(Runner, runner_id)


# ---------------------------------------------------------------- accounts


def _environment_out(
    env: Environment, runners: dict[uuid.UUID, Runner], proxies: dict[uuid.UUID, Proxy], now: datetime
) -> EnvironmentOut:
    runner = runners.get(env.runner_id) if env.runner_id else None
    proxy = proxies.get(env.proxy_id) if env.proxy_id else None
    return EnvironmentOut(
        id=env.id,
        runner_id=env.runner_id,
        runner_name=runner.name if runner else None,
        runner_online=bool(runner and runner_online(runner, now)),
        proxy_id=env.proxy_id,
        proxy_name=proxy.name if proxy else None,
        locale=env.locale,
        timezone=env.timezone,
        viewport_width=env.viewport_width,
        viewport_height=env.viewport_height,
        block_on_exit_change=env.block_on_exit_change,
        exit_ip=env.exit_ip,
        exit_location=env.exit_location,
        exit_checked_at=env.exit_checked_at,
        exit_changed=env.exit_changed_at is not None,
        previous_exit_ip=env.previous_exit_ip,
        last_started_at=env.last_started_at,
    )


def _accounts_out(
    session: Session, ctx: WorkspaceContext, accounts: list[PlatformAccount]
) -> list[AccountOut]:
    if not accounts:
        return []
    ids = [a.id for a in accounts]
    envs = {
        e.account_id: e for e in session.scalars(select(Environment).where(Environment.account_id.in_(ids)))
    }
    leases = {
        lease.account_id: lease
        for lease in session.scalars(select(AccountLease).where(AccountLease.account_id.in_(ids)))
    }
    runners = {
        r.id: r for r in session.scalars(select(Runner).where(Runner.workspace_id == ctx.workspace_id))
    }
    proxies = {p.id: p for p in session.scalars(select(Proxy).where(Proxy.workspace_id == ctx.workspace_id))}
    allowed = granted_ids(session, ctx)
    admin = _is_admin(ctx)
    grants: dict[uuid.UUID, list[uuid.UUID]] = {}
    if admin:
        for account_id, user_id in session.execute(
            select(AccountGrant.account_id, AccountGrant.user_id).where(AccountGrant.account_id.in_(ids))
        ):
            grants.setdefault(account_id, []).append(user_id)
    names = identity.display_names(
        session, [*(a.owner_id for a in accounts), *(lease.holder_user_id for lease in leases.values())]
    )
    checking = set(
        session.scalars(
            select(BrowserSession.account_id).where(
                BrowserSession.account_id.in_(ids),
                BrowserSession.kind == SessionKind.CHECK.value,
                BrowserSession.status.in_([SessionStatus.REQUESTED.value, SessionStatus.OPEN.value]),
            )
        )
    )
    now = utcnow()
    out: list[AccountOut] = []
    for a in accounts:
        lease = leases.get(a.id)
        official = platforms.is_official(a.platform)
        status = AccountStatus(a.status)
        out.append(
            AccountOut(
                id=a.id,
                platform=a.platform,
                name=a.name,
                platform_uid=a.platform_uid,
                official=official,
                status=status,
                status_label="未授权"
                if official and status == AccountStatus.LOGGED_OUT
                else ACCOUNT_STATUS_LABELS[status],
                status_reason=a.status_reason,
                tags=list(a.tags or []),
                owner_id=a.owner_id,
                owner_name=names.get(a.owner_id) if a.owner_id else None,
                notes=a.notes,
                paused=a.paused_at is not None,
                paused_reason=a.paused_reason,
                last_login_at=a.last_login_at,
                last_checked_at=a.last_checked_at,
                checking=a.id in checking,
                environment=_environment_out(envs[a.id], runners, proxies, now),
                lease=LeaseOut(
                    holder_kind=LeaseHolder(lease.holder_kind),
                    holder_id=lease.holder_id,
                    holder_user_name=names.get(lease.holder_user_id) if lease.holder_user_id else None,
                    acquired_at=lease.acquired_at,
                    expires_at=lease.expires_at,
                )
                if lease
                else None,
                can_use=allowed is None or a.id in allowed,
                grants=grants.get(a.id, []) if admin else None,
                created_at=a.created_at,
            )
        )
    return out


def list_accounts(
    session: Session, ctx: WorkspaceContext, *, platform: str | None = None, usable: bool = False
) -> list[AccountOut]:
    query = select(PlatformAccount).where(PlatformAccount.workspace_id == ctx.workspace_id)
    if platform:
        query = query.where(PlatformAccount.platform == platform)
    if usable:
        allowed = granted_ids(session, ctx)
        if allowed is not None:
            query = query.where(PlatformAccount.id.in_(allowed or {uuid.UUID(int=0)}))
    accounts = list(session.scalars(query.order_by(PlatformAccount.platform, PlatformAccount.created_at)))
    return _accounts_out(session, ctx, accounts)


def get_account(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> AccountOut:
    return _accounts_out(session, ctx, [_account(session, ctx, account_id)])[0]


def account_activity(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, *, limit: int, offset: int
) -> AuditPage:
    """The account's entries in the audit log, for those who may use it."""
    require_use(session, ctx, account_id)
    return audit.list_events(session, ctx, account_id=account_id, limit=limit, offset=offset)


def account_names(session: Session, account_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str]]:
    """``(platform, name)`` by account ID, for other modules' listings."""
    if not account_ids:
        return {}
    rows = session.execute(
        select(PlatformAccount.id, PlatformAccount.platform, PlatformAccount.name).where(
            PlatformAccount.id.in_(set(account_ids))
        )
    )
    return {account_id: (platform, name) for account_id, platform, name in rows}


def _check_owner(session: Session, ctx: WorkspaceContext, owner_id: uuid.UUID | None) -> None:
    if owner_id is not None and workspace.role_of(session, ctx.workspace_id, owner_id) is None:
        raise AppError("负责人必须是工作区成员", code="owner_not_member")


def create_account(session: Session, ctx: WorkspaceContext, data: AccountIn, *, embedded: bool) -> AccountOut:
    account = _new_account(session, ctx, data, embedded=embedded)
    return get_account(session, ctx, account.id)


def import_accounts(
    session: Session, ctx: WorkspaceContext, items: list[AccountImportRow], *, embedded: bool
) -> AccountImportResult:
    """Add a pasted list of accounts. One already in the workspace (same platform and name, or same
    platform ID) or repeated in the list is skipped, as is one the rules refuse (unknown platform,
    proxy or runner, owner not a member), each with the row number it was sent with; the others are
    added, logged out."""
    names: set[tuple[str, str]] = set()
    uids: set[tuple[str, str]] = set()
    for platform, name, uid in session.execute(
        select(PlatformAccount.platform, PlatformAccount.name, PlatformAccount.platform_uid).where(
            PlatformAccount.workspace_id == ctx.workspace_id
        )
    ):
        names.add((platform, name.casefold()))
        if uid:
            uids.add((platform, uid))
    created: list[PlatformAccount] = []
    skipped: list[AccountSkip] = []
    for item in items:
        name = item.name.strip()
        uid = (item.platform_uid or "").strip()
        reason: str | None = None
        if uid and (item.platform, uid) in uids:
            reason = "已经有平台 ID 相同的账号"
        elif (item.platform, name.casefold()) in names:
            reason = "已经有同名的账号"
        else:
            try:
                with session.begin_nested():
                    created.append(_new_account(session, ctx, item, embedded=embedded))
            except AppError as exc:
                reason = exc.message
        if reason:
            skipped.append(AccountSkip(platform=item.platform, name=name, reason=reason, row=item.row))
            continue
        names.add((item.platform, name.casefold()))
        if uid:
            uids.add((item.platform, uid))
    return AccountImportResult(created=_accounts_out(session, ctx, created), skipped=skipped)


def account_counts(session: Session, workspace_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Platform accounts per workspace (for platform admins and limits)."""
    if not workspace_ids:
        return {}
    rows = session.execute(
        select(PlatformAccount.workspace_id, func.count())
        .where(PlatformAccount.workspace_id.in_(workspace_ids))
        .group_by(PlatformAccount.workspace_id)
    )
    return {workspace_id: count for workspace_id, count in rows}


def _check_account_limit(session: Session, ctx: WorkspaceContext) -> None:
    limit = workspace.account_limit(session, ctx.workspace_id)
    if limit is not None and account_counts(session, [ctx.workspace_id]).get(ctx.workspace_id, 0) >= limit:
        raise Conflict(f"这个工作区最多 {limit} 个平台账号，已经满了。请联系平台管理员", code="account_limit")


def _new_account(
    session: Session, ctx: WorkspaceContext, data: AccountIn, *, embedded: bool
) -> PlatformAccount:
    if not data.name.strip():
        raise AppError("账号名称不能为空", code="name_required")
    _check_account_limit(session, ctx)
    platforms.platform(data.platform)
    _check_owner(session, ctx, data.owner_id)
    official = platforms.is_official(data.platform)
    if official:
        # Published by the server through the platform's API: no browser, runner or proxy.
        data = data.model_copy(update={"proxy_id": None, "runner_id": None})
    if data.proxy_id:
        _proxy(session, ctx, data.proxy_id)
    runner_id = data.runner_id
    if runner_id:
        _runner(session, ctx, runner_id)
    elif embedded and not official:
        runner_id = embedded_runner(session, ctx.workspace_id).id
    account = PlatformAccount(
        workspace_id=ctx.workspace_id,
        platform=data.platform,
        name=data.name.strip(),
        platform_uid=(data.platform_uid or "").strip() or None,
        tags=_clean_tags(data.tags),
        owner_id=data.owner_id,
        notes=data.notes.strip(),
        status=AccountStatus.LOGGED_OUT.value,
    )
    session.add(account)
    session.flush()
    session.add(
        Environment(
            workspace_id=ctx.workspace_id, account_id=account.id, runner_id=runner_id, proxy_id=data.proxy_id
        )
    )
    audit.record(
        session,
        ctx,
        "account.created",
        target_type="account",
        target_id=account.id,
        target_label=account.name,
        account_id=account.id,
        proxy_id=data.proxy_id,
        details={"platform": account.platform},
    )
    session.flush()
    return account


def update_account(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, data: AccountUpdate
) -> AccountOut:
    account = _account(session, ctx, account_id)
    changed = data.model_dump(exclude_unset=True)
    if "owner_id" in changed:
        _check_owner(session, ctx, data.owner_id)
        account.owner_id = data.owner_id
    if data.name is not None:
        account.name = data.name.strip()
    if "platform_uid" in changed:
        account.platform_uid = (data.platform_uid or "").strip() or None
    if data.tags is not None:
        account.tags = _clean_tags(data.tags)
    if data.notes is not None:
        account.notes = data.notes.strip()
    if data.disabled is not None:
        if data.disabled:
            account.status = AccountStatus.DISABLED.value
            account.status_reason = "管理员停用"
        elif account.status == AccountStatus.DISABLED.value:
            account.status = AccountStatus.LOGGED_OUT.value
            account.status_reason = "重新启用，登录后可以使用"
    account.updated_at = utcnow()
    audit.record(
        session,
        ctx,
        "account.updated",
        target_type="account",
        target_id=account.id,
        target_label=account.name,
        account_id=account.id,
        details={"fields": sorted(changed)},
    )
    session.flush()
    return get_account(session, ctx, account.id)


def delete_account(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> uuid.UUID:
    """Remove the account and its environment. Returns the environment ID, whose browser profile
    the runner deletes the next time it calls in."""
    account = _account(session, ctx, account_id)
    lease = session.get(AccountLease, account.id)
    if lease is not None:
        raise AccountBusy("账号正在登录、接管或有待核对的发布任务，处理完后才能删除")
    env = _environment(session, account.id)
    audit.record(
        session,
        ctx,
        "account.deleted",
        target_type="account",
        target_id=account.id,
        target_label=account.name,
        account_id=account.id,
        details={"platform": account.platform},
    )
    session.delete(account)
    session.flush()
    return env.id


def set_grants(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, user_ids: Collection[uuid.UUID]
) -> AccountOut:
    account = _account(session, ctx, account_id)
    operators = workspace.member_ids(session, ctx.workspace_id, Role.OPERATOR)
    wanted = set(user_ids)
    strangers = wanted - operators.keys()
    if strangers:
        raise AppError(
            "只能把账号授权给运营及以上角色的成员",
            code="grant_not_operator",
            details={"user_ids": sorted(map(str, strangers))},
        )
    current = set(
        session.scalars(select(AccountGrant.user_id).where(AccountGrant.account_id == account.id)).all()
    )
    names = identity.display_names(session, wanted ^ current)
    for user_id in wanted - current:
        session.add(AccountGrant(account_id=account.id, user_id=user_id, workspace_id=ctx.workspace_id))
        audit.record(
            session,
            ctx,
            "account.granted",
            target_type="member",
            target_id=user_id,
            target_label=names.get(user_id, ""),
            account_id=account.id,
            details={"account": account.name},
        )
    for user_id in current - wanted:
        session.execute(
            delete(AccountGrant).where(AccountGrant.account_id == account.id, AccountGrant.user_id == user_id)
        )
        audit.record(
            session,
            ctx,
            "account.revoked",
            target_type="member",
            target_id=user_id,
            target_label=names.get(user_id, ""),
            account_id=account.id,
            details={"account": account.name},
        )
    session.flush()
    return get_account(session, ctx, account.id)


def pause_account(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, reason: str) -> AccountOut:
    account = require_use(session, ctx, account_id)
    if account.paused_at is None:
        account.paused_at = utcnow()
        account.paused_reason = reason.strip() or "手动暂停"
        audit.record(
            session,
            ctx,
            "account.paused",
            target_type="account",
            target_id=account.id,
            target_label=account.name,
            account_id=account.id,
            details={"reason": account.paused_reason},
        )
        session.flush()
    return get_account(session, ctx, account.id)


def resume_account(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> AccountOut:
    account = require_use(session, ctx, account_id)
    if account.paused_at is not None:
        account.paused_at = None
        account.paused_reason = None
        account.failure_streak = 0
        audit.record(
            session,
            ctx,
            "account.resumed",
            target_type="account",
            target_id=account.id,
            target_label=account.name,
            account_id=account.id,
        )
        session.flush()
    return get_account(session, ctx, account.id)


def update_environment(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, data: EnvironmentUpdate
) -> AccountOut:
    account = _account(session, ctx, account_id)
    if platforms.is_official(account.platform) and (data.runner_id or data.proxy_id):
        raise Conflict(
            f"{platforms.platform_name(account.platform)}通过官方接口发布，不使用执行节点和代理",
            code="official_account",
        )
    env = _environment(session, account.id)
    if data.runner_id:
        _runner(session, ctx, data.runner_id)
    if data.proxy_id:
        _proxy(session, ctx, data.proxy_id)
    if session.get(AccountLease, account.id) is not None and (
        data.runner_id != env.runner_id or data.proxy_id != env.proxy_id
    ):
        raise AccountBusy("账号正在使用中，等当前操作结束后再换执行节点或代理")
    before = {"runner_id": env.runner_id, "proxy_id": env.proxy_id}
    if data.runner_id != env.runner_id and env.runner_id is not None:
        # The browser profile (and its login) stays on the old runner.
        _logged_out(session, account.id, "换了执行节点，需要在新节点上重新登录")
    if data.proxy_id != env.proxy_id:
        env.exit_ip = env.exit_location = env.previous_exit_ip = None
        env.exit_checked_at = env.exit_changed_at = None
    env.runner_id = data.runner_id
    env.proxy_id = data.proxy_id
    env.locale = data.locale
    env.timezone = data.timezone
    env.viewport_width = data.viewport_width
    env.viewport_height = data.viewport_height
    env.block_on_exit_change = data.block_on_exit_change
    env.updated_at = utcnow()
    audit.record(
        session,
        ctx,
        "account.environment_changed",
        target_type="account",
        target_id=account.id,
        target_label=account.name,
        account_id=account.id,
        proxy_id=data.proxy_id,
        details={k: str(v) if v else None for k, v in before.items()}
        | {"locale": data.locale, "timezone": data.timezone},
    )
    session.flush()
    return get_account(session, ctx, account.id)


def confirm_exit(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> AccountOut:
    """A member accepts the proxy's new exit address."""
    account = require_use(session, ctx, account_id)
    env = _environment(session, account.id)
    if env.exit_changed_at is not None:
        env.exit_changed_at = None
        env.previous_exit_ip = None
        audit.record(
            session,
            ctx,
            "account.exit_confirmed",
            target_type="account",
            target_id=account.id,
            target_label=account.name,
            account_id=account.id,
            proxy_id=env.proxy_id,
            details={"ip": env.exit_ip},
        )
        session.flush()
    return get_account(session, ctx, account.id)


def _logged_out(session: Session, account_id: uuid.UUID, reason: str) -> None:
    account = session.get_one(PlatformAccount, account_id)
    if account.status != AccountStatus.DISABLED.value:
        account.status = AccountStatus.LOGGED_OUT.value
        account.status_reason = reason


# ---------------------------------------------------------------- what runners and publishing need


@dataclass(frozen=True, slots=True)
class AccountState:
    """What decides whether an account's queued jobs can start."""

    status: str
    paused_reason: str | None
    runner_name: str | None
    runner_online: bool
    lease_holder: uuid.UUID | None


def account_states(session: Session, account_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, AccountState]:
    if not account_ids:
        return {}
    ids = set(account_ids)
    leases = {
        lease.account_id: lease.holder_id
        for lease in session.scalars(select(AccountLease).where(AccountLease.account_id.in_(ids)))
    }
    now = utcnow()
    out: dict[uuid.UUID, AccountState] = {}
    for account, runner in session.execute(
        select(PlatformAccount, Runner)
        .join(Environment, Environment.account_id == PlatformAccount.id)
        .outerjoin(Runner, Runner.id == Environment.runner_id)
        .where(PlatformAccount.id.in_(ids))
    ):
        out[account.id] = AccountState(
            status=account.status,
            paused_reason=account.paused_reason if account.paused_at is not None else None,
            runner_name=runner.name if runner else None,
            runner_online=bool(runner and runner_online(runner, now)),
            lease_holder=leases.get(account.id),
        )
    return out


def runner_names(session: Session, runner_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not runner_ids:
        return {}
    rows = session.execute(select(Runner.id, Runner.name).where(Runner.id.in_(set(runner_ids))))
    return {runner_id: name for runner_id, name in rows}


def runner_last_seen(session: Session, runner_id: uuid.UUID) -> datetime | None:
    return session.scalar(select(Runner.last_seen_at).where(Runner.id == runner_id))


def environment_for(session: Session, account_id: uuid.UUID) -> Environment:
    return _environment(session, account_id)


def account_row(session: Session, account_id: uuid.UUID) -> PlatformAccount | None:
    return session.get(PlatformAccount, account_id)


def dispatchable_accounts(session: Session, runner_id: uuid.UUID) -> list[uuid.UUID]:
    """Accounts on this runner that may start a job now: logged in, not paused, not disabled and
    not leased (R1)."""
    leased = select(AccountLease.account_id)
    return list(
        session.scalars(
            select(PlatformAccount.id)
            .join(Environment, Environment.account_id == PlatformAccount.id)
            .where(
                Environment.runner_id == runner_id,
                PlatformAccount.status == AccountStatus.ACTIVE.value,
                PlatformAccount.paused_at.is_(None),
                PlatformAccount.id.not_in(leased),
            )
        ).all()
    )


def acquire_lease(
    session: Session,
    account: PlatformAccount,
    holder: LeaseHolder,
    holder_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    runner_id: uuid.UUID | None = None,
) -> bool:
    """Take the account's lease. False when someone else holds it."""
    if session.get(AccountLease, account.id) is not None:
        return False
    try:
        with session.begin_nested():
            session.add(
                AccountLease(
                    account_id=account.id,
                    workspace_id=account.workspace_id,
                    holder_kind=holder.value,
                    holder_id=holder_id,
                    holder_user_id=user_id,
                    runner_id=runner_id,
                )
            )
    except IntegrityError:
        return False
    return True


def release_lease(session: Session, account_id: uuid.UUID, holder_id: uuid.UUID) -> None:
    session.execute(
        delete(AccountLease).where(AccountLease.account_id == account_id, AccountLease.holder_id == holder_id)
    )


def lease_of(session: Session, account_id: uuid.UUID) -> AccountLease | None:
    return session.get(AccountLease, account_id)


def job_finished(
    session: Session, account_id: uuid.UUID, *, succeeded: bool, reason: str | None = None
) -> bool:
    """Count consecutive failures; pause the account's queue after too many. True if it was paused now."""
    account = session.get(PlatformAccount, account_id)
    if account is None:
        return False
    if succeeded:
        account.failure_streak = 0
        return False
    account.failure_streak += 1
    if account.failure_streak >= FAILURES_BEFORE_PAUSE and account.paused_at is None:
        account.paused_at = utcnow()
        account.paused_reason = (
            f"连续 {account.failure_streak} 次发布失败，已暂停这个账号的队列。检查后点「恢复」继续"
        )
        audit.record(
            session,
            None,
            "account.paused",
            workspace_id=account.workspace_id,
            actor="风控",
            target_type="account",
            target_id=account.id,
            target_label=account.name,
            account_id=account.id,
            details={"reason": account.paused_reason, "last_error": reason},
        )
        return True
    return False


def platform_challenge(session: Session, account_id: uuid.UUID, message: str) -> None:
    """The platform asked for a check (captcha, slider, SMS…): a person has to take over."""
    account = session.get(PlatformAccount, account_id)
    if account is None:
        return
    account.status = AccountStatus.NEEDS_VERIFICATION.value
    account.status_reason = message[:300]
    if account.paused_at is None:
        account.paused_at = utcnow()
        account.paused_reason = "平台要求验证，处理完后恢复"
    audit.record(
        session,
        None,
        "account.verification_needed",
        workspace_id=account.workspace_id,
        actor="执行节点",
        target_type="account",
        target_id=account.id,
        target_label=account.name,
        account_id=account.id,
        details={"message": message[:300]},
    )


def official_dispatchable(session: Session, platform_ids: Collection[str]) -> list[uuid.UUID]:
    """Accounts that publish through an official API and may start a job now: connected, not
    paused, not disabled and not leased (R1)."""
    if not platform_ids:
        return []
    leased = select(AccountLease.account_id)
    return list(
        session.scalars(
            select(PlatformAccount.id).where(
                PlatformAccount.platform.in_(list(platform_ids)),
                PlatformAccount.status == AccountStatus.ACTIVE.value,
                PlatformAccount.paused_at.is_(None),
                PlatformAccount.id.not_in(leased),
            )
        )
    )


def connected(
    session: Session, ctx: WorkspaceContext | None, account_id: uuid.UUID, uid: str, name: str
) -> None:
    """An official-API account was authorized: it can publish. Records who connected it."""
    account = session.get_one(PlatformAccount, account_id)
    now = utcnow()
    if account.status != AccountStatus.DISABLED.value:
        account.status = AccountStatus.ACTIVE.value
        account.status_reason = None
    account.platform_uid = uid[:128] or account.platform_uid
    account.last_login_at = now
    account.last_checked_at = now
    account.updated_at = now
    audit.record(
        session,
        ctx,
        "account.connected",
        workspace_id=account.workspace_id,
        target_type="account",
        target_id=account.id,
        target_label=account.name,
        account_id=account.id,
        details={"platform": account.platform, "as": name[:120]},
    )


def login_lost(session: Session, account_id: uuid.UUID, message: str, *, actor: str = "执行节点") -> None:
    account = session.get(PlatformAccount, account_id)
    if account is None or account.status == AccountStatus.DISABLED.value:
        return
    was_logged_out = account.status == AccountStatus.LOGGED_OUT.value
    account.status = AccountStatus.LOGGED_OUT.value
    account.status_reason = message[:300]
    if was_logged_out:
        return
    audit.record(
        session,
        None,
        "account.login_lost",
        workspace_id=account.workspace_id,
        actor=actor,
        target_type="account",
        target_id=account.id,
        target_label=account.name,
        account_id=account.id,
        details={"message": message[:300]},
    )


def exit_seen(
    session: Session, account_id: uuid.UUID, ip: str | None, location: str | None
) -> tuple[bool, bool]:
    """Record the proxy exit an environment saw. Returns ``(changed, block)``: the exit differs from
    the one seen before, and the environment is set to stop publishing when it does."""
    env = _environment(session, account_id)
    now = utcnow()
    changed = bool(ip and env.exit_ip and ip != env.exit_ip)
    if changed:
        env.previous_exit_ip = env.exit_ip
        env.exit_changed_at = now
        account = session.get_one(PlatformAccount, account_id)
        audit.record(
            session,
            None,
            "account.exit_changed",
            workspace_id=env.workspace_id,
            actor="执行节点",
            target_type="account",
            target_id=account_id,
            target_label=account.name,
            account_id=account_id,
            proxy_id=env.proxy_id,
            details={"from": env.exit_ip, "to": ip, "blocked": env.block_on_exit_change},
        )
    if ip:
        env.exit_ip = ip
        env.exit_location = location
    env.exit_checked_at = now
    env.last_started_at = now
    block = env.exit_changed_at is not None and env.block_on_exit_change
    return changed, block


def environments_on(session: Session, runner_id: uuid.UUID) -> set[uuid.UUID]:
    """Environments whose browser profiles the runner keeps; it is told to delete the others.

    The embedded runners of all workspaces keep their profiles in the server's one data directory,
    so each of them sees the others' too and keeps them: deleting another workspace's profiles
    would sign its accounts out.
    """
    runner = session.get_one(Runner, runner_id)
    if runner.kind == RunnerKind.EMBEDDED:
        embedded = select(Runner.id).where(Runner.kind == RunnerKind.EMBEDDED)
        held = Environment.runner_id.in_(embedded)
    else:
        held = Environment.runner_id == runner_id
    return set(session.scalars(select(Environment.id).where(held)).all())


# ---------------------------------------------------------------- browser sessions


def _session_out(row: BrowserSession, names: dict[uuid.UUID, str]) -> BrowserSessionOut:
    return BrowserSessionOut(
        id=row.id,
        account_id=row.account_id,
        kind=SessionKind(row.kind),
        status=SessionStatus(row.status),
        url=row.url,
        started_by_name=names.get(row.started_by) if row.started_by else None,
        created_at=row.created_at,
        opened_at=row.opened_at,
        ended_at=row.ended_at,
        end_reason=row.end_reason,
        logged_in=row.logged_in,
    )


def _browser_session(session: Session, ctx: WorkspaceContext, session_id: uuid.UUID) -> BrowserSession:
    row = session.get(BrowserSession, session_id)
    if row is None or row.workspace_id != ctx.workspace_id:
        raise NotFound("浏览器会话不存在")
    return row


def start_session(
    session: Session,
    ctx: WorkspaceContext,
    account_id: uuid.UUID,
    kind: SessionKind,
    *,
    job_id: uuid.UUID | None = None,
    url: str | None = None,
) -> BrowserSessionOut:
    """Open the account's browser for a member (log in, pass a platform check, finish a post), or
    queue a background login check.

    Takes the account's lease, except when finishing a job that already holds it, and for a check,
    which takes it when its runner picks the check up (``claim_check``).
    """
    account = require_use(session, ctx, account_id)
    if account.status == AccountStatus.DISABLED.value:
        raise Conflict("账号已停用", code="account_disabled")
    if platforms.is_official(account.platform):
        raise Conflict(
            f"{platforms.platform_name(account.platform)}通过官方接口发布，不需要打开浏览器；在账号上点「授权」连接即可",
            code="official_account",
        )
    env = _environment(session, account.id)
    runner = session.get(Runner, env.runner_id) if env.runner_id else None
    if runner is None:
        raise Conflict("这个账号还没有指定执行节点，先在运行环境里选择一个", code="no_runner")
    if not runner_online(runner):
        raise Conflict(f"执行节点「{runner.name}」不在线", code="runner_offline")
    open_row = session.scalar(
        select(BrowserSession).where(
            BrowserSession.account_id == account.id,
            BrowserSession.status.in_([SessionStatus.REQUESTED.value, SessionStatus.OPEN.value]),
        )
    )
    if (
        open_row is not None
        and open_row.kind == SessionKind.CHECK.value
        and open_row.status == SessionStatus.REQUESTED.value
        and kind != SessionKind.CHECK
    ):
        # A member wants the browser: a check still waiting for its turn gives way.
        session_failed(session, open_row, "有成员要使用浏览器，这次检查已取消")
        open_row = None
    if open_row is not None:
        is_check = open_row.kind == SessionKind.CHECK.value
        if (is_check == (kind == SessionKind.CHECK)) and open_row.started_by == ctx.user.id:
            return _session_out(open_row, identity.display_names(session, [open_row.started_by]))
        if is_check:
            raise AccountBusy("这个账号正在检查登录，稍等一会儿")
        if kind == SessionKind.CHECK:
            raise AccountBusy("这个账号的浏览器正在使用，用完再检查")
        raise AccountBusy("其他成员正在操作这个账号的浏览器")
    row = BrowserSession(
        workspace_id=ctx.workspace_id,
        account_id=account.id,
        runner_id=runner.id,
        kind=kind.value,
        job_id=job_id,
        url=url,
        started_by=ctx.user.id,
        heartbeat_at=utcnow(),
    )
    session.add(row)
    session.flush()
    if kind == SessionKind.CHECK:
        # The lease is taken when the runner picks the check up (``claim_check``), so a long queue of
        # checks does not hold accounts that have posts to send.
        if session.get(AccountLease, account.id) is not None:
            raise AccountBusy()
        return _session_out(row, identity.display_names(session, [ctx.user.id]))
    lease = session.get(AccountLease, account.id)
    if kind == SessionKind.FINISH:
        if lease is None or lease.holder_id != job_id:
            raise Conflict("这条任务不在等待人工完成", code="job_not_waiting")
    elif not acquire_lease(
        session,
        account,
        LeaseHolder.LOGIN if kind == SessionKind.LOGIN else LeaseHolder.TAKEOVER,
        row.id,
        user_id=ctx.user.id,
        runner_id=runner.id,
    ):
        raise AccountBusy()
    audit.record(
        session,
        ctx,
        "account.login_started" if kind == SessionKind.LOGIN else "account.takeover_started",
        target_type="account",
        target_id=account.id,
        target_label=account.name,
        account_id=account.id,
        proxy_id=env.proxy_id,
        details={"session_id": str(row.id), "kind": kind.value},
    )
    session.flush()
    return _session_out(row, identity.display_names(session, [ctx.user.id]))


def get_session(session: Session, ctx: WorkspaceContext, session_id: uuid.UUID) -> BrowserSessionOut:
    row = _browser_session(session, ctx, session_id)
    if not can_use(session, ctx, row.account_id):
        raise Forbidden("你没有使用这个账号的权限", code="account_not_granted")
    return _session_out(row, identity.display_names(session, [row.started_by]))


def check_session_access(session: Session, ctx: WorkspaceContext, session_id: uuid.UUID) -> BrowserSession:
    row = _browser_session(session, ctx, session_id)
    if not can_use(session, ctx, row.account_id):
        raise Forbidden("你没有使用这个账号的权限", code="account_not_granted")
    return row


def end_session(
    session: Session, ctx: WorkspaceContext | None, session_id: uuid.UUID, reason: str
) -> BrowserSession | None:
    """Close a session (from the member, the runner or a sweep) and release its lease."""
    row = session.get(BrowserSession, session_id)
    if row is None:
        return None
    if ctx is not None and row.workspace_id != ctx.workspace_id:
        raise NotFound("浏览器会话不存在")
    if row.status in (SessionStatus.CLOSED.value, SessionStatus.FAILED.value):
        return row
    row.status = SessionStatus.CLOSED.value
    row.ended_at = utcnow()
    row.end_reason = reason[:300]
    if row.kind != SessionKind.FINISH.value:
        release_lease(session, row.account_id, row.id)
    account = session.get(PlatformAccount, row.account_id)
    if account is not None and row.kind != SessionKind.CHECK.value:
        audit.record(
            session,
            ctx,
            "account.login_finished" if row.kind == SessionKind.LOGIN.value else "account.takeover_finished",
            workspace_id=row.workspace_id,
            actor=None if ctx else "系统",
            target_type="account",
            target_id=account.id,
            target_label=account.name,
            account_id=account.id,
            details={"session_id": str(row.id), "reason": row.end_reason, "logged_in": row.logged_in},
        )
    session.flush()
    return row


def session_opened(session: Session, row: BrowserSession, url: str | None) -> None:
    """The runner has the page open (a frame arrived). Heartbeats are written at most every 5 s."""
    now = utcnow()
    if row.status == SessionStatus.REQUESTED.value:
        row.status = SessionStatus.OPEN.value
        row.opened_at = now
    if row.heartbeat_at is None or now - row.heartbeat_at > timedelta(seconds=5):
        row.heartbeat_at = now
    if url and url[:2048] != row.url:
        row.url = url[:2048]


def session_failed(session: Session, row: BrowserSession, reason: str) -> None:
    if row.status in (SessionStatus.CLOSED.value, SessionStatus.FAILED.value):
        return
    row.status = SessionStatus.FAILED.value
    row.ended_at = utcnow()
    row.end_reason = reason[:300]
    if row.kind != SessionKind.FINISH.value:
        release_lease(session, row.account_id, row.id)


def session_logged_in(session: Session, row: BrowserSession, logged_in: bool) -> bool:
    """The runner saw whether the account is signed in. True when it just became signed in."""
    account = session.get(PlatformAccount, row.account_id)
    if account is None:
        return False
    if not logged_in:
        if row.logged_in:
            row.logged_in = False
        return False
    first = not row.logged_in
    row.logged_in = True
    if account.status != AccountStatus.ACTIVE.value or first:
        _signed_in(account)
        account.last_login_at = utcnow()
    return first


def _signed_in(account: PlatformAccount) -> None:
    was = account.status
    account.status = AccountStatus.ACTIVE.value
    account.status_reason = None
    if (
        was == AccountStatus.NEEDS_VERIFICATION.value
        and account.paused_reason == "平台要求验证，处理完后恢复"
    ):
        account.paused_at = None
        account.paused_reason = None


def requested_sessions(session: Session, runner_id: uuid.UUID, *, checks: bool) -> list[BrowserSession]:
    """Sessions waiting for this runner, oldest first: the ones members asked for, or login checks."""
    kind = BrowserSession.kind == SessionKind.CHECK.value
    return list(
        session.scalars(
            select(BrowserSession)
            .where(
                BrowserSession.runner_id == runner_id,
                BrowserSession.status == SessionStatus.REQUESTED.value,
                kind if checks else ~kind,
            )
            .order_by(BrowserSession.created_at)
        )
    )


def claim_check(session: Session, row: BrowserSession, runner_id: uuid.UUID) -> bool:
    """The runner is about to start this login check: take the account's lease. False while the
    account is busy; the check then waits for a later turn."""
    account = session.get(PlatformAccount, row.account_id)
    if account is None:
        return False
    return acquire_lease(
        session, account, LeaseHolder.CHECK, row.id, user_id=row.started_by, runner_id=runner_id
    )


def check_finished(session: Session, row: BrowserSession, end: SessionEnd) -> None:
    """A login check ended on its runner: put what it found on the account and in the audit log."""
    if row.status in (SessionStatus.CLOSED.value, SessionStatus.FAILED.value):
        return
    account = session.get(PlatformAccount, row.account_id)
    if account is None:
        session_failed(session, row, "账号已删除")
        return
    if end.failed:
        result = end.reason or "检查没有完成"
        session_failed(session, row, result)
    else:
        if end.exit_ip:
            exit_seen(session, account.id, end.exit_ip, end.exit_location)
        if account.status == AccountStatus.DISABLED.value:
            result = "账号已停用，没有改动状态"
        elif end.challenge:
            result = "平台要求验证"
            platform_challenge(
                session, account.id, "检查登录时平台要求验证（验证码、滑块或短信），请接管浏览器处理"
            )
        elif end.logged_in:
            result = "登录正常"
            _signed_in(account)
        elif end.logged_in is False and account.status == AccountStatus.LOGGED_OUT.value:
            result = "仍未登录"  # the reason it already shows (never logged in, expired…) still holds
        elif end.logged_in is False:
            result = "登录已失效"
            login_lost(session, account.id, "检查时发现登录已失效，需要重新登录")
        else:
            result = end.reason or "没有看出是否已登录"
        row.logged_in = end.logged_in
        row.status = SessionStatus.CLOSED.value
        row.ended_at = utcnow()
        row.end_reason = result[:300]
        release_lease(session, account.id, row.id)
    account.last_checked_at = utcnow()
    env = _environment(session, account.id)
    actor = identity.display_names(session, [row.started_by]).get(row.started_by) if row.started_by else None
    audit.record(
        session,
        None,
        "account.checked",
        workspace_id=account.workspace_id,
        actor=actor or "系统（发布前检查）",
        actor_id=row.started_by,
        target_type="account",
        target_id=account.id,
        target_label=account.name,
        account_id=account.id,
        proxy_id=env.proxy_id,
        details={"result": row.end_reason, "logged_in": end.logged_in, "exit_ip": end.exit_ip},
    )
    session.flush()


def start_due_checks(session: Session, account_ids: Collection[uuid.UUID]) -> int:
    """Before scheduled posts: queue a login check for each account that has not been checked or
    logged in recently, so an expired login shows while there is still time to log in again.
    Returns how many checks were queued."""
    if not account_ids:
        return 0
    now = utcnow()
    recent = now - CHECK_RECENT
    started = 0
    candidates = session.scalars(
        select(PlatformAccount)
        .where(
            PlatformAccount.id.in_(account_ids),
            PlatformAccount.status == AccountStatus.ACTIVE.value,
            PlatformAccount.paused_at.is_(None),
        )
        .order_by(PlatformAccount.id)
    )
    for account in candidates:
        if started >= AUTO_CHECKS_PER_SWEEP:
            break
        if any(t is not None and t > recent for t in (account.last_checked_at, account.last_login_at)):
            continue
        if session.get(AccountLease, account.id) is not None:
            continue
        env = _environment(session, account.id)
        runner = session.get(Runner, env.runner_id) if env.runner_id else None
        if runner is None or not runner_online(runner, now):
            continue
        busy_or_recent = session.scalar(
            select(BrowserSession.id)
            .where(
                BrowserSession.account_id == account.id,
                (BrowserSession.status.in_([SessionStatus.REQUESTED.value, SessionStatus.OPEN.value]))
                | ((BrowserSession.kind == SessionKind.CHECK.value) & (BrowserSession.created_at > recent)),
            )
            .limit(1)
        )
        if busy_or_recent is not None:
            continue
        session.add(
            BrowserSession(
                workspace_id=account.workspace_id,
                account_id=account.id,
                runner_id=runner.id,
                kind=SessionKind.CHECK.value,
                heartbeat_at=now,
            )
        )
        started += 1
    session.flush()
    return started


def session_row(session: Session, session_id: uuid.UUID) -> BrowserSession | None:
    return session.get(BrowserSession, session_id)


def sweep_sessions(session: Session) -> list[uuid.UUID]:
    """Close sessions whose runner stopped answering, and login checks that waited or ran too long.
    Returns their IDs."""
    now = utcnow()
    cutoff = now - timedelta(seconds=SESSION_IDLE_SECONDS)
    is_check = BrowserSession.kind == SessionKind.CHECK.value
    rows = session.scalars(
        select(BrowserSession).where(
            BrowserSession.status.in_([SessionStatus.REQUESTED.value, SessionStatus.OPEN.value]),
            is_check | (BrowserSession.heartbeat_at < cutoff),
        )
    )
    stale: list[uuid.UUID] = []
    for row in rows:
        if row.kind != SessionKind.CHECK.value:
            reason = "执行节点没有响应，浏览器会话已结束"
        elif row.status == SessionStatus.REQUESTED.value:
            if row.created_at > now - timedelta(seconds=CHECK_QUEUE_SECONDS):
                continue
            reason = "等了 30 分钟还没轮到执行节点，这次检查已取消"
        else:
            if (row.opened_at or row.created_at) > now - timedelta(seconds=CHECK_RUN_SECONDS):
                continue
            reason = "执行节点没有回报检查结果"
        session_failed(session, row, reason)
        stale.append(row.id)
    return stale


def recover_sessions(session: Session, runner_ids: Collection[uuid.UUID] | None = None) -> int:
    """After a restart no session is open any more: close them and free their accounts. With
    ``runner_ids``, only the sessions on those runners (the ones that ran in the stopped process)."""
    query = select(BrowserSession).where(
        BrowserSession.status.in_([SessionStatus.REQUESTED.value, SessionStatus.OPEN.value])
    )
    if runner_ids is not None:
        query = query.where(BrowserSession.runner_id.in_(list(runner_ids)))
    rows = list(session.scalars(query))
    for row in rows:
        session_failed(session, row, "服务已重启，浏览器会话已结束")
    return len(rows)
