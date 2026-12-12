import re
from typing import TYPE_CHECKING, ClassVar, Literal

from .base import (
    CHALLENGE,
    LOGIN_GATE,
    Challenge,
    Control,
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

LoginState = Literal["signed_in", "signed_out", "challenge"]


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
    controls: ClassVar[dict[str, Control]] = {}
    """The post options the publishing page offers (visibility, download, declaration) and how
    each choice is labelled there. An option the page does not offer hands the page to a person."""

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

    def login_state(self, page: "Page", seconds: float = 20) -> LoginState | None:
        """Wait until the open page shows whether the account is signed in. A platform check wins
        over everything else on the page; None when the page shows none of the three in time."""
        found: list[LoginState] = []

        def settled() -> bool:
            if visible_text(page, CHALLENGE):
                found.append("challenge")
            elif self.is_authenticated(page):
                found.append("signed_in")
            elif visible_text(page, LOGIN_GATE):
                found.append("signed_out")
            return bool(found)

        wait_until(settled, seconds)
        return found[-1] if found else None

    def check_login(self, page: "Page") -> LoginState | None:
        """Open the publishing page, as a post would, and say whether the account is signed in.
        Nothing is filled in or sent."""
        page.goto(self.portal.upload, wait_until="domcontentloaded", timeout=45_000)
        return self.login_state(page)

    def open_upload(self, page: "Page", hooks: Hooks) -> None:
        hooks.progress("打开发布页")
        page.goto(self.portal.upload, wait_until="domcontentloaded", timeout=45_000)
        state = self.login_state(page)
        if state is None:
            raise Handoff("发布页没有正常打开，请接管浏览器查看")
        if state == "challenge":
            raise Challenge("平台要求验证（验证码、滑块或短信），请接管浏览器处理")
        if state == "signed_out":
            raise LoginRequired("账号登录已失效，需要重新登录")

    def publish(self, page: "Page", post: PostInput, hooks: Hooks) -> Receipt:  # pragma: no cover - abstract
        raise NotImplementedError
