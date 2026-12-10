"""Instagram, Threads and Facebook Pages (Meta's Graph APIs).

Instagram and Threads publish in two steps: create a media container from a picture link, wait
until the platform has fetched it, then publish the container. Facebook Pages take the picture
bytes as unpublished photos and attach them to one post.
"""

from typing import Any, ClassVar

from .base import (
    App,
    AuthExpired,
    Connector,
    Credential,
    Grant,
    NotReady,
    OfficialError,
    Post,
    Receipt,
    Rejected,
    Submitting,
    Target,
    Tokens,
    Unavailable,
    body,
    expires_in,
)

GRAPH = "v23.0"


def _wait(connector: Connector, url: str, token: str, field: str, done: str, error: set[str]) -> None:
    """Poll a container until the platform has fetched its media (about 30 seconds at most)."""
    for _ in range(30):
        data = connector.http.json("GET", url, params={"fields": field, "access_token": token})
        status = str(data.get(field) or "")
        if status == done:
            return
        if status in error:
            raise Rejected(f"{connector.name}处理图片失败：{data.get('status') or status}")
        connector.http.sleep(2)
    raise Unavailable(f"{connector.name}处理图片超时，稍后重试")


def _permalink(connector: Connector, path: str, token: str) -> str | None:
    """The post's public link. Publishing already succeeded, so a failure here only loses the link."""
    try:
        data = connector.http.json(
            "GET", connector.http.url("graph", path, {"fields": "permalink", "access_token": token})
        )
    except OfficialError:
        return None
    link = data.get("permalink")
    return str(link) if link else None


class Instagram(Connector):
    id = "instagram"
    name = "Instagram"
    hosts: ClassVar[dict[str, str]] = {
        "auth": "https://www.instagram.com",
        "token": "https://api.instagram.com",
        "graph": "https://graph.instagram.com",
    }
    scopes = ("instagram_business_basic", "instagram_business_content_publish")
    console = "https://developers.facebook.com/apps/"
    pulls_media = True

    def authorize_url(self, app: App, redirect_uri: str, state: str, challenge: str) -> str:
        return self.http.url(
            "auth",
            "/oauth/authorize",
            {
                "client_id": app.client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": ",".join(self.scopes),
                "state": state,
            },
        )

    def exchange(self, app: App, code: str, redirect_uri: str, verifier: str) -> Grant:
        short = self.http.json(
            "POST",
            self.http.url("token", "/oauth/access_token"),
            data={
                "client_id": app.client_id,
                "client_secret": app.client_secret,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code": code,
            },
        )
        if isinstance(short.get("data"), list) and short["data"]:
            short = short["data"][0]
        long = self.http.json(
            "GET",
            self.http.url(
                "graph",
                "/access_token",
                {
                    "grant_type": "ig_exchange_token",
                    "client_secret": app.client_secret,
                    "access_token": short["access_token"],
                },
            ),
        )
        token = long["access_token"]
        me = self.http.json(
            "GET",
            self.http.url("graph", f"/{GRAPH}/me", {"fields": "user_id,username", "access_token": token}),
        )
        uid = str(me.get("user_id") or me.get("id") or short.get("user_id"))
        return Grant(
            tokens=Tokens(access=token, expires_at=expires_in(long.get("expires_in"))),
            uid=uid,
            name=str(me.get("username") or uid),
        )

    def refresh(self, app: App | None, cred: Credential) -> Tokens | None:
        data = self.http.json(
            "GET",
            self.http.url(
                "graph",
                "/refresh_access_token",
                {"grant_type": "ig_refresh_token", "access_token": cred.tokens.access},
            ),
        )
        return Tokens(access=data["access_token"], expires_at=expires_in(data.get("expires_in")))

    def publish(self, app: App | None, cred: Credential, post: Post, submitting: Submitting) -> Receipt:
        if post.video is not None:
            raise Rejected("Instagram 目前只支持发布图片")
        if not post.images:
            raise Rejected("Instagram 帖子至少需要 1 张图片")
        token = cred.tokens.access
        urls = self.need_urls(post.images)
        caption = body(post, title=True)
        media = self.http.url("graph", f"/{GRAPH}/{cred.uid}/media")

        def container(**params: Any) -> str:
            data = self.http.json("POST", media, params={**params, "access_token": token})
            return str(data["id"])

        if len(urls) == 1:
            creation = container(image_url=urls[0], caption=caption)
        else:
            children = [container(image_url=u, is_carousel_item="true") for u in urls]
            for child in children:
                _wait(
                    self,
                    self.http.url("graph", f"/{GRAPH}/{child}"),
                    token,
                    "status_code",
                    "FINISHED",
                    {"ERROR"},
                )
            creation = container(media_type="CAROUSEL", children=",".join(children), caption=caption)
        _wait(
            self, self.http.url("graph", f"/{GRAPH}/{creation}"), token, "status_code", "FINISHED", {"ERROR"}
        )
        submitting()
        published = self.http.json(
            "POST",
            self.http.url("graph", f"/{GRAPH}/{cred.uid}/media_publish"),
            params={"creation_id": creation, "access_token": token},
            submit=True,
        )
        post_id = str(published["id"])
        return Receipt(post_id=post_id, url=_permalink(self, f"/{GRAPH}/{post_id}", token))


class Threads(Connector):
    id = "threads"
    name = "Threads"
    hosts: ClassVar[dict[str, str]] = {"auth": "https://threads.net", "graph": "https://graph.threads.net"}
    scopes = ("threads_basic", "threads_content_publish")
    console = "https://developers.facebook.com/apps/"
    pulls_media = True

    def authorize_url(self, app: App, redirect_uri: str, state: str, challenge: str) -> str:
        return self.http.url(
            "auth",
            "/oauth/authorize",
            {
                "client_id": app.client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": ",".join(self.scopes),
                "state": state,
            },
        )

    def exchange(self, app: App, code: str, redirect_uri: str, verifier: str) -> Grant:
        short = self.http.json(
            "POST",
            self.http.url("graph", "/oauth/access_token"),
            data={
                "client_id": app.client_id,
                "client_secret": app.client_secret,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code": code,
            },
        )
        long = self.http.json(
            "GET",
            self.http.url(
                "graph",
                "/access_token",
                {
                    "grant_type": "th_exchange_token",
                    "client_secret": app.client_secret,
                    "access_token": short["access_token"],
                },
            ),
        )
        token = long["access_token"]
        me = self.http.json(
            "GET", self.http.url("graph", "/v1.0/me", {"fields": "id,username", "access_token": token})
        )
        uid = str(me.get("id") or short.get("user_id"))
        return Grant(
            tokens=Tokens(access=token, expires_at=expires_in(long.get("expires_in"))),
            uid=uid,
            name=str(me.get("username") or uid),
        )

    def refresh(self, app: App | None, cred: Credential) -> Tokens | None:
        data = self.http.json(
            "GET",
            self.http.url(
                "graph",
                "/refresh_access_token",
                {"grant_type": "th_refresh_token", "access_token": cred.tokens.access},
            ),
        )
        return Tokens(access=data["access_token"], expires_at=expires_in(data.get("expires_in")))

    def publish(self, app: App | None, cred: Credential, post: Post, submitting: Submitting) -> Receipt:
        if post.video is not None:
            raise Rejected("Threads 目前只支持文字和图片")
        token = cred.tokens.access
        text = body(post, title=True)
        threads = self.http.url("graph", f"/v1.0/{cred.uid}/threads")

        def container(**params: Any) -> str:
            data = self.http.json("POST", threads, params={**params, "access_token": token})
            return str(data["id"])

        urls = self.need_urls(post.images) if post.images else []
        if not urls:
            creation = container(media_type="TEXT", text=text)
        elif len(urls) == 1:
            creation = container(media_type="IMAGE", image_url=urls[0], text=text)
        else:
            children = [container(media_type="IMAGE", image_url=u, is_carousel_item="true") for u in urls]
            creation = container(media_type="CAROUSEL", children=",".join(children), text=text)
        if urls:
            _wait(
                self,
                self.http.url("graph", f"/v1.0/{creation}"),
                token,
                "status",
                "FINISHED",
                {"ERROR", "EXPIRED"},
            )
        submitting()
        published = self.http.json(
            "POST",
            self.http.url("graph", f"/v1.0/{cred.uid}/threads_publish"),
            params={"creation_id": creation, "access_token": token},
            submit=True,
        )
        post_id = str(published["id"])
        return Receipt(post_id=post_id, url=_permalink(self, f"/v1.0/{post_id}", token))


class Facebook(Connector):
    id = "facebook"
    name = "Facebook"
    hosts: ClassVar[dict[str, str]] = {
        "auth": "https://www.facebook.com",
        "graph": "https://graph.facebook.com",
    }
    scopes = ("pages_show_list", "pages_manage_posts", "pages_read_engagement")
    console = "https://developers.facebook.com/apps/"
    targets = "主页"

    def authorize_url(self, app: App, redirect_uri: str, state: str, challenge: str) -> str:
        return self.http.url(
            "auth",
            f"/{GRAPH}/dialog/oauth",
            {
                "client_id": app.client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": ",".join(self.scopes),
                "state": state,
            },
        )

    def exchange(self, app: App, code: str, redirect_uri: str, verifier: str) -> Grant:
        token_url = self.http.url("graph", f"/{GRAPH}/oauth/access_token")
        short = self.http.json(
            "GET",
            token_url,
            params={
                "client_id": app.client_id,
                "client_secret": app.client_secret,
                "redirect_uri": redirect_uri,
                "code": code,
            },
        )
        long = self.http.json(
            "GET",
            token_url,
            params={
                "grant_type": "fb_exchange_token",
                "client_id": app.client_id,
                "client_secret": app.client_secret,
                "fb_exchange_token": short["access_token"],
            },
        )
        token = long["access_token"]
        me = self.http.json(
            "GET", self.http.url("graph", f"/{GRAPH}/me", {"fields": "id,name", "access_token": token})
        )
        pages = self.http.json(
            "GET",
            self.http.url(
                "graph", f"/{GRAPH}/me/accounts", {"fields": "id,name,access_token", "access_token": token}
            ),
        )
        rows = [p for p in pages.get("data", []) if p.get("id") and p.get("access_token")]
        if not rows:
            raise Rejected("这个 Facebook 账号没有可以管理的主页，或者授权时没有勾选主页")
        return Grant(
            tokens=Tokens(access=token, expires_at=None),
            uid=str(me["id"]),
            name=str(me.get("name") or me["id"]),
            targets=[Target(id=str(p["id"]), name=str(p.get("name") or p["id"])) for p in rows],
            secrets={str(p["id"]): str(p["access_token"]) for p in rows},
        )

    def publish(self, app: App | None, cred: Credential, post: Post, submitting: Submitting) -> Receipt:
        if post.video is not None:
            raise Rejected("Facebook 主页目前只支持文字和图片")
        page = cred.target
        if not page:
            raise NotReady("还没有选择发布到哪个 Facebook 主页")
        token = cred.secrets.get(page)
        if not token:
            raise AuthExpired("这个主页的授权已失效，请重新授权")
        photos = []
        for image in post.images:
            data = self.http.json(
                "POST",
                self.http.url("graph", f"/{GRAPH}/{page}/photos"),
                data={"published": "false", "access_token": token},
                files={"source": (image.name, image.read(), image.media_type)},
            )
            photos.append(str(data["id"]))
        form: dict[str, str] = {"message": body(post, title=True), "access_token": token}
        for i, photo in enumerate(photos):
            form[f"attached_media[{i}]"] = f'{{"media_fbid":"{photo}"}}'
        submitting()
        data = self.http.json("POST", self.http.url("graph", f"/{GRAPH}/{page}/feed"), data=form, submit=True)
        post_id = str(data["id"])
        return Receipt(post_id=post_id, url=f"https://www.facebook.com/{post_id}")
