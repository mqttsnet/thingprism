"""Stand-ins for the official publishing APIs of nine platforms, for tests only.

Standard library only. It answers the requests ThingPrism's connectors make
(``server/src/thingprism/integrations/official``) under one prefix per platform::

    /official/<platform>/<host>/<path>      e.g. /official/x/api/2/tweets

which is what ``THINGPRISM_OFFICIAL_ORIGINS`` = ``{"x": "http://mock-platforms:9100/official/x", …}``
produces. The authorization pages show an 允许 and a 拒绝 link back to the redirect URI. Picture links
(Instagram, Threads, TikTok photos) are really downloaded with ``fetch``, so a test proves the
links ThingPrism hands out work.

It checks what a real platform would refuse: unknown codes, a PKCE verifier that does not match, a
wrong client secret (``wrong``), unknown or revoked tokens, and empty posts. It shares nothing with
the real services beyond the documented request shapes.

Modes per platform (``set_mode``): ``normal``; ``reject`` (the publishing request is refused, 400);
``down`` (the publishing request fails with 500: the outcome is unknown; reading metrics fails with
503); ``revoked`` (every token is refused, 401).

Post metrics (read-only): YouTube's ``videos.list`` with ``part=statistics`` and Bluesky's public
AppView ``app.bsky.feed.getPosts``. They start at zero; ``set_stats`` sets them, in the platform's
own field names (``viewCount``… for YouTube, ``likeCount``… for Bluesky).
"""

import base64
import email.parser
import email.policy
import hashlib
import html
import itertools
import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

PLATFORMS = ("instagram", "facebook", "threads", "x", "linkedin", "tiktok", "youtube", "pinterest", "bluesky")
MODES = ("normal", "reject", "down", "revoked")
STATS = {
    "youtube": {"viewCount": "0", "likeCount": "0", "favoriteCount": "0", "commentCount": "0"},
    "bluesky": {"likeCount": 0, "replyCount": 0, "repostCount": 0, "quoteCount": 0, "bookmarkCount": 0},
}
NAMES = {
    "instagram": "Instagram",
    "facebook": "Facebook",
    "threads": "Threads",
    "x": "X",
    "linkedin": "LinkedIn",
    "tiktok": "TikTok",
    "youtube": "YouTube",
    "pinterest": "Pinterest",
    "bluesky": "Bluesky",
}
PROFILES = {
    "instagram": {"uid": "17841400000000001", "name": "sakura.trip"},
    "facebook": {"uid": "100000000000001", "name": "Sakura Test"},
    "threads": {"uid": "27000000000000001", "name": "sakura.trip"},
    "x": {"uid": "1500000000000000001", "name": "sakura_trip"},
    "linkedin": {"uid": "aBcD123", "name": "Sakura Test"},
    "tiktok": {"uid": "open-id-0001", "name": "Sakura Trip"},
    "youtube": {"uid": "UC000000000000000000test", "name": "Sakura Channel"},
    "pinterest": {"uid": "sakura_pins", "name": "sakura_pins"},
    "bluesky": {"uid": "did:plc:sakuratest000001", "name": "sakura.bsky.social"},
}
PAGES = [{"id": "1001", "name": "樱花旅行主页"}, {"id": "1002", "name": "Second Page"}]
BOARDS = [{"id": "b-travel", "name": "旅行灵感"}, {"id": "b-food", "name": "美食"}]


@dataclass
class Request:
    method: str
    path: str
    """After ``/official``: ``/<platform>/<host>/…``."""
    query: dict[str, str]
    headers: dict[str, str]
    """Lower-case names."""
    body: bytes
    origin: str
    """``scheme://host[:port]`` this stand-in is reached at, for upload links it hands out."""
    multi: dict[str, list[str]] = field(default_factory=dict)
    """Every value of each query parameter (``uris=…&uris=…``); ``query`` keeps the first."""

    def values(self, name: str) -> list[str]:
        return self.multi.get(name) or ([self.query[name]] if name in self.query else [])


@dataclass
class Reply:
    status: int
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)


def _json(data: Any, status: int = 200, **headers: str) -> Reply:
    return Reply(status, json.dumps(data, ensure_ascii=False).encode(), {"Content-Type": "application/json", **headers})


def _form(req: Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(req.body.decode(), keep_blank_values=True).items()}


def _multipart(req: Request) -> dict[str, tuple[str | None, bytes]]:
    """``name → (filename, bytes)`` of a multipart/form-data body."""
    head = f"Content-Type: {req.headers.get('content-type', '')}\r\n\r\n".encode()
    message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(head + req.body)
    parts: dict[str, tuple[str | None, bytes]] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name:
            parts[str(name)] = (part.get_filename(), part.get_payload(decode=True) or b"")
    return parts


class OfficialApis:
    def __init__(self, fetch: Callable[[str], bytes]) -> None:
        self.fetch = fetch
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self._ids = itertools.count(1)
        self.modes = dict.fromkeys(PLATFORMS, "normal")
        self.posts: dict[str, list[dict[str, Any]]] = {p: [] for p in PLATFORMS}
        self.codes: dict[str, dict[str, Any]] = {}
        self.tokens: dict[str, str] = {}
        """token → platform"""
        self.refresh_tokens: dict[str, str] = {}
        self.containers: dict[str, dict[str, Any]] = {}
        self.uploads: dict[str, dict[str, Any]] = {}
        self.authorized: dict[str, int] = dict.fromkeys(PLATFORMS, 0)
        self.stats: dict[tuple[str, str], dict[str, Any]] = {}
        self.stats_reads: dict[str, int] = dict.fromkeys(STATS, 0)

    def state(self) -> dict[str, Any]:
        with self.lock:
            return {
                "posts": self.posts,
                "modes": self.modes,
                "authorized": self.authorized,
                "stats_reads": self.stats_reads,
            }

    def set_stats(self, platform: str, stats: dict[str, Any], post_id: str | None = None) -> str:
        """Set a post's metrics (the platform's field names); without ``post_id``, its latest post.
        Returns the post's ID."""
        with self.lock:
            if platform not in STATS:
                raise ValueError(platform)
            known = [p["post_id"] for p in self.posts[platform] if p.get("post_id")]
            post = post_id or (known[-1] if known else None)
            if post not in known:
                raise ValueError(f"no post {post_id}")
            self.stats[(platform, str(post))] = {**STATS[platform], **self.stats.get((platform, str(post)), {}), **stats}
            return str(post)

    def _stats(self, platform: str, post_id: str) -> dict[str, Any]:
        return self.stats.get((platform, post_id)) or dict(STATS[platform])

    def set_mode(self, platform: str, mode: str) -> None:
        if platform not in PLATFORMS or mode not in MODES:
            raise ValueError(f"{platform} / {mode}")
        with self.lock:
            self.modes[platform] = mode

    # ------------------------------------------------------------ helpers

    def _id(self) -> str:
        return str(next(self._ids))

    def _issue(self, platform: str, refresh: bool = True) -> dict[str, Any]:
        access = f"{platform}-at-{self._id()}"
        self.tokens[access] = platform
        out: dict[str, Any] = {"access_token": access}
        if refresh:
            token = f"{platform}-rt-{self._id()}"
            self.refresh_tokens[token] = platform
            out["refresh_token"] = token
        return out

    def _bearer(self, req: Request, platform: str) -> bool:
        auth = req.headers.get("authorization", "")
        token = auth.removeprefix("Bearer ").strip() if auth.startswith("Bearer ") else ""
        token = token or req.query.get("access_token", "")
        if not token and req.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
            token = _form(req).get("access_token", "")
        if not token and req.headers.get("content-type", "").startswith("multipart/"):
            token = (_multipart(req).get("access_token") or (None, b""))[1].decode()
        return self.modes[platform] != "revoked" and self.tokens.get(token) == platform

    def _unauthorized(self, platform: str) -> Reply:
        if platform == "bluesky":
            return _json({"error": "ExpiredToken", "message": "Token has expired"}, 401)
        return _json({"error": {"message": "Invalid OAuth access token", "code": 190}}, 401)

    def _final(self, platform: str) -> Reply | None:
        """The answer to a publishing request in ``reject`` or ``down`` mode."""
        mode = self.modes[platform]
        if mode == "reject":
            return _json({"error": {"message": "The post violates the test rules"}, "detail": "rejected"}, 400)
        if mode == "down":
            return _json({"error": {"message": "Internal error"}}, 500)
        return None

    def _code(self, req: Request, platform: str, client_id: str, secret: str, redirect_uri: str | None) -> Reply | None:
        """Check a code exchange; None when it is good."""
        if secret == "wrong":
            return _json({"error": "invalid_client", "error_description": "Client authentication failed"}, 401)
        grant = self.codes.pop(req.query.get("code") or _form(req).get("code", ""), None)
        if grant is None or grant["platform"] != platform or grant["client_id"] != client_id:
            return _json({"error": "invalid_grant", "error_description": "Unknown or used code"}, 400)
        if redirect_uri is not None and redirect_uri != grant["redirect_uri"]:
            return _json({"error": "invalid_grant", "error_description": "redirect_uri mismatch"}, 400)
        if grant.get("challenge"):
            verifier = _form(req).get("code_verifier", "")
            digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
            if digest != grant["challenge"]:
                return _json({"error": "invalid_grant", "error_description": "PKCE verification failed"}, 400)
        self.authorized[platform] += 1
        return None

    def _pull(self, urls: list[str]) -> list[int]:
        """Download every picture link, as the platform would. Returns their sizes."""
        return [len(self.fetch(u)) for u in urls]

    def _post(self, platform: str, **data: Any) -> dict[str, Any]:
        post = {"id": self._id(), **data}
        self.posts[platform].append(post)
        return post

    # ------------------------------------------------------------ dispatch

    def handle(self, req: Request) -> Reply:
        parts = req.path.lstrip("/").split("/", 2)
        if len(parts) < 2 or parts[0] not in PLATFORMS:
            return Reply(404, b"unknown platform")
        platform, host = parts[0], parts[1]
        rest = "/" + (parts[2] if len(parts) > 2 else "")
        if host == "auth" and req.method == "GET" and self._is_authorize(platform, rest):
            return self._authorize(req, platform)
        with self.lock:
            handler = getattr(self, f"_{platform}")
            try:
                return handler(req, host, rest)
            except (KeyError, ValueError) as exc:
                return _json({"error": {"message": f"bad request: {exc}"}}, 400)

    @staticmethod
    def _is_authorize(platform: str, rest: str) -> bool:
        return rest.rstrip("/") in {
            "/oauth/authorize",
            "/v23.0/dialog/oauth",
            "/i/oauth2/authorize",
            "/oauth/v2/authorization",
            "/v2/auth/authorize",
            "/o/oauth2/v2/auth",
            "/oauth",
        }

    def _authorize(self, req: Request, platform: str) -> Reply:
        q = req.query
        client_id = q.get("client_id") or q.get("client_key") or ""
        redirect_uri, state = q.get("redirect_uri", ""), q.get("state", "")
        if not client_id or not redirect_uri:
            return Reply(400, b"client_id and redirect_uri are required")
        code = f"code-{platform}-{len(self.codes) + 1}-{hashlib.sha256(state.encode()).hexdigest()[:8]}"
        with self.lock:
            self.codes[code] = {
                "platform": platform,
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "challenge": q.get("code_challenge"),
                "scope": q.get("scope", ""),
            }
        sep = "&" if "?" in redirect_uri else "?"
        allow = f"{redirect_uri}{sep}{urlencode({'code': code, 'state': state})}"
        deny = f"{redirect_uri}{sep}{urlencode({'error': 'access_denied', 'state': state})}"
        name = NAMES[platform]
        page = (
            "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
            f"<title>授权 {name}（测试）</title></head><body style='font-family:sans-serif;padding:40px'>"
            f"<h1>{name} 授权（测试替身）</h1>"
            f"<p>应用 <code>{html.escape(client_id)}</code> 请求权限：{html.escape(q.get('scope', ''))}</p>"
            f"<p><a id='allow' href='{html.escape(allow)}'>允许</a> · "
            f"<a id='deny' href='{html.escape(deny)}'>拒绝</a></p></body></html>"
        )
        return Reply(200, page.encode(), {"Content-Type": "text/html; charset=utf-8"})

    # ------------------------------------------------------------ Meta

    def _container(self, req: Request, platform: str, **extra: Any) -> Reply:
        q = req.query
        url = q.get("image_url")
        if url:
            try:
                self._pull([url])
                status = "FINISHED"
            except Exception:
                status = "ERROR"
        else:
            status = "FINISHED"
        cid = f"c{self._id()}"
        self.containers[cid] = {"platform": platform, "status": status, "image_url": url, **q, **extra}
        return _json({"id": cid})

    def _publish_container(self, platform: str, creation: str) -> Reply:
        final = self._final(platform)
        if final:
            return final
        container = self.containers[creation]
        children = [c for c in container.get("children", "").split(",") if c]
        images = len(children) if children else (1 if container.get("image_url") else 0)
        text = container.get("caption") or container.get("text") or ""
        post = self._post(platform, text=text, images=images)
        return _json({"id": post["id"]})

    def _permalink(self, platform: str, post_id: str) -> Reply:
        base = {"instagram": "https://www.instagram.com/p/", "threads": "https://www.threads.net/post/"}[platform]
        return _json({"id": post_id, "permalink": f"{base}{post_id}/"})

    def _instagram(self, req: Request, host: str, rest: str) -> Reply:
        p = "instagram"
        if host == "token" and rest == "/oauth/access_token":
            form = _form(req)
            bad = self._code(req, p, form["client_id"], form["client_secret"], form.get("redirect_uri"))
            if bad:
                return bad
            return _json({"data": [{**self._issue(p, refresh=False), "user_id": PROFILES[p]["uid"]}]})
        if host != "graph":
            return Reply(404)
        if rest in ("/access_token", "/refresh_access_token"):
            if self.tokens.get(req.query.get("access_token", "")) != p or self.modes[p] == "revoked":
                return self._unauthorized(p)
            return _json({**self._issue(p, refresh=False), "token_type": "bearer", "expires_in": 5183944})
        if not self._bearer(req, p):
            return self._unauthorized(p)
        uid = PROFILES[p]["uid"]
        if rest == "/v23.0/me":
            return _json({"id": uid, "user_id": uid, "username": PROFILES[p]["name"]})
        if rest == f"/v23.0/{uid}/media" and req.method == "POST":
            return self._container(req, p)
        if rest == f"/v23.0/{uid}/media_publish" and req.method == "POST":
            return self._publish_container(p, req.query["creation_id"])
        object_id = rest.removeprefix("/v23.0/")
        if object_id in self.containers:
            return _json({"id": object_id, "status_code": self.containers[object_id]["status"]})
        if any(post["id"] == object_id for post in self.posts[p]):
            return self._permalink(p, object_id)
        return Reply(404)

    def _threads(self, req: Request, host: str, rest: str) -> Reply:
        p = "threads"
        if host != "graph":
            return Reply(404)
        if rest == "/oauth/access_token":
            form = _form(req)
            bad = self._code(req, p, form["client_id"], form["client_secret"], form.get("redirect_uri"))
            if bad:
                return bad
            return _json({**self._issue(p, refresh=False), "user_id": PROFILES[p]["uid"]})
        if rest in ("/access_token", "/refresh_access_token"):
            if self.tokens.get(req.query.get("access_token", "")) != p or self.modes[p] == "revoked":
                return self._unauthorized(p)
            return _json({**self._issue(p, refresh=False), "token_type": "bearer", "expires_in": 5183944})
        if not self._bearer(req, p):
            return self._unauthorized(p)
        uid = PROFILES[p]["uid"]
        if rest == "/v1.0/me":
            return _json({"id": uid, "username": PROFILES[p]["name"]})
        if rest == f"/v1.0/{uid}/threads" and req.method == "POST":
            if req.query.get("media_type") == "TEXT" and not req.query.get("text"):
                return _json({"error": {"message": "text is required"}}, 400)
            return self._container(req, p)
        if rest == f"/v1.0/{uid}/threads_publish" and req.method == "POST":
            return self._publish_container(p, req.query["creation_id"])
        object_id = rest.removeprefix("/v1.0/")
        if object_id in self.containers:
            return _json({"id": object_id, "status": self.containers[object_id]["status"]})
        if any(post["id"] == object_id for post in self.posts[p]):
            return self._permalink(p, object_id)
        return Reply(404)

    def _facebook(self, req: Request, host: str, rest: str) -> Reply:
        p = "facebook"
        if host != "graph":
            return Reply(404)
        q = req.query
        if rest == "/v23.0/oauth/access_token":
            if q.get("grant_type") == "fb_exchange_token":
                if self.tokens.get(q.get("fb_exchange_token", "")) != p:
                    return self._unauthorized(p)
                return _json({**self._issue(p, refresh=False), "token_type": "bearer", "expires_in": 5183944})
            bad = self._code(req, p, q["client_id"], q["client_secret"], q.get("redirect_uri"))
            if bad:
                return bad
            return _json(self._issue(p, refresh=False))
        if rest in ("/v23.0/me", "/v23.0/me/accounts"):
            if not self._bearer(req, p):
                return self._unauthorized(p)
            if rest == "/v23.0/me":
                return _json({"id": PROFILES[p]["uid"], "name": PROFILES[p]["name"]})
            pages = []
            for page in PAGES:
                token = f"page-{page['id']}-{self._id()}"
                self.tokens[token] = p
                pages.append({**page, "access_token": token})
            return _json({"data": pages})
        page_id, _, action = rest.removeprefix("/v23.0/").partition("/")
        if page_id not in {pg["id"] for pg in PAGES}:
            return Reply(404)
        if action == "photos":
            parts = _multipart(req)
            token = parts.get("access_token", (None, b""))[1].decode()
            if self.tokens.get(token) != p or self.modes[p] == "revoked":
                return self._unauthorized(p)
            if not parts.get("source", (None, b""))[1]:
                return _json({"error": {"message": "source is required"}}, 400)
            photo = f"ph{self._id()}"
            self.uploads[photo] = {"page": page_id, "published": parts.get("published", (None, b""))[1].decode()}
            return _json({"id": photo})
        if action == "feed":
            form = _form(req)
            if self.tokens.get(form.get("access_token", "")) != p or self.modes[p] == "revoked":
                return self._unauthorized(p)
            final = self._final(p)
            if final:
                return final
            photos = [json.loads(v)["media_fbid"] for k, v in form.items() if k.startswith("attached_media[")]
            if any(self.uploads.get(ph, {}).get("page") != page_id for ph in photos):
                return _json({"error": {"message": "unknown photo"}}, 400)
            post = self._post(p, text=form.get("message", ""), images=len(photos), target=page_id)
            return _json({"id": f"{page_id}_{post['id']}"})
        return Reply(404)

    # ------------------------------------------------------------ X

    def _x(self, req: Request, host: str, rest: str) -> Reply:
        p = "x"
        if host != "api":
            return Reply(404)
        if rest == "/2/oauth2/token":
            form = _form(req)
            client_id, _, secret = base64.b64decode(
                req.headers.get("authorization", "Basic ").removeprefix("Basic ")
            ).decode().partition(":")
            if form.get("grant_type") == "refresh_token":
                if self.refresh_tokens.pop(form.get("refresh_token", ""), None) != p:
                    return _json({"error": "invalid_request", "error_description": "Invalid refresh token"}, 400)
            else:
                bad = self._code(req, p, client_id, secret, form.get("redirect_uri"))
                if bad:
                    return bad
            return _json({**self._issue(p), "token_type": "bearer", "expires_in": 7200, "scope": "tweet.write"})
        if not self._bearer(req, p):
            return _json({"title": "Unauthorized", "detail": "Unauthorized", "status": 401}, 401)
        if rest == "/2/users/me":
            return _json({"data": {"id": PROFILES[p]["uid"], "username": PROFILES[p]["name"], "name": "Sakura"}})
        if rest == "/2/media/upload":
            parts = _multipart(req)
            if not parts.get("media", (None, b""))[1]:
                return _json({"title": "Invalid Request", "detail": "media is required"}, 400)
            media_id = f"m{self._id()}"
            self.uploads[media_id] = {"size": len(parts["media"][1])}
            return _json({"data": {"id": media_id, "media_key": f"3_{media_id}"}})
        if rest == "/2/tweets":
            data = json.loads(req.body)
            if not data.get("text") and not data.get("media"):
                return _json({"title": "Invalid Request", "detail": "text or media is required"}, 400)
            media = (data.get("media") or {}).get("media_ids", [])
            if any(m not in self.uploads for m in media):
                return _json({"title": "Invalid Request", "detail": "unknown media"}, 400)
            final = self._final(p)
            if final:
                return final
            post = self._post(p, text=data.get("text", ""), images=len(media))
            return _json({"data": {"id": post["id"], "text": data.get("text", "")}}, 201)
        return Reply(404)

    # ------------------------------------------------------------ LinkedIn

    def _linkedin(self, req: Request, host: str, rest: str) -> Reply:
        p = "linkedin"
        if host == "auth" and rest == "/oauth/v2/accessToken":
            form = _form(req)
            bad = self._code(req, p, form["client_id"], form["client_secret"], form.get("redirect_uri"))
            if bad:
                return bad
            return _json({**self._issue(p, refresh=False), "expires_in": 5184000})
        if host != "api":
            return Reply(404)
        if not self._bearer(req, p):
            return _json({"status": 401, "message": "Invalid access token"}, 401)
        if rest == "/v2/userinfo":
            return _json({"sub": PROFILES[p]["uid"], "name": PROFILES[p]["name"]})
        if rest.startswith("/rest/") and req.headers.get("linkedin-version") is None:
            return _json({"status": 426, "message": "LinkedIn-Version header is required"}, 426)
        if rest == "/rest/images" and req.query.get("action") == "initializeUpload":
            data = json.loads(req.body)
            if data["initializeUploadRequest"]["owner"] != f"urn:li:person:{PROFILES[p]['uid']}":
                return _json({"status": 403, "message": "owner mismatch"}, 403)
            n = self._id()
            self.uploads[f"urn:li:image:{n}"] = {"size": 0}
            return _json(
                {
                    "value": {
                        "uploadUrl": f"{req.origin}/official/linkedin/api/upload/{n}",
                        "image": f"urn:li:image:{n}",
                    }
                }
            )
        if rest.startswith("/upload/") and req.method == "PUT":
            self.uploads[f"urn:li:image:{rest.rsplit('/', 1)[-1]}"] = {"size": len(req.body)}
            return Reply(201)
        if rest == "/rest/posts" and req.method == "POST":
            data = json.loads(req.body)
            content = data.get("content") or {}
            images = [content["media"]["id"]] if "media" in content else []
            images += [i["id"] for i in (content.get("multiImage") or {}).get("images", [])]
            if any(not self.uploads.get(i, {}).get("size") for i in images):
                return _json({"status": 422, "message": "image not uploaded"}, 422)
            final = self._final(p)
            if final:
                return final
            post = self._post(p, text=data.get("commentary", ""), images=len(images))
            return Reply(201, b"", {"x-restli-id": f"urn:li:share:{post['id']}"})
        return Reply(404)

    # ------------------------------------------------------------ TikTok

    def _tiktok(self, req: Request, host: str, rest: str) -> Reply:
        p = "tiktok"
        ok = {"code": "ok", "message": "", "log_id": "test"}
        if host != "api":
            return Reply(404)
        if rest == "/v2/oauth/token/":
            form = _form(req)
            if form.get("grant_type") == "refresh_token":
                if self.refresh_tokens.pop(form.get("refresh_token", ""), None) != p:
                    return _json({"error": "invalid_grant", "error_description": "Refresh token is invalid"})
            else:
                bad = self._code(req, p, form["client_key"], form["client_secret"], form.get("redirect_uri"))
                if bad:
                    return bad
            return _json(
                {
                    **self._issue(p),
                    "expires_in": 86400,
                    "open_id": PROFILES[p]["uid"],
                    "refresh_expires_in": 31536000,
                    "scope": "user.info.basic,video.publish",
                    "token_type": "Bearer",
                }
            )
        if rest.startswith("/upload/") and req.method == "PUT":
            upload = self.uploads.get(rest.rsplit("/", 1)[-1])
            if upload is None:
                return Reply(404)
            upload["received"] = upload.get("received", 0) + len(req.body)
            return Reply(201)
        if not self._bearer(req, p):
            return _json({"error": {"code": "access_token_invalid", "message": "The access token is invalid"}}, 401)
        if rest == "/v2/user/info/":
            return _json({"data": {"user": {"open_id": PROFILES[p]["uid"], "display_name": PROFILES[p]["name"]}}, "error": ok})
        if rest == "/v2/post/publish/creator_info/query/":
            # An app TikTok has not audited may only post privately.
            return _json({"data": {"privacy_level_options": ["SELF_ONLY"], "creator_username": "sakura"}, "error": ok})
        if rest in ("/v2/post/publish/content/init/", "/v2/post/publish/video/init/"):
            data = json.loads(req.body)
            final = self._final(p)
            if final:
                return final
            privacy = data["post_info"]["privacy_level"]
            if privacy != "SELF_ONLY":
                return _json({"error": {"code": "unaudited_client_can_only_post_to_private_accounts", "message": "private only"}})
            publish_id = f"v_pub_{self._id()}"
            source = data["source_info"]
            if source["source"] == "PULL_FROM_URL":
                sizes = self._pull(source["photo_images"])
                self.uploads[publish_id] = {"kind": "photo", "received": sum(sizes), "size": sum(sizes)}
                self._post(p, text=data["post_info"].get("description", ""), title=data["post_info"].get("title", ""), images=len(sizes), privacy=privacy)
                return _json({"data": {"publish_id": publish_id}, "error": ok})
            self.uploads[publish_id] = {"kind": "video", "size": source["video_size"], "title": data["post_info"]["title"], "privacy": privacy}
            return _json({"data": {"publish_id": publish_id, "upload_url": f"{req.origin}/official/tiktok/api/upload/{publish_id}"}, "error": ok})
        if rest == "/v2/post/publish/status/fetch/":
            publish_id = json.loads(req.body)["publish_id"]
            upload = self.uploads.get(publish_id)
            if upload is None:
                return _json({"error": {"code": "invalid_params", "message": "unknown publish_id"}})
            if upload.get("received", 0) < upload["size"]:
                return _json({"data": {"status": "PROCESSING_UPLOAD"}, "error": ok})
            if upload["kind"] == "video" and not upload.get("posted"):
                upload["posted"] = self._post(p, text=upload["title"], video=True, privacy=upload["privacy"])["id"]
            post_id = upload.get("posted") or self.posts[p][-1]["id"]
            return _json({"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [post_id]}, "error": ok})
        return Reply(404)

    # ------------------------------------------------------------ YouTube

    def _youtube(self, req: Request, host: str, rest: str) -> Reply:
        p = "youtube"
        if host == "token" and rest == "/token":
            form = _form(req)
            if form.get("client_secret") == "wrong":
                return _json({"error": "invalid_client", "error_description": "Unauthorized"}, 401)
            if form.get("grant_type") == "refresh_token":
                if self.refresh_tokens.get(form.get("refresh_token", "")) != p:
                    return _json({"error": "invalid_grant", "error_description": "Token has been expired or revoked."}, 400)
                issued = self._issue(p, refresh=False)
            else:
                bad = self._code(req, p, form["client_id"], form["client_secret"], form.get("redirect_uri"))
                if bad:
                    return bad
                issued = self._issue(p)
            return _json({**issued, "expires_in": 3599, "token_type": "Bearer"})
        if host != "api":
            return Reply(404)
        if not self._bearer(req, p):
            return _json({"error": {"code": 401, "message": "Request had invalid authentication credentials."}}, 401)
        if rest == "/youtube/v3/channels":
            return _json({"items": [{"id": PROFILES[p]["uid"], "snippet": {"title": PROFILES[p]["name"]}}]})
        if rest == "/upload/youtube/v3/videos" and req.method == "POST":
            upload = f"u{self._id()}"
            self.uploads[upload] = {"metadata": json.loads(req.body), "size": int(req.headers["x-upload-content-length"])}
            location = f"{req.origin}/official/youtube/api/upload/youtube/v3/videos?upload_id={upload}"
            return Reply(200, b"", {"Location": location})
        if rest == "/upload/youtube/v3/videos" and req.method == "PUT":
            upload = self.uploads[req.query["upload_id"]]
            if len(req.body) != upload["size"]:
                return _json({"error": {"code": 400, "message": "size mismatch"}}, 400)
            final = self._final(p)
            if final:
                return final
            meta = upload["metadata"]
            post = self._post(
                p,
                title=meta["snippet"]["title"],
                text=meta["snippet"]["description"],
                tags=meta["snippet"].get("tags", []),
                privacy=meta["status"]["privacyStatus"],
                synthetic=bool(meta["status"].get("containsSyntheticMedia")),
                video=True,
            )
            post["post_id"] = f"vid{post['id']}"
            return _json({"id": post["post_id"], "snippet": meta["snippet"], "status": meta["status"]})
        if rest == "/youtube/v3/videos" and req.method == "GET":
            if req.query.get("part") != "statistics":
                return _json({"error": {"code": 400, "message": "part must be statistics"}}, 400)
            if self.modes[p] == "down":
                return _json({"error": {"code": 503, "message": "Backend Error"}}, 503)
            self.stats_reads[p] += 1
            known = {post["post_id"] for post in self.posts[p] if post.get("post_id")}
            wanted = [i for i in req.query.get("id", "").split(",") if i]
            if len(wanted) > 50:
                return _json({"error": {"code": 400, "message": "too many ids"}}, 400)
            items = [
                {"kind": "youtube#video", "id": vid, "statistics": self._stats(p, vid)} for vid in wanted if vid in known
            ]
            return _json({"kind": "youtube#videoListResponse", "items": items, "pageInfo": {"totalResults": len(items)}})
        if rest == "/upload/youtube/v3/thumbnails/set":
            return _json({"error": {"code": 403, "message": "The authenticated user doesnt have permissions to upload and set custom video thumbnails."}}, 403)
        return Reply(404)

    # ------------------------------------------------------------ Pinterest

    def _pinterest(self, req: Request, host: str, rest: str) -> Reply:
        p = "pinterest"
        if host != "api":
            return Reply(404)
        if rest == "/v5/oauth/token":
            form = _form(req)
            client_id, _, secret = base64.b64decode(
                req.headers.get("authorization", "Basic ").removeprefix("Basic ")
            ).decode().partition(":")
            if form.get("grant_type") == "refresh_token":
                if self.refresh_tokens.get(form.get("refresh_token", "")) != p:
                    return _json({"code": 1, "message": "Invalid refresh token"}, 400)
                return _json({**self._issue(p, refresh=False), "expires_in": 2592000})
            bad = self._code(req, p, client_id, secret, form.get("redirect_uri"))
            if bad:
                return bad
            return _json({**self._issue(p), "expires_in": 2592000, "refresh_token_expires_in": 31536000})
        if not self._bearer(req, p):
            return _json({"code": 2, "message": "Authentication failed."}, 401)
        if rest == "/v5/user_account":
            return _json({"username": PROFILES[p]["uid"], "account_type": "BUSINESS"})
        if rest == "/v5/boards":
            return _json({"items": BOARDS, "bookmark": None})
        if rest == "/v5/pins" and req.method == "POST":
            data = json.loads(req.body)
            if data.get("board_id") not in {b["id"] for b in BOARDS}:
                return _json({"code": 1, "message": "Board not found."}, 400)
            source = data["media_source"]
            items = source.get("items") or [source]
            sizes = [len(base64.b64decode(i["data"])) for i in items]
            if not all(sizes):
                return _json({"code": 1, "message": "Invalid image."}, 400)
            final = self._final(p)
            if final:
                return final
            post = self._post(p, title=data.get("title", ""), text=data.get("description", ""), images=len(sizes), target=data["board_id"])
            return _json({"id": post["id"], "board_id": data["board_id"]}, 201)
        return Reply(404)

    # ------------------------------------------------------------ Bluesky

    def _bluesky(self, req: Request, host: str, rest: str) -> Reply:
        p = "bluesky"
        profile = PROFILES[p]
        if host == "appview":
            return self._bluesky_appview(req, rest)
        if host != "pds":
            return Reply(404)
        if rest == "/xrpc/com.atproto.server.createSession":
            data = json.loads(req.body)
            if data.get("password") == "wrong" or not data.get("identifier"):
                return _json({"error": "AuthenticationRequired", "message": "Invalid identifier or password"}, 401)
            self.authorized[p] += 1
            issued = self._issue(p)
            return _json({"accessJwt": issued["access_token"], "refreshJwt": issued["refresh_token"], "did": profile["uid"], "handle": profile["name"]})
        if rest == "/xrpc/com.atproto.server.refreshSession":
            token = req.headers.get("authorization", "").removeprefix("Bearer ")
            if self.refresh_tokens.pop(token, None) != p or self.modes[p] == "revoked":
                return _json({"error": "ExpiredToken", "message": "Token has expired"}, 400)
            issued = self._issue(p)
            return _json({"accessJwt": issued["access_token"], "refreshJwt": issued["refresh_token"], "did": profile["uid"], "handle": profile["name"]})
        if not self._bearer(req, p):
            return self._unauthorized(p)
        if rest == "/xrpc/com.atproto.repo.uploadBlob":
            if not req.body:
                return _json({"error": "InvalidRequest", "message": "empty blob"}, 400)
            link = f"bafk{hashlib.sha256(req.body).hexdigest()[:20]}"
            self.uploads[link] = {"size": len(req.body)}
            return _json({"blob": {"$type": "blob", "ref": {"$link": link}, "mimeType": req.headers.get("content-type"), "size": len(req.body)}})
        if rest == "/xrpc/com.atproto.repo.createRecord":
            data = json.loads(req.body)
            if data.get("repo") != profile["uid"]:
                return _json({"error": "InvalidRequest", "message": "repo mismatch"}, 400)
            record = data["record"]
            images = (record.get("embed") or {}).get("images", [])
            if any(i["image"]["ref"]["$link"] not in self.uploads for i in images):
                return _json({"error": "InvalidRequest", "message": "unknown blob"}, 400)
            for facet in record.get("facets", []):
                start, end = facet["index"]["byteStart"], facet["index"]["byteEnd"]
                if record["text"].encode()[start:end].decode() != f"#{facet['features'][0]['tag']}":
                    return _json({"error": "InvalidRequest", "message": "facet offsets are wrong"}, 400)
            final = self._final(p)
            if final:
                return final
            post = self._post(p, text=record["text"], images=len(images), tags=[f["features"][0]["tag"] for f in record.get("facets", [])])
            rkey = f"3k{post['id']}"
            post["post_id"] = f"at://{profile['uid']}/app.bsky.feed.post/{rkey}"
            return _json({"uri": post["post_id"], "cid": f"bafyrei{rkey}"})
        return Reply(404)

    def _bluesky_appview(self, req: Request, rest: str) -> Reply:
        """The public AppView: anyone may read posts, no token."""
        p = "bluesky"
        if rest != "/xrpc/app.bsky.feed.getPosts" or req.method != "GET":
            return Reply(404)
        if self.modes[p] == "down":
            return _json({"error": "InternalServerError", "message": "Internal Server Error"}, 502)
        uris = req.values("uris")
        if not uris or len(uris) > 25:
            return _json({"error": "InvalidRequest", "message": "uris: 1 to 25"}, 400)
        self.stats_reads[p] += 1
        posts = {post["post_id"]: post for post in self.posts[p] if post.get("post_id")}
        profile = PROFILES[p]
        out = [
            {
                "uri": uri,
                "cid": f"bafyrei{uri.rsplit('/', 1)[-1]}",
                "author": {"did": profile["uid"], "handle": profile["name"]},
                "record": {"$type": "app.bsky.feed.post", "text": posts[uri]["text"]},
                **self._stats(p, uri),
                "indexedAt": "2026-12-10T00:00:00.000Z",
            }
            for uri in uris
            if uri in posts
        ]
        return _json({"posts": out})


def split(url: str) -> tuple[str, str, dict[str, str]]:
    """``(origin, path, query)`` of a URL, for adapters that host ``OfficialApis``."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}", parts.path, {k: v[0] for k, v in parse_qs(parts.query).items()}


_PREFIX = re.compile(r"^/official(?=/)")


def strip_prefix(path: str) -> str | None:
    """``/official/x/api/…`` → ``/x/api/…``; None for other paths."""
    return _PREFIX.sub("", path) if _PREFIX.match(path) else None
