"""X: OAuth 2.0 with PKCE, pictures through the v2 media upload, then one post."""

import unicodedata
from typing import ClassVar

from .base import (
    App,
    Connector,
    Credential,
    Grant,
    Post,
    Receipt,
    Rejected,
    Submitting,
    Tokens,
    body,
    expires_in,
)

LIMIT = 280


def weighted_length(text: str) -> int:
    """X counts CJK and other wide characters twice (its 280 limit is "weighted")."""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)


class X(Connector):
    id = "x"
    name = "X"
    hosts: ClassVar[dict[str, str]] = {"auth": "https://x.com", "api": "https://api.x.com"}
    scopes = ("tweet.read", "tweet.write", "users.read", "media.write", "offline.access")
    console = "https://developer.x.com/en/portal/dashboard"
    pkce = True

    def authorize_url(self, app: App, redirect_uri: str, state: str, challenge: str) -> str:
        return self.http.url(
            "auth",
            "/i/oauth2/authorize",
            {
                "response_type": "code",
                "client_id": app.client_id,
                "redirect_uri": redirect_uri,
                "scope": " ".join(self.scopes),
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            },
        )

    def _token(self, app: App, form: dict[str, str]) -> Tokens:
        data = self.http.json(
            "POST",
            self.http.url("api", "/2/oauth2/token"),
            data={**form, "client_id": app.client_id},
            auth=(app.client_id, app.client_secret),
        )
        return Tokens(
            access=data["access_token"],
            refresh=data.get("refresh_token"),
            expires_at=expires_in(data.get("expires_in")),
        )

    def exchange(self, app: App, code: str, redirect_uri: str, verifier: str) -> Grant:
        tokens = self._token(
            app,
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": verifier,
            },
        )
        me = self.http.json("GET", self.http.url("api", "/2/users/me"), token=tokens.access)["data"]
        return Grant(
            tokens=tokens, uid=str(me["id"]), name=f"@{me['username']}", extra={"username": me["username"]}
        )

    def refresh(self, app: App | None, cred: Credential) -> Tokens | None:
        if app is None or not cred.tokens.refresh:
            return None
        tokens = self._token(app, {"grant_type": "refresh_token", "refresh_token": cred.tokens.refresh})
        tokens.refresh = tokens.refresh or cred.tokens.refresh
        return tokens

    def publish(self, app: App | None, cred: Credential, post: Post, submitting: Submitting) -> Receipt:
        if post.video is not None:
            raise Rejected("X 目前只支持文字和图片")
        if len(post.images) > 4:
            raise Rejected("X 每条最多 4 张图片")
        text = body(post, title=True)
        if weighted_length(text) > LIMIT:
            raise Rejected(f"正文超过 X 的 {LIMIT} 字符上限（中文按 2 个字符计）")
        token = cred.tokens.access
        media_ids = []
        for image in post.images:
            data = self.http.json(
                "POST",
                self.http.url("api", "/2/media/upload"),
                token=token,
                data={"media_category": "tweet_image"},
                files={"media": (image.name, image.read(), image.media_type)},
            )
            inner = data.get("data") or data
            media_ids.append(str(inner.get("id") or inner.get("media_id_string")))
        payload: dict[str, object] = {"text": text}
        if media_ids:
            payload["media"] = {"media_ids": media_ids}
        submitting()
        data = self.http.json(
            "POST", self.http.url("api", "/2/tweets"), token=token, json=payload, submit=True
        )
        post_id = str(data["data"]["id"])
        username = cred.extra.get("username") or "i"
        return Receipt(post_id=post_id, url=f"https://x.com/{username}/status/{post_id}")
