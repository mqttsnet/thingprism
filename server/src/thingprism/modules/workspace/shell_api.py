"""How the desktop app gets in on somebody's own computer: without registering, a token or a password.

Only for one person alone who has not chosen otherwise: with several people, or where the app shall ask, it
gets nothing here and the page asks for the sign-in as everywhere.
"""

import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from thingprism.core.config import Settings
from thingprism.core.db import DB
from thingprism.core.shell import EntryCodes, not_here, on_this_computer, only_the_shell
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import Language

from . import service

router = APIRouter(prefix="/api/shell/enter", tags=["shell"], include_in_schema=False)


class EnterIn(BaseModel):
    display_name: str = Field(default="", max_length=80)
    """What the computer calls its user."""
    language: Language = "auto"


class EnterOut(BaseModel):
    code: str
    new: bool
    """This is the first start: nothing is here yet."""


@router.post("", dependencies=[Depends(only_the_shell)], response_model=None)
def enter(data: EnterIn, request: Request, session: DB) -> EnterOut | Response:
    """A code for the app's window; 204 when somebody has to sign in."""
    state = request.app.state
    settings: Settings = state.settings
    if settings.deployment != "desktop":
        raise not_here()
    new = not identity.has_users(session)
    user = service.owner_of_this_computer(session, data.display_name, data.language)
    if user is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    if state.setup_token is not None:
        state.setup_token = None
        (settings.data_dir / "setup-token").unlink(missing_ok=True)
    codes: EntryCodes = state.entry_codes
    return EnterOut(code=codes.make(user.id), new=new)


@router.get("", dependencies=[Depends(on_this_computer)])
def let_in(request: Request, session: DB, code: str = "", next: str = "/") -> RedirectResponse:
    """The window opens this once. A code that is wrong, old or used leads to the page all the same, which
    then asks for the sign-in."""
    settings: Settings = request.app.state.settings
    codes: EntryCodes = request.app.state.entry_codes
    back = RedirectResponse(identity.safe_path(next), status_code=status.HTTP_303_SEE_OTHER)
    back.headers["Cache-Control"] = "no-store"
    user_id: uuid.UUID | None = codes.take(code)
    user = identity.let_in_by_the_app(session) if user_id is not None else None
    if user is not None and user.id == user_id:
        token = identity.start_desktop_session(session, user, settings.session_days)
        identity.set_session_cookies(back, token, days=settings.session_days, secure=settings.cookie_secure)
    return back
