"""Exporting accounts into a locked file and importing them from one."""

import base64
import binascii
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.errors import AppError
from thingprism.core.redact import hiding
from thingprism.core.trace import Trace, trace
from thingprism.integrations import bundle
from thingprism.integrations.bundle import BundleError
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace.service import WorkspaceContext

from . import collecting, comparing, content, restoring
from .content import Content
from .reasons import reason
from .schemas import (
    AccountCheck,
    LockedFile,
    TransferCheck,
    TransferExport,
    TransferImport,
    TransferImported,
    TransferPreview,
)


def file_name(at: str) -> str:
    return f"thingprism-accounts-{at}{bundle.SUFFIX}"


def export(session: Session, ctx: WorkspaceContext, box: SecretBox, data: TransferExport) -> bytes:
    """The chosen accounts with their proxies, pools, keys and settings, without any sign-in."""
    password = data.password.get_secret_value()
    with (
        trace("account.export", "导出账号", workspace_id=ctx.workspace_id) as t,
        _said_plainly(),
        hiding(password),
    ):
        t.step("collect", "收集账号、代理和号池")
        found = collecting.collect(session, ctx, box, data.ids)
        t.step("lock", "用密码加密")
        out = bundle.write(bundle.create(password), found.dump())
        _record(session, ctx, found)
    return out


def _record(session: Session, ctx: WorkspaceContext, found: Content) -> None:
    """Who took which accounts along, and whether with their keys. The other owners are told of it."""
    names = [a.name for a in found.accounts]
    audit.record(
        session,
        ctx,
        "account.exported",
        target_type="account",
        target_label="、".join(names),
        details={
            "locked": True,
            "count": len(names),
            "accounts": names,
            "keys": any(login.api_key for a in found.accounts for login in a.logins),
        },
    )


def preview(session: Session, ctx: WorkspaceContext, box: SecretBox, data: LockedFile) -> TransferPreview:
    with (
        trace("account.import_preview", "打开导出的文件", workspace_id=ctx.workspace_id) as t,
        _opened(t, data) as found,
    ):
        return comparing.preview(session, ctx, box, found)


def check(
    session: Session, ctx: WorkspaceContext, box: SecretBox, data: TransferCheck, ask: comparing.Ask
) -> list[AccountCheck]:
    with (
        trace("account.import_check", "导入前检查环境", workspace_id=ctx.workspace_id) as t,
        _opened(t, data) as found,
    ):
        plan = comparing.plan(session, ctx, box, found, data)
        session.commit()  # nothing stays open while the proxies are asked
        return comparing.compare(plan, ask)


def restore(
    session: Session, ctx: WorkspaceContext, box: SecretBox, data: TransferImport
) -> tuple[TransferImported, list[uuid.UUID]]:
    """Returns what was done, and the new proxies, which want to be checked once this is committed."""
    with (
        trace("account.import", "导入账号", workspace_id=ctx.workspace_id) as t,
        _opened(t, data) as found,
    ):
        t.step("restore", "添加代理、账号和号池")
        done = restoring.restore(session, ctx, box, found, data)
        out = TransferImported(
            added=done.added,
            updated=done.updated,
            skipped=done.skipped,
            to_sign_in=done.to_sign_in,
            not_in_pool=done.not_in_pool,
            proxies_added=len(done.proxies),
            trace_id=t.id,
        )
    return out, done.proxies


@contextmanager
def _said_plainly() -> Iterator[None]:
    """What is wrong with a file, as an answer to the request."""
    try:
        yield
    except BundleError as exc:
        raise AppError.because(exc.reason) from None


@contextmanager
def _opened(t: Trace, data: LockedFile) -> Iterator[Content]:
    """The content of the file, which exists only inside the block. Nothing of it reaches the log."""
    password = data.password.get_secret_value()
    with _said_plainly(), hiding(password):
        t.step("open", "用密码打开文件")
        found = _open(data.file, password)
        with hiding(*_secrets(found)):
            yield found


def _open(file: str, password: str) -> Content:
    try:
        raw = base64.b64decode(file, validate=True)
    except (binascii.Error, ValueError):
        raise BundleError(reason("bundle_not_ours")) from None
    opened = bundle.read(raw, password)
    return content.load(opened.content, len(opened.parts))


def _secrets(found: Content) -> Iterator[str | None]:
    for proxy in found.proxies:
        yield proxy.password
    for account in found.accounts:
        yield account.otp
        yield from (login.api_key for login in account.logins)
