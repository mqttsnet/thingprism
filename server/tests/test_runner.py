"""The adapters and the runner in a real Chromium, against the stand-in sites in tools/mock-platforms."""

import importlib.util
import re
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.integrations import browser as browsers
from thingprism.integrations import platforms
from thingprism.integrations.platforms import base
from thingprism.integrations.platforms.xianyu import HANDOFF
from thingprism.modules.dispatch.embedded import EmbeddedLink
from thingprism.runner.agent import KEEP_SECONDS, Agent, EnvironmentWorker

from .conftest import png_bytes, upload
from .test_content import Editor, doc, figure, para
from .test_variants import Variant

MOCK_SERVER = Path(__file__).resolve().parents[2] / "tools" / "mock-platforms" / "server.py"


def _load_mock() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mock_platforms", MOCK_SERVER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Mock:
    def __init__(self) -> None:
        self.module = _load_mock()
        self.server, self.state = self.module.serve()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.origins = {p: f"{self.url}/{p}" for p in self.module.PLATFORMS}

    def control(self, action: str, **body: Any) -> dict[str, Any]:
        response = httpx2.post(f"{self.url}/_mock/{action}", json=body)
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture(scope="module")
def mock() -> Iterator[Mock]:
    server = Mock()
    yield server
    server.server.shutdown()


@pytest.fixture(autouse=True)
def reset_mock(mock: Mock) -> None:
    mock.control("reset")


@pytest.fixture
def browser(tmp_path: Path) -> Iterator[browsers.Browser]:
    instance = browsers.Browser(
        browsers.BrowserSpec(
            profile_dir=tmp_path / "profile", locale="zh-CN", timezone="Asia/Shanghai", width=1280, height=800
        )
    )
    yield instance
    instance.close()


class Hooks:
    def __init__(self, allow: bool = True) -> None:
        self.allow = allow
        self.steps: list[str] = []
        self.asked = 0

    def progress(self, message: str) -> None:
        self.steps.append(message)

    def submitting(self) -> bool:
        self.asked += 1
        return self.allow


def _file(tmp_path: Path, name: str, data: bytes = b"\x00\x00\x00\x18ftypmp42") -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def _adapter(mock: Mock, platform: str) -> platforms.Adapter:
    adapter = platforms.adapter(platform, mock.origins)
    adapter.receipt_seconds = 3
    return adapter


def test_the_browser_is_installed() -> None:
    assert browsers.available() is not None, "run: playwright install --with-deps --no-shell chromium"


def test_a_video_is_published_with_title_and_description(
    mock: Mock, browser: browsers.Browser, tmp_path: Path
) -> None:
    mock.control("login", platform="douyin")
    hooks = Hooks()
    post = platforms.PostInput(
        format="video",
        title="春天的陶杯",
        text="青色的釉面。\n适合每天喝茶",
        tags=["陶瓷", "手作"],
        video=_file(tmp_path, "cup.mp4"),
    )
    receipt = _adapter(mock, "douyin").publish(browser.new_page(), post, hooks)
    assert receipt.message == "发布成功"
    [sent] = mock.state.posts["douyin"]
    assert sent["title"] == "春天的陶杯"
    assert sent["text"].split() == ["青色的釉面。", "适合每天喝茶", "#陶瓷", "#手作"]
    assert sent["files"] == ["cup.mp4"]
    assert hooks.asked == 1 and hooks.steps[-1] == "提交"


def test_without_a_title_field_the_title_leads_the_description(
    mock: Mock, browser: browsers.Browser, tmp_path: Path
) -> None:
    mock.control("login", platform="kuaishou")
    post = platforms.PostInput(
        format="video", title="春天的陶杯", text="青色的釉面。", tags=[], video=_file(tmp_path, "cup.mp4")
    )
    _adapter(mock, "kuaishou").publish(browser.new_page(), post, Hooks())
    assert mock.state.posts["kuaishou"][0]["text"].split() == ["春天的陶杯", "青色的釉面。"]


def test_an_image_note_with_several_pictures(mock: Mock, browser: browsers.Browser, tmp_path: Path) -> None:
    mock.control("login", platform="xiaohongshu")
    images = [_file(tmp_path, f"{n}.png", png_bytes(n)) for n in (1, 2, 3)]
    post = platforms.PostInput(
        format="images", title="手作陶杯", text="三种釉色", tags=["陶瓷"], images=images
    )
    receipt = _adapter(mock, "xiaohongshu").publish(browser.new_page(), post, Hooks())
    assert (
        receipt.message == "发布成功" and receipt.url is not None and receipt.url.endswith("/publish/success")
    )
    sent = mock.state.posts["xiaohongshu"][0]
    assert sent["format"] == "images" and sent["files"] == ["1.png", "2.png", "3.png"]
    assert sent["title"] == "手作陶杯"


@pytest.mark.parametrize(
    ("platform", "options", "chosen"),
    [
        (
            "douyin",
            {"visibility": "private", "allow_download": "disallow", "declaration": "ai"},
            {"visibility": "仅自己可见", "allow_download": "不允许", "declaration": "内容由AI生成"},
        ),
        ("kuaishou", {"allow_download": "disallow"}, {"visibility": "公开", "allow_download": "不允许"}),
        (
            "xiaohongshu",
            {"declaration": "ai"},
            {"visibility": "公开可见", "declaration": "笔记含AI合成内容"},
        ),
    ],
)
def test_the_cover_and_the_options_are_set_on_the_page(
    platform: str,
    options: dict[str, str],
    chosen: dict[str, str],
    mock: Mock,
    browser: browsers.Browser,
    tmp_path: Path,
) -> None:
    mock.control("login", platform=platform)
    post = platforms.PostInput(
        format="video",
        title="春天的陶杯",
        text="青色的釉面。",
        tags=[],
        video=_file(tmp_path, "cup.mp4"),
        cover=_file(tmp_path, "cover.png", png_bytes(7)),
        options=options,
    )
    hooks = Hooks()
    receipt = _adapter(mock, platform).publish(browser.new_page(), post, hooks)
    assert receipt.message == "发布成功"
    [sent] = mock.state.posts[platform]
    assert sent["cover"] == "cover.png"
    assert sent["settings"] == chosen
    assert "上传封面" in hooks.steps


def test_an_option_the_page_does_not_offer_is_left_to_a_person(
    mock: Mock, browser: browsers.Browser, tmp_path: Path
) -> None:
    mock.control("login", platform="kuaishou")
    post = platforms.PostInput(
        format="video",
        title="陶杯",
        text="釉色",
        tags=[],
        video=_file(tmp_path, "cup.mp4"),
        options={"declaration": "ai"},
    )
    hooks = Hooks()
    with pytest.raises(platforms.Handoff, match="发布选项需要在平台上设置"):
        _adapter(mock, "kuaishou").publish(browser.new_page(), post, hooks)
    assert hooks.asked == 0 and mock.state.posts["kuaishou"] == []


def test_a_listing_is_filled_in_and_left_for_the_seller(
    mock: Mock, browser: browsers.Browser, tmp_path: Path
) -> None:
    mock.control("login", platform="xianyu")
    page = browser.new_page()
    post = platforms.PostInput(
        format="images",
        title="陶杯一只",
        text="九成新，无磕碰",
        tags=[],
        price="88",
        images=[_file(tmp_path, "a.png", png_bytes(1))],
    )
    hooks = Hooks()
    with pytest.raises(platforms.Handoff) as handoff:
        _adapter(mock, "xianyu").publish(page, post, hooks)
    assert str(handoff.value) == HANDOFF
    assert hooks.asked == 0 and mock.state.posts["xianyu"] == []
    assert page.get_by_placeholder("¥0.00").input_value() == "88"
    assert page.locator("textarea").input_value().split() == ["陶杯一只", "九成新，无磕碰"]


@pytest.mark.parametrize("platform", ["douyin", "kuaishou", "xiaohongshu"])
def test_a_semi_automatic_post_is_filled_in_and_left_before_publishing(
    platform: str, mock: Mock, browser: browsers.Browser, tmp_path: Path
) -> None:
    mock.control("login", platform=platform)
    page = browser.new_page()
    post = platforms.PostInput(
        format="video",
        title="春天的陶杯",
        text="青色的釉面。",
        tags=["陶瓷"],
        video=_file(tmp_path, "cup.mp4"),
        hold=True,
    )
    hooks = Hooks()
    with pytest.raises(platforms.Handoff) as handoff:
        _adapter(mock, platform).publish(page, post, hooks)
    assert str(handoff.value) == platforms.READY
    # Uploaded and filled in, the publish button ready, and nothing asked or sent.
    assert hooks.asked == 0 and mock.state.posts[platform] == []
    assert page.get_by_role("button", name="发布", exact=True).is_enabled()
    filled = page.locator("textarea, [contenteditable=true]").first
    assert "青色的釉面。" in (filled.input_value() if platform == "kuaishou" else filled.inner_text())


def test_pages_left_for_a_person_close_after_a_while() -> None:
    """A member may publish a filled-in post elsewhere and only tell the server: the page goes."""

    class Page:
        closed = False

        def close(self) -> None:
            self.closed = True

    old, fresh = uuid.uuid4(), uuid.uuid4()
    pages = {old: Page(), fresh: Page()}
    now = time.monotonic()
    worker = SimpleNamespace(kept=dict(pages), kept_at={old: now - KEEP_SECONDS - 1, fresh: now})
    EnvironmentWorker._expire_kept(worker)  # type: ignore[arg-type]
    assert list(worker.kept) == [fresh] and list(worker.kept_at) == [fresh]
    assert pages[old].closed and not pages[fresh].closed


def test_signed_out_and_platform_checks_stop_before_anything_is_sent(
    mock: Mock, browser: browsers.Browser, tmp_path: Path
) -> None:
    video = _file(tmp_path, "cup.mp4")
    post = platforms.PostInput(format="video", title="陶杯", text="釉色", tags=[], video=video)
    with pytest.raises(platforms.LoginRequired):
        _adapter(mock, "douyin").publish(browser.new_page(), post, Hooks())
    mock.control("login", platform="douyin")
    mock.control("mode", platform="douyin", mode="challenge")
    with pytest.raises(platforms.Challenge):
        _adapter(mock, "douyin").publish(browser.new_page(), post, Hooks())
    mock.control("mode", platform="douyin", mode="upload-fails")
    with pytest.raises(platforms.Handoff, match="上传失败"):
        _adapter(mock, "douyin").publish(browser.new_page(), post, Hooks())
    gallery = platforms.PostInput(format="images", title="陶杯", text="", tags=[], images=[video])
    with pytest.raises(platforms.Handoff, match="手动上传"):
        _adapter(mock, "douyin").publish(browser.new_page(), gallery, Hooks())
    assert mock.state.posts["douyin"] == []


def test_the_button_is_clicked_only_with_the_servers_agreement(
    mock: Mock, browser: browsers.Browser, tmp_path: Path
) -> None:
    mock.control("login", platform="douyin")
    post = platforms.PostInput(
        format="video", title="陶杯", text="釉色", tags=[], video=_file(tmp_path, "cup.mp4")
    )
    with pytest.raises(platforms.Superseded):
        _adapter(mock, "douyin").publish(browser.new_page(), post, Hooks(allow=False))
    assert mock.state.posts["douyin"] == []

    # Clicked, but no success message: maybe published. A person has to check (R4).
    mock.control("mode", platform="douyin", mode="no-receipt")
    with pytest.raises(platforms.Handoff, match="没有看到平台的成功提示"):
        _adapter(mock, "douyin").publish(browser.new_page(), post, Hooks())
    assert len(mock.state.posts["douyin"]) == 1


@pytest.mark.parametrize(("platform", "step"), [("douyin", "视频上传入口"), ("xianyu", "图片上传入口")])
def test_a_changed_page_is_reported_as_a_page_change_and_nothing_is_sent(
    platform: str, step: str, mock: Mock, browser: browsers.Browser, tmp_path: Path
) -> None:
    """The site was redesigned: its upload input no longer says which files it takes. Signed in,
    no check showing, the page loaded: a page change at that step, not a hand-off."""
    mock.control("login", platform=platform)
    mock.control("mode", platform=platform, mode="page-changed")
    post = platforms.PostInput(
        format="video" if platform == "douyin" else "images",
        title="陶杯",
        text="釉色",
        tags=[],
        video=_file(tmp_path, "cup.mp4") if platform == "douyin" else None,
        images=[] if platform == "douyin" else [_file(tmp_path, "a.png", png_bytes(1))],
    )
    hooks = Hooks()
    with pytest.raises(platforms.PageChanged) as changed:
        _adapter(mock, platform).publish(browser.new_page(), post, hooks)
    assert changed.value.step == step
    assert changed.value.detail.startswith("没有找到，页面 /") and "?" not in changed.value.detail
    assert str(changed.value).startswith(f"平台页面变了：{step}")
    assert hooks.asked == 0 and mock.state.posts[platform] == []

    # A platform check on the changed page is still a platform check, and a signed-out account
    # still has to sign in again: neither is a page change.
    mock.control("mode", platform=platform, mode="challenge")
    with pytest.raises(platforms.Challenge):
        _adapter(mock, platform).publish(browser.new_page(), post, Hooks())
    mock.control("mode", platform=platform, mode="page-changed")
    mock.control("logout", platform=platform)
    with pytest.raises(platforms.LoginRequired):
        _adapter(mock, platform).publish(browser.new_page(), post, Hooks())


def test_a_missing_step_is_a_page_change_only_on_a_page_that_has_loaded(
    browser: browsers.Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(base, "SETTLE_SECONDS", 1.0)
    monkeypatch.setattr(base, "GRACE_SECONDS", 1.0)
    page = browser.new_page()
    page.set_content("<p>发布笔记</p><button>发布</button><button>发布</button>")
    with pytest.raises(platforms.PageChanged) as missing:
        base.unique(page.get_by_placeholder("标题"), 0.5, "标题输入框")
    assert missing.value.step == "标题输入框" and missing.value.detail.startswith("没有找到")
    with pytest.raises(platforms.PageChanged, match="找到 2 个"):
        base.unique(page.get_by_role("button", name="发布"), 0.5, "发布按钮")
    with pytest.raises(platforms.PageChanged, match="视频上传入口"):
        base.unique_input(page.locator("input[type=file]"), 0.5, "视频上传入口")
    # A field that appears a moment after its wait, on a loaded page, is found.
    page.evaluate(
        "setTimeout(() => document.body.append(Object.assign(document.createElement('input'),"
        " {placeholder: '标题'})), 700)"
    )
    assert base.unique(page.get_by_placeholder("标题"), 0.2, "标题输入框").is_visible()

    # A page still loading (a picture that never arrives) is the network, not a changed page.
    slow = browser.new_page()
    slow.route("**/stalled.png", lambda route: None)
    slow.set_content(
        "<p>发布笔记</p><img src='https://stalled.test/stalled.png'>", wait_until="domcontentloaded"
    )
    with pytest.raises(platforms.Handoff, match="没有加载完"):
        base.unique(slow.get_by_placeholder("标题"), 0.5, "标题输入框")
    with pytest.raises(platforms.Handoff, match="没有加载完"):
        base.unique_input(slow.locator("input[type=file]"), 0.5, "上传入口")

    # Loaded, but still uploading: the next step has not come yet.
    busy = browser.new_page()
    busy.set_content("<p>发布笔记</p><p>上传中 30%</p>")
    with pytest.raises(platforms.Handoff, match="上传或处理中"):
        base.unique(busy.get_by_placeholder("标题"), 0.5, "标题输入框")


def test_a_login_check_reads_the_page_and_sends_nothing(mock: Mock, browser: browsers.Browser) -> None:
    adapter = _adapter(mock, "xiaohongshu")
    assert adapter.check_login(browser.new_page()) == "signed_out"
    mock.control("login", platform="xiaohongshu")
    assert adapter.check_login(browser.new_page()) == "signed_in"
    mock.control("mode", platform="xiaohongshu", mode="challenge")
    assert adapter.check_login(browser.new_page()) == "challenge"
    assert mock.state.posts["xiaohongshu"] == []


# ---------------------------------------------------------------- the runner, end to end


def _wait(check: Any, seconds: float = 60) -> Any:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.3)
    raise AssertionError("timed out")


def _until_online(client: TestClient, base: str, runner_id: str) -> None:
    """The agent says hello from its own thread. A session asked for before that finds the runner
    offline, so wait for the runner list to show it online."""
    _wait(lambda: any(r["id"] == runner_id and r["online"] for r in client.get(f"{base}/runners").json()))


def test_a_login_outlives_its_pages_and_the_browser(mock: Mock, tmp_path: Path) -> None:
    """Chromium drops cookies without an expiry when its last page closes or it exits."""
    adapter = _adapter(mock, "xiaohongshu")
    spec = browsers.BrowserSpec(
        profile_dir=tmp_path / "profile", locale="zh-CN", timezone="Asia/Shanghai", width=1280, height=800
    )

    def signed_in(browser: browsers.Browser) -> bool:
        page = browser.new_page()
        page.goto(adapter.portal.upload)
        page.get_by_text(re.compile("上传图文|扫码登录")).first.wait_for()
        result = adapter.is_authenticated(page)
        page.close()
        return result

    browser = browsers.Browser(spec)
    try:
        page = browser.new_page()
        page.goto(adapter.start_url("login"))
        page.get_by_text("模拟扫码登录").click()
        page.wait_for_url(re.compile("/new/note-manager"))
        assert [c.get("expires") for c in browser.context.cookies()] == [-1]
        for p in browser.pages():
            p.close()
        assert browser.pages() == []
        assert signed_in(browser)
    finally:
        browser.close()

    browser = browsers.Browser(spec)
    try:
        assert signed_in(browser)
    finally:
        browser.close()
    mock.control("logout", platform="xiaohongshu")
    browser = browsers.Browser(spec)
    try:
        assert not signed_in(browser)
    finally:
        browser.close()


def test_a_profile_left_locked_by_a_stopped_container_opens(tmp_path: Path) -> None:
    """A recreated container has a new host name; Chromium's lock from the old one must not block it."""
    spec = browsers.BrowserSpec(
        profile_dir=tmp_path / "profile", locale="zh-CN", timezone="Asia/Shanghai", width=1280, height=800
    )
    browsers.Browser(spec).close()
    # What a container stopped while its browser ran leaves behind.
    (spec.profile_dir / "SingletonLock").symlink_to("43a25bf9985b-393")
    (spec.profile_dir / "SingletonCookie").symlink_to("1234567890")

    browser = browsers.Browser(spec)
    try:
        assert browser.new_page().evaluate("1 + 1") == 2
        # While it runs, the profile is not handed to a second browser.
        with pytest.raises(browsers.ProfileInUse):
            browsers.Browser(spec)
        assert browser.new_page().evaluate("2 + 2") == 4
    finally:
        browser.close()
    browsers.Browser(spec).close()


def test_the_runner_logs_in_and_publishes(
    app: FastAPI, client: TestClient, workspace_id: str, mock: Mock, tmp_path: Path
) -> None:
    base = f"/api/workspaces/{workspace_id}"
    runner = client.post(f"{base}/runners", json={"name": "本机"}).json()
    account = client.post(
        f"{base}/accounts", json={"platform": "xiaohongshu", "name": "主号", "runner_id": runner["id"]}
    ).json()
    agent = Agent(
        EmbeddedLink(
            app.state.session_factory,
            uuid.UUID(runner["id"]),
            box=app.state.secret_box,
            hub=app.state.session_hub,
            store=app.state.blob_store,
            check_url=f"{mock.url}/ipinfo",
        ),
        tmp_path,
        version="test",
        origins=mock.origins,
    )
    stop = threading.Event()
    thread = threading.Thread(target=agent.run, args=(stop,), daemon=True)
    thread.start()
    _until_online(client, base, runner["id"])
    try:
        # Log in: the member watches the page and signs in on it (the site keeps the login in a
        # session cookie); once the site shows the account, it is active.
        sid = client.post(f"{base}/accounts/{account['id']}/sessions", json={"kind": "login"}).json()["id"]
        _wait(lambda: client.get(f"{base}/browser-sessions/{sid}/frame").status_code == 200)
        frame = client.get(f"{base}/browser-sessions/{sid}/frame")
        assert frame.content[:2] == b"\xff\xd8"
        keys = [{"type": "key", "key": "Tab"}, {"type": "key", "key": "Enter"}]
        client.post(f"{base}/browser-sessions/{sid}/input", json={"actions": keys})
        _wait(lambda: client.get(f"{base}/accounts/{account['id']}").json()["status"] == "active")
        client.post(f"{base}/browser-sessions/{sid}/close")
        _wait(lambda: client.get(f"{base}/browser-sessions/{sid}").json()["status"] == "closed")
        _wait(lambda: client.get(f"{base}/accounts/{account['id']}").json()["lease"] is None)

        image = upload(client, workspace_id, "cup.png", png_bytes(5))
        editor = Editor(client, workspace_id, title="手作陶杯")
        editor.save("手作陶杯", doc(para("青色的釉面。"), figure(image["id"], "")))
        work = client.post(
            f"{base}/works/{editor.work['id']}/variants", json={"platforms": ["xiaohongshu"]}
        ).json()
        variant = Variant(
            client, workspace_id, next(d["id"] for d in work["documents"] if d["kind"] == "variant")
        )
        variant.edit(fields={"tags": ["陶瓷"]})
        job = client.post(
            f"{base}/publish",
            json={
                "request_key": "runner-e2e-1",
                "items": [{"variant_id": variant.document_id, "account_ids": [account["id"]]}],
            },
        ).json()["jobs"][0]

        done = _wait(
            lambda: (
                (j := client.get(f"{base}/publish/jobs/{job['id']}").json())["status"]
                in {"succeeded", "failed", "awaiting_confirmation"}
                and j
            )
        )
        assert done["status"] == "succeeded", done["message"]
        assert done["completed_by"] == "platform" and done["receipt_url"].endswith("/publish/success")
        [sent] = mock.state.posts["xiaohongshu"]
        assert sent["title"] == "手作陶杯" and sent["files"] == ["cup.png"]
        assert sent["text"].split() == ["青色的釉面。", "#陶瓷"]
        assert [a["outcome"] for a in done["attempts_detail"]] == ["succeeded"]

        # Semi-automatic: filled in on the platform and left open for the member; nothing sent.
        semi = client.post(
            f"{base}/publish",
            json={
                "request_key": "runner-e2e-2",
                "items": [{"variant_id": variant.document_id, "account_ids": [account["id"]]}],
                "mode": "semi",
            },
        ).json()["jobs"][0]
        held = _wait(
            lambda: (
                (j := client.get(f"{base}/publish/jobs/{semi['id']}").json())["status"]
                in {"succeeded", "failed", "awaiting_confirmation"}
                and j
            )
        )
        assert held["status"] == "awaiting_confirmation", held["message"]
        assert held["status_label"] == "待你发布" and held["message"] == platforms.READY
        assert len(mock.state.posts["xiaohongshu"]) == 1
        assert any(uuid.UUID(semi["id"]) in w.kept for w in agent._workers.values())
    finally:
        stop.set()
        thread.join(timeout=20)


def test_the_runner_checks_logins_in_the_background(
    app: FastAPI, client: TestClient, workspace_id: str, mock: Mock, tmp_path: Path
) -> None:
    base = f"/api/workspaces/{workspace_id}"
    runner = client.post(f"{base}/runners", json={"name": "本机"}).json()
    account = client.post(
        f"{base}/accounts", json={"platform": "xiaohongshu", "name": "主号", "runner_id": runner["id"]}
    ).json()
    # Through the mock, which is also a forward proxy, so the check sees an exit address.
    port = int(mock.url.rsplit(":", 1)[1])
    proxy = client.post(f"{base}/proxies", json={"name": "本地", "host": "127.0.0.1", "port": port}).json()
    env = client.put(
        f"{base}/accounts/{account['id']}/environment",
        json={"runner_id": runner["id"], "proxy_id": proxy["id"]},
    )
    assert env.status_code == 200, env.text
    agent = Agent(
        EmbeddedLink(
            app.state.session_factory,
            uuid.UUID(runner["id"]),
            box=app.state.secret_box,
            hub=app.state.session_hub,
            store=app.state.blob_store,
            check_url=f"{mock.url}/ipinfo",
        ),
        tmp_path,
        version="test",
        origins=mock.origins,
    )
    stop = threading.Event()
    thread = threading.Thread(target=agent.run, args=(stop,), daemon=True)
    thread.start()
    _until_online(client, base, runner["id"])

    def check() -> dict[str, Any]:
        sid = client.post(f"{base}/accounts/{account['id']}/sessions", json={"kind": "check"}).json()["id"]
        _wait(lambda: client.get(f"{base}/browser-sessions/{sid}").json()["status"] in {"closed", "failed"})
        return client.get(f"{base}/accounts/{account['id']}").json()

    try:
        found = check()
        assert found["status"] == "logged_out" and found["last_checked_at"] is not None
        assert found["environment"]["exit_ip"] == "203.0.113.10"
        assert found["lease"] is None
        mock.control("login", platform="xiaohongshu")
        assert check()["status"] == "active"
        mock.control("mode", platform="xiaohongshu", mode="challenge")
        assert check()["status"] == "needs_verification"
        # Nobody was watching: the browser opened for the checks is closed again.
        [worker] = agent._workers.values()  # pyright: ignore[reportPrivateUsage]
        _wait(lambda: worker.browser is None and not worker.busy, 20)
        assert mock.state.posts["xiaohongshu"] == []
    finally:
        stop.set()
        thread.join(timeout=20)


def test_the_runner_reports_a_changed_page_and_the_job_fails_without_sending(
    app: FastAPI, client: TestClient, workspace_id: str, mock: Mock, tmp_path: Path
) -> None:
    base_url = f"/api/workspaces/{workspace_id}"
    runner = client.post(f"{base_url}/runners", json={"name": "本机"}).json()
    account = client.post(
        f"{base_url}/accounts", json={"platform": "xiaohongshu", "name": "主号", "runner_id": runner["id"]}
    ).json()
    mock.control("login", platform="xiaohongshu")
    agent = Agent(
        EmbeddedLink(
            app.state.session_factory,
            uuid.UUID(runner["id"]),
            box=app.state.secret_box,
            hub=app.state.session_hub,
            store=app.state.blob_store,
            check_url=f"{mock.url}/ipinfo",
        ),
        tmp_path,
        version="test",
        origins=mock.origins,
    )
    stop = threading.Event()
    thread = threading.Thread(target=agent.run, args=(stop,), daemon=True)
    thread.start()
    _until_online(client, base_url, runner["id"])
    try:
        # The site counts every browser as signed in: a login check makes the account active.
        sid = client.post(f"{base_url}/accounts/{account['id']}/sessions", json={"kind": "check"}).json()[
            "id"
        ]
        _wait(lambda: client.get(f"{base_url}/browser-sessions/{sid}").json()["status"] == "closed")
        assert client.get(f"{base_url}/accounts/{account['id']}").json()["status"] == "active"

        mock.control("mode", platform="xiaohongshu", mode="page-changed")
        image = upload(client, workspace_id, "cup.png", png_bytes(5))
        editor = Editor(client, workspace_id, title="手作陶杯")
        editor.save("手作陶杯", doc(para("青色的釉面。"), figure(image["id"], "")))
        work = client.post(
            f"{base_url}/works/{editor.work['id']}/variants", json={"platforms": ["xiaohongshu"]}
        ).json()
        variant = next(d["id"] for d in work["documents"] if d["kind"] == "variant")
        job = client.post(
            f"{base_url}/publish",
            json={
                "request_key": "runner-page-changed",
                "items": [{"variant_id": variant, "account_ids": [account["id"]]}],
            },
        ).json()["jobs"][0]

        done = _wait(
            lambda: (
                (j := client.get(f"{base_url}/publish/jobs/{job['id']}").json())["status"]
                in {"succeeded", "failed", "awaiting_confirmation"}
                and j
            )
        )
        assert done["status"] == "failed", done["message"]
        assert done["reason"] == "page_changed" and done["reason_step"] == "上传入口"
        assert done["message"].startswith("平台页面变了：上传入口") and not done["needs_review"]
        [attempt] = done["attempts_detail"]
        assert attempt["outcome"] == "page_changed" and attempt["step"] == "上传入口"
        assert mock.state.posts["xiaohongshu"] == []
        # One page change on one account is not enough to pause the platform.
        assert client.get(f"{base_url}/publish/pauses").json() == []
        # Nothing is left open for a person: the job failed before anything was sent.
        assert not any(uuid.UUID(job["id"]) in w.kept for w in agent._workers.values())  # pyright: ignore[reportPrivateUsage]
    finally:
        stop.set()
        thread.join(timeout=20)
