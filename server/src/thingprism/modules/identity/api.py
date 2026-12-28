import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse

from thingprism.core.config import Settings
from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, ErrorResponse, NotFound, Unauthorized
from thingprism.core.security import SESSION_COOKIE, tokens_match
from thingprism.integrations.oauth import OAuthClient, OAuthError, authorize_url, fetch_profile

from . import mfa, oauth, service
from .schemas import (
    AppStart,
    IdentityOut,
    LoginIn,
    LoginOut,
    MfaCodeIn,
    MfaStatus,
    OAuthProvider,
    OAuthProviderOut,
    OAuthStartIn,
    OAuthStartOut,
    PasswordByLink,
    PasswordChange,
    PasswordConfirm,
    PasswordLinkIn,
    PasswordLinkOut,
    ProfileUpdate,
    RecoveryCodesOut,
    SecondStepIn,
    SessionOut,
    TotpSetupOut,
    UserOut,
)

log = logging.getLogger("thingprism")
router = APIRouter(prefix="/api/auth", tags=["auth"], responses=ERROR_RESPONSES)


def app_settings(request: Request) -> Settings:
    return request.app.state.settings


def secret_box(request: Request) -> SecretBox:
    return request.app.state.secret_box


def oauth_clients(request: Request) -> dict[OAuthProvider, OAuthClient]:
    return request.app.state.oauth_clients


AppSettings = Annotated[Settings, Depends(app_settings)]
Box = Annotated[SecretBox, Depends(secret_box)]
Clients = Annotated[dict[OAuthProvider, OAuthClient], Depends(oauth_clients)]


@router.post(
    "/login",
    operation_id="login",
    responses={429: {"model": ErrorResponse, "description": "Too many failed sign-ins (``login_locked``)"}},
)
def login(body: LoginIn, response: Response, session: DB, settings: AppSettings, box: Box) -> LoginOut:
    """Sign in with an address and password. For a user with two-step sign-in no session starts:
    the answer has ``mfa_required`` and the browser gets a five-minute challenge cookie for
    ``POST /api/auth/login/mfa``. Ten failures for an address from one IP address, a hundred from
    everywhere, or fifty for whatever address from one IP address in 15 minutes answer 429 until the window
    passes."""
    user = service.password_login(session, body.email, body.password)
    if user.mfa_enabled:
        first = mfa.Challenge.new(user.id, "password", service.password_mark(session, user.id))
        mfa.set_cookie(response, first, box, secure=settings.cookie_secure)
        return LoginOut(mfa_required=True, user=None)
    token = service.start_session(session, user, settings.session_days, method="password")
    service.set_session_cookies(response, token, days=settings.session_days, secure=settings.cookie_secure)
    return LoginOut(mfa_required=False, user=user)


@router.post(
    "/login/mfa",
    operation_id="loginMfa",
    responses={429: {"model": ErrorResponse, "description": "Too many wrong codes (``mfa_locked``)"}},
)
def login_mfa(
    body: MfaCodeIn, request: Request, response: Response, session: DB, settings: AppSettings, box: Box
) -> UserOut:
    """Second step of signing in: a code from the authenticator app, or a recovery code. Five wrong
    codes in 15 minutes answer 429; by then the challenge has expired and sign-in starts over."""
    challenge = mfa.Challenge.open(box, request.cookies.get(mfa.COOKIE))
    if challenge is None:
        raise Unauthorized("登录已过期，请重新输入密码", code="mfa_expired")
    user, factor = service.finish_mfa_login(session, box, challenge.user_id, challenge.password, body.code)
    token = service.start_session(
        session, user, settings.session_days, method=challenge.method, factor=factor
    )
    mfa.clear_cookie(response)
    service.set_session_cookies(response, token, days=settings.session_days, secure=settings.cookie_secure)
    return user


@router.post("/logout", status_code=204, operation_id="logout")
def logout(request: Request, response: Response, session: DB) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        service.end_session(session, token)
    service.clear_session_cookies(response)


@router.get("/me", operation_id="getMe")
def me(user: service.CurrentUser) -> UserOut:
    return user


@router.patch("/me", operation_id="updateMe")
def update_me(body: ProfileUpdate, user: service.CurrentUser, session: DB) -> UserOut:
    return service.update_profile(session, user, body)


@router.post("/password", status_code=204, operation_id="changePassword")
def change_password(body: PasswordChange, request: Request, user: service.CurrentUser, session: DB) -> None:
    """Change the password; other sessions of this user are logged out."""
    service.change_password(session, user, body, request.cookies.get(SESSION_COOKIE))


@router.post("/password-link/look", operation_id="lookAtPasswordLink")
def look_at_password_link(body: PasswordLinkIn, session: DB) -> PasswordLinkOut:
    """Whose password a link from a mail is about. A request with a body, so that the link's secret is in no
    address and in no log."""
    return service.by_password_link(session, body.token)


@router.put("/password-link", status_code=204, operation_id="choosePassword")
def choose_password(body: PasswordByLink, session: DB) -> None:
    """Choose a new password by a link from a mail. It works once, ends every session of the user and signs
    nobody in; a second step stays as it is."""
    service.choose_password(session, body.token, body.new_password)


@router.put("/app-start", operation_id="setAppStart")
def set_app_start(body: AppStart, user: service.CurrentUser, session: DB) -> UserOut:
    """Whether the desktop app asks its owner for the sign-in when it opens."""
    return service.ask_at_app_start(session, user, body)


# ---------------------------------------------------------------- two-step sign-in


@router.get("/mfa", operation_id="getMfa")
def get_mfa(user: service.CurrentUser, session: DB) -> MfaStatus:
    return service.mfa_status(session, user)


@router.post("/mfa/totp", operation_id="startTotp")
def start_totp(body: PasswordConfirm, user: service.CurrentUser, session: DB, box: Box) -> TotpSetupOut:
    """Begin adding an authenticator app: a new secret to scan. Nothing changes until a code from
    it is confirmed with ``POST /api/auth/mfa/totp/confirm``."""
    return service.start_totp(session, box, user, body.password)


@router.post("/mfa/totp/confirm", operation_id="confirmTotp")
def confirm_totp(
    body: MfaCodeIn, request: Request, user: service.CurrentUser, session: DB, box: Box
) -> RecoveryCodesOut:
    """Turn on two-step sign-in with the code the new authenticator shows. Returns ten recovery
    codes, shown only here. The user's other devices are signed out."""
    return service.confirm_totp(session, box, user, body.code, request.cookies.get(SESSION_COOKIE))


@router.post("/mfa/disable", status_code=204, operation_id="disableMfa")
def disable_mfa(body: SecondStepIn, user: service.CurrentUser, session: DB, box: Box) -> None:
    """Turn two-step sign-in off; needs the password and a code (or a recovery code)."""
    service.disable_mfa(session, box, user, body.password, body.code)


@router.post("/mfa/recovery-codes", operation_id="resetRecoveryCodes")
def reset_recovery_codes(
    body: SecondStepIn, user: service.CurrentUser, session: DB, box: Box
) -> RecoveryCodesOut:
    """Ten new recovery codes; the old ones stop working. Needs the password and a code."""
    return service.reset_recovery_codes(session, box, user, body.password, body.code)


# ---------------------------------------------------------------- devices


@router.get("/sessions", operation_id="listSessions")
def list_sessions(request: Request, user: service.CurrentUser, session: DB) -> list[SessionOut]:
    """Devices the current user is signed in on, this one first."""
    return service.list_sessions(session, user, request.cookies.get(SESSION_COOKIE))


@router.delete("/sessions/{session_id}", status_code=204, operation_id="revokeSession")
def revoke_session(session_id: uuid.UUID, user: service.CurrentUser, session: DB) -> None:
    service.revoke_session(session, user, session_id)


@router.post("/sessions/sign-out-others", status_code=204, operation_id="signOutOtherSessions")
def sign_out_others(request: Request, user: service.CurrentUser, session: DB) -> None:
    service.sign_out_others(session, user, request.cookies.get(SESSION_COOKIE))


# ---------------------------------------------------------------- Google and GitHub


@router.get("/providers", operation_id="listAuthProviders")
def providers(clients: Clients) -> list[OAuthProviderOut]:
    """Sign-in providers this deployment offers (``THINGPRISM_GOOGLE_*``, ``THINGPRISM_GITHUB_*``)."""
    return [OAuthProviderOut(id=provider, name=client.name) for provider, client in clients.items()]


@router.post("/oauth/{provider}/start", operation_id="startOAuth")
def start_oauth(
    provider: OAuthProvider,
    body: OAuthStartIn,
    request: Request,
    response: Response,
    session: DB,
    settings: AppSettings,
    box: Box,
    clients: Clients,
) -> OAuthStartOut:
    """Begin signing in (or, with ``link``, binding an account). Open the returned ``url`` in the
    same browser; the provider then returns to ``/api/auth/oauth/{provider}/callback``."""
    client = clients.get(provider)
    if client is None:
        raise NotFound(
            f"管理员没有开启 {provider.value} 登录",
            code="oauth_not_configured",
            params={"provider": provider.value},
        )
    link_user = service.current_user(request, session).id if body.link else None
    attempt = oauth.Attempt.new(
        provider,
        redirect_uri=oauth.callback_url(settings, request, provider),
        next=oauth.safe_next(body.redirect),
        link_user=link_user,
    )
    response.set_cookie(
        oauth.COOKIE,
        attempt.seal(box),
        max_age=oauth.ATTEMPT_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path=oauth.COOKIE_PATH,
    )
    return OAuthStartOut(
        url=authorize_url(
            client, redirect_uri=attempt.redirect_uri, state=attempt.state, verifier=attempt.verifier
        )
    )


@router.get(
    "/oauth/{provider}/callback",
    operation_id="finishOAuth",
    response_class=RedirectResponse,
    status_code=303,
    responses={303: {"description": "Back to the web app: signed in, bound, or ``?oauth_error=<code>``"}},
)
def finish_oauth(
    provider: OAuthProvider,
    request: Request,
    session: DB,
    settings: AppSettings,
    box: Box,
    clients: Clients,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Where the provider sends the browser back. Always redirects to the web app: on success to
    the page the sign-in started from; on failure with ``oauth_error`` set to one of ``cancelled``,
    ``expired``, ``not_configured``, ``provider_failed``, ``unavailable`` or a refusal code from
    ``identity.service.OAuthRefused``."""
    attempt = oauth.Attempt.open(box, request.cookies.get(oauth.COOKIE))

    def back(path: str) -> RedirectResponse:
        redirect = RedirectResponse(path, status_code=303)
        redirect.delete_cookie(oauth.COOKIE, path=oauth.COOKIE_PATH)
        return redirect

    def fail(reason: str) -> RedirectResponse:
        if attempt is not None and attempt.link_user is not None:
            return back(oauth.with_query(attempt.next, oauth_error=reason))
        params = {"oauth_error": reason}
        if attempt is not None and attempt.next != "/":
            params["redirect"] = attempt.next
        return back(oauth.with_query("/login", **params))

    if attempt is None or attempt.provider != provider or not state or not tokens_match(attempt.state, state):
        return fail("expired")
    if error == "access_denied":
        return fail("cancelled")
    if error or not code:
        return fail("provider_failed")
    client = clients.get(provider)
    if client is None:
        return fail("not_configured")
    binding: UserOut | None = None
    if attempt.link_user is not None:
        # Still the same person signed in as when binding started.
        current = request.cookies.get(SESSION_COOKIE)
        binding = service.user_for_token(session, current) if current else None
        if binding is None or binding.id != attempt.link_user:
            return fail("expired")

    try:
        profile = fetch_profile(
            client,
            code=code,
            verifier=attempt.verifier,
            redirect_uri=attempt.redirect_uri,
            transport=request.app.state.outbound.transport,
        )
    except OAuthError as exc:
        log.warning("%s sign-in failed (%s): %s", client.name, exc.code, exc.detail)
        return fail(exc.code)

    try:
        if binding is not None:
            service.link_identity(session, binding, provider, profile)
            return back(oauth.with_query(attempt.next, oauth_linked=provider.value))
        user = service.user_for_profile(session, provider, profile)
    except service.OAuthRefused as exc:
        log.info("%s sign-in refused (%s) for account %s", client.name, exc.code, profile.label)
        return fail(exc.code)
    if user.mfa_enabled:
        # The second step happens on the login page, which then opens ``attempt.next``.
        params = {"mfa": "1"} | ({"redirect": attempt.next} if attempt.next != "/" else {})
        redirect = back(oauth.with_query("/login", **params))
        first = mfa.Challenge.new(user.id, provider.value, service.password_mark(session, user.id))
        mfa.set_cookie(redirect, first, box, secure=settings.cookie_secure)
        return redirect
    token = service.start_session(session, user, settings.session_days, method=provider.value)
    redirect = back(attempt.next)
    service.set_session_cookies(redirect, token, days=settings.session_days, secure=settings.cookie_secure)
    return redirect


@router.get("/identities", operation_id="listIdentities")
def list_identities(user: service.CurrentUser, session: DB) -> list[IdentityOut]:
    """Google and GitHub accounts linked to the current user."""
    return service.list_identities(session, user)


@router.delete("/identities/{provider}", status_code=204, operation_id="unlinkIdentity")
def unlink_identity(provider: OAuthProvider, user: service.CurrentUser, session: DB) -> None:
    service.unlink_identity(session, user, provider)
