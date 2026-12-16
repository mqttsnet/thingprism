"""The runner loop: ask the server for work, run each environment's tasks on its own thread.

Every environment (one account's browser profile) has one worker thread that owns its Playwright
instance; tasks for the same environment run one after another. Publishing follows the protocol:
report each step, click the final submit button only after the server has acknowledged it, and
report how the attempt ended. Pages a person has to finish stay open for a ``finish`` session.
"""

import contextlib
import logging
import queue
import shutil
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from thingprism.integrations import browser as browsers
from thingprism.integrations import platforms, proxies

from .link import LinkError, ServerLink
from .protocol import (
    ALLOWED_KEYS,
    FrameMeta,
    Hello,
    InputAction,
    NextIn,
    PublishTask,
    Report,
    ReportState,
    SessionEnd,
    SessionTask,
)

if TYPE_CHECKING:
    from playwright.sync_api import Page

log = logging.getLogger("thingprism.runner")
IDLE_CLOSE_SECONDS = 180
KEEP_SECONDS = 12 * 3600
"""How long a page left for a person stays open. The member may publish elsewhere and only tell the
server, which the runner never hears of; after this the page goes and the browser can close."""
SESSION_LIMIT_SECONDS = 30 * 60
LOGIN_CHECK_SECONDS = 2.0
HELLO_EVERY_SECONDS = 300


class _Hooks:
    def __init__(self, send: Callable[[ReportState, str], bool]) -> None:
        self._send = send
        self.submitted = False
        self._last = 0.0

    def progress(self, message: str) -> None:
        now = time.monotonic()
        if now - self._last > 0.5:
            self._last = now
            self._send(ReportState.RUNNING, message)

    def submitting(self) -> bool:
        ok = self._send(ReportState.SUBMITTING, "正在提交到平台")
        self.submitted = ok
        return ok


class EnvironmentWorker:
    """One environment's thread: its browser and its tasks, in order."""

    def __init__(self, agent: "Agent", env_id: uuid.UUID) -> None:
        self.agent = agent
        self.env_id = env_id
        self.tasks: queue.Queue[PublishTask | SessionTask | None] = queue.Queue()
        self.busy = False
        self.browser: browsers.Browser | None = None
        self.spec: browsers.BrowserSpec | None = None
        self.kept: dict[uuid.UUID, Page] = {}
        """Pages left for a person, by job ID."""
        self.kept_at: dict[uuid.UUID, float] = {}
        self.idle_since = time.monotonic()
        self.thread = threading.Thread(target=self._run, name=f"env-{str(env_id)[:8]}", daemon=True)
        self.thread.start()

    def submit(self, task: PublishTask | SessionTask) -> None:
        self.busy = True
        self.tasks.put(task)

    def stop(self) -> None:
        self.tasks.put(None)

    def _run(self) -> None:
        while True:
            try:
                task = self.tasks.get(timeout=15)
            except queue.Empty:
                self._expire_kept()
                if (
                    self.browser is not None
                    and not self.kept
                    and time.monotonic() - self.idle_since > IDLE_CLOSE_SECONDS
                ):
                    self._close_browser()
                continue
            if task is None:
                self._close_browser()
                return
            self.busy = True
            try:
                if isinstance(task, PublishTask):
                    self._publish(task)
                elif task.session_kind == "check":
                    self._check(task)
                else:
                    self._session(task)
            except Exception:
                log.exception("task failed on environment %s", self.env_id)
            finally:
                self.busy = not self.tasks.empty()
                self.idle_since = time.monotonic()
                self.agent.wake()

    # ------------------------------------------------------------ browser

    def _browser(self, task: PublishTask | SessionTask) -> browsers.Browser:
        env = task.environment
        proxy = (env.proxy.server, env.proxy.username, env.proxy.password) if env.proxy else None
        spec = browsers.BrowserSpec(
            profile_dir=self.agent.profiles / str(env.id),
            locale=env.locale,
            timezone=env.timezone,
            width=env.viewport_width,
            height=env.viewport_height,
            proxy=proxy,
        )
        if self.browser is not None and spec != self.spec:
            self._close_browser()
        if self.browser is None:
            self.browser = browsers.Browser(spec)
            self.spec = spec
        return self.browser

    def _expire_kept(self) -> None:
        now = time.monotonic()
        for job_id in [j for j, at in self.kept_at.items() if now - at > KEEP_SECONDS]:
            self.kept_at.pop(job_id, None)
            page = self.kept.pop(job_id, None)
            if page is not None:
                with contextlib.suppress(Exception):
                    page.close()
        self.kept_at = {j: at for j, at in self.kept_at.items() if j in self.kept}

    def _close_browser(self) -> None:
        self.kept.clear()
        self.kept_at.clear()
        if self.browser is not None:
            self.browser.close()
            self.browser = None
            self.spec = None

    # ------------------------------------------------------------ publish

    def _publish(self, task: PublishTask) -> None:
        link = self.agent.link

        def send(state: ReportState, message: str = "", **extra: str | None) -> bool:
            ack = link.report(
                task.attempt_id,
                Report(attempt_no=task.attempt_no, state=state, message=message[:500], **extra),
            )
            return ack.ok and not (ack.stop and state in (ReportState.CHECKING, ReportState.SUBMITTING))

        hooks = _Hooks(lambda state, message: send(state, message))
        page: Page | None = None
        try:
            try:
                files = self._files(task)
            except (LinkError, OSError) as exc:
                raise platforms.SetupIssue(f"下载素材失败：{exc}") from exc
            proxy = task.environment.proxy
            if proxy is not None:
                result = proxies.check(proxy.url, task.check_url)
                if result.error:
                    raise platforms.SetupIssue(f"代理不可用：{result.error}")
                if not send(ReportState.CHECKING, "", exit_ip=result.ip, exit_location=result.location):
                    return
            adapter = platforms.adapter(task.platform, self.agent.origins)
            page = self._browser(task).new_page()
            post = platforms.PostInput(
                format=task.post.format,
                title=task.post.title,
                text=task.post.text,
                tags=task.post.tags,
                options=task.post.options,
                price=task.post.price,
                images=[files[m.sha256] for m in task.post.images],
                video=files[task.post.video.sha256] if task.post.video else None,
                cover=files[task.post.cover.sha256] if task.post.cover else None,
                hold=task.post.hold,
            )
            receipt = adapter.publish(page, post, hooks)
            send(ReportState.SUCCEEDED, receipt.message, receipt_url=receipt.url)
        except platforms.Superseded:
            log.info("attempt %s stopped by the server", task.attempt_id)
        except platforms.LoginRequired as exc:
            send(ReportState.LOGGED_OUT, str(exc))
        except platforms.Challenge as exc:
            send(ReportState.CHALLENGE, str(exc))
            page = self._keep(task.job_id, page)
        except platforms.Handoff as exc:
            send(ReportState.NEEDS_ATTENTION, str(exc))
            page = self._keep(task.job_id, page)
        except platforms.PageChanged as exc:
            if hooks.submitted:  # never after the click; if it were, a person checks (R4)
                send(ReportState.NEEDS_ATTENTION, str(exc))
                page = self._keep(task.job_id, page)
            else:
                log.warning("%s page changed at %s: %s", task.platform, exc.step, exc.detail)
                send(ReportState.PAGE_CHANGED, str(exc), step=exc.step)
        except platforms.SetupIssue as exc:
            send(ReportState.NEEDS_ATTENTION if hooks.submitted else ReportState.FAILED, str(exc))
        except Exception as exc:
            log.exception("publishing %s failed", task.job_id)
            message = f"执行出错：{str(exc).splitlines()[0][:200] if str(exc) else type(exc).__name__}"
            send(ReportState.NEEDS_ATTENTION if hooks.submitted else ReportState.FAILED, message)
            page = self._keep(task.job_id, page) if hooks.submitted else page
        finally:
            if page is not None:
                with contextlib.suppress(Exception):
                    page.close()
            if self.browser is not None:
                self.browser.save_session()

    def _keep(self, job_id: uuid.UUID, page: "Page | None") -> None:
        if page is not None:
            old = self.kept.pop(job_id, None)
            if old is not None and old is not page:
                with contextlib.suppress(Exception):
                    old.close()
            self.kept[job_id] = page
            self.kept_at[job_id] = time.monotonic()

    def _files(self, task: PublishTask) -> dict[str, Path]:
        wanted = [
            *task.post.images,
            *([task.post.video] if task.post.video else []),
            *([task.post.cover] if task.post.cover else []),
        ]
        files: dict[str, Path] = {}
        for media in wanted:
            blob = self.agent.link.blob(media.sha256, self.agent.cache)
            # Platforms show and check file names: upload under the name the member gave it.
            named = self.agent.cache / "named" / media.sha256 / _upload_name(media.name, media.sha256)
            if not named.exists():
                named.parent.mkdir(parents=True, exist_ok=True)
                try:
                    named.hardlink_to(blob)
                except OSError:
                    shutil.copyfile(blob, named)
            files[media.sha256] = named
        return files

    # ------------------------------------------------------------ login checks

    def _check(self, task: SessionTask) -> None:
        """See whether the account is still signed in: check the proxy exit, open the publishing
        page with nobody watching, report what it shows and end. A browser opened only for this is
        closed again, so checking many accounts does not leave many browsers running."""
        opened_here = self.browser is None
        page: Page | None = None
        end = SessionEnd(reason="检查没有完成", failed=True)
        try:
            exit_ip = exit_location = None
            proxy = task.environment.proxy
            if proxy is not None and task.check_url:
                result = proxies.check(proxy.url, task.check_url)
                if result.error:
                    end = SessionEnd(reason=f"代理不可用：{result.error}"[:300], failed=True)
                    return
                exit_ip, exit_location = result.ip, result.location
            adapter = platforms.adapter(task.platform, self.agent.origins)
            page = self._browser(task).new_page()
            state = adapter.check_login(page)
            if state == "signed_in":
                end = SessionEnd(reason="登录正常", logged_in=True)
            elif state == "signed_out":
                end = SessionEnd(reason="登录已失效", logged_in=False)
            elif state == "challenge":
                end = SessionEnd(reason="平台要求验证", challenge=True)
            else:
                end = SessionEnd(reason="平台页面没有正常打开，稍后再试", failed=True)
            end.exit_ip, end.exit_location = exit_ip, exit_location
        except Exception as exc:
            log.exception("login check %s failed", task.session_id)
            detail = str(exc).splitlines()[0][:200] if str(exc) else type(exc).__name__
            end = SessionEnd(reason=f"浏览器出错：{detail}", failed=True)
        finally:
            if page is not None:
                with contextlib.suppress(Exception):
                    page.close()
            if self.browser is not None:
                self.browser.save_session()
                if opened_here and not self.kept:
                    self._close_browser()
            try:
                self.agent.link.end_session(task.session_id, end)
            except LinkError:
                log.warning("could not report login check %s", task.session_id)

    # ------------------------------------------------------------ browser sessions

    def _session(self, task: SessionTask) -> None:
        link = self.agent.link
        logged_in: bool | None = None
        reason = "已关闭"
        failed = False
        page: Page | None = None
        current: list[Page] = []
        browser: browsers.Browser | None = None

        def opened(p: "Page") -> None:
            current.append(p)

        try:
            adapter = platforms.adapter(task.platform, self.agent.origins)
            browser = self._browser(task)
            page = self.kept.pop(task.job_id, None) if task.job_id else None
            if page is None or page.is_closed():
                page = browser.new_page()
                page.goto(adapter.start_url(task.session_kind), wait_until="domcontentloaded", timeout=45_000)
            current.append(page)
            browser.context.on("page", opened)
            started = time.monotonic()
            checked = 0.0
            while True:
                pages = [p for p in current if not p.is_closed()]
                if not pages:
                    reason = "页面已关闭"
                    break
                active = pages[-1]
                now = time.monotonic()
                if now - checked > LOGIN_CHECK_SECONDS:
                    checked = now
                    with contextlib.suppress(Exception):
                        logged_in = adapter.is_authenticated(active)
                try:
                    jpeg = active.screenshot(type="jpeg", quality=60, timeout=5000)
                    title = active.title()
                except Exception:
                    jpeg, title = b"", ""
                ack = link.frame(
                    task.session_id,
                    jpeg,
                    FrameMeta(
                        url=active.url[:2048],
                        title=title[:300],
                        logged_in=logged_in,
                        width=task.environment.viewport_width,
                        height=task.environment.viewport_height,
                    ),
                )
                for action in ack.actions:
                    _apply(active, action, task.environment.viewport_width, task.environment.viewport_height)
                if ack.closed:
                    break
                if now - started > SESSION_LIMIT_SECONDS:
                    reason = "超过 30 分钟，已自动结束"
                    break
                time.sleep(0.25 if ack.watching or ack.actions else 1.5)
        except LinkError as exc:
            reason, failed = f"与服务端的连接中断：{exc}", True
        except Exception as exc:
            log.exception("browser session %s failed", task.session_id)
            reason, failed = (
                f"浏览器出错：{str(exc).splitlines()[0][:200] if str(exc) else type(exc).__name__}",
                True,
            )
        finally:
            if browser is not None:
                with contextlib.suppress(Exception):
                    browser.context.remove_listener("page", opened)
            for p in list(self.browser.pages() if self.browser else []):
                if p is not None and p not in self.kept.values():
                    with contextlib.suppress(Exception):
                        p.close()
            if self.browser is not None:
                self.browser.save_session()
            try:
                link.end_session(
                    task.session_id, SessionEnd(reason=reason, logged_in=logged_in, failed=failed)
                )
            except LinkError:
                log.warning("could not tell the server that session %s ended", task.session_id)


def _apply(page: "Page", action: InputAction, width: int, height: int) -> None:
    try:
        if action.type in ("click", "dblclick") and action.x is not None and action.y is not None:
            x, y = action.x * width, action.y * height
            if action.type == "click":
                page.mouse.click(x, y)
            else:
                page.mouse.dblclick(x, y)
        elif action.type == "scroll" and action.x is not None and action.y is not None:
            page.mouse.move(action.x * width, action.y * height)
            page.mouse.wheel(action.dx, action.dy)
        elif action.type == "text" and action.text:
            page.keyboard.insert_text(action.text)
        elif action.type == "key" and action.key in ALLOWED_KEYS:
            page.keyboard.press(" " if action.key == "Space" else action.key)
        elif action.type == "back":
            page.go_back(timeout=15_000)
        elif action.type == "forward":
            page.go_forward(timeout=15_000)
        elif action.type == "reload":
            page.reload(timeout=30_000)
    except Exception:
        log.debug("input %s failed", action.type, exc_info=True)


class Agent:
    def __init__(
        self,
        link: ServerLink,
        data_dir: Path,
        *,
        version: str,
        max_browsers: int = 3,
        origins: dict[str, str] | None = None,
        name: str = "runner",
    ) -> None:
        self.link = link
        self.profiles = data_dir / "environments"
        self.cache = data_dir / "runner-cache"
        self.version = version
        self.max_browsers = max(1, max_browsers)
        self.origins = origins or {}
        self.name = name
        self._workers: dict[uuid.UUID, EnvironmentWorker] = {}
        self._wake = threading.Event()
        self.browser = browsers.available()

    def wake(self) -> None:
        self._wake.set()

    def _hello(self) -> None:
        present = [uuid.UUID(p.name) for p in self.profiles.glob("*") if p.is_dir() and _is_uuid(p.name)]
        welcome = self.link.hello(
            Hello(
                version=self.version,
                platforms=sorted(platforms.ADAPTERS),
                browser=self.browser,
                environments=present,
            )
        )
        for env_id in welcome.forget:
            worker = self._workers.pop(env_id, None)
            if worker is not None:
                worker.stop()
            browsers.remove_profile(self.profiles / str(env_id))

    def run(self, stop: threading.Event) -> None:
        self.profiles.mkdir(parents=True, exist_ok=True, mode=0o700)
        backoff = 2.0
        last_hello = 0.0
        while not stop.is_set():
            try:
                if time.monotonic() - last_hello > HELLO_EVERY_SECONDS:
                    self._hello()
                    last_hello = time.monotonic()
                busy = {env_id for env_id, w in self._workers.items() if w.busy}
                capacity = 0 if self.browser is None else max(0, self.max_browsers - len(busy))
                out = self.link.next(
                    NextIn(
                        wait_seconds=15 if capacity else 0, capacity=capacity, busy_environments=sorted(busy)
                    )
                )
                backoff = 2.0
                if out.task is not None:
                    env_id = out.task.environment.id
                    worker = self._workers.get(env_id)
                    if worker is None or not worker.thread.is_alive():
                        worker = self._workers[env_id] = EnvironmentWorker(self, env_id)
                    worker.submit(out.task)
                elif capacity == 0:
                    self._wake.wait(5)
                    self._wake.clear()
            except LinkError as exc:
                log.warning("%s: %s", self.name, exc)
                stop.wait(backoff)
                backoff = min(backoff * 2, 60)
            except Exception:
                log.exception("%s: unexpected error", self.name)
                stop.wait(backoff)
                backoff = min(backoff * 2, 60)
        for worker in self._workers.values():
            worker.stop()


def _upload_name(name: str, sha256: str) -> str:
    """A safe file name: the original one without folders or control characters."""
    clean = "".join(
        c for c in Path(name.replace("\\", "/")).name if c.isprintable() and c not in '/:*?"<>|'
    ).strip(" .")
    if not clean:
        return sha256[:16]
    stem, suffix = Path(clean).stem, Path(clean).suffix.lower()
    return f"{stem[:100]}{suffix[:10]}"


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True
