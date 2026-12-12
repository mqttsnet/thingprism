"""Official-API channel: developer apps, account authorization and server-side publishing.

Platforms outside mainland China (Instagram, X, YouTube, …) are published through their official
APIs instead of their websites. An admin registers the workspace's developer app per platform
(client ID and secret, sealed); a member then authorizes each account with OAuth, or with an app
password where the platform uses one (Bluesky). Tokens are sealed per account and refreshed before
they lapse.

Jobs on these accounts are claimed by the server itself (``worker``), with the same lease, attempt
and ``awaiting_confirmation`` rules as runner jobs: once the publishing request has been sent, a
failure without a clear answer becomes "please check on the platform", never a silent retry.
"""

import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable, key_hint
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.integrations import official
from thingprism.integrations.storage import LocalBlobStore
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountStatus
from thingprism.modules.audit import service as audit
from thingprism.modules.identity.schemas import UserOut
from thingprism.modules.media import service as media
from thingprism.modules.metrics import service as metrics
from thingprism.modules.metrics.schemas import JobMetrics
from thingprism.modules.platforms import service as platforms
from thingprism.modules.publishing import service as publishing
from thingprism.modules.publishing.schemas import OfficialTask
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_RANK, Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import MediaFile, Report, ReportState

from .models import AccountConnection, ChannelSettings, OfficialApp
from .schemas import (
    ChannelSettingsIn,
    ChannelSettingsOut,
    ConnectionOut,
    ConnectionTarget,
    ConnectStart,
    OfficialAppIn,
    OfficialAppOut,
    PasswordConnectIn,
    TargetIn,
)

log = logging.getLogger("thingprism.channels")

CALLBACK = "/api/channels/callback"
STATE_TTL = timedelta(minutes=15)
MEDIA_TTL = timedelta(days=1)
REFRESH_BEFORE_USE = timedelta(minutes=10)
KEEP_ALIVE = timedelta(days=3)
"""Tokens that expire within a week are refreshed when they were last refreshed this long ago."""


class NotOfficial(AppError):
    status = 422
    code = "not_official_platform"


class AppMissing(Conflict):
    code = "official_app_missing"


class ConnectFailed(AppError):
    status = 422
    code = "connect_failed"


class InvalidInput(AppError):
    status = 422
    code = "invalid_input"


class MetricsFailed(AppError):
    status = 422
    code = "metrics_pull_failed"


@dataclass(frozen=True, slots=True)
class Deps:
    box: SecretBox
    store: LocalBlobStore
    transport: httpx2.BaseTransport | None = None
    origins: dict[str, str] | None = None
    """Testing only: platform → base URL of a stand-in (``THINGPRISM_OFFICIAL_ORIGINS``)."""
    sleep: Callable[[float], None] | None = None


def connector(platform: str, deps: Deps) -> official.Connector:
    return official.connector(
        platform, transport=deps.transport, base=(deps.origins or {}).get(platform), sleep=deps.sleep
    )


def _official(platform: str) -> type[official.Connector]:
    cls = official.CONNECTORS.get(platform)
    if cls is None or not platforms.is_official(platform):
        raise NotOfficial("这个平台不通过官方接口发布", details={"platform": platform})
    return cls


# ---------------------------------------------------------------- developer apps and settings


def _app_row(session: Session, workspace_id: uuid.UUID, platform: str) -> OfficialApp | None:
    return session.scalar(
        select(OfficialApp).where(OfficialApp.workspace_id == workspace_id, OfficialApp.platform == platform)
    )


def _app_out(cls: type[official.Connector], row: OfficialApp | None) -> OfficialAppOut:
    return OfficialAppOut(
        platform=cls.id,
        name=cls.name,
        auth=cls.auth,
        configured=cls.auth == "password" or row is not None,
        client_id=row.client_id if row else "",
        secret_hint=row.secret_hint if row else None,
        scopes=list(cls.scopes),
        console=cls.console,
        pulls_media=cls.pulls_media,
        targets=cls.targets,
    )


def list_apps(session: Session, ctx: WorkspaceContext) -> list[OfficialAppOut]:
    rows = {
        r.platform: r
        for r in session.scalars(select(OfficialApp).where(OfficialApp.workspace_id == ctx.workspace_id))
    }
    return [_app_out(official.CONNECTORS[p], rows.get(p)) for p in platforms.official_ids()]


def _secret_context(workspace_id: uuid.UUID, platform: str) -> str:
    return f"official-app:{workspace_id}:{platform}"


def save_app(
    session: Session, ctx: WorkspaceContext, platform: str, data: OfficialAppIn, box: SecretBox
) -> OfficialAppOut:
    cls = _official(platform)
    if cls.auth != "oauth":
        raise NotOfficial(f"{cls.name}不需要开发者应用，添加账号时用应用密码连接")
    row = _app_row(session, ctx.workspace_id, platform)
    secret = (data.client_secret or "").strip()
    if row is None:
        if not secret:
            raise InvalidInput("请填写应用密钥（Client Secret）", code="secret_required")
        row = OfficialApp(workspace_id=ctx.workspace_id, platform=platform, secret_sealed="", secret_hint="")
        session.add(row)
    row.client_id = data.client_id.strip()
    if secret:
        row.secret_sealed = box.seal(secret, context=_secret_context(ctx.workspace_id, platform))
        row.secret_hint = key_hint(secret)
    row.updated_by = ctx.user.id
    row.updated_at = utcnow()
    session.flush()
    audit.record(
        session,
        ctx,
        "settings.official_apps_changed",
        target_type="settings",
        target_label=cls.name,
        details={"platform": platform, "action": "saved"},
    )
    return _app_out(cls, row)


def delete_app(session: Session, ctx: WorkspaceContext, platform: str) -> None:
    cls = _official(platform)
    row = _app_row(session, ctx.workspace_id, platform)
    if row is None:
        return
    session.delete(row)
    audit.record(
        session,
        ctx,
        "settings.official_apps_changed",
        target_type="settings",
        target_label=cls.name,
        details={"platform": platform, "action": "removed"},
    )


def _app(session: Session, workspace_id: uuid.UUID, platform: str, box: SecretBox) -> official.App | None:
    """The workspace's developer app, or None for platforms that need none."""
    cls = _official(platform)
    if cls.auth != "oauth":
        return None
    row = _app_row(session, workspace_id, platform)
    if row is None:
        raise AppMissing(f"管理员还没有在「设置 → 海外平台」接入 {cls.name} 开发者应用")
    try:
        secret = box.open(row.secret_sealed, context=_secret_context(workspace_id, platform))
    except SecretUnreadable:
        raise AppMissing(f"{cls.name} 的应用密钥无法读取（密钥已更换），请管理员重新填写") from None
    return official.App(client_id=row.client_id, client_secret=secret)


def _oauth_app(session: Session, workspace_id: uuid.UUID, platform: str, box: SecretBox) -> official.App:
    app = _app(session, workspace_id, platform, box)
    if app is None:
        raise NotOfficial("这个平台不需要开发者应用")
    return app


def _public_url(session: Session, workspace_id: uuid.UUID) -> str:
    row = session.get(ChannelSettings, workspace_id)
    return row.public_url if row else ""


def get_settings(session: Session, ctx: WorkspaceContext) -> ChannelSettingsOut:
    url = _public_url(session, ctx.workspace_id)
    return ChannelSettingsOut(public_url=url, redirect_uri=f"{url}{CALLBACK}" if url else None)


def save_settings(session: Session, ctx: WorkspaceContext, data: ChannelSettingsIn) -> ChannelSettingsOut:
    row = session.get(ChannelSettings, ctx.workspace_id)
    if row is None:
        row = ChannelSettings(workspace_id=ctx.workspace_id)
        session.add(row)
    row.public_url = data.public_url.strip().rstrip("/")
    row.updated_by = ctx.user.id
    row.updated_at = utcnow()
    session.flush()
    audit.record(
        session,
        ctx,
        "settings.official_apps_changed",
        target_type="settings",
        target_label="对外访问地址",
        details={"public_url": row.public_url},
    )
    return get_settings(session, ctx)


# ---------------------------------------------------------------- connecting accounts


def _tokens_context(account_id: uuid.UUID) -> str:
    return f"official-tokens:{account_id}"


def _seal_tokens(
    box: SecretBox, account_id: uuid.UUID, tokens: official.Tokens, secrets: dict[str, str]
) -> str:
    payload = {"access": tokens.access, "refresh": tokens.refresh, "secrets": secrets}
    return box.seal(json.dumps(payload), context=_tokens_context(account_id))


def _connection_out(row: AccountConnection) -> ConnectionOut:
    return ConnectionOut(
        account_id=row.account_id,
        platform=row.platform,
        name=row.name,
        targets=[ConnectionTarget(id=str(t["id"]), name=str(t["name"])) for t in row.targets or []],
        target_id=row.target_id,
        expires_at=row.expires_at,
        connected_at=row.connected_at,
        refresh_error=row.refresh_error,
    )


def list_connections(session: Session, ctx: WorkspaceContext) -> list[ConnectionOut]:
    rows = session.scalars(
        select(AccountConnection).where(AccountConnection.workspace_id == ctx.workspace_id)
    )
    return [_connection_out(r) for r in rows]


def _store_grant(
    session: Session,
    ctx: WorkspaceContext | None,
    account_id: uuid.UUID,
    user_id: uuid.UUID | None,
    grant: official.Grant,
    box: SecretBox,
) -> AccountConnection:
    account = accounts.account_row(session, account_id)
    if account is None:
        raise NotFound("账号不存在")
    row = session.get(AccountConnection, account_id)
    if row is None:
        row = AccountConnection(
            account_id=account_id,
            workspace_id=account.workspace_id,
            platform=account.platform,
            tokens_sealed="",
        )
        session.add(row)
    targets = [{"id": t.id, "name": t.name} for t in grant.targets]
    keep = row.target_id if any(t["id"] == row.target_id for t in targets) else None
    row.uid = grant.uid[:160]
    row.name = grant.name[:160]
    row.tokens_sealed = _seal_tokens(box, account_id, grant.tokens, grant.secrets)
    row.expires_at = grant.tokens.expires_at
    row.targets = targets
    row.target_id = keep or (targets[0]["id"] if len(targets) == 1 else None)
    row.extra = dict(grant.extra)
    row.connected_by = user_id
    row.connected_at = utcnow()
    row.refreshed_at = None
    row.refresh_error = None
    session.flush()
    accounts.connected(session, ctx, account_id, grant.uid, grant.name)
    return row


def _connectable(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID
) -> tuple[Any, type[official.Connector]]:
    account = accounts.require_use(session, ctx, account_id)
    return account, _official(account.platform)


def start_connect(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, origin: str, deps: Deps
) -> ConnectStart:
    """Where to send the member's browser to authorize the account (OAuth)."""
    account, cls = _connectable(session, ctx, account_id)
    if cls.auth != "oauth":
        raise NotOfficial(f"{cls.name}用应用密码连接，不需要跳转授权")
    app = _oauth_app(session, ctx.workspace_id, account.platform, deps.box)
    base = _public_url(session, ctx.workspace_id) or origin.rstrip("/")
    redirect_uri = f"{base}{CALLBACK}"
    verifier, challenge = official.pkce_pair()
    state = deps.box.seal(
        json.dumps(
            {
                "w": str(ctx.workspace_id),
                "a": str(account.id),
                "u": str(ctx.user.id),
                "v": verifier,
                "r": redirect_uri,
                "e": int((utcnow() + STATE_TTL).timestamp()),
            }
        ),
        context="official-oauth",
    )
    return ConnectStart(
        url=connector(account.platform, deps).authorize_url(app, redirect_uri, state, challenge)
    )


@dataclass(frozen=True, slots=True)
class Finished:
    workspace_id: uuid.UUID | None
    account_id: uuid.UUID | None
    error: str | None


def finish_connect(
    session: Session, user: UserOut, state: str, code: str | None, error: str | None, deps: Deps
) -> Finished:
    """The platform sent the member back. Checks the state (same member, not expired), exchanges the
    code for tokens and stores them on the account."""
    try:
        data = json.loads(deps.box.open(state, context="official-oauth"))
    except (SecretUnreadable, ValueError):
        return Finished(None, None, "授权请求无效，请重新点「授权」")
    workspace_id, account_id = uuid.UUID(data["w"]), uuid.UUID(data["a"])
    if uuid.UUID(data["u"]) != user.id:
        return Finished(workspace_id, account_id, "授权请求不是当前登录的成员发起的，请重新点「授权」")
    if time.time() > data["e"]:
        return Finished(workspace_id, account_id, "授权超时，请重新点「授权」")
    if error or not code:
        return Finished(workspace_id, account_id, f"没有完成授权：{error or '平台没有返回授权码'}")
    role = workspace.role_of(session, workspace_id, user.id)
    if role is None:
        return Finished(None, None, "你已不是这个工作区的成员")
    if ROLE_RANK[role] < ROLE_RANK[Role.OPERATOR]:
        return Finished(workspace_id, account_id, "当前角色无权授权账号")
    ctx = workspace.context(session, workspace_id, user, role)
    if Feature.ACCOUNTS not in ctx.features:
        return Finished(workspace_id, account_id, "这个工作区没有开通「账号与环境」")
    try:
        account = accounts.require_use(session, ctx, account_id)
    except AppError as exc:
        return Finished(workspace_id, None, exc.message)
    try:
        app = _oauth_app(session, workspace_id, account.platform, deps.box)
        grant = connector(account.platform, deps).exchange(app, code, data["r"], data["v"])
    except AppError as exc:
        return Finished(workspace_id, account_id, exc.message)
    except official.OfficialError as exc:
        return Finished(workspace_id, account_id, exc.message)
    _store_grant(session, ctx, account_id, user.id, grant, deps.box)
    return Finished(workspace_id, account_id, None)


def connect_password(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, data: PasswordConnectIn, deps: Deps
) -> ConnectionOut:
    account, cls = _connectable(session, ctx, account_id)
    if cls.auth != "password":
        raise NotOfficial(f"{cls.name}需要跳转到平台授权")
    try:
        grant = connector(account.platform, deps).login(data.identifier, data.password)
    except official.OfficialError as exc:
        raise ConnectFailed(exc.message) from None
    return _connection_out(_store_grant(session, ctx, account_id, ctx.user.id, grant, deps.box))


def choose_target(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, data: TargetIn
) -> ConnectionOut:
    accounts.require_use(session, ctx, account_id)
    row = session.get(AccountConnection, account_id)
    if row is None:
        raise NotFound("账号还没有授权")
    if not any(str(t["id"]) == data.target_id for t in row.targets or []):
        raise InvalidInput("没有这个发布位置，请重新授权后再选", code="unknown_target")
    row.target_id = data.target_id
    return _connection_out(row)


def disconnect(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> None:
    account = accounts.require_use(session, ctx, account_id)
    row = session.get(AccountConnection, account_id)
    if row is None:
        return
    session.delete(row)
    accounts.login_lost(session, account_id, "已断开授权，重新授权后才能发布", actor=ctx.user.display_name)
    audit.record(
        session,
        ctx,
        "account.disconnected",
        target_type="account",
        target_id=account.id,
        target_label=account.name,
        account_id=account.id,
        details={"platform": account.platform},
    )


# ---------------------------------------------------------------- tokens


def _credential(row: AccountConnection, box: SecretBox) -> official.Credential:
    try:
        data = json.loads(box.open(row.tokens_sealed, context=_tokens_context(row.account_id)))
    except (SecretUnreadable, ValueError):
        raise official.AuthExpired("保存的授权无法读取（密钥已更换），请重新授权") from None
    return official.Credential(
        tokens=official.Tokens(access=data["access"], refresh=data.get("refresh"), expires_at=row.expires_at),
        uid=row.uid,
        name=row.name,
        target=row.target_id,
        secrets=dict(data.get("secrets") or {}),
        extra={str(k): str(v) for k, v in (row.extra or {}).items()},
    )


def _aware(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


def _refresh(session: Session, row: AccountConnection, deps: Deps) -> official.Credential:
    """Refresh the tokens now. Lost authorization marks the account logged out and re-raises."""
    cred = _credential(row, deps.box)
    name = platforms.platform_name(row.platform)
    try:
        app = _app(session, row.workspace_id, row.platform, deps.box)
        tokens = connector(row.platform, deps).refresh(app, cred)
    except official.AuthExpired as exc:
        row.refresh_error = exc.message[:300]
        accounts.login_lost(session, row.account_id, exc.message, actor=f"{name}官方接口")
        raise
    except (official.OfficialError, AppError) as exc:
        row.refresh_error = getattr(exc, "message", str(exc))[:300]
        raise
    row.refreshed_at = utcnow()
    row.refresh_error = None
    if tokens is not None:
        row.tokens_sealed = _seal_tokens(deps.box, row.account_id, tokens, cred.secrets)
        row.expires_at = tokens.expires_at
        cred.tokens = tokens
    return cred


def fresh_credential(session: Session, row: AccountConnection, deps: Deps) -> official.Credential:
    expires = _aware(row.expires_at)
    if expires is not None and expires - utcnow() < REFRESH_BEFORE_USE:
        return _refresh(session, row, deps)
    return _credential(row, deps.box)


def keep_alive(session: Session, deps: Deps, now: datetime | None = None) -> int:
    """Refresh tokens that expire within a week and have not been refreshed for a few days, so an
    account that rarely posts stays connected. Returns how many were refreshed."""
    now = now or utcnow()
    count = 0
    rows = session.scalars(
        select(AccountConnection).where(
            AccountConnection.expires_at.is_not(None), AccountConnection.expires_at < now + timedelta(days=7)
        )
    )
    for row in rows:
        last = _aware(row.refreshed_at) or _aware(row.connected_at)
        if last is not None and now - last < KEEP_ALIVE and (_aware(row.expires_at) or now) > now:
            continue
        account = accounts.account_row(session, row.account_id)
        if account is None or account.status != AccountStatus.ACTIVE.value:
            continue
        try:
            # No savepoint: a failed refresh keeps its note and, if the authorization is gone,
            # the account shows as logged out.
            _refresh(session, row, deps)
            count += 1
        except (official.OfficialError, AppError) as exc:
            log.info("refreshing %s for account %s failed: %s", row.platform, row.account_id, exc)
    return count


# ---------------------------------------------------------------- media links


def media_link(public_url: str, box: SecretBox, file: MediaFile) -> str:
    expires = int((utcnow() + MEDIA_TTL).timestamp())
    token = box.seal(
        json.dumps({"s": file.sha256, "t": file.media_type, "e": expires}), context="official-media"
    )
    suffix = Path(file.name).suffix.lower()[:8]
    return f"{public_url}/api/channels/media/{token}{suffix}"


def media_file(token: str, box: SecretBox, store: LocalBlobStore) -> tuple[Path, str]:
    """The file behind a picture link a platform downloads (no login: the link is the permission)."""
    token = token.split(".", 1)[0]
    try:
        data = json.loads(box.open(token, context="official-media"))
    except (SecretUnreadable, ValueError):
        raise NotFound("链接无效") from None
    if time.time() > data["e"]:
        raise NotFound("链接已过期")
    return media.blob_path(store, data["s"]), str(data["t"])


# ---------------------------------------------------------------- publishing


def _media(file: MediaFile, store: LocalBlobStore, link: Callable[[MediaFile], str] | None) -> official.Media:
    path = media.blob_path(store, file.sha256)
    return official.Media(
        name=file.name,
        media_type=file.media_type,
        size=path.stat().st_size,
        open=lambda: path.open("rb"),
        url=link(file) if link else None,
    )


@dataclass(slots=True)
class Prepared:
    connector: official.Connector
    app: official.App | None
    credential: official.Credential
    post: official.Post


def credential_for(session: Session, task: OfficialTask, deps: Deps) -> official.Credential:
    """The account's tokens, refreshed if they are about to lapse. Commit the session afterwards
    even when this raises: a platform that rotates refresh tokens has already used the old one."""
    row = session.get(AccountConnection, task.account_id)
    if row is None:
        raise official.AuthExpired("账号还没有授权")
    return fresh_credential(session, row, deps)


def prepare(session: Session, task: OfficialTask, deps: Deps, cred: official.Credential) -> Prepared:
    """Everything a job needs before talking to the platform. Raises ``OfficialError`` or ``AppError``."""
    app = _app(session, task.workspace_id, task.platform, deps.box)
    public = _public_url(session, task.workspace_id)
    link = (lambda f: media_link(public, deps.box, f)) if public else None
    spec = task.post
    if task.platform == "instagram":
        wrong = [i.name for i in spec.images if i.media_type != "image/jpeg"]
        if wrong:
            raise official.Rejected(f"Instagram 只接受 JPEG 图片，请换成 JPG：{', '.join(wrong)}")
    post = official.Post(
        format=spec.format,
        title=spec.title,
        text=spec.text,
        tags=list(spec.tags),
        images=[_media(i, deps.store, link) for i in spec.images],
        video=_media(spec.video, deps.store, link) if spec.video else None,
        cover=_media(spec.cover, deps.store, link) if spec.cover else None,
        options=dict(spec.options),
    )
    return Prepared(connector(task.platform, deps), app, cred, post)


def report(session: Session, task: OfficialTask, state: ReportState, message: str, **kwargs: Any) -> None:
    definite = bool(kwargs.pop("definite", False))
    data = Report(attempt_no=task.attempt_no, state=state, message=message[:500], **kwargs)
    ack = publishing.official_report(session, task.attempt_id, data, definite=definite)
    if ack.ok and state == ReportState.SUCCEEDED:
        metrics.track(session, task.job_id)


# ---------------------------------------------------------------- post metrics


def metrics_reader(
    session: Session, deps: Deps, workspace_id: uuid.UUID, platform: str, account_id: uuid.UUID | None
) -> tuple[official.Connector, official.App | None, official.Credential | None]:
    """What reading a post's metrics on this account needs. Commit the session afterwards even
    when this raises (tokens may have been refreshed)."""
    conn = connector(platform, deps)
    if not conn.metrics_read:
        raise official.NotConnected(f"{conn.name}的帖子数据还没有接入")
    if not conn.metrics_need_auth:
        return conn, None, None
    row = session.get(AccountConnection, account_id) if account_id else None
    if row is None:
        raise official.AuthExpired("账号还没有授权，读不到平台数据")
    cred = fresh_credential(session, row, deps)
    return conn, _app(session, workspace_id, platform, deps.box), cred


def refresh_metrics(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID, deps: Deps) -> JobMetrics:
    """「从平台更新」: read one post's metrics from the official API now."""
    task = metrics.refresh_target(session, ctx, job_id)
    try:
        conn, app, cred = metrics_reader(session, deps, task.workspace_id, task.platform, task.account_id)
        found = conn.metrics(app, cred, [task.post_id])
    except official.OfficialError as exc:
        raise MetricsFailed(exc.message) from None
    counts = found.get(task.post_id)
    if counts is None:
        name = platforms.platform_name(task.platform)
        raise MetricsFailed(f"{name}上找不到这条帖子（可能已删除或不公开）")
    return metrics.refreshed(session, ctx, task, counts)
