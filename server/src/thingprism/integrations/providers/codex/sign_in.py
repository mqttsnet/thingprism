"""Signing in to Codex.

The app server is asked for a sign-in: it hands out the link without opening a browser, so the
user decides in which window to open it, and a failed attempt leaves an existing sign-in alone
(``codex login`` deletes it first). Older versions do not offer this; for them the official
command is run instead. Codex waits on one fixed port, so one sign-in runs at a time.
"""

import contextlib
import re
import threading
import time
from collections.abc import Sequence
from urllib.parse import urlsplit

from thingprism.core.reasons import register_reasons
from thingprism.core.schemas import Reason
from thingprism.core.trace import register_hints

from ..base import (
    LoginMethod,
    SignInProgress,
    SignInRequest,
    SignInRun,
    SignInState,
    ToolFailed,
)
from ..common import callback as callbacks
from ..common.official_sign_in import CommandSignIn, Progress, Script, timed_out
from ..reasons import reason
from .app_server import FILE_STORE, AppServer, RpcError
from .errors import explain
from .isolation import CodexIsolation, read_identity

register_reasons({"device_code_off": "要先在 ChatGPT 的安全设置里打开「设备码登录」"})
register_hints(
    {"device_code_off": ("在 ChatGPT 网页的「设置 → 安全」里打开它，或者换一种登录方式", "relogin")}
)

PARAMS = {
    LoginMethod.BROWSER: {"type": "chatgpt"},
    LoginMethod.LINK: {"type": "chatgpt"},
    LoginMethod.DEVICE_CODE: {"type": "chatgptDeviceCode"},
}


class CodexSignIn:
    exclusive = "port-1455"

    def start(self, request: SignInRequest) -> SignInRun:
        if request.method is LoginMethod.API_KEY:
            return _command(request)
        return AppServerSignIn(request)


class AppServerSignIn:
    def __init__(self, request: SignInRequest) -> None:
        self._request = request
        self._progress = Progress(request)
        self._cancelled = threading.Event()
        self._callback: callbacks.Callback | None = None
        self._server: AppServer | None = None
        self._older: SignInRun | None = None

    @property
    def output(self) -> list[str]:
        if self._older is not None:
            return self._older.output
        return self._server.output if self._server else []

    def run(self) -> SignInProgress:
        try:
            with AppServer(self._request.call) as server:
                self._server = server
                try:
                    started = server.request("account/login/start", dict(PARAMS[self._request.method]))
                except RpcError as exc:
                    if not exc.unknown_method:
                        return self._progress.failed(_refused(exc))
                else:
                    return self._wait(server, started)
            self._older = older = _command(self._request)
            if self._cancelled.is_set():
                older.cancel()
            return older.run()
        except ToolFailed as exc:
            return self._progress.failed(exc.reason)

    def _wait(self, server: AppServer, started: dict[str, object]) -> SignInProgress:
        number = str(started.get("loginId") or "")
        link = str(started.get("authUrl") or started.get("verificationUrl") or "")
        self._callback = callbacks.Callback.from_link(link)
        self._progress.change(
            url=link or None,
            user_code=started.get("userCode"),
            state={
                LoginMethod.LINK: SignInState.WAITING_PASTE,
                LoginMethod.DEVICE_CODE: SignInState.WAITING_CODE,
            }.get(self._request.method, SignInState.WAITING_BROWSER),
        )
        if self._request.method is LoginMethod.BROWSER and link:
            self._request.open_url(link)
        deadline = time.monotonic() + self._request.timeout
        while time.monotonic() < deadline:
            if self._cancelled.is_set():
                self._give_up(server, number)
                return self._progress.cancelled()
            done = server.notice("account/login/completed", 0.3)
            if done is None or (done.get("loginId") not in (None, number) and number):
                continue
            if not done.get("success"):
                return self._progress.failed(_not_completed(str(done.get("error") or "")))
            return self._progress.finish(
                self._request.call, lambda c: read_identity(server, c.homes.used, names=True)
            )
        self._give_up(server, number)
        return self._progress.failed(timed_out())

    @staticmethod
    def _give_up(server: AppServer, number: str) -> None:
        with contextlib.suppress(RpcError, ToolFailed):  # it is ended right after this anyway
            server.request("account/login/cancel", {"loginId": number})

    def paste(self, text: str) -> Reason | None:
        if self._older is not None:
            return self._older.paste(text)
        if self._progress.now.over or self._progress.now.state is SignInState.STARTING:
            return reason("sign_in_not_waiting")
        wrong = callbacks.check(text, self._callback)
        if wrong is not None or self._callback is None:
            return wrong
        self._progress.change(state=SignInState.CHECKING, reason=None)
        return callbacks.deliver(text, self._callback)

    def cancel(self) -> None:
        self._cancelled.set()
        if self._older is not None:
            self._older.cancel()


def _refused(error: RpcError) -> Reason:
    text = error.message.lower()
    if "address already in use" in text or "port" in text:
        return reason("port_busy")
    if "device" in text:
        return _device_off()
    return explain(error)


def _device_off() -> Reason:
    return reason("device_code_off")


def _not_completed(error: str) -> Reason:
    text = error.lower()
    if "device" in text and ("not enabled" in text or "disabled" in text):
        return _device_off()
    if "access_denied" in text or "denied" in text or "cancel" in text:
        return reason("sign_in_declined")
    if "sending request" in text or "timed out" in text:
        return reason("vendor_unreachable", vendor="OpenAI")
    return reason("sign_in_failed", tool="Codex")


def _command(request: SignInRequest) -> CommandSignIn:
    """The official command: for an API key, and for versions without the app server's sign-in."""
    script = Script(
        args=(*FILE_STORE, "login", *{
            LoginMethod.API_KEY: ("--with-api-key",),
            LoginMethod.DEVICE_CODE: ("--device-auth",),
        }.get(request.method, ())),
        is_link=_is_sign_in_page,
        user_code=re.compile(r"^([A-Z0-9]{4,5}-[A-Z0-9]{4,5})$")
        if request.method is LoginMethod.DEVICE_CODE
        else None,
        secret_input=(lambda call: call.api_key or "") if request.method is LoginMethod.API_KEY else None,
        failure=_printed,
    )  # fmt: skip
    # ``codex login`` opens the browser by itself.
    return CommandSignIn(request, script, CodexIsolation().identity, open_link=False)


def _is_sign_in_page(address: str) -> bool:
    parts = urlsplit(address)
    return parts.scheme == "https" and (parts.hostname or "").endswith("openai.com")


def _printed(lines: Sequence[str]) -> Reason | None:
    text = " ".join(lines).lower()
    if "device code login is not enabled" in text or "enable device code" in text:
        return _device_off()
    if "address already in use" in text:
        return reason("port_busy")
    return None
