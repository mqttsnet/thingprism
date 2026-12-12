"""What every platform adapter shares: outcomes, guards, filling text and reading receipts.

An adapter fills in the platform's own publishing page the way a person would, in the account's
own browser. It never solves a platform check, never retries a submit and never guesses: when a
page does not look the way it expects, it stops and hands the page to a person (``Handoff``).
"""

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page

log = logging.getLogger("thingprism.platforms")


class Outcome(Exception):
    """Base of the ways an attempt ends without the platform's receipt."""


class Handoff(Outcome):
    """A person has to finish or check on the platform. The page is left open for them."""


class SetupIssue(Outcome):
    """Could not start (missing file, unsupported format). Nothing was submitted."""


class LoginRequired(Outcome):
    """The account is not signed in. Nothing was submitted."""


class Challenge(Outcome):
    """The platform asks for a check (captcha, slider, SMS code). A person has to take over."""


class Superseded(Outcome):
    """The server refused this attempt (cancelled, superseded or blocked); stop quietly."""


class Hooks(Protocol):
    def progress(self, message: str) -> None: ...

    def submitting(self) -> bool:
        """Ask the server before the final click. False: do not click."""
        ...


@dataclass(frozen=True, slots=True)
class Receipt:
    message: str
    url: str | None = None


@dataclass(frozen=True, slots=True)
class PostInput:
    format: str
    title: str
    text: str
    tags: list[str]
    options: dict[str, str] = field(default_factory=dict)
    price: str | None = None
    images: list[Path] = field(default_factory=list)
    video: Path | None = None
    cover: Path | None = None
    hold: bool = False
    """Semi-automatic: fill everything in, then stop before the final publish button (``Handoff``)."""

    @property
    def body(self) -> str:
        """The text with its topics on the last line, as people type them."""
        topics = " ".join(f"#{tag}" for tag in self.tags)
        return f"{self.text.strip()}\n\n{topics}".strip() if topics else self.text.strip()


@dataclass(frozen=True, slots=True)
class Portal:
    origin: str
    login: str
    upload: str
    manage: str

    def url(self, path: str) -> str:
        return self.origin.rstrip("/") + path


CHALLENGE = re.compile(r"(验证码|滑块|安全验证|请完成验证|拖动|人机验证|身份验证|请使用正常浏览器|访问受限)")
LOGIN_GATE = re.compile(r"(扫码登录|手机号登录|密码登录|验证码登录)")
RECEIPT = re.compile(r"(发布成功|提交成功|已提交审核|已发布)")
RECEIPT_AREAS = (
    "[role=alert], [role=status], [role=dialog], [aria-live], "
    "[class*=toast], [class*=Toast], [class*=message], [class*=notice], [class*=success]"
)
READY = "内容已经填好，停在了发布前。打开页面核对后在平台上点发布，发完回来点「已在平台发布」"
"""The hand-off of a semi-automatic post, filled in and checked."""
EDITABLE = "input, textarea, [contenteditable=true], [contenteditable=''], [class*=preview], [class*=Preview]"


def _visible(locator: "Locator") -> "Locator":
    return locator.filter(visible=True)


def visible_text(page: "Page", pattern: re.Pattern[str]) -> bool:
    try:
        return _visible(page.get_by_text(pattern)).count() > 0
    except Exception:
        return False


def on_portal(page: "Page", portal: Portal, *paths: str) -> bool:
    current = urlsplit(page.url)
    origin = urlsplit(portal.origin)
    if (current.scheme, current.netloc) != (origin.scheme, origin.netloc):
        return False
    base = origin.path.rstrip("/")
    return not paths or any(current.path.startswith(base + p) for p in paths)


def guard(page: "Page", portal: Portal, *paths: str) -> None:
    """Still on the platform's publishing page, and no check or login prompt in the way."""
    if visible_text(page, CHALLENGE):
        raise Challenge("平台要求验证（验证码、滑块或短信），请接管浏览器处理")
    if not on_portal(page, portal, *paths):
        if visible_text(page, LOGIN_GATE):
            raise LoginRequired("账号登录已失效，需要重新登录")
        raise Handoff(f"页面跳转到了意料之外的地址：{page.url[:120]}")


def wait_until(check: Callable[[], bool], seconds: float, step: float = 0.25) -> bool:
    deadline = time.monotonic() + seconds
    while True:
        try:
            if check():
                return True
        except Outcome:
            raise
        except Exception:  # the page may be navigating; look again
            log.debug("wait check failed", exc_info=True)
        if time.monotonic() >= deadline:
            return False
        time.sleep(step)


def unique(locator: "Locator", seconds: float, what: str) -> "Locator":
    """Exactly one visible match, or a handoff (more than one means the page is not what we know)."""
    found = wait_until(lambda: _visible(locator).count() >= 1, seconds)
    if not found:
        raise Handoff(f"没有找到{what}，平台页面可能改版了，请手动完成")
    matches = _visible(locator)
    if matches.count() != 1:
        raise Handoff(f"找到多个{what}，为避免填错已停止，请手动完成")
    return matches.first


def unique_input(locator: "Locator", seconds: float, what: str) -> "Locator":
    """A file input (usually hidden): exactly one."""
    if not wait_until(lambda: locator.count() >= 1, seconds):
        raise Handoff(f"没有找到{what}，平台页面可能改版了，请手动完成")
    if locator.count() != 1:
        raise Handoff(f"找到多个{what}，为避免传错已停止，请手动完成")
    return locator.first


def _normalize(text: str) -> str:
    return " ".join(text.split())


def read_text(locator: "Locator") -> str:
    tag = locator.evaluate("e => e.tagName.toLowerCase()")
    if tag in ("input", "textarea"):
        return locator.input_value()
    return locator.inner_text()


def set_text(page: "Page", locator: "Locator", text: str, what: str) -> None:
    """Type the text into a field and read it back; a difference hands the page to a person."""
    tag = locator.evaluate("e => e.tagName.toLowerCase()")
    if tag in ("input", "textarea"):
        locator.fill(text)
    else:
        locator.click()
        page.keyboard.press("ControlOrMeta+A")
        page.keyboard.press("Delete")
        lines = text.split("\n")
        for index, line in enumerate(lines):
            if line:
                page.keyboard.insert_text(line)
            if index < len(lines) - 1:
                page.keyboard.press("Enter")
    verify_text(locator, text, what)


def verify_text(locator: "Locator", text: str, what: str) -> None:
    if _normalize(read_text(locator)) != _normalize(text):
        raise Handoff(f"{what}填写后与内容不一致，请在平台上核对后手动发布")


def receipt(page: "Page") -> str | None:
    """The platform's success message, if one is showing in a toast, alert or dialog (never text
    inside an editor or preview, which could be the user's own title)."""
    try:
        for area in _visible(page.locator(RECEIPT_AREAS)).all():
            text = area.inner_text(timeout=1000)
            match = RECEIPT.search(text)
            if not match:
                continue
            inside_editor = area.evaluate(
                "(e, sel) => !!e.closest(sel) || !!e.querySelector('input, textarea, [contenteditable]')",
                EDITABLE,
            )
            if not inside_editor:
                return match.group(1)
    except Exception:  # the page is navigating: no receipt readable right now
        log.debug("reading the receipt failed", exc_info=True)
    return None


def submit(
    page: "Page",
    button: "Locator",
    hooks: Hooks,
    *,
    check: Callable[[], None],
    hold: bool = False,
    receipt_of: Callable[["Page"], str | None] = receipt,
    seconds: float = 50,
) -> Receipt:
    """Ask the server, click once, wait for the receipt. Without a receipt a person checks (R4).
    With ``hold`` (semi-automatic) stop once the post is checked, without asking or clicking."""
    if receipt_of(page):
        raise Handoff("页面上已经有成功提示，为避免重复发布没有再点击，请到平台核对")
    check()
    if hold:
        raise Handoff(READY)
    if not hooks.submitting():
        raise Superseded("服务端没有确认提交")
    button.click()
    seen: list[str] = []

    def done() -> bool:
        message = receipt_of(page)
        if message:
            seen.append(message)
        return bool(message)

    if wait_until(done, seconds, step=0.5):
        return Receipt(message=seen[0], url=page.url)
    raise Handoff("已点击发布，但没有看到平台的成功提示")
