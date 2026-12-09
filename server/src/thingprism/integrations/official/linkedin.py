"""LinkedIn: posts on the member's own feed through the Posts API, pictures through the Images API.

Post text uses LinkedIn's "little text" format, where a few characters are reserved and have to be
escaped; hashtags are written as hashtag templates.
"""

import re
from typing import ClassVar

from .base import App, Connector, Credential, Grant, Post, Receipt, Rejected, Submitting, Tokens, expires_in

VERSION = "202505"
HEADERS = {"LinkedIn-Version": VERSION, "X-Restli-Protocol-Version": "2.0.0"}
_RESERVED = re.compile(r"([\\|{}@\[\]()<>#*_~])")


def little_text(text: str) -> str:
    return _RESERVED.sub(r"\\\1", text)


class LinkedIn(Connector):
    id = "linkedin"
    name = "LinkedIn"
    hosts: ClassVar[dict[str, str]] = {"auth": "https://www.linkedin.com", "api": "https://api.linkedin.com"}
    scopes = ("openid", "profile", "w_member_social")
    console = "https://www.linkedin.com/developers/apps"

    def authorize_url(self, app: App, redirect_uri: str, state: str, challenge: str) -> str:
        return self.http.url(
            "auth",
            "/oauth/v2/authorization",
            {
                "response_type": "code",
                "client_id": app.client_id,
                "redirect_uri": redirect_uri,
                "state": state,
                "scope": " ".join(self.scopes),
            },
        )

    def _token(self, app: App, form: dict[str, str]) -> Tokens:
        data = self.http.json(
            "POST",
            self.http.url("auth", "/oauth/v2/accessToken"),
            data={**form, "client_id": app.client_id, "client_secret": app.client_secret},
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
        me = self.http.json("GET", self.http.url("api", "/v2/userinfo"), token=tokens.access)
        return Grant(tokens=tokens, uid=str(me["sub"]), name=str(me.get("name") or me["sub"]))

    def refresh(self, app: App | None, cred: Credential) -> Tokens | None:
        if app is None or not cred.tokens.refresh:
            return None
        tokens = self._token(app, {"grant_type": "refresh_token", "refresh_token": cred.tokens.refresh})
        tokens.refresh = tokens.refresh or cred.tokens.refresh
        return tokens

    def publish(self, app: App | None, cred: Credential, post: Post, submitting: Submitting) -> Receipt:
        if post.video is not None:
            raise Rejected("LinkedIn 目前只支持文字和图片")
        if len(post.images) > 20:
            raise Rejected("LinkedIn 每条最多 20 张图片")
        token = cred.tokens.access
        author = f"urn:li:person:{cred.uid}"
        images = []
        for image in post.images:
            data = self.http.json(
                "POST",
                self.http.url("api", "/rest/images", {"action": "initializeUpload"}),
                token=token,
                headers=HEADERS,
                json={"initializeUploadRequest": {"owner": author}},
            )["value"]
            self.http.call(
                "PUT",
                data["uploadUrl"],
                token=token,
                content=image.read(),
                headers={"Content-Type": image.media_type},
            )
            images.append(str(data["image"]))
        parts = [little_text(p.strip()) for p in (post.title, post.text) if p.strip()]
        if post.tags:
            parts.append(" ".join(f"{{hashtag|\\#|{little_text(t)}}}" for t in post.tags))
        payload: dict[str, object] = {
            "author": author,
            "commentary": "\n\n".join(parts),
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        if len(images) == 1:
            payload["content"] = {"media": {"id": images[0]}}
        elif images:
            payload["content"] = {"multiImage": {"images": [{"id": i} for i in images]}}
        submitting()
        response = self.http.call(
            "POST",
            self.http.url("api", "/rest/posts"),
            token=token,
            headers=HEADERS,
            json=payload,
            submit=True,
        )
        urn = response.headers.get("x-restli-id") or response.headers.get("x-linkedin-id") or ""
        return Receipt(post_id=urn, url=f"https://www.linkedin.com/feed/update/{urn}/" if urn else None)
