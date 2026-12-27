"""What the desktop shell asks the server it started. Nobody else can: the shell makes up a secret at
every start and hands it to the server in its environment.

The password of a page's relay goes this way and only this way, so that neither the web client nor the
official page ever sees one.
"""

import hmac
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, NotFound
from thingprism.integrations.providers.base import PageReading

from . import service
from .schemas import ShellState, ShellView


def only_the_shell(request: Request, x_shell_token: Annotated[str, Header()] = "") -> None:
    wanted = request.app.state.settings.shell_token
    if wanted is None or not hmac.compare_digest(wanted.get_secret_value().encode(), x_shell_token.encode()):
        raise NotFound("不存在")  # as if it were not there


router = APIRouter(
    prefix="/api/shell/web-views",
    tags=["shell"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(only_the_shell)],
    include_in_schema=False,
)


@router.get("/cleared")
def list_cleared(session: DB) -> list[str]:
    """Data stores of removed accounts, for the shell to delete."""
    return service.cleared(session)


@router.delete("/cleared/{data_key}", status_code=status.HTTP_204_NO_CONTENT)
def confirm_cleared(session: DB, data_key: str) -> None:
    service.confirm_cleared(session, data_key)


@router.get("/{view_id}")
def get_view(session: DB, view_id: uuid.UUID, request: Request) -> ShellView:
    return service.for_shell(session, request.app.state.secret_box, view_id)


@router.post("/{view_id}/state", status_code=status.HTTP_204_NO_CONTENT)
def take_state(session: DB, view_id: uuid.UUID, data: ShellState) -> None:
    service.shell_state(session, view_id, data)


@router.post("/{view_id}/reading", status_code=status.HTTP_204_NO_CONTENT)
def take_reading(session: DB, view_id: uuid.UUID, data: PageReading) -> None:
    service.read(session, view_id, data)
