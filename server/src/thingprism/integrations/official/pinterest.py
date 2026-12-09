"""Pinterest API v5: one Pin on a chosen board, with one picture or a carousel of 2 to 5."""

import base64
from typing import ClassVar

from .base import (
    App,
    Connector,
    Credential,
    Grant,
    NotReady,
    Post,
    Receipt,
    Rejected,
    Submitting,
    Target,
    Tokens,
    body,
    expires_in,
)


class Pinterest(Connector):
    id = "pinterest"
    name = "Pinterest"
    hosts: ClassVar[dict[str, str]] = {
        "auth": "https://www.pinterest.com",
        "api": "https://api.pinterest.com",
    }
    scopes = ("boards:read", "pins:read", "pins:write", "user_accounts:read")
    console = "https://developers.pinterest.com/apps/"
    targets = "画板"

    def authorize_url(self, app: App, redirect_uri: str, state: str, challenge: str) -> str:
        return self.http.url(
            "auth",
            "/oauth/",
            {
                "client_id": app.client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": ",".join(self.scopes),
                "state": state,
            },
        )

    def _token(self, app: App, form: dict[str, str]) -> Tokens:
        data = self.http.json(
            "POST",
            self.http.url("api", "/v5/oauth/token"),
            data=form,
            auth=(app.client_id, app.client_secret),
        )
        return Tokens(
            access=data["access_token"],
            refresh=data.get("refresh_token"),
            expires_at=expires_in(data.get("expires_in")),
        )

    def exchange(self, app: App, code: str, redirect_uri: str, verifier: str) -> Grant:
        tokens = self._token(
            app, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
        )
        me = self.http.json("GET", self.http.url("api", "/v5/user_account"), token=tokens.access)
        boards = self.http.json(
            "GET", self.http.url("api", "/v5/boards", {"page_size": "100"}), token=tokens.access
        )
        username = str(me.get("username") or "")
        return Grant(
            tokens=tokens,
            uid=username,
            name=username,
            targets=[
                Target(id=str(b["id"]), name=str(b.get("name") or b["id"])) for b in boards.get("items", [])
            ],
        )

    def refresh(self, app: App | None, cred: Credential) -> Tokens | None:
        if app is None or not cred.tokens.refresh:
            return None
        tokens = self._token(app, {"grant_type": "refresh_token", "refresh_token": cred.tokens.refresh})
        tokens.refresh = tokens.refresh or cred.tokens.refresh
        return tokens

    def publish(self, app: App | None, cred: Credential, post: Post, submitting: Submitting) -> Receipt:
        if post.video is not None:
            raise Rejected("Pinterest 目前只支持图片 Pin")
        if not cred.target:
            raise NotReady("还没有选择发布到哪个 Pinterest 画板")
        images = post.images
        if not images:
            raise Rejected("Pin 至少需要 1 张图片")
        if len(images) > 5:
            raise Rejected("Pinterest 轮播 Pin 最多 5 张图片")

        def encoded(i: int) -> dict[str, str]:
            return {"content_type": images[i].media_type, "data": base64.b64encode(images[i].read()).decode()}

        if len(images) == 1:
            source: dict[str, object] = {"source_type": "image_base64", **encoded(0)}
        else:
            source = {
                "source_type": "multiple_image_base64",
                "items": [encoded(i) for i in range(len(images))],
            }
        payload = {
            "board_id": cred.target,
            "title": post.title.strip()[:100],
            "description": body(post, title=False)[:800],
            "media_source": source,
        }
        submitting()
        data = self.http.json(
            "POST", self.http.url("api", "/v5/pins"), token=cred.tokens.access, json=payload, submit=True
        )
        pin = str(data["id"])
        return Receipt(post_id=pin, url=f"https://www.pinterest.com/pin/{pin}/")
