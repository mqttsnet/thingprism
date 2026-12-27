"""Keeping the secret of an account's one-time codes, and showing the code (``otp`` computes it)."""

import uuid

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.errors import Conflict, NotFound
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace.service import WorkspaceContext

from . import otp, service
from .models import Account
from .schemas import AccountOut, OtpCode


def _context(row: Account) -> str:
    # The code belongs to the person, not to one login: every row of the account can open it.
    return f"account-otp:{row.identity_id}"


def save(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, secret: str, box: SecretBox
) -> AccountOut:
    row = service.get(session, ctx.workspace_id, account_id)
    sealed = box.seal(otp.parse(secret).dump(), context=_context(row))
    return _write(session, ctx, row, sealed, "account.otp_saved")


def remove(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> AccountOut:
    row = service.get(session, ctx.workspace_id, account_id)
    return _write(session, ctx, row, None, "account.otp_removed")


def _write(
    session: Session, ctx: WorkspaceContext, row: Account, sealed: str | None, action: str
) -> AccountOut:
    for login in service.logins(session, row):
        login.otp_sealed = sealed
    audit.record(
        session,
        ctx,
        action,
        target_type="account",
        target_id=row.id,
        target_label=row.name,
        account_id=row.id,
    )
    session.flush()
    return service.account_out(session, row)


def read(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, box: SecretBox, now: float
) -> OtpCode:
    row = service.get(session, ctx.workspace_id, account_id)
    if row.otp_sealed is None:
        raise NotFound("这个账号没有保存两步验证密钥", code="otp_missing")
    try:
        saved = otp.Otp.load(box.open(row.otp_sealed, context=_context(row)))
    except SecretUnreadable:
        raise Conflict(
            "保存的两步验证密钥打不开（服务密钥可能换过），请重新填写", code="otp_unreadable"
        ) from None
    code, seconds = otp.code(saved, now)
    return OtpCode(code=code, seconds_left=seconds)
