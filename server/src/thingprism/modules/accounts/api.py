import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, AppError, Forbidden
from thingprism.integrations import proxies as proxy_check
from thingprism.modules.audit.schemas import AuditPage
from thingprism.modules.publishing import service as publishing
from thingprism.modules.workspace.schemas import ROLE_RANK, Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature
from thingprism.runner.protocol import ALLOWED_KEYS

from . import service
from .hub import SessionHub
from .schemas import (
    OPERATOR_BATCH_ACTIONS,
    AccountBatch,
    AccountBatchResult,
    AccountImport,
    AccountImportResult,
    AccountIn,
    AccountOut,
    AccountUpdate,
    BatchChange,
    BatchCheck,
    BatchDelete,
    BatchGrants,
    BatchOwner,
    BatchPause,
    BatchProxy,
    BatchResume,
    BatchRunner,
    BatchSkip,
    BatchTags,
    BrowserSessionOut,
    EnvironmentUpdate,
    GrantsUpdate,
    InputBatch,
    PauseIn,
    ProxyImport,
    ProxyImportResult,
    ProxyIn,
    ProxyOut,
    RunnerCreated,
    RunnerIn,
    RunnerOut,
    SessionKind,
    SessionStart,
)

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
    prefix="/api/workspaces/{workspace_id}",
    tags=["accounts"],
    responses=ERROR_RESPONSES,
)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Operator = Annotated[WorkspaceContext, Depends(require_role(Role.OPERATOR))]
Admin = Annotated[WorkspaceContext, Depends(require_role(Role.ADMIN))]


def secret_box(request: Request) -> SecretBox:
    return request.app.state.secret_box


def session_hub(request: Request) -> SessionHub:
    return request.app.state.session_hub


def embedded(request: Request) -> bool:
    return bool(request.app.state.settings.embedded_runner)


Box = Annotated[SecretBox, Depends(secret_box)]
Hub = Annotated[SessionHub, Depends(session_hub)]
Embedded = Annotated[bool, Depends(embedded)]


# ---------------------------------------------------------------- accounts


@router.get("/accounts", operation_id="listAccounts")
def list_accounts(
    ctx: Viewer, session: DB, platform: str | None = None, usable: bool = False
) -> list[AccountOut]:
    """Platform accounts. ``usable`` keeps only those the member may publish with."""
    return service.list_accounts(session, ctx, platform=platform, usable=usable)


@router.post("/accounts", operation_id="createAccount", status_code=status.HTTP_201_CREATED)
def create_account(ctx: Admin, session: DB, data: AccountIn, on_server: Embedded) -> AccountOut:
    return service.create_account(session, ctx, data, embedded=on_server)


@router.post("/accounts/import", operation_id="importAccounts")
def import_accounts(ctx: Admin, session: DB, data: AccountImport, on_server: Embedded) -> AccountImportResult:
    """Add up to 200 accounts at once, as pasted from a spreadsheet. Accounts already there (same
    platform and name, or same platform ID), repeated or refused are skipped with the reason. The
    new accounts are logged out; log each in from its browser."""
    return service.import_accounts(session, ctx, data.accounts, embedded=on_server)


@router.get("/accounts/{account_id}", operation_id="getAccount")
def get_account(ctx: Viewer, session: DB, account_id: uuid.UUID) -> AccountOut:
    return service.get_account(session, ctx, account_id)


@router.get("/accounts/{account_id}/activity", operation_id="listAccountActivity")
def account_activity(
    ctx: Operator,
    session: DB,
    account_id: uuid.UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditPage:
    """What happened to the account, newest first: logins and checks, changes, exit changes and
    posts. For admins and the members the account is granted to."""
    return service.account_activity(session, ctx, account_id, limit=limit, offset=offset)


@router.patch("/accounts/{account_id}", operation_id="updateAccount")
def update_account(ctx: Admin, session: DB, account_id: uuid.UUID, data: AccountUpdate) -> AccountOut:
    return service.update_account(session, ctx, account_id, data)


@router.delete("/accounts/{account_id}", operation_id="deleteAccount", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(ctx: Admin, session: DB, account_id: uuid.UUID) -> None:
    """Delete the account and its environment. Queued jobs are cancelled; refused while one runs or
    waits for review."""
    service.require_use(session, ctx, account_id)
    publishing.stop_for_account(session, ctx, account_id)
    service.delete_account(session, ctx, account_id)


@router.put("/accounts/{account_id}/grants", operation_id="setAccountGrants")
def set_grants(ctx: Admin, session: DB, account_id: uuid.UUID, data: GrantsUpdate) -> AccountOut:
    return service.set_grants(session, ctx, account_id, data.user_ids)


@router.put("/accounts/{account_id}/environment", operation_id="updateEnvironment")
def update_environment(ctx: Admin, session: DB, account_id: uuid.UUID, data: EnvironmentUpdate) -> AccountOut:
    return service.update_environment(session, ctx, account_id, data)


@router.post("/accounts/{account_id}/pause", operation_id="pauseAccount")
def pause_account(ctx: Operator, session: DB, account_id: uuid.UUID, data: PauseIn) -> AccountOut:
    """Stop starting new jobs on this account (running ones finish)."""
    return service.pause_account(session, ctx, account_id, data.reason)


@router.post("/accounts/{account_id}/resume", operation_id="resumeAccount")
def resume_account(ctx: Operator, session: DB, account_id: uuid.UUID) -> AccountOut:
    return service.resume_account(session, ctx, account_id)


@router.post("/accounts/{account_id}/confirm-exit", operation_id="confirmExit")
def confirm_exit(ctx: Operator, session: DB, account_id: uuid.UUID) -> AccountOut:
    """Accept the proxy's new exit address."""
    return service.confirm_exit(session, ctx, account_id)


@router.post("/accounts/batch", operation_id="batchAccounts")
def batch_accounts(ctx: Operator, session: DB, data: AccountBatch) -> AccountBatchResult:
    """Make one change to several accounts. Each account is changed or skipped on its own, with the
    reason (busy, not granted, a post waiting for review…). Pausing and resuming need an operator,
    everything else an admin."""
    if data.change.action not in OPERATOR_BATCH_ACTIONS and ROLE_RANK[ctx.role] < ROLE_RANK[Role.ADMIN]:
        raise Forbidden("当前角色无权执行此操作")
    done: list[uuid.UUID] = []
    skipped: list[BatchSkip] = []
    for account_id in dict.fromkeys(data.account_ids):
        name = ""
        try:
            with session.begin_nested():
                account = service.get_account(session, ctx, account_id)
                name = account.name
                _apply(session, ctx, account, data.change)
        except AppError as exc:
            skipped.append(BatchSkip(account_id=account_id, name=name, reason=exc.message))
            continue
        done.append(account_id)
    return AccountBatchResult(done=done, skipped=skipped)


def _apply(session: DB, ctx: WorkspaceContext, account: AccountOut, change: BatchChange) -> None:
    """One account's part of a batch, through the same service calls as the single-account routes.
    Accounts already in the wanted state are left alone, so the audit log only shows real changes."""
    match change:
        case BatchPause(reason=reason):
            service.pause_account(session, ctx, account.id, reason)  # checks the grant; no-op when paused
        case BatchResume():
            service.resume_account(session, ctx, account.id)
        case BatchTags(action=action, tags=tags):
            wanted = [t.strip() for t in tags if t.strip()]
            if action == "add_tags":
                new = [*account.tags, *(t for t in dict.fromkeys(wanted) if t not in account.tags)]
            else:
                new = [t for t in account.tags if t not in wanted]
            if new != account.tags:
                service.update_account(session, ctx, account.id, AccountUpdate(tags=new))
        case BatchOwner(owner_id=owner_id):
            if owner_id != account.owner_id:
                service.update_account(
                    session, ctx, account.id, AccountUpdate.model_validate({"owner_id": owner_id})
                )
        case BatchProxy(proxy_id=proxy_id):
            if proxy_id != account.environment.proxy_id:
                service.update_environment(session, ctx, account.id, _environment(account, proxy_id=proxy_id))
        case BatchRunner(runner_id=runner_id):
            if runner_id != account.environment.runner_id:
                service.update_environment(
                    session, ctx, account.id, _environment(account, runner_id=runner_id)
                )
        case BatchGrants(action=action, user_ids=user_ids):
            current = list(account.grants or [])
            if action == "grant":
                new_grants = [*current, *(u for u in dict.fromkeys(user_ids) if u not in current)]
            else:
                new_grants = [u for u in current if u not in user_ids]
            if new_grants != current:
                service.set_grants(session, ctx, account.id, new_grants)
        case BatchDelete():
            service.require_use(session, ctx, account.id)
            publishing.stop_for_account(session, ctx, account.id)
            service.delete_account(session, ctx, account.id)
        case BatchCheck():
            service.start_session(session, ctx, account.id, SessionKind.CHECK)


def _environment(account: AccountOut, **change: uuid.UUID | None) -> EnvironmentUpdate:
    env = account.environment
    current = EnvironmentUpdate(
        runner_id=env.runner_id,
        proxy_id=env.proxy_id,
        locale=env.locale,
        timezone=env.timezone,
        viewport_width=env.viewport_width,
        viewport_height=env.viewport_height,
        block_on_exit_change=env.block_on_exit_change,
    )
    return current.model_copy(update=change)


# ---------------------------------------------------------------- browser sessions


def _with_page(session: Session, out: BrowserSessionOut, hub: SessionHub) -> BrowserSessionOut:
    seq, meta = hub.page(session, out.id)
    return out.model_copy(
        update={"page_title": meta.title or None, "frame_seq": seq, "url": meta.url or out.url}
    )


@router.post(
    "/accounts/{account_id}/sessions", operation_id="startBrowserSession", status_code=status.HTTP_201_CREATED
)
def start_session(ctx: Operator, session: DB, account_id: uuid.UUID, data: SessionStart) -> BrowserSessionOut:
    """Open the account's browser on its runner: to log in, to take over and handle something the
    platform asks for, or (``check``) to see in the background whether it is still signed in. A
    check ends on its own; its result shows in the account's status and ``last_checked_at``."""
    if data.kind.value == "finish":
        raise AppError("完成发布请从发布任务打开", code="use_job_finish")
    return service.start_session(session, ctx, account_id, data.kind)


@router.get("/browser-sessions/{session_id}", operation_id="getBrowserSession")
def get_session(ctx: Operator, session: DB, session_id: uuid.UUID, hub: Hub) -> BrowserSessionOut:
    return _with_page(session, service.get_session(session, ctx, session_id), hub)


@router.get(
    "/browser-sessions/{session_id}/frame",
    operation_id="getBrowserFrame",
    responses={200: {"content": {"image/jpeg": {}}}, 204: {"description": "No newer frame"}},
    response_class=Response,
)
def get_frame(ctx: Operator, session: DB, session_id: uuid.UUID, hub: Hub, after: int = 0) -> Response:
    """The page as the runner sees it (JPEG). ``after``: the frame number the viewer already has."""
    service.check_session_access(session, ctx, session_id)
    jpeg, seq = hub.frame(session, session_id, after)
    if jpeg is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": "no-store"})
    return Response(
        jpeg, media_type="image/jpeg", headers={"X-Frame-Seq": str(seq), "Cache-Control": "no-store"}
    )


@router.post(
    "/browser-sessions/{session_id}/input",
    operation_id="sendBrowserInput",
    status_code=status.HTTP_204_NO_CONTENT,
)
def send_input(ctx: Operator, session: DB, session_id: uuid.UUID, data: InputBatch, hub: Hub) -> None:
    """Clicks, scrolling, text and a short list of keys, passed to the page in order."""
    row = service.check_session_access(session, ctx, session_id)
    if row.status not in ("requested", "open"):
        raise AppError("浏览器会话已经结束", code="session_closed")
    for action in data.actions:
        if action.type == "key" and action.key not in ALLOWED_KEYS:
            raise AppError("不支持这个按键", code="key_not_allowed", details={"key": action.key})
        if action.type in ("click", "dblclick", "scroll") and (action.x is None or action.y is None):
            raise AppError("缺少点击位置", code="missing_position")
    hub.add_input(session, session_id, data.actions)


@router.post("/browser-sessions/{session_id}/close", operation_id="closeBrowserSession")
def close_session(ctx: Operator, session: DB, session_id: uuid.UUID, hub: Hub) -> BrowserSessionOut:
    service.check_session_access(session, ctx, session_id)
    service.end_session(session, ctx, session_id, "成员已关闭")
    hub.close(session, session_id)
    return _with_page(session, service.get_session(session, ctx, session_id), hub)


# ---------------------------------------------------------------- proxies


@router.get("/proxies", operation_id="listProxies")
def list_proxies(ctx: Admin, session: DB) -> list[ProxyOut]:
    return service.list_proxies(session, ctx)


@router.post("/proxies", operation_id="createProxy", status_code=status.HTTP_201_CREATED)
def create_proxy(ctx: Admin, session: DB, data: ProxyIn, box: Box) -> ProxyOut:
    return service.create_proxy(session, ctx, data, box)


@router.post("/proxies/import", operation_id="importProxies")
def import_proxies(ctx: Admin, session: DB, data: ProxyImport, box: Box) -> ProxyImportResult:
    """Save a pasted list of proxies. Lines already saved (same type, address and user) or refused
    are skipped with the reason. Check the new ones afterwards with checkProxy."""
    return service.import_proxies(session, ctx, data.proxies, box)


@router.put("/proxies/{proxy_id}", operation_id="updateProxy")
def update_proxy(ctx: Admin, session: DB, proxy_id: uuid.UUID, data: ProxyIn, box: Box) -> ProxyOut:
    return service.update_proxy(session, ctx, proxy_id, data, box)


@router.delete("/proxies/{proxy_id}", operation_id="deleteProxy", status_code=status.HTTP_204_NO_CONTENT)
def delete_proxy(ctx: Admin, session: DB, proxy_id: uuid.UUID) -> None:
    service.delete_proxy(session, ctx, proxy_id)


@router.post("/proxies/{proxy_id}/check", operation_id="checkProxy")
def check_proxy(ctx: Admin, session: DB, proxy_id: uuid.UUID, box: Box, request: Request) -> ProxyOut:
    """Look up the exit address through the proxy (from the server's network)."""
    url = service.proxy_check_url(session, ctx, proxy_id, box)
    result = proxy_check.check(url, request.app.state.settings.proxy_check_url)
    return service.record_proxy_check(session, ctx, proxy_id, result)


# ---------------------------------------------------------------- runners


@router.get("/runners", operation_id="listRunners")
def list_runners(ctx: Operator, session: DB, on_server: Embedded) -> list[RunnerOut]:
    return service.list_runners(session, ctx, embedded=on_server)


@router.post("/runners", operation_id="createRunner", status_code=status.HTTP_201_CREATED)
def create_runner(ctx: Admin, session: DB, data: RunnerIn) -> RunnerCreated:
    """Register a remote runner. The token is shown once."""
    return service.create_runner(session, ctx, data)


@router.patch("/runners/{runner_id}", operation_id="renameRunner")
def rename_runner(ctx: Admin, session: DB, runner_id: uuid.UUID, data: RunnerIn) -> RunnerOut:
    return service.rename_runner(session, ctx, runner_id, data)


@router.post("/runners/{runner_id}/token", operation_id="resetRunnerToken")
def reset_runner_token(ctx: Admin, session: DB, runner_id: uuid.UUID) -> RunnerCreated:
    return service.reset_runner_token(session, ctx, runner_id)


@router.delete("/runners/{runner_id}", operation_id="deleteRunner", status_code=status.HTTP_204_NO_CONTENT)
def delete_runner(ctx: Admin, session: DB, runner_id: uuid.UUID) -> None:
    service.delete_runner(session, ctx, runner_id)
