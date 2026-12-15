"""Douyin and Kuaishou: one video, a title (Douyin), a description, the cover and the post's
options, then 发布."""

import re
from typing import TYPE_CHECKING, ClassVar

from .adapter import Adapter
from .base import (
    Control,
    Handoff,
    Hooks,
    PageChanged,
    PostInput,
    Receipt,
    guard,
    page_path,
    set_cover,
    set_options,
    set_text,
    submit,
    unique,
    unique_input,
    verify_cover,
    verify_options,
    verify_text,
    visible_text,
    wait_until,
)

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page

PUBLISH_BUTTON = re.compile(r"^\s*(立即|确认)?发布\s*$")
UPLOADING = re.compile(r"(取消上传|上传中|正在上传)")
UPLOAD_FAILED = re.compile(r"(上传失败|转码失败)")


class VideoAdapter(Adapter):
    has_title = True
    gallery_hint = "图文作品"
    upload_seconds: float = 300
    """How long the video may take to upload before the page is handed to a person."""

    def _description(self, page: "Page") -> "Locator":
        return page.locator(
            "[contenteditable=true][data-placeholder*='简介'],"
            " [contenteditable=true][data-placeholder*='描述'],"
            " textarea[placeholder*='描述'], textarea[placeholder*='简介']"
        )

    def fill(self, page: "Page", post: PostInput, hooks: Hooks) -> Receipt:
        if post.format != "video" or post.video is None:
            raise Handoff(f"{self.gallery_hint}需要在平台上手动上传：请接管浏览器完成后回来确认")
        self.open_upload(page, hooks)
        paths = (self.upload_path, *self.editor_paths)
        guard(page, self.portal, *paths)
        file_input = unique_input(page.locator("input[type=file][accept*='video']"), 12.5, "视频上传入口")
        hooks.progress("上传视频")
        file_input.set_input_files(str(post.video), timeout=10_000)

        title = (
            unique(page.get_by_placeholder(re.compile("标题")), 60, "标题输入框") if self.has_title else None
        )
        body = unique(self._description(page), 60 if not self.has_title else 10, "描述输入框")
        guard(page, self.portal, *paths)
        text = post.body if title is not None else f"{post.title.strip()}\n{post.body}".strip()
        if title is not None:
            set_text(page, title, post.title, "标题")
        set_text(page, body, text, "描述")
        if post.cover:
            set_cover(page, post.cover, hooks)
        set_options(page, self.controls, post.options, hooks)

        hooks.progress("等待视频上传完成")
        button = page.get_by_role("button", name=PUBLISH_BUTTON).filter(visible=True)

        def uploaded() -> bool:
            if visible_text(page, UPLOAD_FAILED):
                raise Handoff("视频上传失败，请在平台上查看")
            return not visible_text(page, UPLOADING) and button.count() == 1 and button.first.is_enabled()

        if not wait_until(uploaded, self.upload_seconds, 1.0):
            if visible_text(page, UPLOADING):
                raise Handoff("视频长时间没有上传完成，请在平台上查看")
            buttons = button.count()
            if buttons != 1:
                found = "没有找到" if buttons == 0 else f"找到 {buttons} 个"
                raise PageChanged("发布按钮", f"视频已上传完，{found}，页面 {page_path(page)}")
            raise Handoff("视频上传后发布按钮一直不能点，请在平台上查看")

        def check() -> None:
            guard(page, self.portal, *paths)
            if title is not None:
                verify_text(title, post.title, "标题")
            verify_text(body, text, "描述")
            if post.cover:
                verify_cover(page)
            verify_options(page, self.controls, post.options)

        hooks.progress("提交")
        return submit(page, button.first, hooks, check=check, hold=post.hold, seconds=self.receipt_seconds)


class Douyin(VideoAdapter):
    platform = "douyin"
    default_origin = "https://creator.douyin.com"
    login_path = "/"
    upload_path = "/creator-micro/content/upload"
    editor_paths = ("/creator-micro/content/post/video",)
    manage_path = "/creator-micro/content/manage"
    signed_in = re.compile(r"(内容管理|作品管理|数据中心)")
    gallery_hint = "抖音图文"
    controls: ClassVar[dict[str, Control]] = {
        "visibility": Control(
            "可见范围", re.compile("谁可以看"), {"public": "公开", "private": "仅自己可见"}
        ),
        "allow_download": Control(
            "下载权限", re.compile("保存权限|下载"), {"allow": "允许", "disallow": "不允许"}
        ),
        "declaration": Control("作品声明", re.compile("声明"), {"original": "原创", "ai": "内容由AI生成"}),
    }


class Kuaishou(VideoAdapter):
    platform = "kuaishou"
    default_origin = "https://cp.kuaishou.com"
    login_path = "/"
    upload_path = "/article/publish/video"
    manage_path = "/article/manage/video"
    signed_in = re.compile(r"(内容管理|作品管理|数据中心)")
    has_title = False
    gallery_hint = "快手图文"
    controls: ClassVar[dict[str, Control]] = {
        "visibility": Control(
            "可见范围", re.compile("谁可以看"), {"public": "公开", "private": "仅自己可见"}
        ),
        "allow_download": Control("下载权限", re.compile("下载"), {"allow": "允许", "disallow": "不允许"}),
    }
