from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from thingprism.core.config import Settings
from thingprism.core.db import get_session
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import UserOut

from . import service
from .schemas import Role, SetupIn, SetupStatus, WorkspaceOut

router = APIRouter(prefix="/api", tags=["workspace"], responses=ERROR_RESPONSES)
DB = Annotated[Session, Depends(get_session)]


@router.get("/setup", operation_id="getSetupStatus")
def setup_status(session: DB) -> SetupStatus:
    return SetupStatus(required=not identity.has_users(session))


@router.post("/setup", operation_id="runSetup")
def setup(body: SetupIn, request: Request, response: Response, session: DB) -> UserOut:
    settings: Settings = request.app.state.settings
    user = service.run_setup(session, body, request.app.state.setup_token)
    token = identity.start_session(session, user, settings.session_days)
    identity.set_session_cookies(response, token, days=settings.session_days, secure=settings.cookie_secure)
    request.app.state.setup_token = None
    (settings.data_dir / "setup-token").unlink(missing_ok=True)
    return user


@router.get("/workspaces", operation_id="listWorkspaces")
def list_workspaces(user: identity.CurrentUser, session: DB) -> list[WorkspaceOut]:
    return service.list_workspaces(session, user)


@router.get("/workspaces/{workspace_id}", operation_id="getWorkspace")
def get_workspace(
    ctx: Annotated[service.WorkspaceContext, Depends(service.require_role(Role.VIEWER))], session: DB
) -> WorkspaceOut:
    return service.get_workspace(session, ctx)
