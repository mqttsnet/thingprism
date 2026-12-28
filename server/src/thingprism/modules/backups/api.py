"""Backups of the installation, for super admins."""

import asyncio
import shutil
from pathlib import Path
from typing import BinaryIO

from fastapi import APIRouter, BackgroundTasks, Request, status
from fastapi.responses import StreamingResponse

from thingprism import restarting
from thingprism.core.config import Settings
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, AppError
from thingprism.modules.identity import service as identity

from . import service
from .reasons import reason
from .schemas import (
    BackupContents,
    BackupDownload,
    BackupItem,
    BackupRestore,
    BackupSettingsIn,
    BackupsOut,
    BackupUnlock,
    BackupUpload,
    EarlierVersion,
)

router = APIRouter(prefix="/api/backups", tags=["backups"], responses=ERROR_RESPONSES)
MEGABYTE = 1024 * 1024
SPARE = 100 * MEGABYTE
"""What an upload leaves free: a full disk would stop the server that is running."""


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("", operation_id="getBackups")
def get_backups(_: identity.SuperAdmin, request: Request, session: DB) -> BackupsOut:
    return service.show(session, _settings(request))


@router.get("/earlier-version", operation_id="getEarlierVersion")
def get_earlier_version(user: identity.PlatformAdmin, request: Request, session: DB) -> EarlierVersion | None:
    """What an administrator is told once after the upgrade from 0.0.x, which was another product."""
    return service.earlier_version(session, _settings(request), user)


@router.post(
    "/earlier-version/told", status_code=status.HTTP_204_NO_CONTENT, operation_id="earlierVersionTold"
)
def earlier_version_told(user: identity.PlatformAdmin, request: Request, session: DB) -> None:
    service.earlier_version_told(session, _settings(request), user)


@router.put("/settings", operation_id="putBackupSettings")
def put_backup_settings(
    body: BackupSettingsIn, actor: identity.SuperAdmin, request: Request, session: DB
) -> BackupsOut:
    return service.set_automatic(session, _settings(request), actor, body.automatic)


@router.post("", status_code=status.HTTP_201_CREATED, operation_id="makeBackup")
def make_backup(actor: identity.SuperAdmin, request: Request, session: DB) -> BackupItem:
    """Make one now. Answers when it is written and has been read again."""
    session.commit()  # nothing is held while it is written
    return service.make_by_hand(session, _settings(request), request.app.state.engine, actor)


@router.post("/upload", operation_id="uploadBackup")
async def upload_backup(_: identity.SuperAdmin, request: Request) -> BackupUpload:
    """The file as the body, however large. It is only kept for a restore, for two days."""
    settings = _settings(request)
    path, out = await asyncio.to_thread(service.new_upload, settings)
    try:
        with out:
            async for piece in request.stream():
                await asyncio.to_thread(_write, out, path, piece)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return await asyncio.to_thread(service.uploaded, settings, path)


def _write(out: BinaryIO, path: Path, piece: bytes) -> None:
    free = shutil.disk_usage(path.parent).free
    if free < SPARE + len(piece):
        why = reason("backup_no_room", needed=(SPARE + len(piece)) // MEGABYTE, free=free // MEGABYTE)
        raise AppError.because(why)
    out.write(piece)


@router.post("/{name}/unlock", operation_id="unlockBackup")
def unlock_backup(name: str, body: BackupUnlock, _: identity.SuperAdmin, request: Request) -> BackupUpload:
    """Open an uploaded one with the password it was downloaded with."""
    return service.unlock(_settings(request), name, body.password.get_secret_value())


@router.post("/{name}/look", operation_id="lookIntoBackup")
def look_into_backup(name: str, _: identity.SuperAdmin, request: Request, session: DB) -> BackupContents:
    """Read it from the beginning to the end: when it was made, how much is in it, and who may do everything
    once it is restored."""
    return service.look_into(session, _settings(request), name)


@router.post(
    "/{name}/download",
    operation_id="downloadBackup",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "A ``.tpb`` file, locked"}},
)
def download_backup(
    name: str, body: BackupDownload, actor: identity.SuperAdmin, request: Request, session: DB
) -> StreamingResponse:
    """The backup, locked with a password: it opens every API key and password of this installation."""
    file_name, pieces = service.take_away(
        session,
        _settings(request),
        actor,
        name,
        body.my_password.get_secret_value(),
        body.password.get_secret_value(),
    )
    return StreamingResponse(
        pieces,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{file_name}"', "Cache-Control": "no-store"},
    )


@router.post("/{name}/restore", status_code=status.HTTP_202_ACCEPTED, operation_id="restoreBackup")
def restore_backup(
    name: str,
    body: BackupRestore,
    actor: identity.SuperAdmin,
    request: Request,
    session: DB,
    after: BackgroundTasks,
) -> None:
    """The server ends with this answer, restores at its start and is back afterwards. Everything since the
    backup is moved aside, not deleted. All people have to sign in again."""
    settings = _settings(request)
    path, made_at = service.put_back(session, settings, actor, name, body.my_password.get_secret_value())
    session.commit()
    restarting.want(settings, path, made_at)
    after.add_task(restarting.restart)


@router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteBackup")
def delete_backup(name: str, actor: identity.SuperAdmin, request: Request, session: DB) -> None:
    service.delete(session, _settings(request), actor, name)
