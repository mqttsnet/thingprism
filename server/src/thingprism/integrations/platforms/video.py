"""Douyin and Kuaishou: one video, a title (Douyin) and a description, then 发布."""

import re
from typing import TYPE_CHECKING

from .adapter import Adapter
from .base import (
    Handoff,
    Hooks,
    PostInput,
    Receipt,
    guard,
    set_text,
    submit,
    unique,
    unique_input,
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

    def _description(self, page: "Page") -> "Locator":
        return page.locator(
            "[contenteditable=true][data-placeholder*='简介'],"
            " [contenteditable=true][data-placeholder*='描述'],"
            " textarea[placeholder*='描述'], textarea[placeholder*='简介']"
        )

    def publish(self, page: "Page", post: PostInput, hooks: Hooks) -> Receipt:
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
        if post.cover or post.options:
            raise Handoff("已填好标题和描述。封面和发布选项需要在平台上设置，设置后手动点发布，再回来确认")

        hooks.progress("等待视频上传完成")
        button = page.get_by_role("button", name=PUBLISH_BUTTON).filter(visible=True)

        def uploaded() -> bool:
            if visible_text(page, UPLOAD_FAILED):
                raise Handoff("视频上传失败，请在平台上查看")
            return not visible_text(page, UPLOADING) and button.count() == 1 and button.first.is_enabled()

        if not wait_until(uploaded, 300, 1.0):
            raise Handoff("视频长时间没有上传完成，或发布按钮不唯一，请在平台上查看")

        def check() -> None:
            guard(page, self.portal, *paths)
            if title is not None:
                verify_text(title, post.title, "标题")
            verify_text(body, text, "描述")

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


class Kuaishou(VideoAdapter):
    platform = "kuaishou"
    default_origin = "https://cp.kuaishou.com"
    login_path = "/"
    upload_path = "/article/publish/video"
    manage_path = "/article/manage/video"
    signed_in = re.compile(r"(内容管理|作品管理|数据中心)")
    has_title = False
    gallery_hint = "快手图文"
