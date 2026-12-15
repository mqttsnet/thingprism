from fastapi import APIRouter, Request, Response

from thingprism.core.config import Settings
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, ErrorResponse
from thingprism.core.lan import PhoneListener
from thingprism.core.security import SESSION_COOKIE
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import UserOut

from . import service
from .schemas import PairIn, PairingCodeOut, PhoneInfo

router = APIRouter(prefix="/api/auth", tags=["phone"], responses=ERROR_RESPONSES)


def listener(request: Request) -> PhoneListener:
    return request.app.state.phone_listener


@router.get("/phone", operation_id="getPhoneInfo")
def phone_info(request: Request, user: identity.CurrentUser, session: DB) -> PhoneInfo:
    """Where a phone can reach this server, and 允许手机连接 on desktop and source installs."""
    settings: Settings = request.app.state.settings
    origin = f"{request.url.scheme}://{request.url.netloc}"
    return service.phone_info(session, settings, listener(request), origin, user)


@router.post("/pairing-codes", status_code=201, operation_id="createPairingCode")
def create_pairing_code(user: identity.CurrentUser, session: DB) -> PairingCodeOut:
    """A one-time code for the QR code that signs a phone in as you, valid for 10 minutes. Making a
    new one ends the codes you made before. Ten an hour per member."""
    return service.create_code(session, user)


@router.post(
    "/pair",
    operation_id="pairPhone",
    responses={429: {"model": ErrorResponse, "description": "Too many failed pairings (``pairing_locked``)"}},
)
def pair(body: PairIn, request: Request, response: Response, session: DB) -> UserOut:
    """Exchange a pairing code for a login session on this device (the phone app's web view). The
    phone is then listed under 登录设备 as 手机 App and can be signed out there."""
    settings: Settings = request.app.state.settings
    user, token = service.pair(session, body.code, settings.session_days)
    previous = request.cookies.get(SESSION_COOKIE)
    if previous:
        # The phone was signed in before, perhaps as someone else: that session ends.
        identity.end_session(session, previous)
    identity.set_session_cookies(response, token, days=settings.session_days, secure=settings.cookie_secure)
    return user
