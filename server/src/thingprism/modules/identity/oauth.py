"""The browser side of signing in with Google or GitHub.

Starting a sign-in remembers the attempt in a short-lived cookie sealed with the server's secret
key: the provider, a random ``state``, the PKCE verifier, the callback address, where to go
afterwards and, when binding an account, the user. The callback accepts only a ``state`` that
matches the cookie in the same browser, which stops another site from completing a sign-in for
someone (login CSRF). Unfinished attempts leave nothing in the database.
"""

import json
import time
import uuid
from dataclasses import asdict, dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import Request

from thingprism.core.config import Settings
from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.security import new_token
from thingprism.core.site import address_of
from thingprism.integrations.oauth import OAuthClient, OAuthProvider, new_verifier

COOKIE = "tp_oauth"
COOKIE_PATH = "/api/auth/oauth/"
ATTEMPT_SECONDS = 600
_CONTEXT = "oauth-attempt"


@dataclass(frozen=True, slots=True)
class Attempt:
    provider: OAuthProvider
    state: str
    verifier: str
    redirect_uri: str
    """The callback address sent to the provider; the token request must repeat it exactly."""
    next: str
    """Path to open afterwards."""
    link_user: uuid.UUID | None
    """Binding an account for this user, instead of signing in."""
    expires: int

    @classmethod
    def new(
        cls, provider: OAuthProvider, *, redirect_uri: str, next: str, link_user: uuid.UUID | None
    ) -> "Attempt":
        return cls(
            provider=provider,
            state=new_token(),
            verifier=new_verifier(),
            redirect_uri=redirect_uri,
            next=next,
            link_user=link_user,
            expires=int(time.time()) + ATTEMPT_SECONDS,
        )

    def seal(self, box: SecretBox) -> str:
        data = asdict(self) | {"link_user": str(self.link_user) if self.link_user else None}
        return box.seal(json.dumps(data, separators=(",", ":")), context=_CONTEXT)

    @classmethod
    def open(cls, box: SecretBox, value: str | None) -> "Attempt | None":
        """The attempt in the cookie, or ``None`` if it is missing, tampered with or expired."""
        if not value:
            return None
        try:
            data = json.loads(box.open(value, context=_CONTEXT))
            attempt = cls(
                provider=OAuthProvider(data["provider"]),
                state=str(data["state"]),
                verifier=str(data["verifier"]),
                redirect_uri=str(data["redirect_uri"]),
                next=safe_next(data["next"]),
                link_user=uuid.UUID(data["link_user"]) if data["link_user"] else None,
                expires=int(data["expires"]),
            )
        except (SecretUnreadable, ValueError, KeyError, TypeError):
            return None
        return attempt if attempt.expires > time.time() else None


def clients_from_settings(settings: Settings) -> dict[OAuthProvider, OAuthClient]:
    """The providers this deployment offers, in the order the login page lists them."""
    clients: dict[OAuthProvider, OAuthClient] = {}
    if settings.google_client_id and settings.google_client_secret:
        clients[OAuthProvider.GOOGLE] = OAuthClient(
            OAuthProvider.GOOGLE, settings.google_client_id, settings.google_client_secret.get_secret_value()
        )
    if settings.github_client_id and settings.github_client_secret:
        clients[OAuthProvider.GITHUB] = OAuthClient(
            OAuthProvider.GITHUB,
            settings.github_client_id,
            settings.github_client_secret.get_secret_value(),
            base_url=settings.github_url,
        )
    return clients


def callback_url(settings: Settings, request: Request, provider: OAuthProvider) -> str:
    return f"{address_of(settings, request)}/api/auth/oauth/{provider.value}/callback"


def safe_next(path: object, fallback: str = "/") -> str:
    """``path`` if it is a path on this site, else ``fallback``. Stops open redirects such as
    ``//evil.example`` or ``/\\evil.example``."""
    if (
        not isinstance(path, str)
        or not path.startswith("/")
        or path.startswith("//")
        or "\\" in path
        or not path.isprintable()
        or len(path) > 2048
    ):
        return fallback
    parts = urlsplit(path)
    if parts.scheme or parts.netloc:
        return fallback
    return path


def with_query(path: str, **params: str) -> str:
    """``path`` with ``params`` added to its query string (replacing ones with the same name)."""
    parts = urlsplit(path)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in params]
    return urlunsplit(parts._replace(query=urlencode([*query, *params.items()])))
