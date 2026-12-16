"""What every platform adapter shares: outcomes, guards, filling text and reading receipts.

An adapter fills in the platform's own publishing page the way a person would, in the account's
own browser. It never solves a platform check, never retries a submit and never guesses: when a
page does not look the way it expects, it stops. When the page has finished loading and still
lacks what the adapter looks for, the platform has probably changed it (``PageChanged``); when it
has not finished loading, or something else needs a person, the page is handed to one
(``Handoff``).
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


class PageChanged(Outcome):
    """The platform's publishing page has loaded, the account is signed in and no check is in the
    way, but what the adapter looks for at ``step`` is not there, or not once: the platform has
    probably changed its page. Raised only before the final publish button is clicked, so nothing
    was submitted. ``detail`` is a short technical note (what was missing, the page's path), never
    page content."""

    def __init__(self, step: str, detail: str) -> None:
        self.step = " ".join(step.split())[:80]
        self.detail = " ".join(detail.split())[:200]
        super().__init__(f"平台页面变了：{self.step}（{self.detail}）")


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
BUSY = re.compile(r"(上传中|正在上传|取消上传|转码中|处理中|加载中)")
"""The page is still uploading or working on something: a step it has not shown yet is not missing."""
COVER_SET = re.compile(r"(封面已上传|已设置封面)")
COVER_FAILED = re.compile(r"(封面上传失败)")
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


SETTLE_SECONDS = 10.0
"""How much longer a page that has not finished loading gets before a missing step is put down to
the network rather than to a changed page."""
GRACE_SECONDS = 3.0
"""How long a missing step is looked for again once the page has finished loading."""


def page_path(page: "Page") -> str:
    """The page's path, without its query (which may carry IDs): for technical notes."""
    return urlsplit(page.url).path[:120]


def settled(page: "Page", seconds: float | None = None) -> bool:
    """Whether the page has finished loading (its ``load`` event), waiting up to ``seconds``
    (``SETTLE_SECONDS``). A page still loading is a slow network or platform, not a changed page."""
    try:
        page.wait_for_load_state("load", timeout=(SETTLE_SECONDS if seconds is None else seconds) * 1000)
        return page.evaluate("document.readyState") == "complete"
    except Exception:
        log.debug("the page did not finish loading", exc_info=True)
        return False


def _missing(page: "Page", found: Callable[[], bool], what: str) -> bool:
    """After ``found`` failed for its whole wait: True when it is still missing on a page that has
    finished loading and is not busy uploading (a page change), after one more short look. A page
    still loading or uploading hands off: that is the network, not the page."""
    if not settled(page):
        raise Handoff(f"页面一直没有加载完，没有等到{what}。可能是网络慢，请稍后重试或接管浏览器查看")
    if wait_until(found, GRACE_SECONDS):
        return False
    if visible_text(page, BUSY):
        raise Handoff(f"页面还在上传或处理中，没有等到{what}。可能是网络慢，请在平台上查看")
    return True


def unique(locator: "Locator", seconds: float, what: str) -> "Locator":
    """Exactly one visible match. None, or more than one, on a loaded page means the page is not
    the one the adapter knows (``PageChanged``)."""

    def found() -> bool:
        return _visible(locator).count() >= 1

    if not wait_until(found, seconds) and _missing(locator.page, found, what):
        raise PageChanged(what, f"没有找到，页面 {page_path(locator.page)}")
    count = _visible(locator).count()
    if count != 1:
        raise PageChanged(what, f"找到 {count} 个，页面 {page_path(locator.page)}")
    return _visible(locator).first


def unique_input(locator: "Locator", seconds: float, what: str) -> "Locator":
    """A file input (usually hidden): exactly one, or ``PageChanged`` as for ``unique``."""

    def found() -> bool:
        return locator.count() >= 1

    if not wait_until(found, seconds) and _missing(locator.page, found, what):
        raise PageChanged(what, f"没有找到，页面 {page_path(locator.page)}")
    count = locator.count()
    if count != 1:
        raise PageChanged(what, f"找到 {count} 个，页面 {page_path(locator.page)}")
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


@dataclass(frozen=True, slots=True)
class Control:
    """One post option on a platform's publishing page: a group of choices with a name."""

    what: str
    """What people call the setting, for messages."""
    group: re.Pattern[str]
    """The accessible name of the group (a radio group) on the page."""
    choices: dict[str, str]
    """ThingPrism's value -> the label of the choice on the page."""


def set_cover(page: "Page", cover: Path, hooks: Hooks) -> None:
    """Upload the cover in the page's cover area and wait until the page shows it is set."""
    area = unique(page.get_by_role("region", name="封面", exact=True), 10, "封面设置")
    file_input = unique_input(area.locator("input[type=file][accept*='image']"), 5, "封面上传入口")
    hooks.progress("上传封面")
    file_input.set_input_files(str(cover), timeout=30_000)

    def shown() -> bool:
        if _visible(area.get_by_text(COVER_FAILED)).count():
            raise Handoff("封面上传失败，请在平台上设置封面后手动发布")
        return _visible(area.get_by_text(COVER_SET)).count() > 0

    if not wait_until(shown, 60, 0.5):
        raise Handoff("封面长时间没有上传完成，请在平台上设置封面后手动发布")


def verify_cover(page: "Page") -> None:
    area = page.get_by_role("region", name="封面", exact=True)
    if _visible(area.get_by_text(COVER_SET)).count() != 1:
        raise Handoff("封面不在了，请在平台上核对后手动发布")


def _choice(page: "Page", control: Control, value: str) -> "Locator":
    label = control.choices.get(value)
    if label is None:
        raise Handoff(f"「{control.what}」的这个选项需要在平台上设置，设置后手动点发布，再回来确认")
    group = unique(page.get_by_role("radiogroup", name=control.group), 10, f"「{control.what}」设置")
    return unique(group.get_by_role("radio", name=label, exact=True), 5, f"「{label}」选项")


def set_options(page: "Page", controls: dict[str, Control], options: dict[str, str], hooks: Hooks) -> None:
    """Choose each option the post sets; one the page does not offer hands the page to a person."""
    for key, value in options.items():
        control = controls.get(key)
        if control is None:
            raise Handoff("已填好内容。有发布选项需要在平台上设置，设置后手动点发布，再回来确认")
        choice = _choice(page, control, value)
        hooks.progress(f"设置{control.what}")
        choice.check()
        if not choice.is_checked():
            raise Handoff(f"「{control.what}」没有选上，请在平台上设置后手动发布")


def verify_options(page: "Page", controls: dict[str, Control], options: dict[str, str]) -> None:
    for key, value in options.items():
        if not _choice(page, controls[key], value).is_checked():
            raise Handoff(f"「{controls[key].what}」被改动了，请在平台上核对后手动发布")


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
