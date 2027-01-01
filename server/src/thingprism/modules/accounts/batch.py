"""One change for many accounts, and accounts in bulk from text and back."""

import contextlib
import uuid

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.core.reasons import reason
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import LoginMethod, ProviderKind
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.web import Outbound
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace.service import WorkspaceContext

from . import balances, keeper, service, sign_ins, transfer
from .models import Account
from .ports import pools
from .schemas import (
    AccountBatch,
    AccountBatchResult,
    AccountImportResult,
    AccountUpdate,
    ImportSkipped,
    Skipped,
)


def run(
    session: Session,
    ctx: WorkspaceContext,
    data: AccountBatch,
    box: SecretBox,
    *,
    outbound: Outbound,
) -> AccountBatchResult:
    done: list[uuid.UUID] = []
    skipped: list[Skipped] = []
    asks = data.action == "refresh"
    """Services may take their time, so each account is done by itself and nothing is held for the next."""
    for account_id in dict.fromkeys(data.ids):
        try:
            if asks:
                _apply(session, ctx, service.get(session, ctx, account_id), data, box, outbound)
                session.commit()
            else:
                with session.begin_nested():
                    _apply(session, ctx, service.get(session, ctx, account_id), data, box, outbound)
        except AppError as exc:
            if asks:
                session.rollback()
            skipped.append(Skipped(id=account_id, reason=as_reason(exc)))
        else:
            done.append(account_id)
    return AccountBatchResult(done=done, skipped=skipped)


def as_reason(exc: AppError) -> Reason:
    return Reason(code=exc.code, text=exc.message, params=exc.params)


def _apply(
    session: Session,
    ctx: WorkspaceContext,
    row: Account,
    data: AccountBatch,
    box: SecretBox,
    outbound: Outbound,
) -> None:
    match data.action:
        case "pause" | "resume":
            service.update(session, ctx, row.id, AccountUpdate(paused=data.action == "pause"), box)
        case "wake":
            service.wake(session, ctx, row.id)
        case "delete":
            service.delete(session, ctx, row.id)
        case "refresh":
            refresh(session, ctx, row, box, outbound=outbound)
        case "set_proxy":
            service.update(session, ctx, row.id, AccountUpdate(proxy_id=_id(data.value)), box)
        case "set_pool":
            service.require_change(ctx, row)
            service.require_no_seat(session, row)
            pool_id = _id(data.value)
            if pool_id is None:
                pools().leave(session, ctx, row.id)
            else:
                pools().join(session, ctx, pool_id, row.id)
        case "add_tag" | "remove_tag":
            tag = (data.value or "").strip()
            if not tag:
                raise AppError("请写上标签", code="tag_missing")
            kept = [t for t in row.tags if t != tag]
            tags = [*kept, tag] if data.action == "add_tag" else kept
            service.update(session, ctx, row.id, AccountUpdate(tags=tags), box)


def _id(value: str | None) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        raise AppError("请求参数不正确", code="validation_error") from None


def refresh(
    session: Session, ctx: WorkspaceContext, row: Account, box: SecretBox, *, outbound: Outbound
) -> None:
    """Look again now: the key is tried, a quota is asked for on the account's computer."""
    service.require_change(ctx, row)
    for login in service.logins(session, row):
        if login.kind == ProviderKind.API:
            sign_ins.recheck_key(session, login, box, outbound=outbound)
            balances.read_now(session, login, box, outbound, utcnow())
        elif login.device_id is not None:
            devices.require_use(session, login.device_id, ctx.user.id, "view")
            keeper.ask(session, login, box, utcnow(), by_person=True)


def _known_keys(session: Session, workspace_id: uuid.UUID, box: SecretBox) -> set[str]:
    """The keys that are there already. One that cannot be opened any more (the secret key of the server
    has changed) is nobody's double."""
    keys: set[str] = set()
    for row in service.api_accounts(session, workspace_id):
        with contextlib.suppress(AppError):
            keys.add(service.secret(session, box, row.id))
    return keys


def import_text(session: Session, ctx: WorkspaceContext, text: str, box: SecretBox) -> AccountImportResult:
    """Add what can be read from ``text``. A key that is there already is not added twice."""
    created: list[Account] = []
    skipped: list[ImportSkipped] = []
    keys = _known_keys(session, ctx.workspace_id, box)
    proxy_id = proxies.default_proxy(session, ctx.workspace_id)
    for row in transfer.read(text, registry.all()):
        problem = row.problem or (reason("import_twice") if row.api_key in keys else None)
        if problem is not None or row.provider is None:
            skipped.append(ImportSkipped(line=row.line, reason=problem or reason("import_unknown_provider")))
            continue
        try:
            base_url = service.address(row.base_url)
            account = service.add(
                session, ctx, row.provider, method=LoginMethod.API_KEY, name=row.name, proxy_id=proxy_id
            )
        except AppError as exc:
            skipped.append(ImportSkipped(line=row.line, reason=as_reason(exc)))
            continue
        service.keep_key(box, account, row.api_key)
        account.base_url = base_url
        account.tags, account.note = row.tags[:20], row.note[:500]
        keys.add(row.api_key)
        created.append(account)
    session.flush()
    if created:
        audit.record(session, ctx, "account.imported", target_type="account", details={"count": len(created)})
    return AccountImportResult(
        created=[service.account_out(session, ctx, a) for a in created], skipped=skipped
    )


def export(session: Session, ctx: WorkspaceContext) -> str:
    accounts = service.list_accounts(session, ctx)
    audit.record(session, ctx, "account.exported", target_type="account", details={"count": len(accounts)})
    return transfer.write(
        {
            "provider": a.provider,
            "name": a.name,
            "email": a.email,
            "plan": a.plan,
            "expires_on": a.expires_on,
            "tags": a.tags,
            "note": a.note,
            "base_url": a.base_url,
        }
        for a in accounts
    )
