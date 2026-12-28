"""Keeping the secret of an account's one-time codes, and showing the code (``otp`` computes it)."""

import uuid

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.errors import NotFound
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace.service import WorkspaceContext

from . import otp, service
from .models import Account
from .schemas import AccountOut, OtpCode


def save(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, secret: str, box: SecretBox
) -> AccountOut:
    row = service.get(session, ctx, account_id)
    service.require_change(ctx, row)
    service.keep_otp(box, service.logins(session, row, ctx), secret)
    return _written(session, ctx, row, "account.otp_saved")


def remove(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> AccountOut:
    row = service.get(session, ctx, account_id)
    service.require_change(ctx, row)
    for login in service.logins(session, row, ctx):
        login.otp_sealed = None
    return _written(session, ctx, row, "account.otp_removed")


def _written(session: Session, ctx: WorkspaceContext, row: Account, action: str) -> AccountOut:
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
    return service.account_out(session, ctx, row)


def read(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, box: SecretBox, now: float
) -> OtpCode:
    row = service.get(session, ctx, account_id)
    service.require_change(ctx, row)
    saved = service.otp_secret(box, row)
    if saved is None:
        raise NotFound("这个账号没有保存两步验证密钥", code="otp_missing")
    code, seconds = otp.code(saved, now)
    return OtpCode(code=code, seconds_left=seconds)
