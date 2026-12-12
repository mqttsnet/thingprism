"""Overseas platforms through their official APIs, against the stand-ins in tools/mock-platforms.

Nothing here talks to a real platform: every request goes through ``official.OfficialApis``, which
checks codes, PKCE, tokens and post shapes the way the platforms document them.
"""

import html
import importlib.util
import io
import re
import sys
import time
import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update

from thingprism.core.db import utcnow
from thingprism.integrations import official
from thingprism.modules.channels import service as channels
from thingprism.modules.channels.models import AccountConnection
from thingprism.modules.platforms import service as platforms
from thingprism.runner.protocol import MediaFile

from .conftest import add_member, login_as, png_bytes, upload, use_csrf
from .test_content import Editor, doc, figure, para
from .test_variants import Variant

STAND_IN = Path(__file__).resolve().parents[2] / "tools" / "mock-platforms" / "official.py"
APP = {"client_id": "test-client", "client_secret": "test-secret"}


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mock_official", STAND_IN)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["mock_official"] = module
    spec.loader.exec_module(module)
    return module


mock = _load()


def jpeg_bytes(seed: int = 0) -> bytes:
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + seed.to_bytes(4, "big") + b"\x00" * 64


def transport(apis: Any) -> httpx2.MockTransport:
    def handle(request: httpx2.Request) -> httpx2.Response:
        rest = mock.strip_prefix(request.url.path)
        if rest is None:
            return httpx2.Response(404)
        reply = apis.handle(
            mock.Request(
                method=request.method,
                path=rest,
                query={k: v for k, v in request.url.params.items()},
                headers={k.lower(): v for k, v in request.headers.items()},
                body=request.read(),
                origin="http://mock",
                multi={k: request.url.params.get_list(k) for k in request.url.params},
            )
        )
        return httpx2.Response(reply.status, content=reply.body, headers=reply.headers)

    return httpx2.MockTransport(handle)


ORIGINS = {p: f"http://mock/official/{p}" for p in mock.PLATFORMS}


@pytest.fixture
def apis(app: FastAPI) -> Iterator[Any]:
    """Point the app's official APIs at the stand-ins; picture links are read back through the
    app's own signed-link check, as the platform's download would."""
    deps_before = app.state.channel_deps

    def fetch(url: str) -> bytes:
        token = urlsplit(url).path.rsplit("/", 1)[-1]
        path, _ = channels.media_file(token, deps_before.box, deps_before.store)
        return path.read_bytes()

    stand_in = mock.OfficialApis(fetch)
    deps = channels.Deps(
        box=deps_before.box,
        store=deps_before.store,
        transport=transport(stand_in),
        origins=ORIGINS,
        sleep=lambda _: None,
    )
    publisher = app.state.official_publisher
    app.state.channel_deps = publisher.deps = deps
    yield stand_in
    app.state.channel_deps = publisher.deps = deps_before


class Desk:
    """A workspace with a work of three pictures and helpers to connect accounts and publish."""

    def __init__(self, app: FastAPI, client: TestClient, workspace_id: str, apis: Any) -> None:
        self.app = app
        self.client = client
        self.apis = apis
        self.workspace_id = workspace_id
        self.base = f"/api/workspaces/{workspace_id}"
        self.pictures = [
            upload(client, workspace_id, f"sakura-{i}.png", png_bytes(500 + i)) for i in range(2)
        ]
        self.photo = upload(client, workspace_id, "kyoto.jpg", jpeg_bytes(7))

    def work(self, *assets: dict[str, Any], text: str = "三月的京都，樱花开了。") -> str:
        editor = Editor(self.client, self.workspace_id, title="樱花季出游")
        editor.save("樱花季出游", doc(para(text), *(figure(a["id"], "") for a in assets)))
        return editor.work["id"]

    def variant(self, work_id: str, platform: str, **fields: Any) -> Variant:
        work = self.client.post(f"{self.base}/works/{work_id}/variants", json={"platforms": [platform]})
        assert work.status_code == 200, work.text
        doc_id = next(d["id"] for d in work.json()["documents"] if d.get("platform") == platform)
        variant = Variant(self.client, self.workspace_id, doc_id)
        if fields:
            assert variant.edit(fields=fields).status_code == 200
        return variant

    def register(self, platform: str, **app: str | None) -> Any:
        return self.client.put(f"{self.base}/channels/apps/{platform}", json={**APP, **app})

    def account(self, platform: str, name: str) -> str:
        response = self.client.post(f"{self.base}/accounts", json={"platform": platform, "name": name})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def authorize(self, account_id: str, *, choice: str = "allow") -> httpx2.Response:
        """Start OAuth, follow the stand-in's 允许/拒绝 link back to our callback."""
        started = self.client.post(f"{self.base}/accounts/{account_id}/connect")
        assert started.status_code == 200, started.text
        with httpx2.Client(transport=transport(self.apis)) as c:
            page = c.get(started.json()["url"]).text
        link = html.unescape(re.search(rf"id='{choice}' href='([^']+)'", page).group(1))  # type: ignore[union-attr]
        parts = urlsplit(link)
        assert parts.path == "/api/channels/callback"
        return self.client.get(f"{parts.path}?{parts.query}", follow_redirects=False)

    def connect(self, platform: str, name: str) -> str:
        account_id = self.account(platform, name)
        done = self.authorize(account_id)
        assert done.status_code == 303 and done.headers["location"].endswith(f"?connected={account_id}"), (
            done.headers
        )
        return account_id

    def publish(self, variant: Variant, *account_ids: str) -> str:
        response = self.client.post(
            f"{self.base}/publish",
            json={
                "request_key": f"req-{uuid.uuid4()}",
                "items": [{"variant_id": variant.document_id, "account_ids": list(account_ids)}],
            },
        )
        assert response.status_code == 201, response.text
        return response.json()["jobs"][0]["id"]

    def job(self, job_id: str) -> dict[str, Any]:
        return self.client.get(f"{self.base}/publish/jobs/{job_id}").json()

    def wait(self, job_id: str, *statuses: str) -> dict[str, Any]:
        wanted = statuses or ("succeeded", "failed", "awaiting_confirmation")
        job: dict[str, Any] = {}
        for _ in range(100):
            self.app.state.official_publisher.kick()
            job = self.job(job_id)
            if job["status"] in wanted:
                return job
            time.sleep(0.05)
        raise AssertionError(f"job stayed {job['status']}: {job['message']}")

    def account_out(self, account_id: str) -> dict[str, Any]:
        return self.client.get(f"{self.base}/accounts/{account_id}").json()

    def connection(self, account_id: str) -> dict[str, Any]:
        rows = self.client.get(f"{self.base}/channels/connections").json()
        return next(r for r in rows if r["account_id"] == account_id)


@pytest.fixture
def desk(app: FastAPI, client: TestClient, workspace_id: str, apis: Any) -> Desk:
    use_csrf(client)
    return Desk(app, client, workspace_id, apis)


# ---------------------------------------------------------------- every connector, without the database


def _code(apis: Any, url: str) -> str:
    """Open the stand-in's authorization page and take the code from its 允许 link."""
    parts = urlsplit(url)
    rest = mock.strip_prefix(parts.path)
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    page = apis.handle(mock.Request("GET", rest, query, {}, b"", "http://mock")).body.decode()
    link = html.unescape(re.search(r"id='allow' href='([^']+)'", page).group(1))  # type: ignore[union-attr]
    return parse_qs(urlsplit(link).query)["code"][0]


def _media(name: str, data: bytes, media_type: str, files: dict[str, bytes]) -> official.Media:
    files[name] = data
    return official.Media(
        name=name,
        media_type=media_type,
        size=len(data),
        open=lambda: io.BytesIO(data),
        url=f"http://files/{name}",
    )


@pytest.mark.parametrize(
    ("platform", "video", "pictures"),
    [
        ("instagram", False, 3),
        ("facebook", False, 2),
        ("threads", False, 2),
        ("x", False, 4),
        ("linkedin", False, 3),
        ("tiktok", False, 2),
        ("tiktok", True, 0),
        ("youtube", True, 0),
        ("pinterest", False, 3),
        ("bluesky", False, 2),
    ],
)
def test_each_connector_authorizes_and_publishes(platform: str, video: bool, pictures: int) -> None:
    files: dict[str, bytes] = {}
    apis = mock.OfficialApis(lambda url: files[url.rsplit("/", 1)[-1]])
    conn = official.connector(
        platform, transport=transport(apis), base=ORIGINS[platform], sleep=lambda _: None
    )
    app = official.App(**APP)
    if conn.auth == "password":
        grant = conn.login("sakura.bsky.social", "abcd-efgh-ijkl-mnop")
    else:
        verifier, challenge = official.pkce_pair()
        redirect = "https://thingprism.example/api/channels/callback"
        code = _code(apis, conn.authorize_url(app, redirect, "state-1", challenge))
        grant = conn.exchange(app, code, redirect, verifier)
    assert grant.uid == mock.PROFILES[platform]["uid"]
    cred = official.Credential(
        tokens=grant.tokens,
        uid=grant.uid,
        name=grant.name,
        target=grant.targets[0].id if grant.targets else None,
        secrets=grant.secrets,
        extra=grant.extra,
    )
    images = [_media(f"p{i}.jpg", jpeg_bytes(i), "image/jpeg", files) for i in range(pictures)]
    clip = (
        _media("clip.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x01" * 2048, "video/mp4", files)
        if video
        else None
    )
    post = official.Post(
        format="video" if video else "gallery",
        title="樱花季出游",
        text="三月的京都，樱花开了。",
        tags=["京都", "樱花"],
        images=images,
        video=clip,
        options={"visibility": "public"},
    )
    submitted: list[bool] = []
    receipt = conn.publish(app, cred, post, lambda: submitted.append(True))
    assert submitted == [True]
    posted = apis.state()["posts"][platform]
    assert len(posted) == 1 and receipt.post_id
    if not video:
        assert posted[0]["images"] == pictures
    if platform in ("x", "threads", "instagram", "bluesky", "linkedin", "facebook"):
        assert "樱花季出游" in posted[0]["text"]  # no title field: the title opens the text
    if platform == "bluesky":
        assert posted[0]["tags"] == ["京都", "樱花"]  # the stand-in checked the byte offsets
    if platform == "linkedin":
        assert "{hashtag|\\#|京都}" in posted[0]["text"]
    if platform == "tiktok":
        assert posted[0]["privacy"] == "SELF_ONLY"  # an unaudited app may only post privately
    if platform == "youtube":
        assert posted[0]["privacy"] == "public" and posted[0]["tags"] == ["京都", "樱花"]
    tokens = conn.refresh(app, cred)
    if platform in ("facebook", "linkedin"):
        # Page tokens do not expire; most LinkedIn apps get no refresh token (re-authorize in 60 days).
        assert tokens is None
    else:
        assert tokens is not None and tokens.access != cred.tokens.access


def test_x_counts_wide_characters_twice() -> None:
    assert official.weighted_length("abc") == 3
    assert official.weighted_length("樱花") == 4
    long = platforms.Post(title="", text="樱" * 141, images=0, cover=False, fields={"tags": []})
    assert [i.code for i in platforms.check("x", long)] == ["text_too_long"]
    fits = platforms.Post(title="", text="樱" * 140, images=0, cover=False, fields={"tags": []})
    assert platforms.check("x", fits) == []


# ---------------------------------------------------------------- through the API


def test_admins_register_developer_apps_and_secrets_stay_sealed(
    app: FastAPI, client: TestClient, workspace_id: str, desk: Desk
) -> None:
    apps = {a["platform"]: a for a in client.get(f"{desk.base}/channels/apps").json()}
    assert list(apps) == [
        "instagram",
        "facebook",
        "threads",
        "x",
        "linkedin",
        "tiktok",
        "youtube",
        "pinterest",
        "bluesky",
    ]
    assert (
        apps["x"]["configured"] is False and apps["bluesky"]["configured"] is True
    )  # app password, nothing to register
    assert apps["instagram"]["pulls_media"] is True and apps["pinterest"]["targets"] == "画板"
    assert desk.register("x", client_secret="").status_code == 422  # a new app needs its secret
    saved = desk.register("x", client_secret="s3cret-value-1234")
    assert saved.status_code == 200 and saved.json()["secret_hint"] == "…1234"
    assert "s3cret" not in client.get(f"{desk.base}/channels/apps").text
    kept = desk.register("x", client_id="new-client", client_secret=None)  # empty secret keeps the stored one
    assert kept.json()["client_id"] == "new-client" and kept.json()["secret_hint"] == "…1234"
    assert desk.register("bluesky").status_code == 422
    assert desk.register("xiaohongshu").status_code == 422

    add_member(app, workspace_id, "editor-official@example.com", "editor")
    login_as(client, "editor-official@example.com")
    assert client.put(f"{desk.base}/channels/apps/x", json=APP).status_code == 403
    assert client.get(f"{desk.base}/channels/apps").status_code == 200


def test_an_account_authorized_with_oauth_publishes_pictures_to_x(desk: Desk) -> None:
    desk.register("x")
    account_id = desk.account("x", "樱花 X")
    out = desk.account_out(account_id)
    assert out["status"] == "logged_out" and out["environment"]["runner_id"] is None  # no browser, no runner
    browser = desk.client.post(f"{desk.base}/accounts/{account_id}/sessions", json={"kind": "login"})
    assert browser.status_code == 409 and browser.json()["error"]["code"] == "official_account"

    denied = desk.authorize(account_id, choice="deny")
    assert "connect_error=" in denied.headers["location"]
    assert desk.account_out(account_id)["status"] == "logged_out"

    done = desk.authorize(account_id)
    assert done.headers["location"] == f"/w/{desk.workspace_id}/accounts?connected={account_id}"
    assert desk.account_out(account_id)["status"] == "active"
    assert desk.connection(account_id)["name"] == "@sakura_trip"
    assert "x-at-" not in desk.client.get(f"{desk.base}/channels/connections").text  # tokens never leave

    variant = desk.variant(desk.work(*desk.pictures), "x")
    job = desk.wait(desk.publish(variant, account_id))
    assert job["status"] == "succeeded", job["message"]
    assert job["receipt_url"].startswith("https://x.com/sakura_trip/status/")
    assert "官方接口" in job["message"]
    posted = desk.apis.state()["posts"]["x"]
    assert posted[-1]["images"] == 2 and posted[-1]["text"].startswith("樱花季出游")


def test_a_callback_for_another_member_or_an_old_state_is_refused(app: FastAPI, desk: Desk) -> None:
    desk.register("linkedin")
    account_id = desk.account("linkedin", "领英")
    started = desk.client.post(f"{desk.base}/accounts/{account_id}/connect").json()["url"]
    state = parse_qs(urlsplit(started).query)["state"][0]
    add_member(app, desk.workspace_id, "other-official@example.com", "editor")
    login_as(desk.client, "other-official@example.com")
    stolen = desk.client.get(f"/api/channels/callback?state={state}&code=any", follow_redirects=False)
    assert "connect_error=" in stolen.headers["location"]
    forged = desk.client.get("/api/channels/callback?state=forged&code=any", follow_redirects=False)
    assert forged.headers["location"].startswith("/?connect_error=")


def test_instagram_downloads_pictures_from_signed_links(desk: Desk) -> None:
    desk.register("instagram")
    account_id = desk.connect("instagram", "樱花 IG")
    png = desk.variant(desk.work(*desk.pictures), "instagram")
    job = desk.wait(desk.publish(png, account_id))
    assert job["status"] == "failed" and "JPEG" in job["message"]

    photo = desk.variant(desk.work(desk.photo), "instagram")
    job = desk.wait(desk.publish(photo, account_id))
    assert job["status"] == "failed" and "对外访问地址" in job["message"]  # links need a public address

    saved = desk.client.put(f"{desk.base}/channels/settings", json={"public_url": "https://tp.example.com/"})
    assert saved.json() == {
        "public_url": "https://tp.example.com",
        "redirect_uri": "https://tp.example.com/api/channels/callback",
    }
    job = desk.wait(desk.publish(photo, account_id))
    assert job["status"] == "succeeded", job["message"]
    assert job["receipt_url"].startswith("https://www.instagram.com/p/")

    link = channels.media_link("", desk.app.state.channel_deps.box, _file(desk.photo))
    served = desk.client.get(link)
    assert served.status_code == 200 and served.content == jpeg_bytes(7)
    assert desk.client.get(link.replace("/media/", "/media/x")).status_code == 404


def _file(asset: dict[str, Any]) -> MediaFile:
    return MediaFile(sha256=asset["sha256"], name=asset["name"], media_type=asset["media_type"])


def test_bluesky_connects_with_an_app_password_and_tags_become_links(desk: Desk) -> None:
    account_id = desk.account("bluesky", "樱花 Bluesky")
    wrong = desk.client.post(
        f"{desk.base}/accounts/{account_id}/connect/password",
        json={"identifier": "sakura", "password": "wrong"},
    )
    assert wrong.status_code == 422 and "应用密码" in wrong.json()["error"]["message"]
    right = desk.client.post(
        f"{desk.base}/accounts/{account_id}/connect/password",
        json={"identifier": "@sakura.bsky.social", "password": "abcd-efgh-ijkl-mnop"},
    )
    assert right.status_code == 200 and right.json()["name"] == "@sakura.bsky.social"
    assert desk.client.post(f"{desk.base}/accounts/{account_id}/connect").status_code == 422  # no OAuth here
    variant = desk.variant(desk.work(desk.pictures[0]), "bluesky", tags=["京都", "樱花"])
    job = desk.wait(desk.publish(variant, account_id))
    assert job["status"] == "succeeded", job["message"]
    assert job["receipt_url"].startswith("https://bsky.app/profile/sakura.bsky.social/post/")
    assert desk.apis.state()["posts"]["bluesky"][-1]["tags"] == ["京都", "樱花"]


def test_facebook_posts_to_the_page_the_member_chose(desk: Desk) -> None:
    desk.register("facebook")
    account_id = desk.connect("facebook", "樱花主页")
    connection = desk.connection(account_id)
    assert [t["name"] for t in connection["targets"]] == ["樱花旅行主页", "Second Page"]
    assert connection["target_id"] is None  # two pages: the member picks one
    variant = desk.variant(desk.work(*desk.pictures), "facebook")
    job = desk.wait(desk.publish(variant, account_id))
    assert job["status"] == "failed" and "主页" in job["message"]

    bad = desk.client.put(f"{desk.base}/accounts/{account_id}/connection/target", json={"target_id": "999"})
    assert bad.status_code == 422
    chosen = desk.client.put(
        f"{desk.base}/accounts/{account_id}/connection/target", json={"target_id": "1001"}
    )
    assert chosen.json()["target_id"] == "1001"
    retried = desk.client.post(f"{desk.base}/publish/jobs/{job['id']}/retry", json={})
    assert retried.status_code == 200, retried.text
    job = desk.wait(job["id"], "succeeded")
    assert job["receipt_url"].startswith("https://www.facebook.com/1001_")
    assert desk.apis.state()["posts"]["facebook"][-1]["target"] == "1001"


def test_an_unclear_end_waits_for_a_person_and_a_refusal_fails(desk: Desk) -> None:
    desk.register("x")
    account_id = desk.connect("x", "樱花 X 2")
    variant = desk.variant(desk.work(desk.pictures[0]), "x")

    desk.apis.set_mode("x", "down")
    job = desk.wait(desk.publish(variant, account_id))
    assert job["status"] == "awaiting_confirmation" and job["phase"] == "unknown"
    assert "核对" in job["message"]
    # The account stays with that job until a member has looked on the platform (R4).
    desk.apis.set_mode("x", "normal")
    waiting = desk.publish(variant, account_id)
    assert desk.job(waiting)["waiting"] == "等待这个账号的上一项操作结束"
    checked = desk.client.post(
        f"{desk.base}/publish/jobs/{job['id']}/confirm", json={"published": False, "reviewed_attempt": 1}
    )
    assert checked.status_code == 200, checked.text
    assert desk.wait(waiting)["status"] == "succeeded"

    desk.apis.set_mode("x", "reject")
    job = desk.wait(desk.publish(variant, account_id))
    assert job["status"] == "failed" and "拒绝" in job["message"]
    desk.apis.set_mode("x", "normal")


def test_a_revoked_authorization_waits_for_reauthorizing_then_continues(desk: Desk) -> None:
    desk.register("pinterest")
    account_id = desk.connect("pinterest", "樱花 Pins")
    assert desk.connection(account_id)["target_id"] is None
    desk.client.put(f"{desk.base}/accounts/{account_id}/connection/target", json={"target_id": "b-travel"})
    variant = desk.variant(desk.work(*desk.pictures), "pinterest")

    desk.apis.set_mode("pinterest", "revoked")
    job_id = desk.publish(variant, account_id)
    job = desk.wait(job_id, "queued")
    for _ in range(100):
        if desk.account_out(account_id)["status"] == "logged_out":
            break
        time.sleep(0.05)
    account = desk.account_out(account_id)
    assert account["status"] == "logged_out" and "授权" in (account["status_reason"] or "")
    assert desk.job(job_id)["waiting"] == "账号还没有授权，授权后自动开始"

    desk.apis.set_mode("pinterest", "normal")
    assert desk.authorize(account_id).status_code == 303
    assert desk.connection(account_id)["target_id"] == "b-travel"  # the board choice survives
    job = desk.wait(job_id, "succeeded")
    assert job["receipt_url"].startswith("https://www.pinterest.com/pin/")


def test_tokens_are_refreshed_before_they_lapse(desk: Desk) -> None:
    desk.register("x")
    account_id = desk.connect("x", "樱花 X 3")
    with desk.app.state.session_factory.begin() as session:
        session.execute(
            update(AccountConnection)
            .where(AccountConnection.account_id == uuid.UUID(account_id))
            .values(expires_at=utcnow() - timedelta(minutes=1))
        )
    variant = desk.variant(desk.work(), "x")
    job = desk.wait(desk.publish(variant, account_id))
    assert job["status"] == "succeeded", job["message"]
    with desk.app.state.session_factory() as session:
        row = session.get_one(AccountConnection, uuid.UUID(account_id))
        assert row.refreshed_at is not None and row.expires_at is not None and row.expires_at > utcnow()

    # Keep-alive: a token close to expiry that was not refreshed for days is refreshed in the background.
    with desk.app.state.session_factory.begin() as session:
        session.execute(
            update(AccountConnection)
            .where(AccountConnection.account_id == uuid.UUID(account_id))
            .values(expires_at=utcnow() + timedelta(days=2), refreshed_at=utcnow() - timedelta(days=4))
        )
    with desk.app.state.session_factory.begin() as session:
        assert channels.keep_alive(session, desk.app.state.channel_deps) == 1

    disconnected = desk.client.delete(f"{desk.base}/accounts/{account_id}/connection")
    assert disconnected.status_code == 204
    assert desk.account_out(account_id)["status"] == "logged_out"


def test_official_accounts_have_no_semi_automatic_mode(desk: Desk) -> None:
    desk.register("x")
    account_id = desk.connect("x", "樱花账号")
    variant = desk.variant(desk.work(desk.photo), "x")
    refused = desk.client.post(
        f"{desk.base}/publish",
        json={
            "request_key": f"req-{uuid.uuid4()}",
            "items": [{"variant_id": variant.document_id, "account_ids": [account_id]}],
            "mode": "semi",
        },
    )
    assert refused.status_code == 400, refused.text
    assert refused.json()["error"]["code"] == "semi_auto_unsupported"
    assert desk.client.get(f"{desk.base}/publish/jobs").json()["total"] == 0


def test_official_accounts_have_no_browser(desk: Desk) -> None:
    account_id = desk.account("youtube", "樱花频道")
    out = desk.account_out(account_id)
    assert out["official"] is True
    assert out["status"] == "logged_out" and out["status_label"] == "未授权"
    assert out["environment"]["runner_id"] is None and out["environment"]["proxy_id"] is None

    opened = desk.client.post(f"{desk.base}/accounts/{account_id}/sessions", json={"kind": "check"})
    assert opened.status_code == 409 and opened.json()["error"]["code"] == "official_account"
    runner = desk.client.post(f"{desk.base}/runners", json={"name": "工作室电脑"}).json()
    moved = desk.client.put(
        f"{desk.base}/accounts/{account_id}/environment",
        json={**out["environment"], "runner_id": runner["id"]},
    )
    assert moved.status_code == 409 and moved.json()["error"]["code"] == "official_account"
    batch = desk.client.post(
        f"{desk.base}/accounts/batch", json={"account_ids": [account_id], "change": {"action": "check_login"}}
    ).json()
    assert batch["done"] == [] and "官方接口" in batch["skipped"][0]["reason"]


def test_only_operators_and_up_authorize_accounts(app: FastAPI, desk: Desk) -> None:
    """Authorizing an account is logging it in: the same role as opening its browser."""
    desk.register("x")
    account_id = desk.account("x", "樱花 X 3")
    started = desk.client.post(f"{desk.base}/accounts/{account_id}/connect").json()["url"]
    state = parse_qs(urlsplit(started).query)["state"][0]
    add_member(app, desk.workspace_id, "editor-connect@example.com", "editor")
    login_as(desk.client, "editor-connect@example.com")
    assert desk.client.post(f"{desk.base}/accounts/{account_id}/connect").status_code == 403
    assert desk.client.delete(f"{desk.base}/accounts/{account_id}/connection").status_code == 403
    assert (
        "connect_error="
        in desk.client.get(f"/api/channels/callback?state={state}&code=any", follow_redirects=False).headers[
            "location"
        ]
    )
