"""Exporting accounts into a locked file and importing them from one."""

import base64
import binascii
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.redact import hiding
from thingprism.core.trace import Trace, trace
from thingprism.integrations import bundle
from thingprism.integrations.bundle import BundleError
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace.service import WorkspaceContext

from . import collecting, comparing, content, moving, restoring
from .content import Content, Opened
from .moving import open_ones as open_moves
from .moving import tidy as tidy_moves
from .reasons import reason, said_plainly
from .schemas import (
    AccountCheck,
    LockedFile,
    TransferCheck,
    TransferExport,
    TransferImport,
    TransferImported,
    TransferPreview,
)

__all__ = ["check", "export", "file_name", "open_moves", "preview", "restore", "tidy_moves"]


def file_name(at: str) -> str:
    return f"thingprism-accounts-{at}{bundle.SUFFIX}"


def export(session: Session, ctx: WorkspaceContext, box: SecretBox, data: TransferExport) -> bytes:
    """The chosen accounts with their proxies, pools, keys and settings, without any sign-in."""
    identity.confirm_password(session, ctx.user.id, data.my_password.get_secret_value())
    password = data.password.get_secret_value()
    with (
        trace("account.export", "导出账号", workspace_id=ctx.workspace_id) as t,
        said_plainly(),
        hiding(password, data.my_password.get_secret_value()),
    ):
        t.step("collect", "收集账号、代理和号池")
        found, _ = collecting.collect(session, ctx, box, data.ids)
        t.step("lock", "用密码加密")
        out = bundle.write(bundle.create(password), found.dump())
        collecting.record(session, ctx, found)
    return out


def preview(session: Session, ctx: WorkspaceContext, box: SecretBox, data: LockedFile) -> TransferPreview:
    with (
        trace("account.import_preview", "打开导出的文件", workspace_id=ctx.workspace_id) as t,
        _opened(session, t, data) as found,
    ):
        return comparing.preview(session, ctx, box, found)


def check(
    session: Session, ctx: WorkspaceContext, box: SecretBox, data: TransferCheck, ask: comparing.Ask
) -> list[AccountCheck]:
    with (
        trace("account.import_check", "导入前检查环境", workspace_id=ctx.workspace_id) as t,
        _opened(session, t, data) as found,
    ):
        plan = comparing.plan(session, ctx, box, found.content, data)
        session.commit()  # nothing stays open while the proxies are asked
        return comparing.compare(plan, ask)


def restore(
    session: Session, ctx: WorkspaceContext, box: SecretBox, data: TransferImport
) -> tuple[TransferImported, list[uuid.UUID]]:
    """Returns what was done, and the new proxies, which want to be checked once this is committed."""
    with (
        trace("account.import", "导入账号", workspace_id=ctx.workspace_id) as t,
        _opened(session, t, data) as found,
    ):
        t.step("restore", "添加代理、账号和号池")
        done = restoring.restore(session, ctx, box, found, data)
        out = TransferImported(
            added=done.added,
            updated=done.updated,
            skipped=done.skipped,
            to_sign_in=done.to_sign_in,
            arriving=done.arriving,
            not_in_pool=done.not_in_pool,
            proxies_added=len(done.proxies),
            trace_id=t.id,
        )
    return out, done.proxies


@contextmanager
def _opened(session: Session, t: Trace, data: LockedFile) -> Iterator[Opened]:
    """The content of the file, which exists only inside the block. Nothing of it reaches the log."""
    password = data.password.get_secret_value()
    with said_plainly(), hiding(password):
        t.step("open", "用密码打开文件")
        found = _open(data.file, password)
        found.taken.update(moving.taken_in(session, found.parts))
        with hiding(*_secrets(found.content)):
            yield found


def _open(file: str, password: str) -> Opened:
    try:
        raw = base64.b64decode(file, validate=True)
    except (binascii.Error, ValueError):
        raise BundleError(reason("bundle_not_ours")) from None
    opened = bundle.read(raw, password)
    return content.load(opened.content, opened.parts)


def _secrets(found: Content) -> Iterator[str | None]:
    for proxy in found.proxies:
        yield proxy.password
    for account in found.accounts:
        yield account.otp
        for login in account.logins:
            yield login.api_key
            yield login.sign_in.private if login.sign_in else None
