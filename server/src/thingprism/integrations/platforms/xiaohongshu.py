"""Xiaohongshu: a video note or an image note, title, text, cover and options, then 发布."""

import re
from typing import TYPE_CHECKING, ClassVar
from urllib.parse import parse_qs, urlsplit

from .adapter import Adapter
from .base import (
    RECEIPT,
    Control,
    Handoff,
    Hooks,
    PageChanged,
    PostInput,
    Receipt,
    guard,
    page_path,
    receipt,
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
    from playwright.sync_api import Page

PROCESSING = re.compile(r"(上传中|转码中|处理中)")
FAILED = re.compile(r"(上传失败|转码失败)")


class Xiaohongshu(Adapter):
    platform = "xiaohongshu"
    default_origin = "https://creator.xiaohongshu.com"
    login_path = "/login"
    upload_path = "/publish/publish"
    editor_paths = ("/publish/success",)
    manage_path = "/new/note-manager"
    signed_in = re.compile(r"(发布笔记|笔记管理|上传视频|上传图文)")
    controls: ClassVar[dict[str, Control]] = {
        "visibility": Control(
            "可见范围", re.compile("可见范围"), {"public": "公开可见", "private": "仅自己可见"}
        ),
        "declaration": Control(
            "内容声明", re.compile("声明"), {"original": "原创声明", "ai": "笔记含AI合成内容"}
        ),
    }

    def _receipt(self, page: "Page") -> str | None:
        found = receipt(page)
        if found:
            return found
        if urlsplit(page.url).path.endswith("/publish/success") and visible_text(page, RECEIPT):
            return "发布成功"
        return None

    def fill(self, page: "Page", post: PostInput, hooks: Hooks) -> Receipt:
        video = post.format == "video"
        if video and post.video is None:
            raise Handoff("视频笔记缺少视频")
        if not video and not post.images:
            raise Handoff("图文笔记缺少图片")
        self.open_upload(page, hooks)
        query = parse_qs(urlsplit(page.url).query)
        if {"id", "noteId", "editId", "draftId"} & query.keys():
            raise Handoff("发布页打开了一篇已有的笔记，为避免覆盖已停止")
        guard(page, self.portal, self.upload_path)

        tab = page.get_by_text("上传视频" if video else "上传图文", exact=True).filter(visible=True)
        if tab.count() >= 1:
            tab.first.click()
        accept = "video" if video else "image"
        file_input = unique_input(page.locator(f"input[type=file][accept*='{accept}']"), 12, "上传入口")
        files = [str(post.video)] if video else [str(p) for p in post.images]
        if len(files) > 1 and not file_input.evaluate("e => e.multiple"):
            raise PageChanged("上传入口", f"只能选一个文件，页面 {page_path(page)}")
        hooks.progress("上传视频" if video else f"上传 {len(files)} 张图片")
        file_input.set_input_files(files, timeout=30_000)

        title = unique(page.get_by_placeholder(re.compile("标题")), 60, "标题输入框")
        body = unique(
            page.locator("[contenteditable=true][data-placeholder*='正文'], textarea[placeholder*='正文']"),
            10,
            "正文输入框",
        )

        def processed() -> bool:
            if visible_text(page, FAILED):
                raise Handoff("素材上传失败，请在平台上查看")
            return not visible_text(page, PROCESSING)

        hooks.progress("等待素材处理完成")
        if not wait_until(processed, 180, 1.0):
            raise Handoff("素材长时间没有处理完成，请在平台上查看")
        guard(page, self.portal, self.upload_path)
        set_text(page, title, post.title, "标题")
        set_text(page, body, post.body, "正文")
        if post.cover:
            set_cover(page, post.cover, hooks)
        set_options(page, self.controls, post.options, hooks)

        button = page.get_by_role("button", name=re.compile(r"^\s*发布\s*$")).filter(visible=True)
        if not wait_until(lambda: button.count() == 1 and button.first.is_enabled(), 30, 0.5):
            buttons = button.count()
            if buttons != 1:
                found = "没有找到" if buttons == 0 else f"找到 {buttons} 个"
                raise PageChanged("发布按钮", f"素材已处理完，{found}，页面 {page_path(page)}")
            raise Handoff("发布按钮不可用，请在平台上查看")

        def check() -> None:
            guard(page, self.portal, self.upload_path, *self.editor_paths)
            verify_text(title, post.title, "标题")
            verify_text(body, post.body, "正文")
            if post.cover:
                verify_cover(page)
            verify_options(page, self.controls, post.options)

        hooks.progress("提交")
        return submit(
            page,
            button.first,
            hooks,
            check=check,
            hold=post.hold,
            receipt_of=self._receipt,
            seconds=self.receipt_seconds,
        )
