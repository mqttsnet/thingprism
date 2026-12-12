"""Bluesky (AT Protocol): signs in with an app password, uploads blobs, creates a post record.

No developer app is needed. Hashtags become tag facets, addressed by UTF-8 byte offsets. Post
metrics come from the public AppView (``app.bsky.feed.getPosts``), which needs no sign-in: likes,
replies (comments), reposts plus quotes (shares) and bookmarks (saves) where it reports them.
Bluesky has no view counts.
"""

from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from .base import (
    App,
    AuthExpired,
    Connector,
    Counts,
    Credential,
    Grant,
    Post,
    Receipt,
    Rejected,
    Submitting,
    Tokens,
    count,
)

MAX_IMAGE = 976_560
LIMIT = 300


def _tokens(data: dict[str, Any]) -> Tokens:
    # Access tokens last about two hours; refresh a little before.
    return Tokens(
        access=data["accessJwt"],
        refresh=data.get("refreshJwt"),
        expires_at=datetime.now(UTC) + timedelta(minutes=100),
    )


def compose(post: Post) -> tuple[str, list[dict[str, Any]]]:
    parts = [p.strip() for p in (post.title, post.text) if p.strip()]
    text = "\n\n".join(parts)
    facets: list[dict[str, Any]] = []
    if post.tags:
        text += "\n\n" if text else ""
        for i, tag in enumerate(post.tags):
            clean = tag.replace(" ", "")
            if i:
                text += " "
            start = len(text.encode())
            text += f"#{clean}"
            facets.append(
                {
                    "index": {"byteStart": start, "byteEnd": len(text.encode())},
                    "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": clean}],
                }
            )
    return text, facets


class Bluesky(Connector):
    id = "bluesky"
    name = "Bluesky"
    auth = "password"
    hosts: ClassVar[dict[str, str]] = {"pds": "https://bsky.social", "appview": "https://public.api.bsky.app"}
    console = "https://bsky.app/settings/app-passwords"
    metrics_read = ("likes", "comments", "shares", "saves")
    metrics_need_auth = False
    metrics_batch = 25

    def login(self, identifier: str, password: str) -> Grant:
        try:
            data = self.http.json(
                "POST",
                self.http.url("pds", "/xrpc/com.atproto.server.createSession"),
                json={"identifier": identifier.strip().lstrip("@"), "password": password},
            )
        except (AuthExpired, Rejected):
            raise Rejected("登录 Bluesky 失败：请检查账号和应用密码") from None
        handle = str(data["handle"])
        return Grant(tokens=_tokens(data), uid=str(data["did"]), name=f"@{handle}", extra={"handle": handle})

    def refresh(self, app: App | None, cred: Credential) -> Tokens | None:
        if not cred.tokens.refresh:
            return None
        try:
            data = self.http.json(
                "POST",
                self.http.url("pds", "/xrpc/com.atproto.server.refreshSession"),
                token=cred.tokens.refresh,
            )
        except Rejected as exc:
            raise AuthExpired(f"Bluesky 的登录已过期，请重新连接（{exc.message}）") from None
        return _tokens(data)

    def publish(self, app: App | None, cred: Credential, post: Post, submitting: Submitting) -> Receipt:
        if post.video is not None:
            raise Rejected("Bluesky 目前只支持文字和图片")
        if len(post.images) > 4:
            raise Rejected("Bluesky 每条最多 4 张图片")
        text, facets = compose(post)
        if len(text) > LIMIT:
            raise Rejected(f"正文超过 Bluesky 的 {LIMIT} 字上限")
        too_big = [m.name for m in post.images if m.size > MAX_IMAGE]
        if too_big:
            raise Rejected(f"Bluesky 每张图片不能超过 976 KB：{', '.join(too_big)}")
        token = cred.tokens.access
        blobs = []
        for image in post.images:
            data = self.http.json(
                "POST",
                self.http.url("pds", "/xrpc/com.atproto.repo.uploadBlob"),
                token=token,
                content=image.read(),
                headers={"Content-Type": image.media_type},
            )
            blobs.append(data["blob"])
        record: dict[str, Any] = {
            "$type": "app.bsky.feed.post",
            "text": text,
            "createdAt": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        }
        if facets:
            record["facets"] = facets
        if blobs:
            record["embed"] = {
                "$type": "app.bsky.embed.images",
                "images": [{"alt": "", "image": b} for b in blobs],
            }
        submitting()
        data = self.http.json(
            "POST",
            self.http.url("pds", "/xrpc/com.atproto.repo.createRecord"),
            token=token,
            json={"repo": cred.uid, "collection": "app.bsky.feed.post", "record": record},
            submit=True,
        )
        uri = str(data["uri"])
        handle = cred.extra.get("handle") or cred.uid
        return Receipt(post_id=uri, url=f"https://bsky.app/profile/{handle}/post/{uri.rsplit('/', 1)[-1]}")

    def metrics(self, app: App | None, cred: Credential | None, post_ids: list[str]) -> dict[str, Counts]:
        uris = [p for p in post_ids if p.startswith("at://")][: self.metrics_batch]
        if not uris:
            return {}
        data = self.http.json(
            "GET", self.http.url("appview", "/xrpc/app.bsky.feed.getPosts", [("uris", u) for u in uris])
        )
        out: dict[str, Counts] = {}
        for post in data.get("posts") or []:
            reposts, quotes = count(post.get("repostCount")), count(post.get("quoteCount"))
            out[str(post.get("uri"))] = {
                "views": None,
                "likes": count(post.get("likeCount")),
                "comments": count(post.get("replyCount")),
                "shares": None if reposts is None else reposts + (quotes or 0),
                "saves": count(post.get("bookmarkCount")),
            }
        return out
