"""Xianyu: pictures, description and price are filled in; a person checks category, condition
and shipping on the page and publishes. ThingPrism never submits a listing."""

import re
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

from .adapter import Adapter
from .base import Handoff, Hooks, PostInput, Receipt, guard, read_text, set_text, unique, unique_input

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page

HANDOFF = "已填好图片、描述和售价。请在闲鱼核对类目、成色和运费后手动发布，发布后回到 ThingPrism 确认"


class Xianyu(Adapter):
    platform = "xianyu"
    default_origin = "https://www.goofish.com"
    login_path = "/"
    upload_path = "/publish"
    manage_path = "/personal"
    signed_in = re.compile(r"(我的闲鱼|退出登录|发闲置)")

    def _fill_blank(self, page: "Page", locator: "Locator", text: str, what: str) -> None:
        """Write only into an empty field, so the seller's own draft is kept."""
        if read_text(locator).strip():
            return
        set_text(page, locator, text, what)

    def publish(self, page: "Page", post: PostInput, hooks: Hooks) -> Receipt:
        if not post.images:
            raise Handoff("闲鱼宝贝至少需要一张图片")
        self.open_upload(page, hooks)
        query = parse_qs(urlsplit(page.url).query)
        if {"id", "itemId", "editId"} & query.keys():
            raise Handoff("发布页打开了一个已有的宝贝，为避免覆盖已停止")
        guard(page, self.portal, self.upload_path)
        file_input = unique_input(page.locator("input[type=file][accept*='image']"), 12, "图片上传入口")
        hooks.progress(f"上传 {len(post.images)} 张图片")
        file_input.set_input_files([str(p) for p in post.images], timeout=30_000)

        description = unique(
            page.locator("textarea[placeholder*='描述'], [contenteditable=true][data-placeholder*='描述']"),
            30,
            "描述输入框",
        )
        titles = page.get_by_placeholder(re.compile("标题")).filter(visible=True)
        text = post.body
        if titles.count() == 1:
            self._fill_blank(page, titles.first, post.title, "标题")
        elif post.title.strip():
            text = f"{post.title.strip()}\n{text}".strip()
        self._fill_blank(page, description, text, "描述")
        if post.price:
            price = unique(page.get_by_placeholder(re.compile(r"^(¥|价格|售价)")), 10, "售价输入框")
            self._fill_blank(page, price, post.price, "售价")
        guard(page, self.portal, self.upload_path)
        raise Handoff(HANDOFF)
