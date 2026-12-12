"""YouTube Data API: a resumable video upload with the title, description and tags, and the
views, likes and comments of uploaded videos (``videos.list``, statistics).

Videos uploaded by an API project that Google has not verified are kept private by YouTube. Shares
and watch time are in the YouTube Analytics API, which needs another scope; they are not read.
"""

import contextlib
from typing import ClassVar

from .base import (
    App,
    AuthExpired,
    Connector,
    Counts,
    Credential,
    Grant,
    OfficialError,
    Post,
    Receipt,
    Rejected,
    Submitting,
    Tokens,
    Unknown,
    body,
    count,
    expires_in,
)

PRIVACY = {"public": "public", "private": "private", "default": "public"}


class YouTube(Connector):
    id = "youtube"
    name = "YouTube"
    hosts: ClassVar[dict[str, str]] = {
        "auth": "https://accounts.google.com",
        "token": "https://oauth2.googleapis.com",
        "api": "https://www.googleapis.com",
    }
    scopes = (
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
    )
    console = "https://console.cloud.google.com/apis/credentials"
    metrics_read = ("views", "likes", "comments")

    def authorize_url(self, app: App, redirect_uri: str, state: str, challenge: str) -> str:
        return self.http.url(
            "auth",
            "/o/oauth2/v2/auth",
            {
                "client_id": app.client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": " ".join(self.scopes),
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
                "state": state,
            },
        )

    def _token(self, app: App, form: dict[str, str]) -> Tokens:
        data = self.http.json(
            "POST",
            self.http.url("token", "/token"),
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
        data = self.http.json(
            "GET",
            self.http.url("api", "/youtube/v3/channels", {"part": "snippet", "mine": "true"}),
            token=tokens.access,
        )
        items = data.get("items") or []
        if not items:
            raise Rejected("这个 Google 账号还没有 YouTube 频道，请先在 YouTube 创建频道")
        channel = items[0]
        return Grant(tokens=tokens, uid=str(channel["id"]), name=str(channel["snippet"]["title"]))

    def refresh(self, app: App | None, cred: Credential) -> Tokens | None:
        if app is None or not cred.tokens.refresh:
            return None
        tokens = self._token(app, {"grant_type": "refresh_token", "refresh_token": cred.tokens.refresh})
        tokens.refresh = tokens.refresh or cred.tokens.refresh
        return tokens

    def publish(self, app: App | None, cred: Credential, post: Post, submitting: Submitting) -> Receipt:
        video = post.video
        if video is None:
            raise Rejected("YouTube 只能发布视频")
        token = cred.tokens.access
        title = (post.title.strip() or post.text.strip().split("\n")[0])[:100]
        metadata = {
            "snippet": {
                "title": title or video.name,
                "description": body(post, title=False)[:5000],
                "tags": post.tags[:30],
                "categoryId": "22",
            },
            "status": {
                "privacyStatus": PRIVACY.get(str(post.options.get("visibility") or "default"), "public"),
                "selfDeclaredMadeForKids": False,
                # The video contains realistic altered or synthetic content (AI-generated).
                "containsSyntheticMedia": post.options.get("declaration") == "ai",
            },
        }
        session = self.http.call(
            "POST",
            self.http.url(
                "api", "/upload/youtube/v3/videos", {"uploadType": "resumable", "part": "snippet,status"}
            ),
            token=token,
            json=metadata,
            headers={"X-Upload-Content-Type": video.media_type, "X-Upload-Content-Length": str(video.size)},
        )
        location = session.headers.get("location")
        if not location:
            raise Unknown("YouTube 没有返回上传地址")
        submitting()
        with video.open() as f:
            data = self.http.json(
                "PUT",
                location,
                token=token,
                content=f.read(),
                headers={"Content-Type": video.media_type},
                submit=True,
            )
        video_id = str(data["id"])
        if post.cover is not None:
            # Custom thumbnails need a verified channel; the video is up either way.
            with contextlib.suppress(OfficialError):
                self.http.call(
                    "POST",
                    self.http.url("api", "/upload/youtube/v3/thumbnails/set", {"videoId": video_id}),
                    token=token,
                    content=post.cover.read(),
                    headers={"Content-Type": post.cover.media_type},
                )
        return Receipt(post_id=video_id, url=f"https://www.youtube.com/watch?v={video_id}")

    def metrics(self, app: App | None, cred: Credential | None, post_ids: list[str]) -> dict[str, Counts]:
        if cred is None:
            raise AuthExpired("YouTube 账号还没有授权")
        data = self.http.json(
            "GET",
            self.http.url(
                "api",
                "/youtube/v3/videos",
                {"part": "statistics", "id": ",".join(post_ids[: self.metrics_batch])},
            ),
            token=cred.tokens.access,
        )
        out: dict[str, Counts] = {}
        for item in data.get("items") or []:
            stats = item.get("statistics") or {}
            # A hidden like count or turned-off comments are absent: not known, rather than zero.
            out[str(item.get("id"))] = {
                "views": count(stats.get("viewCount")),
                "likes": count(stats.get("likeCount")),
                "comments": count(stats.get("commentCount")),
                "shares": None,
                "saves": None,
            }
        return out
