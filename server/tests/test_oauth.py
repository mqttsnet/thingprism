"""Signing in with Google and GitHub, and binding those accounts, against scripted providers."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import text, update

from thingprism.core.config import Settings
from thingprism.integrations.oauth import (
    OAuthClient,
    OAuthError,
    OAuthProvider,
    authorize_url,
    code_challenge,
    fetch_profile,
)
from thingprism.integrations.web import Outbound
from thingprism.modules.identity.models import User

from .conftest import OWNER, SECRET_KEY, add_member, login_as, use_csrf

GOOGLE = OAuthClient(OAuthProvider.GOOGLE, "google-client", "google-secret")
GITHUB = OAuthClient(OAuthProvider.GITHUB, "github-client", "github-secret")
CALLBACK = "http://testserver/api/auth/oauth/{}/callback"


@dataclass
class Account:
    """What a provider knows about the person who approves the sign-in."""

    subject: str
    emails: list[tuple[str, bool]] = field(default_factory=list)
    """(address, verified); the first one is primary."""
    name: str = "Someone"
    login: str = "someone"


@dataclass
class FakeProviders:
    """Google and GitHub. ``approve`` plays the provider's consent page and hands out a code."""

    accounts: dict[str, Account] = field(default_factory=dict)
    grants: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    """code -> (PKCE challenge, redirect_uri, client_id)"""
    token_requests: list[dict[str, str]] = field(default_factory=list)
    down: bool = False

    def approve(self, url: str, account: Account, code: str) -> str:
        """Remember the code for ``account`` and return the ``state`` to send back."""
        query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert query["code_challenge_method"] == "S256"
        self.accounts[code] = account
        self.grants[code] = (query["code_challenge"], query["redirect_uri"], query["client_id"])
        return query["state"]

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if self.down:
            raise httpx2.ConnectError("connection refused", request=request)
        host, path = request.url.host, request.url.path
        if request.method == "POST" and (host, path) in {
            ("oauth2.googleapis.com", "/token"),
            ("github.com", "/login/oauth/access_token"),
            ("github.example.com", "/login/oauth/access_token"),
        }:
            return self._token(request, github=host != "oauth2.googleapis.com")
        account = self._bearer(request)
        if account is None:
            return httpx2.Response(401, json={"message": "Bad credentials"})
        primary = account.emails[0] if account.emails else (None, False)
        if (host, path) == ("openidconnect.googleapis.com", "/v1/userinfo"):
            return httpx2.Response(
                200,
                json={
                    "sub": account.subject,
                    "email": primary[0],
                    "email_verified": primary[1],
                    "name": account.name,
                },
            )
        if path.endswith("/user"):
            return httpx2.Response(
                200, json={"id": int(account.subject), "login": account.login, "name": None}
            )
        if path.endswith("/user/emails"):
            rows = [
                {"email": e, "verified": v, "primary": i == 0, "visibility": None}
                for i, (e, v) in enumerate(account.emails)
            ]
            return httpx2.Response(200, json=rows)
        return httpx2.Response(404, json={"message": "Not Found"})

    def _token(self, request: httpx2.Request, *, github: bool) -> httpx2.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.token_requests.append(form)
        grant = self.grants.pop(form.get("code", ""), None)
        if (
            grant is None
            or code_challenge(form.get("code_verifier", "")) != grant[0]
            or form.get("redirect_uri") != grant[1]
            or form.get("client_id") != grant[2]
        ):
            if github:  # GitHub reports a bad code with 200
                return httpx2.Response(200, json={"error": "bad_verification_code"})
            return httpx2.Response(400, json={"error": "invalid_grant"})
        return httpx2.Response(200, json={"access_token": f"at-{form['code']}", "token_type": "bearer"})

    def _bearer(self, request: httpx2.Request) -> Account | None:
        auth = request.headers.get("authorization", "")
        return self.accounts.get(auth.removeprefix("Bearer at-")) if auth.startswith("Bearer at-") else None


@pytest.fixture
def providers(app: FastAPI) -> Iterator[FakeProviders]:
    fake = FakeProviders()
    previous = app.state.outbound, app.state.oauth_clients
    app.state.outbound = Outbound(transport=httpx2.MockTransport(fake.handle))
    app.state.oauth_clients = {OAuthProvider.GOOGLE: GOOGLE, OAuthProvider.GITHUB: GITHUB}
    yield fake
    app.state.outbound, app.state.oauth_clients = previous


def logged_out(client: TestClient) -> None:
    client.cookies.clear()
    client.headers.pop("x-csrf-token", None)


def start(client: TestClient, provider: str, **body: Any) -> str:
    response = client.post(f"/api/auth/oauth/{provider}/start", json=body)
    assert response.status_code == 200, response.text
    return response.json()["url"]


def prove(client: TestClient, proven: bool = True) -> None:
    """The users here have shown that their addresses are theirs (test_who_gets_in.py)."""
    with client.app.state.session_factory.begin() as session:  # type: ignore[attr-defined]
        session.execute(update(User).values(email_proven=proven))


def sign_in(
    client: TestClient,
    fake: FakeProviders,
    provider: str,
    account: Account,
    code: str = "code-1",
    *,
    proven: bool = True,
    **body: Any,
) -> httpx2.Response:
    """Start, approve at the provider, and follow the provider's redirect back to ThingPrism."""
    prove(client, proven)
    state = fake.approve(start(client, provider, **body), account, code)
    return client.get(
        f"/api/auth/oauth/{provider}/callback", params={"code": code, "state": state}, follow_redirects=False
    )


def error_of(response: httpx2.Response) -> str | None:
    assert response.status_code == 303, response.text
    return parse_qs(urlsplit(response.headers["location"]).query).get("oauth_error", [None])[0]


def owner_on_github(*emails: tuple[str, bool], subject: str = "1001") -> Account:
    return Account(subject=subject, emails=list(emails), login="owner-gh")


# ---------------------------------------------------------------- providers and start


def test_providers_lists_only_configured(client: TestClient, app: FastAPI) -> None:
    assert client.get("/api/auth/providers").json() == []
    previous = app.state.oauth_clients
    app.state.oauth_clients = {OAuthProvider.GITHUB: GITHUB}
    try:
        assert client.get("/api/auth/providers").json() == [{"id": "github", "name": "GitHub"}]
        response = client.post("/api/auth/oauth/google/start", json={})
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "oauth_not_configured"
    finally:
        app.state.oauth_clients = previous


def test_start_sends_the_browser_to_the_provider_with_pkce(
    client: TestClient, providers: FakeProviders
) -> None:
    url = start(client, "github", redirect="/w/x/works")

    parts = urlsplit(url)
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "github.com", "/login/oauth/authorize")
    assert query["client_id"] == "github-client"
    assert query["redirect_uri"] == CALLBACK.format("github")
    assert query["scope"] == "read:user user:email"
    assert query["code_challenge_method"] == "S256"
    assert len(query["state"]) >= 32
    assert "github-secret" not in url
    cookie = next(c for c in client.cookies.jar if c.name == "tp_oauth")
    assert cookie.path == "/api/auth/oauth/"
    assert query["state"] not in (cookie.value or "")  # sealed, not readable

    google = urlsplit(start(client, "google"))
    assert (google.netloc, google.path) == ("accounts.google.com", "/o/oauth2/v2/auth")
    assert "openid email profile" in parse_qs(google.query)["scope"]


def test_public_url_sets_the_callback_address(
    client: TestClient, app: FastAPI, providers: FakeProviders
) -> None:
    previous = app.state.settings
    app.state.settings = previous.model_copy(update={"public_url": "https://tp.example.com"})
    try:
        query = parse_qs(urlsplit(start(client, "google")).query)
    finally:
        app.state.settings = previous
    assert query["redirect_uri"] == ["https://tp.example.com/api/auth/oauth/google/callback"]


# ---------------------------------------------------------------- signing in


def test_github_signs_in_the_user_with_its_verified_email(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    logged_out(client)

    response = sign_in(
        client,
        providers,
        "github",
        owner_on_github(("OWNER@example.com", True)),
        redirect="/w/abc/works?tab=1",
    )

    assert response.headers["location"] == "/w/abc/works?tab=1"
    assert client.get("/api/auth/me").json()["email"] == OWNER["email"]
    assert "tp_oauth" not in client.cookies
    identities = client.get("/api/auth/identities").json()
    assert [(i["provider"], i["label"]) for i in identities] == [("github", "owner-gh")]
    assert identities[0]["last_used_at"] is not None
    assert providers.token_requests[0]["client_secret"] == "github-secret"


def test_a_linked_account_keeps_working_after_its_email_changes(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    logged_out(client)
    sign_in(client, providers, "github", owner_on_github((OWNER["email"], True)))
    logged_out(client)

    renamed = owner_on_github(("new-address@example.org", True))
    response = sign_in(client, providers, "github", renamed, code="code-2")

    assert response.headers["location"] == "/"
    assert client.get("/api/auth/me").json()["email"] == OWNER["email"]


def test_unverified_or_unknown_addresses_do_not_sign_in(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    logged_out(client)

    unverified = sign_in(client, providers, "github", owner_on_github((OWNER["email"], False)), code="a")
    assert error_of(unverified) == "no_verified_email"

    stranger = owner_on_github(("stranger@example.org", True), subject="2002")
    unknown = sign_in(client, providers, "github", stranger, code="b", redirect="/w/abc")
    assert error_of(unknown) == "no_account"
    assert unknown.headers["location"].startswith("/login?")
    assert parse_qs(urlsplit(unknown.headers["location"]).query)["redirect"] == ["/w/abc"]

    assert client.get("/api/auth/me").status_code == 401
    with client.app.state.engine.connect() as conn:  # type: ignore[attr-defined]
        assert conn.execute(text("SELECT count(*) FROM user_identities")).scalar() == 0


def test_a_secondary_verified_address_also_matches(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    logged_out(client)
    account = owner_on_github(("personal@example.org", True), (OWNER["email"], True))

    response = sign_in(client, providers, "github", account)

    assert error_of(response) is None
    assert client.get("/api/auth/me").json()["email"] == OWNER["email"]


def test_google_needs_a_verified_address(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    logged_out(client)
    unverified = Account(subject="g-1", emails=[(OWNER["email"], False)])
    assert error_of(sign_in(client, providers, "google", unverified, code="a")) == "no_verified_email"

    verified = Account(subject="g-1", emails=[(OWNER["email"], True)])
    assert error_of(sign_in(client, providers, "google", verified, code="b")) is None
    assert client.get("/api/auth/me").json()["email"] == OWNER["email"]
    use_csrf(client)
    assert client.get("/api/auth/identities").json()[0]["label"] == OWNER["email"]


def test_a_disabled_user_cannot_sign_in(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    logged_out(client)
    with client.app.state.engine.begin() as conn:  # type: ignore[attr-defined]
        conn.execute(text("UPDATE users SET status = 'disabled'"))

    response = sign_in(client, providers, "github", owner_on_github((OWNER["email"], True)))

    assert error_of(response) == "account_disabled"
    with client.app.state.engine.connect() as conn:  # type: ignore[attr-defined]
        assert conn.execute(text("SELECT count(*) FROM user_identities")).scalar() == 0


def test_a_second_account_of_the_same_provider_is_refused(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    logged_out(client)
    sign_in(client, providers, "github", owner_on_github((OWNER["email"], True), subject="1001"), code="a")
    logged_out(client)

    other = owner_on_github((OWNER["email"], True), subject="1002")
    assert error_of(sign_in(client, providers, "github", other, code="b")) == "other_account_linked"


# ---------------------------------------------------------------- the callback's own checks


def test_the_callback_needs_the_state_from_this_browser(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    logged_out(client)
    prove(client)
    account = owner_on_github((OWNER["email"], True))
    callback = "/api/auth/oauth/github/callback"

    def attempt(code: str) -> str:
        return providers.approve(start(client, "github"), account, code)

    attempt("code-1")
    forged = client.get(callback, params={"code": "code-1", "state": "forged"}, follow_redirects=False)
    assert error_of(forged) == "expired"

    state = attempt("code-2")
    other_browser = TestClient(client.app)
    stolen = other_browser.get(callback, params={"code": "code-2", "state": state}, follow_redirects=False)
    assert error_of(stolen) == "expired"

    state = attempt("code-3")
    wrong_provider = client.get(
        "/api/auth/oauth/google/callback", params={"code": "code-3", "state": state}, follow_redirects=False
    )
    assert error_of(wrong_provider) == "expired"
    assert providers.token_requests == []
    assert client.get("/api/auth/me").status_code == 401

    state = attempt("code-4")
    assert (
        error_of(client.get(callback, params={"code": "code-4", "state": state}, follow_redirects=False))
        is None
    )
    replay = client.get(callback, params={"code": "code-4", "state": state}, follow_redirects=False)
    assert error_of(replay) == "expired"


def test_provider_errors_are_reported(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    logged_out(client)
    callback = "/api/auth/oauth/github/callback"

    state = parse_qs(urlsplit(start(client, "github")).query)["state"][0]
    denied = client.get(callback, params={"error": "access_denied", "state": state}, follow_redirects=False)
    assert error_of(denied) == "cancelled"

    state = parse_qs(urlsplit(start(client, "github")).query)["state"][0]
    bad_code = client.get(callback, params={"code": "never-issued", "state": state}, follow_redirects=False)
    assert error_of(bad_code) == "provider_failed"

    providers.down = True
    assert (
        error_of(sign_in(client, providers, "github", owner_on_github((OWNER["email"], True))))
        == "unavailable"
    )
    assert client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize(
    "redirect",
    ["//evil.example/x", "https://evil.example/", "/\\evil.example", "javascript:alert(1)", "w/abc"],
)
def test_the_redirect_stays_on_this_site(
    client: TestClient, owner: dict[str, str], providers: FakeProviders, redirect: str
) -> None:
    logged_out(client)

    response = sign_in(
        client, providers, "github", owner_on_github((OWNER["email"], True)), redirect=redirect
    )

    assert response.headers["location"] == "/"


# ---------------------------------------------------------------- binding accounts


def test_bind_and_unbind_an_account(
    client: TestClient, app: FastAPI, workspace_id: str, providers: FakeProviders
) -> None:
    account_page = f"/w/{workspace_id}/account"
    different_email = Account(subject="3003", emails=[("me@personal.example", True)], login="owner-alt")

    response = sign_in(client, providers, "github", different_email, link=True, redirect=account_page)

    assert response.headers["location"] == f"{account_page}?oauth_linked=github"
    use_csrf(client)
    assert [i["label"] for i in client.get("/api/auth/identities").json()] == ["owner-alt"]

    # Now it signs in as the owner, though its address is not the owner's.
    logged_out(client)
    assert error_of(sign_in(client, providers, "github", different_email, code="again")) is None
    assert client.get("/api/auth/me").json()["email"] == OWNER["email"]

    # Another user cannot bind the same account.
    add_member(app, workspace_id, "editor@example.com", "member")
    login_as(client, "editor@example.com")
    taken = sign_in(client, providers, "github", different_email, code="c", link=True, redirect=account_page)
    assert taken.headers["location"] == f"{account_page}?oauth_error=identity_taken"
    assert client.get("/api/auth/identities").json() == []

    # The owner unbinds it; the password still works.
    login_as_owner(client)
    assert client.delete("/api/auth/identities/github").status_code == 204
    assert client.get("/api/auth/identities").json() == []
    missing = client.delete("/api/auth/identities/github")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "identity_not_found"
    logged_out(client)
    assert error_of(sign_in(client, providers, "github", different_email, code="d")) == "no_account"


def test_binding_needs_the_same_signed_in_user(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    logged_out(client)
    response = client.post("/api/auth/oauth/github/start", json={"link": True})
    assert response.status_code == 401

    login_as_owner(client)
    account = Account(subject="4004", emails=[("x@personal.example", True)])
    state = providers.approve(start(client, "github", link=True, redirect="/w/a/account"), account, "code-1")
    client.post("/api/auth/logout")
    callback = client.get(
        "/api/auth/oauth/github/callback", params={"code": "code-1", "state": state}, follow_redirects=False
    )
    assert callback.headers["location"] == "/w/a/account?oauth_error=expired"
    assert providers.token_requests == []


def login_as_owner(client: TestClient) -> None:
    client.cookies.clear()
    response = client.post("/api/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    assert response.status_code == 200, response.text
    use_csrf(client)


# ---------------------------------------------------------------- integration and settings


def test_github_enterprise_addresses() -> None:
    client = OAuthClient(OAuthProvider.GITHUB, "id", "secret", base_url="https://github.example.com")
    url = urlsplit(authorize_url(client, redirect_uri="https://tp/cb", state="s", verifier="v" * 64))
    assert (url.netloc, url.path) == ("github.example.com", "/login/oauth/authorize")

    fake = FakeProviders()
    fake.grants["c"] = (code_challenge("v" * 64), "https://tp/cb", "id")
    fake.accounts["c"] = Account(subject="7", emails=[("a@example.com", True)], login="a")
    seen: list[str] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(f"{request.url.host}{request.url.path}")
        return fake.handle(request)

    profile = fetch_profile(
        client,
        code="c",
        verifier="v" * 64,
        redirect_uri="https://tp/cb",
        transport=httpx2.MockTransport(handle),
    )
    assert profile.subject == "7" and profile.emails == ("a@example.com",) and profile.label == "a"
    assert seen == [
        "github.example.com/login/oauth/access_token",
        "github.example.com/api/v3/user",
        "github.example.com/api/v3/user/emails",
    ]


def test_github_without_email_permission_has_no_addresses() -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/login/oauth/access_token":
            return httpx2.Response(200, json={"access_token": "t"})
        if request.url.path == "/user":
            return httpx2.Response(200, json={"id": 9, "login": "app-user", "name": "App User"})
        return httpx2.Response(403, json={"message": "Resource not accessible by integration"})

    profile = fetch_profile(
        GITHUB, code="c", verifier="v", redirect_uri="x", transport=httpx2.MockTransport(handle)
    )
    assert (profile.emails, profile.name) == ((), "App User")

    def broken(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, text="<html>")

    with pytest.raises(OAuthError) as caught:
        fetch_profile(
            GITHUB, code="c", verifier="v", redirect_uri="x", transport=httpx2.MockTransport(broken)
        )
    assert caught.value.code == "provider_failed"


def test_settings_need_both_halves_of_a_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base: dict[str, Any] = {"data_dir": tmp_path, "secret_key": SecretStr(SECRET_KEY)}
    with pytest.raises(ValidationError, match="THINGPRISM_GITHUB_CLIENT_SECRET"):
        Settings(**base, github_client_id="id")
    with pytest.raises(ValidationError, match="http"):
        Settings(**base, public_url="tp.example.com")

    # Compose passes unset variables as empty strings.
    for name, value in {
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "GITHUB_CLIENT_ID": "id",
        "GITHUB_CLIENT_SECRET": "secret",
        "GITHUB_URL": "https://github.example.com/",
        "PUBLIC_URL": "https://tp.example.com/",
    }.items():
        monkeypatch.setenv(f"THINGPRISM_{name}", value)
    settings = Settings(**base)
    assert settings.google_client_id is None and settings.google_client_secret is None
    assert settings.github_url == "https://github.example.com"
    assert settings.public_url == "https://tp.example.com"


# ---------------------------------------------------------------- two-step sign-in


def test_two_step_sign_in_also_applies_to_github(
    client: TestClient, owner: dict[str, str], providers: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    from thingprism.core import totp

    step = totp.step_at()
    monkeypatch.setattr(totp, "step_at", lambda _now=None: step)
    secret = client.post("/api/auth/mfa/totp", json={"password": OWNER["password"]}).json()["secret"]
    client.post("/api/auth/mfa/totp/confirm", json={"code": totp.code_at(secret, step)})
    logged_out(client)

    response = sign_in(
        client, providers, "github", owner_on_github(("owner@example.com", True)), redirect="/w/x"
    )

    # No session yet: the login page asks for the code, then opens the page the sign-in started from.
    assert response.headers["location"] == "/login?mfa=1&redirect=%2Fw%2Fx"
    assert "tp_session" not in client.cookies
    assert "tp_oauth" not in client.cookies
    assert client.get("/api/auth/me").status_code == 401
    finished = client.post("/api/auth/login/mfa", json={"code": totp.code_at(secret, step + 1)})
    assert finished.status_code == 200
    use_csrf(client)
    devices = client.get("/api/auth/sessions").json()
    assert [(d["method"], d["mfa"]) for d in devices if d["current"]] == [("github", True)]

    # Starting from the home page, the login page is told nothing more.
    logged_out(client)
    plain = sign_in(client, providers, "github", owner_on_github(("owner@example.com", True)), code="code-2")
    assert plain.headers["location"] == "/login?mfa=1"


def test_linking_and_unlinking_are_recorded(
    client: TestClient, owner: dict[str, str], providers: FakeProviders
) -> None:
    sign_in(
        client, providers, "github", owner_on_github(("x@personal.example", True)), link=True, redirect="/"
    )
    use_csrf(client)
    client.delete("/api/auth/identities/github")
    logged_out(client)
    sign_in(client, providers, "github", owner_on_github(("owner@example.com", True)), code="code-2")
    use_csrf(client)

    events = client.get("/api/admin/security-events", params={"group": "auth"}).json()["items"]
    recorded = [(e["action"], e["details"]) for e in reversed(events)]
    assert recorded[1:] == [
        ("auth.identity_linked", {"provider": "github", "label": "owner-gh"}),
        ("auth.identity_unlinked", {"provider": "github", "label": "owner-gh"}),
        ("auth.identity_linked", {"provider": "github", "label": "owner-gh", "matched_email": True}),
        ("auth.login", {"method": "github", "mfa": "none"}),
    ]
