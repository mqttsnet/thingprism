import re
from typing import TYPE_CHECKING

from .base import (
    CHALLENGE,
    LOGIN_GATE,
    Challenge,
    Handoff,
    Hooks,
    LoginRequired,
    Portal,
    PostInput,
    Receipt,
    visible_text,
    wait_until,
)

if TYPE_CHECKING:
    from playwright.sync_api import Page


class Adapter:
    """One platform's publishing page. Subclasses set ``platform``, ``portal`` and ``signed_in``."""

    platform: str = ""
    default_origin: str = ""
    login_path: str = "/"
    upload_path: str = "/"
    manage_path: str = "/"
    editor_paths: tuple[str, ...] = ()
    signed_in: re.Pattern[str] = re.compile(r"$^")
    receipt_seconds: float = 50
    """How long to wait for the platform's success message after clicking 发布."""

    def __init__(self, origin: str | None = None) -> None:
        origin = (origin or self.default_origin).rstrip("/")
        self.portal = Portal(
            origin=origin,
            login=origin + self.login_path,
            upload=origin + self.upload_path,
            manage=origin + self.manage_path,
        )

    def start_url(self, kind: str) -> str:
        return {"login": self.portal.login, "finish": self.portal.upload}.get(kind, self.portal.manage)

    def is_authenticated(self, page: "Page") -> bool:
        return visible_text(page, self.signed_in) and not visible_text(page, LOGIN_GATE)

    def open_upload(self, page: "Page", hooks: Hooks) -> None:
        hooks.progress("打开发布页")
        page.goto(self.portal.upload, wait_until="domcontentloaded", timeout=45_000)
        settled = wait_until(
            lambda: (
                self.is_authenticated(page) or visible_text(page, LOGIN_GATE) or visible_text(page, CHALLENGE)
            ),
            20,
        )
        if not settled:
            raise Handoff("发布页没有正常打开，请接管浏览器查看")
        if visible_text(page, CHALLENGE):
            raise Challenge("平台要求验证（验证码、滑块或短信），请接管浏览器处理")
        if not self.is_authenticated(page):
            raise LoginRequired("账号登录已失效，需要重新登录")

    def publish(self, page: "Page", post: PostInput, hooks: Hooks) -> Receipt:  # pragma: no cover - abstract
        raise NotImplementedError
