"""TikTok Content Posting API: photo posts pulled from links, videos uploaded as a file.

Posting is asynchronous: after the request the platform downloads and processes the media, and a
status endpoint says how it ended. Apps that TikTok has not audited may only post privately
(``SELF_ONLY``); the privacy level is chosen from what the creator's account allows.
"""

from typing import Any, ClassVar

from .base import (
    App,
    AuthExpired,
    Connector,
    Credential,
    Failed,
    Grant,
    Post,
    Receipt,
    Rejected,
    Submitting,
    Tokens,
    Unknown,
    body,
    expires_in,
)

CHUNK = 10 * 1024 * 1024
SINGLE = 64 * 1024 * 1024


class TikTok(Connector):
    id = "tiktok"
    name = "TikTok"
    hosts: ClassVar[dict[str, str]] = {"auth": "https://www.tiktok.com", "api": "https://open.tiktokapis.com"}
    scopes = ("user.info.basic", "video.publish", "video.upload")
    console = "https://developers.tiktok.com/apps"
    pulls_media = True

    def authorize_url(self, app: App, redirect_uri: str, state: str, challenge: str) -> str:
        return self.http.url(
            "auth",
            "/v2/auth/authorize/",
            {
                "client_key": app.client_id,
                "response_type": "code",
                "scope": ",".join(self.scopes),
                "redirect_uri": redirect_uri,
                "state": state,
            },
        )

    def _token(self, app: App, form: dict[str, str]) -> dict[str, Any]:
        data = self.http.json(
            "POST",
            self.http.url("api", "/v2/oauth/token/"),
            data={**form, "client_key": app.client_id, "client_secret": app.client_secret},
        )
        if "access_token" not in data:
            message = data.get("error_description") or data.get("error") or "授权失败"
            if form.get("grant_type") == "refresh_token":
                raise AuthExpired(f"TikTok 的授权已失效，请重新授权（{message}）")
            raise Rejected(f"TikTok 拒绝了授权：{message}")
        return data

    def _api(
        self, path: str, token: str, payload: dict[str, Any] | None = None, *, submit: bool = False
    ) -> Any:
        data = self.http.json(
            "POST", self.http.url("api", path), token=token, json=payload or {}, submit=submit
        )
        error = data.get("error") or {}
        code = error.get("code", "ok")
        if code != "ok":
            message = error.get("message") or code
            if code in ("access_token_invalid", "scope_not_authorized"):
                raise AuthExpired(f"TikTok 的授权已失效，请重新授权（{message}）")
            raise Rejected(f"TikTok 拒绝了请求：{message}")
        return data.get("data") or {}

    def exchange(self, app: App, code: str, redirect_uri: str, verifier: str) -> Grant:
        data = self._token(
            app, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
        )
        token = data["access_token"]
        user = self.http.json(
            "GET",
            self.http.url("api", "/v2/user/info/", {"fields": "open_id,display_name"}),
            token=token,
        )
        info = (user.get("data") or {}).get("user") or {}
        uid = str(info.get("open_id") or data.get("open_id"))
        return Grant(
            tokens=Tokens(
                access=token, refresh=data.get("refresh_token"), expires_at=expires_in(data.get("expires_in"))
            ),
            uid=uid,
            name=str(info.get("display_name") or uid),
        )

    def refresh(self, app: App | None, cred: Credential) -> Tokens | None:
        if app is None or not cred.tokens.refresh:
            return None
        data = self._token(app, {"grant_type": "refresh_token", "refresh_token": cred.tokens.refresh})
        return Tokens(
            access=data["access_token"],
            refresh=data.get("refresh_token") or cred.tokens.refresh,
            expires_at=expires_in(data.get("expires_in")),
        )

    def _privacy(self, token: str, post: Post) -> str:
        info = self._api("/v2/post/publish/creator_info/query/", token)
        allowed = list(info.get("privacy_level_options") or ["SELF_ONLY"])
        wanted = "SELF_ONLY" if post.options.get("visibility") == "private" else "PUBLIC_TO_EVERYONE"
        return wanted if wanted in allowed else allowed[0]

    def publish(self, app: App | None, cred: Credential, post: Post, submitting: Submitting) -> Receipt:
        token = cred.tokens.access
        privacy = self._privacy(token, post)
        caption = body(post, title=True)
        if post.video is not None:
            video = post.video
            size = video.size
            chunk = size if size <= SINGLE else CHUNK
            count = max(1, size // chunk)
            submitting()
            data = self._api(
                "/v2/post/publish/video/init/",
                token,
                {
                    "post_info": {"title": caption[:2200], "privacy_level": privacy},
                    "source_info": {
                        "source": "FILE_UPLOAD",
                        "video_size": size,
                        "chunk_size": chunk,
                        "total_chunk_count": count,
                    },
                },
                submit=True,
            )
            publish_id = str(data["publish_id"])
            with video.open() as f:
                for i in range(count):
                    start = i * chunk
                    piece = f.read() if i == count - 1 else f.read(chunk)
                    end = start + len(piece) - 1
                    self.http.call(
                        "PUT",
                        data["upload_url"],
                        content=piece,
                        headers={
                            "Content-Type": video.media_type,
                            "Content-Range": f"bytes {start}-{end}/{size}",
                        },
                        submit=True,
                    )
        else:
            if not post.images:
                raise Rejected("TikTok 图文至少需要 1 张图片")
            if len(post.images) > 35:
                raise Rejected("TikTok 图文最多 35 张图片")
            urls = self.need_urls(post.images)
            submitting()
            data = self._api(
                "/v2/post/publish/content/init/",
                token,
                {
                    "post_info": {
                        "title": post.title.strip()[:90],
                        "description": body(post, title=False)[:4000],
                        "privacy_level": privacy,
                        "auto_add_music": True,
                    },
                    "source_info": {"source": "PULL_FROM_URL", "photo_cover_index": 0, "photo_images": urls},
                    "post_mode": "DIRECT_POST",
                    "media_type": "PHOTO",
                },
                submit=True,
            )
            publish_id = str(data["publish_id"])
        return self._outcome(token, publish_id, privacy)

    def _outcome(self, token: str, publish_id: str, privacy: str) -> Receipt:
        for _ in range(45):
            try:
                data = self._api(
                    "/v2/post/publish/status/fetch/", token, {"publish_id": publish_id}, submit=True
                )
            except AuthExpired as exc:
                # TikTok already took the post; only the status check was refused.
                raise Unknown(f"已提交到 TikTok，但查询结果失败：{exc.message}") from None
            status = data.get("status")
            if status == "PUBLISH_COMPLETE":
                ids = data.get("publicaly_available_post_id") or []
                post_id = str(ids[0]) if ids else publish_id
                url = f"https://www.tiktok.com/video/{ids[0]}" if ids else None
                return Receipt(post_id=post_id, url=url)
            if status == "FAILED":
                raise Failed(f"TikTok 处理失败：{data.get('fail_reason') or '未知原因'}")
            self.http.sleep(2)
        note = "（应用未通过 TikTok 审核时只能仅自己可见）" if privacy == "SELF_ONLY" else ""
        raise Unknown(f"已提交到 TikTok，平台仍在处理{note}")
