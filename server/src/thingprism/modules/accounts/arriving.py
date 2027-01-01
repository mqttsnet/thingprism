"""Accounts that move between computers: what one needs to be written down, how it arrives, how it
leaves. Used through ``service``.

Nothing here is a lost sign-in, so nobody is warned: whoever moves an account knows that it has to be
signed in over there, and is signed out here.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict
from thingprism.core.reasons import reason
from thingprism.core.schemas import Reason
from thingprism.core.trace import event
from thingprism.integrations.providers.base import Identity, LoginMethod, ProviderKind
from thingprism.integrations.providers.common.who import fuller
from thingprism.integrations.web import Outbound
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace.service import WorkspaceContext

from .models import Account
from .otp import Otp, parse
from .ports import models
from .schemas import MAX_TAGS, AccountStatus, Share, SignInCreate, clean


def _otp_context(row: Account) -> str:
    # The code belongs to the person, not to one login: every row of the account can open it.
    return f"account-otp:{row.identity_id}"


def otp_secret(box: SecretBox, row: Account) -> Otp | None:
    """The secret of the account's one-time codes, in the clear: to work out a code, or to take it along
    in a locked file. Never to show."""
    if row.otp_sealed is None:
        return None
    try:
        return Otp.load(box.open(row.otp_sealed, context=_otp_context(row)))
    except SecretUnreadable:
        raise Conflict(
            "保存的两步验证密钥打不开（服务密钥可能换过），请重新填写", code="otp_unreadable"
        ) from None


def keep_otp(box: SecretBox, group: Sequence[Account], text: str) -> None:
    """Save the secret for all logins of one account. ``text``: as sites show it, or the ``otpauth://``
    address of a QR code."""
    sealed = box.seal(parse(text).dump(), context=_otp_context(group[0]))
    for login in group:
        login.otp_sealed = sealed


def drop_otp(group: Sequence[Account]) -> None:
    for login in group:
        login.otp_sealed = None


def describe(row: Account, *, tags: Sequence[str], note: str, cli_timezone: bool) -> None:
    """What belongs to the person, for the first login of a new account; the others take it from there."""
    row.tags, row.note, row.cli_timezone = clean(list(tags), MAX_TAGS), note, cli_timezone


@dataclass(frozen=True, slots=True, kw_only=True)
class Brought:
    """What a login from another computer brings along."""

    who: Identity
    status: AccountStatus
    """``ok``: with its sign-in. ``unknown``: a key nobody has tried here. ``needs_login``: without."""
    expires_on: date | None
    base_url: str | None
    share: Share
    options: dict[str, Any]
    """The provider's own settings, as untrusted as the rest."""
    models: Sequence[str] = ()
    """The names somebody has typed for an API key."""


def arrived(session: Session, ctx: WorkspaceContext, row: Account, brought: Brought) -> None:
    """A login that came from another computer. Without its sign-in it says that it never was signed in
    here, which is true and asks for nothing but signing in."""
    from .service import address, checked_options, joined, provider  # they build on this module

    who = brought.who
    row.email, row.plan = who.email or row.email, who.plan or row.plan
    row.identity_key, row.identity_hint = fuller(who.key, row.identity_key), who.hint or row.identity_hint
    row.vendor_workspace = who.workspace or row.vendor_workspace
    row.expires_on, row.base_url = brought.expires_on, address(brought.base_url)
    share = brought.share
    row.share_skills, row.share_mcp, row.share_history = share.skills, share.mcp, share.history
    row.options = checked_options(provider(row.provider), brought.options)
    if brought.models and row.kind == ProviderKind.API:
        models().type_in(session, row, list(brought.models))
    row.status = brought.status.value
    signed_out = brought.status == AccountStatus.NEEDS_LOGIN
    row.status_reason = reason("never_signed_in") if signed_out else None
    joined(session, ctx, row, pool_id=None)


def signed_in_again(session: Session, row: Account, identity: dict[str, Any]) -> None:
    """The official program on its computer has taken a sign-in that came along."""
    from .service import set_status  # it builds on this module

    who = Identity.model_validate(identity)
    row.email, row.plan = who.email or row.email, who.plan or row.plan
    row.identity_key, row.identity_hint = fuller(who.key, row.identity_key), who.hint or row.identity_hint
    row.vendor_workspace = who.workspace or row.vendor_workspace
    set_status(session, row, AccountStatus.OK)
    audit.record(
        session,
        None,
        "account.signed_in",
        workspace_id=row.workspace_id,
        target_type="account",
        target_id=row.id,
        target_label=row.name,
        account_id=row.id,
        proxy_id=row.proxy_id,
        details={"provider": row.provider, "method": "moved"},
    )


def sign_in_with_key(session: Session, ctx: WorkspaceContext, row: Account, box: SecretBox) -> bool:
    """Hand a tool the API key it was used with on the other computer; its official program signs in with
    it. False: that cannot be done now, and a person has to sign in."""
    from . import service, sign_ins

    data = SignInCreate(
        provider=row.provider,
        method=LoginMethod.API_KEY,
        account_id=row.id,
        device_id=row.device_id,
        api_key=service.secret(session, box, row.id),
        base_url=row.base_url,
    )
    try:
        with session.begin_nested():
            # The program on the computer tries the key; from here nothing goes out.
            sign_ins.start(session, ctx, data, box, outbound=Outbound())
    except AppError:
        return False
    return True


def set_aside(session: Session, row: Account, why: Reason) -> None:
    """Its computer has put the sign-in away, for a move that is not over yet. Until ``set_status`` says that
    it is back, nothing starts with it and nothing counts it as there."""
    row.status, row.status_reason, row.updated_at = AccountStatus.NEEDS_LOGIN.value, why, utcnow()
    session.flush()


def left(session: Session, ctx: WorkspaceContext | None, row: Account, why: Reason, *, to: str) -> None:
    """The sign-in lives somewhere else now; ``to`` names where."""
    set_aside(session, row, why)
    event(
        "account.moved",
        f"「{row.name}」的登录搬走了",
        params={"name": row.name},
        reason=why,
        workspace_id=row.workspace_id,
        refs={"account_id": row.id, "device_id": row.device_id},
    )
    audit.record(
        session,
        ctx,
        "account.moved",
        workspace_id=row.workspace_id,
        target_type="account",
        target_id=row.id,
        target_label=row.name,
        account_id=row.id,
        details={"provider": row.provider, "to": to},
    )
    session.flush()
