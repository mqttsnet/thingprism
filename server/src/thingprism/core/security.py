"""Password hashing, opaque tokens, CSRF protection, the request's client and security headers."""

import hashlib
import hmac
import secrets
from contextvars import ContextVar
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

SESSION_COOKIE = "tp_session"
CSRF_COOKIE = "tp_csrf"
CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    """Only digests of session tokens are stored, so a database leak does not leak sessions."""
    return hashlib.sha256(token.encode()).hexdigest()


def tokens_match(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


class CSRFMiddleware(BaseHTTPMiddleware):
    """Double-submit check for cookie-authenticated, state-changing API requests."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if (
            request.method not in SAFE_METHODS
            and request.url.path.startswith("/api/")
            and SESSION_COOKIE in request.cookies
        ):
            cookie = request.cookies.get(CSRF_COOKIE, "")
            header = request.headers.get(CSRF_HEADER, "")
            if not cookie or not tokens_match(cookie, header):
                body = {
                    "error": {
                        "code": "csrf_failed",
                        "message": "请求校验失败，请刷新页面后重试",
                        "details": None,
                    }
                }
                return JSONResponse(body, status_code=403)
        return await call_next(request)


# ---------------------------------------------------------------- the client behind a request

USER_AGENT_LENGTH = 200


@dataclass(frozen=True, slots=True)
class Client:
    """Where a request came from, for the security log and per-address limits.

    ``ip`` is the peer address, or the ``X-Forwarded-For`` address when the peer is one of
    ``THINGPRISM_FORWARDED_ALLOW_IPS`` (uvicorn rewrites the scope before the app sees it).
    """

    ip: str | None
    user_agent: str


NO_CLIENT = Client(ip=None, user_agent="")
_client: ContextVar[Client] = ContextVar("thingprism_client", default=NO_CLIENT)


def current_client() -> Client:
    """The client of the request being handled; empty outside a request (CLI, background jobs)."""
    return _client.get()


class ClientMiddleware:
    """Make the request's address and user agent available to code that records events."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        peer = scope.get("client")
        agent = next((v for k, v in scope.get("headers", []) if k == b"user-agent"), b"")
        client = Client(
            ip=str(peer[0])[:45] if peer else None,
            user_agent=agent.decode("latin-1")[:USER_AGENT_LENGTH],
        )
        token = _client.set(client)
        try:
            await self.app(scope, receive, send)
        finally:
            _client.reset(token)


# ---------------------------------------------------------------- response headers

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)
"""For the web app's pages. Naive UI injects styles at run time, hence ``'unsafe-inline'`` for
styles only; scripts come from this site alone."""

_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"same-origin"),
    (b"x-frame-options", b"DENY"),
)


IN_THE_APP = CONTENT_SECURITY_POLICY.replace("connect-src 'self'", "connect-src 'self' http://ipc.localhost")
"""In the desktop app on Windows the page talks to the shell under this name, which never leaves the app.
Refused, every first call fails before it goes another and slower way."""


class SecurityHeadersMiddleware:
    """Headers every response carries, plus a content security policy on the web app's pages.

    A header the route already set is left alone (media downloads set their own policy). API
    documentation pages load Swagger UI from a CDN and get no policy.
    """

    def __init__(self, app: ASGIApp, *, in_the_app: bool = False) -> None:
        self.app = app
        self.policy = (IN_THE_APP if in_the_app else CONTENT_SECURITY_POLICY).encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path", "")
        page = not (path.startswith("/api/") or path.startswith("/redoc") or path.startswith("/docs"))

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers: list[tuple[bytes, bytes]] = list(message.get("headers", []))
                present = {name.lower() for name, _ in headers}
                headers.extend((name, value) for name, value in _HEADERS if name not in present)
                content_type = next((v for k, v in headers if k.lower() == b"content-type"), b"")
                if (
                    page
                    and content_type.startswith(b"text/html")
                    and b"content-security-policy" not in present
                ):
                    headers.append((b"content-security-policy", self.policy))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)
