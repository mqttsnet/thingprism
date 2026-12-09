"""Signing in with Google or GitHub: the OAuth 2.0 authorization code flow with PKCE (RFC 7636).

Only who the person is gets read: the account's stable ID, its verified email addresses and a
name. The access token is used once, to read that profile, and is not kept.

The addresses are fixed (Google, github.com) or set by whoever deploys ThingPrism (GitHub
Enterprise Server, ``THINGPRISM_GITHUB_URL``). Users never supply one, so these requests do not
go through the public-address check that ``integrations/web/fetch.py`` applies to user links.
"""

import base64
import enum
import hashlib
import secrets
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlencode

import httpx2

TIMEOUT = httpx2.Timeout(15.0)
USER_AGENT = "ThingPrism"
GITHUB_COM = "https://github.com"


class OAuthProvider(enum.StrEnum):
    GOOGLE = "google"
    GITHUB = "github"


PROVIDER_NAMES = {OAuthProvider.GOOGLE: "Google", OAuthProvider.GITHUB: "GitHub"}

ErrorCode = Literal["provider_failed", "unavailable"]
"""``provider_failed``: the provider refused or answered with something unusable.
``unavailable``: it could not be reached."""


class OAuthError(Exception):
    def __init__(self, code: ErrorCode, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail[:300]
        """For the log: what the provider said. Never contains a token."""


@dataclass(frozen=True, slots=True)
class OAuthClient:
    """An OAuth app registered with the provider."""

    provider: OAuthProvider
    client_id: str
    client_secret: str = field(repr=False)
    base_url: str | None = None
    """GitHub Enterprise Server address. ``None`` means github.com; ignored for Google."""

    @property
    def name(self) -> str:
        return PROVIDER_NAMES[self.provider]


@dataclass(frozen=True, slots=True)
class Profile:
    subject: str
    """The provider's stable account ID (Google ``sub``, GitHub user ID). Emails and logins change."""
    emails: tuple[str, ...]
    """Verified addresses only, lowercased, primary first."""
    name: str
    label: str
    """How the account is shown once linked: the GitHub login or the Google address."""


@dataclass(frozen=True, slots=True)
class _Endpoints:
    authorize: str
    token: str
    api: str
    """Google: the userinfo endpoint. GitHub: the REST API root."""
    scope: str


def _endpoints(client: OAuthClient) -> _Endpoints:
    if client.provider is OAuthProvider.GOOGLE:
        return _Endpoints(
            authorize="https://accounts.google.com/o/oauth2/v2/auth",
            token="https://oauth2.googleapis.com/token",  # noqa: S106 - an address, not a secret
            api="https://openidconnect.googleapis.com/v1/userinfo",
            scope="openid email profile",
        )
    base = (client.base_url or GITHUB_COM).rstrip("/")
    return _Endpoints(
        authorize=f"{base}/login/oauth/authorize",
        token=f"{base}/login/oauth/access_token",
        api="https://api.github.com" if base == GITHUB_COM else f"{base}/api/v3",
        scope="read:user user:email",
    )


def new_verifier() -> str:
    """A PKCE code verifier: 64 URL-safe characters (RFC 7636 allows 43 to 128)."""
    return secrets.token_urlsafe(48)


def code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def authorize_url(client: OAuthClient, *, redirect_uri: str, state: str, verifier: str) -> str:
    """Where to send the browser so the person can approve the sign-in."""
    endpoints = _endpoints(client)
    params = {
        "client_id": client.client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": endpoints.scope,
        "state": state,
        "code_challenge": code_challenge(verifier),
        "code_challenge_method": "S256",
    }
    if client.provider is OAuthProvider.GOOGLE:
        params["prompt"] = "select_account"
    else:
        params["allow_signup"] = "false"
    return f"{endpoints.authorize}?{urlencode(params)}"


def fetch_profile(
    client: OAuthClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    transport: httpx2.BaseTransport | None = None,
) -> Profile:
    """Trade the authorization code for an access token and read who signed in."""
    endpoints = _endpoints(client)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    try:
        with httpx2.Client(
            timeout=TIMEOUT, transport=transport, follow_redirects=False, headers=headers
        ) as http:
            token = _access_token(
                http, client, endpoints, code=code, verifier=verifier, redirect_uri=redirect_uri
            )
            if client.provider is OAuthProvider.GOOGLE:
                return _google_profile(http, endpoints, token)
            return _github_profile(http, endpoints, token)
    except httpx2.TimeoutException:
        raise OAuthError("unavailable", f"{client.name} timed out") from None
    except httpx2.TransportError as exc:
        raise OAuthError("unavailable", f"{client.name}: {exc}") from None


def _access_token(
    http: httpx2.Client,
    client: OAuthClient,
    endpoints: _Endpoints,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
) -> str:
    response = http.post(
        endpoints.token,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client.client_id,
            "client_secret": client.client_secret,
            "code_verifier": verifier,
        },
    )
    data = _json(response, "token")
    token = data.get("access_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        # GitHub answers 200 with {"error": "bad_verification_code", ...}.
        error = data.get("error") if isinstance(data, dict) else None
        raise OAuthError("provider_failed", f"token: {error or 'no access_token'}")
    return token


def _google_profile(http: httpx2.Client, endpoints: _Endpoints, token: str) -> Profile:
    data = _json(http.get(endpoints.api, headers={"Authorization": f"Bearer {token}"}), "userinfo")
    if not isinstance(data, dict) or not isinstance(data.get("sub"), str) or not data["sub"]:
        raise OAuthError("provider_failed", "userinfo: no sub")
    email = _text(data.get("email")).lower()
    verified = data.get("email_verified") in (True, "true")
    return Profile(
        subject=data["sub"],
        emails=(email,) if email and verified else (),
        name=_text(data.get("name")) or email.split("@")[0] or "Google 用户",
        label=email or data["sub"],
    )


def _github_profile(http: httpx2.Client, endpoints: _Endpoints, token: str) -> Profile:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    user = _json(http.get(f"{endpoints.api}/user", headers=headers), "user")
    subject = user.get("id") if isinstance(user, dict) else None
    if type(subject) is not int:
        raise OAuthError("provider_failed", "user: no id")
    login = _text(user.get("login"))

    emails: list[str] = []
    response = http.get(f"{endpoints.api}/user/emails", headers=headers)
    # A GitHub App without the "Email addresses" permission gets 403/404: no verified emails then.
    rows = [] if response.status_code in (403, 404) else _json(response, "emails")
    if isinstance(rows, list):
        verified = [r for r in rows if isinstance(r, dict) and r.get("verified") is True]
        verified.sort(key=lambda r: r.get("primary") is not True)
        emails = [_text(r.get("email")).lower() for r in verified if _text(r.get("email"))]
    return Profile(
        subject=str(subject),
        emails=tuple(dict.fromkeys(emails)),
        name=_text(user.get("name")) or login or "GitHub 用户",
        label=login or (emails[0] if emails else str(subject)),
    )


def _json(response: httpx2.Response, step: str) -> Any:
    if response.status_code >= 400:
        raise OAuthError("provider_failed", f"{step}: HTTP {response.status_code} {response.text[:200]}")
    try:
        return response.json()
    except ValueError:
        raise OAuthError("provider_failed", f"{step}: not JSON") from None


def _text(value: object, limit: int = 254) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""
