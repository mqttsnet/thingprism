"""Signing in to an MCP server at an address, as the protocol describes it (2025-06-18, Authorization).

The server says where its sign-in lives, we register there as a program, the user signs in in the browser,
and we get a token for this one server. With it ThingPrism can read which tools the server has and offer
it to other applications. The official tools have sign-ins of their own and do not get this one.

Every address here comes from a stranger, so all of them keep to the installation's rule for addresses
that users type in, and need https unless they are in the own network. What does not fit together is
refused: the sign-in of another server, or an answer that names another issuer than the one asked.
"""

import base64
import hashlib
import json
import re
import secrets
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx2

from thingprism.core.reasons import register_reasons
from thingprism.integrations.web import AddressRefused, AddressRule

from .client import PROTOCOL_VERSION

TIMEOUT = httpx2.Timeout(15.0)
MAX_ANSWER = 256 * 1024
NAME = "ThingPrism"

register_reasons(
    {
        "mcp_no_sign_in": "它没有说明怎么登录，请按它的文档填写密钥",
        "mcp_sign_in_elsewhere": "它不接受在这里登录，请在要用它的工具里登录",
        "mcp_sign_in_wrong": "它的登录信息前后不一致，为了安全没有继续",
        "mcp_sign_in_refused": "登录没有成功，请再试一次",
        "mcp_sign_in_unreachable": "它的登录页面暂时连不上",
        "mcp_sign_in_not_secure": "它的登录没有加密，为了安全没有继续",
    }
)


class SignInFailed(Exception):
    """``code`` is a registered reason. What the other side said is not kept: it may hold a token."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class Place:
    """Where one MCP server lets people sign in."""

    resource: str
    """The server itself, as the token has to name it."""
    issuer: str
    authorize: str
    token: str
    register: str = ""
    revoke: str = ""
    scope: str = ""

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class Registration:
    """We, as this place knows us."""

    client_id: str
    client_secret: str = field(default="", repr=False)


@dataclass(frozen=True, slots=True)
class Tokens:
    access: str = field(repr=False)
    refresh: str = field(default="", repr=False)
    seconds: int | None = None
    """How long ``access`` is good for; ``None``: it was not said."""


class SignIn:
    """The conversation with one place. ``rule``: what this installation may reach."""

    def __init__(self, rule: AddressRule) -> None:
        self._rule = rule

    # -------------------------------------------------------------- finding the way

    def find(self, url: str, headers: Mapping[str, str] | None = None) -> Place:
        """``headers``: those of the server's entry, without a sign-in. Raises ``SignInFailed``."""
        challenge = self._challenge(url, headers or {})
        about = self._resource(url, challenge)
        resource = _canonical(url)
        issuer = _origin(url)  # servers from before 2025-06 are their own place to sign in
        scope = challenge.get("scope", "")
        if about is not None:
            named = _text(about.get("resource"))
            if named and not _covers(named, url):
                raise SignInFailed("mcp_sign_in_wrong")
            resource = named or resource
            places = about.get("authorization_servers")
            if not isinstance(places, list) or not places or not isinstance(places[0], str):
                raise SignInFailed("mcp_no_sign_in")
            issuer = places[0]
            scopes = about.get("scopes_supported")
            if not scope and isinstance(scopes, list):
                scope = " ".join(s for s in scopes if isinstance(s, str))
        found = self._issuer(issuer)
        if found is None:
            raise SignInFailed("mcp_no_sign_in")
        place = Place(
            resource=resource,
            issuer=issuer,
            authorize=_text(found.get("authorization_endpoint")),
            token=_text(found.get("token_endpoint")),
            register=_text(found.get("registration_endpoint")),
            revoke=_text(found.get("revocation_endpoint")),
            scope=scope,
        )
        if not place.authorize or not place.token:
            raise SignInFailed("mcp_no_sign_in")
        methods = found.get("code_challenge_methods_supported")
        if isinstance(methods, list) and "S256" not in methods:
            raise SignInFailed("mcp_sign_in_not_secure")
        for address in (place.authorize, place.token, place.register, place.revoke):
            if address:
                self._check(address)
        return place

    def _challenge(self, url: str, headers: Mapping[str, str]) -> dict[str, str]:
        """What the server says when somebody comes without a sign-in."""
        hello = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": NAME, "version": "1"},
            },
        }
        kept = {name: value for name, value in headers.items() if name.lower() != "authorization"}
        accept = {"Accept": "application/json, text/event-stream"}
        self._check(url)
        status, answered, _ = self._ask("POST", url, headers=accept | kept, content=json.dumps(hello))
        if status not in (401, 403):
            return {}
        return _parameters(answered.get("www-authenticate", ""))

    def _resource(self, url: str, challenge: Mapping[str, str]) -> dict[str, Any] | None:
        parts = urlsplit(url)
        path = parts.path.rstrip("/")
        guesses = [
            urlunsplit((parts.scheme, parts.netloc, f"/.well-known/oauth-protected-resource{p}", "", ""))
            for p in dict.fromkeys((path, ""))
        ]
        told = challenge.get("resource_metadata")
        for address in [told] if told else guesses:
            if (found := self._read(address)) is not None:
                return found
        return None

    def _issuer(self, issuer: str) -> dict[str, Any] | None:
        parts = urlsplit(issuer)
        path = parts.path.rstrip("/")
        for known in (
            f"/.well-known/oauth-authorization-server{path}",
            f"/.well-known/openid-configuration{path}",
            f"{path}/.well-known/openid-configuration",
        ):
            found = self._read(urlunsplit((parts.scheme, parts.netloc, known, "", "")))
            if found is None:
                continue
            # Otherwise one place could pass itself off as another one.
            if _text(found.get("issuer")).rstrip("/") != issuer.rstrip("/"):
                raise SignInFailed("mcp_sign_in_wrong")
            return found
        return None

    # -------------------------------------------------------------- signing in

    def register(self, place: Place, redirect: str) -> Registration:
        """Tells the place that we exist. It costs nothing and needs no person."""
        if not place.register:
            raise SignInFailed("mcp_sign_in_elsewhere")
        body = {
            "client_name": NAME,
            "redirect_uris": [redirect],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        }
        status, _, data = self._ask("POST", place.register, json=body)
        id = _text(data.get("client_id"))
        if status not in (200, 201) or not id:
            raise SignInFailed("mcp_sign_in_elsewhere" if 400 <= status < 500 else "mcp_sign_in_unreachable")
        return Registration(id, _text(data.get("client_secret")))

    def page(self, place: Place, us: Registration, redirect: str, state: str, verifier: str) -> str:
        """The address to open in the user's browser."""
        digest = hashlib.sha256(verifier.encode()).digest()
        query = {
            "response_type": "code",
            "client_id": us.client_id,
            "redirect_uri": redirect,
            "state": state,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
            "resource": place.resource,
        }
        if place.scope:
            query["scope"] = place.scope
        parts = urlsplit(place.authorize)
        given = [pair for pair in parse_qsl(parts.query) if pair[0] not in query]
        return urlunsplit(parts._replace(query=urlencode([*given, *query.items()]), fragment=""))

    def redeem(self, place: Place, us: Registration, redirect: str, code: str, verifier: str) -> Tokens:
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect}
        return self._tokens(place, us, form | {"code_verifier": verifier})

    def renew(self, place: Place, us: Registration, refresh: str) -> Tokens:
        """Raises ``SignInFailed("mcp_sign_in_refused")`` when the user has to sign in again."""
        found = self._tokens(place, us, {"grant_type": "refresh_token", "refresh_token": refresh})
        # A place that does not hand out a new one means that the old one stays good.
        return found if found.refresh else Tokens(found.access, refresh, found.seconds)

    def end(self, place: Place, us: Registration, token: str) -> None:
        """Take a token back. Nobody can do anything about it when that fails."""
        if place.revoke and token:
            form = {"token": token, "client_id": us.client_id}
            self._ask("POST", place.revoke, data=form, auth=_basic(us))

    def _tokens(self, place: Place, us: Registration, form: dict[str, str]) -> Tokens:
        form = form | {"client_id": us.client_id, "resource": place.resource}
        status, _, data = self._ask("POST", place.token, data=form, auth=_basic(us))
        access = _text(data.get("access_token"))
        if status == 200 and access and _text(data.get("token_type")).lower() in ("bearer", ""):
            return Tokens(access, _text(data.get("refresh_token")), _seconds(data.get("expires_in")))
        raise SignInFailed(
            "mcp_sign_in_unreachable" if status >= 500 or status == 429 else "mcp_sign_in_refused"
        )

    # -------------------------------------------------------------- the wire

    def _check(self, address: str) -> None:
        """https, unless it is in the own network and may be reached at all."""
        try:
            parts = urlsplit(address)
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError:
            raise SignInFailed("mcp_sign_in_wrong") from None
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None:
            raise SignInFailed("mcp_sign_in_wrong")
        try:
            inside = self._rule.is_own(parts.hostname, port)
        except AddressRefused as exc:
            raise SignInFailed(
                "mcp_sign_in_unreachable" if exc.code == "address_unknown" else exc.code
            ) from None
        if parts.scheme != "https" and not inside:
            raise SignInFailed("mcp_sign_in_not_secure")

    def _read(self, address: str) -> dict[str, Any] | None:
        self._check(address)
        status, _, data = self._ask("GET", address)
        return data if status == 200 and data else None

    def _ask(self, method: str, address: str, **more: Any) -> tuple[int, Mapping[str, str], dict[str, Any]]:
        headers = {"Accept": "application/json", "User-Agent": NAME, **more.pop("headers", {})}
        if "content" in more:
            headers["Content-Type"] = "application/json"
        try:
            with (
                self._rule.client(timeout=TIMEOUT) as client,
                client.stream(method, address, headers=headers, **more) as response,
            ):
                body = b""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_ANSWER:
                        raise SignInFailed("mcp_sign_in_wrong")
                return response.status_code, response.headers, _object(body)
        except AddressRefused as exc:
            raise SignInFailed(
                "mcp_sign_in_unreachable" if exc.code == "address_unknown" else exc.code
            ) from None
        except httpx2.HTTPError:
            raise SignInFailed("mcp_sign_in_unreachable") from None


def new_secret() -> str:
    """For ``state`` and for the verifier."""
    return secrets.token_urlsafe(48)


def _basic(us: Registration) -> httpx2.BasicAuth | None:
    return httpx2.BasicAuth(us.client_id, us.client_secret) if us.client_secret else None


def _object(body: bytes) -> dict[str, Any]:
    try:
        data = json.loads(body)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _seconds(value: Any) -> int | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        return int(value)
    return None


def _text(value: Any) -> str:
    return value if isinstance(value, str) and len(value) < 20_000 else ""


_PARAMETER = re.compile(r'(\w+)\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^\s,"]+))')


def _parameters(header: str) -> dict[str, str]:
    """``Bearer resource_metadata="https://…", scope="a b"``."""
    scheme, _, rest = header.strip().partition(" ")
    if scheme.lower() != "bearer":
        return {}
    return {m[1].lower(): m[2] if m[2] is not None else m[3] for m in _PARAMETER.finditer(rest)}


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _canonical(url: str) -> str:
    parts = urlsplit(url)
    return f"{_origin(url)}{parts.path.rstrip('/')}" + (f"?{parts.query}" if parts.query else "")


def _covers(resource: str, url: str) -> bool:
    """Whether a token for ``resource`` is one for this server: the same host, and a path above it."""
    if _origin(resource) != _origin(url):
        return False
    above, path = urlsplit(resource).path.rstrip("/"), urlsplit(url).path.rstrip("/")
    return path == above or path.startswith(f"{above}/")
