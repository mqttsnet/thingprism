"""Sign-ins going on on this computer: each runs an official program and passes messages along."""

import threading
import uuid
from collections.abc import Callable
from typing import Any

from pydantic import Field

from thingprism.core.redact import hiding
from thingprism.core.trace import Trace, trace
from thingprism.integrations.providers.base import (
    LoginMethod,
    SignIn,
    SignInProgress,
    SignInRequest,
    SignInRun,
    SignInState,
    ToolCall,
    ToolFailed,
)

from .environments import Environments
from .environments.sign_in import OwnWindow, SignInPlace, open_in_browser
from .instances.supervisor import Supervisor
from .protocol import Command, ToolSpec
from .reasons import reason

Reply = Callable[..., None]
"""``reply(result, final=True, ok=True, reason=None)``."""


class SignInSpec(ToolSpec):
    sign_in_id: uuid.UUID
    method: LoginMethod
    place: SignInPlace = Field(default_factory=SignInPlace)
    """Where the page opens, for ``browser``."""


class AlreadyTold(ToolFailed):
    """The answer has been given; raised only so that the trace ends as failed."""


COMES_BACK = (LoginMethod.BROWSER, LoginMethod.LINK)
"""The ways where the browser returns to an address on this computer, for which there may be one fixed port.
With a code for another device nothing listens here, so nobody has to wait for anybody."""


class SignIns:
    def __init__(
        self, supervisor: Supervisor, open_url: Callable[[str], object], environments: Environments
    ) -> None:
        self._supervisor = supervisor
        self._preparer = supervisor.preparer
        self._open_url = open_url
        self._environments = environments
        self._lock = threading.Lock()
        self._running: dict[uuid.UUID, SignInRun] = {}
        self._cancelled: set[uuid.UUID] = set()
        self._turns: dict[str, threading.Lock] = {}

    def start(self, command: Command, reply: Reply) -> None:
        spec = SignInSpec.model_validate(command.payload)
        provider = self._preparer.provider(spec.account.provider)
        tool = provider.descriptor.name
        refs = {"account_id": spec.account.id}
        existing = spec.method is LoginMethod.EXISTING
        if existing:
            spec = spec.model_copy(update={"account": spec.account.model_copy(update={"existing": True})})
        with trace(
            "sign_in.run",
            f"登录 {tool}",
            params={"tool": tool},
            trace_id=command.trace_id,
            workspace_id=command.workspace_id,
            area="sign_in",
            refs=refs,
        ) as t:
            t.step("account_home", "准备这个账号的文件夹和代理", method=spec.method)
            in_use = self._supervisor.in_use
            with hiding(spec.account.api_key), self._preparer.calling(spec, in_use=in_use) as call:
                if existing:
                    done = self._existing(call, provider.isolation, t)
                elif provider.sign_in is None or spec.method not in provider.descriptor.login_methods:
                    raise ToolFailed(reason("sign_in_not_offered", tool=tool))
                else:
                    done = self._official(spec, provider.sign_in, call, reply, t)
                if done.identity is not None and call.homes.account is not None:
                    self._preparer.profiles.remember_identity(call.homes.account, done.identity)
            # Told only now: everything that belonged to the sign-in is gone.
            why = done.reason if done.state is not SignInState.DONE else None
            reply(done.model_dump(mode="json"), ok=why is None, reason=why)
            if why is not None and done.state is SignInState.FAILED:
                raise AlreadyTold(why)

    @staticmethod
    def _existing(call: ToolCall, isolation: Any, t: Trace) -> SignInProgress:
        """The sign-in that is already in the tool's own directory, used where it is."""
        t.step("who", "看看现在登录的是谁")
        identity = isolation.identity(call)
        if identity is None:
            raise ToolFailed(reason("sign_in_missing"))
        return SignInProgress(state=SignInState.DONE, identity=identity)

    def _official(
        self, spec: SignInSpec, sign_in: SignIn, call: ToolCall, reply: Reply, t: Trace
    ) -> SignInProgress:
        with self._turn(sign_in.exclusive if spec.method in COMES_BACK else "") as turn:
            if turn.locked_by_other:
                t.step("queue", "另一个登录正在进行，排队等它结束")
                queued = SignInProgress(reason=reason("sign_in_queued"))
                reply(queued.model_dump(mode="json"), final=False)
                if not turn.wait(lambda: self._is_cancelled(spec.sign_in_id)):
                    with self._lock:
                        self._cancelled.discard(spec.sign_in_id)
                    return SignInProgress(state=SignInState.CANCELLED)
            t.step("official", "运行官方登录程序")
            return self._run(spec, sign_in, call, reply, t)

    def _run(
        self, spec: SignInSpec, sign_in: SignIn, call: ToolCall, reply: Reply, t: Trace
    ) -> SignInProgress:
        def report(now: SignInProgress) -> None:
            if not now.over:
                reply(now.model_dump(mode="json"), final=False)

        page = spec.place.page
        window = OwnWindow(self._environments, page) if page is not None else None

        def show(url: str) -> None:
            if window is not None:
                window.show(url)
            else:
                machine = self._preparer.machine()
                open_in_browser(spec.place.browser, url, machine, self._open_url)

        run = sign_in.start(SignInRequest(method=spec.method, call=call, report=report, open_url=show))
        if window is not None:
            window.watch(run)
        with self._lock:
            self._running[spec.sign_in_id] = run
            if spec.sign_in_id in self._cancelled:
                run.cancel()
        try:
            done = run.run()
        finally:
            if window is not None:
                window.end()
            with self._lock:
                self._running.pop(spec.sign_in_id, None)
                self._cancelled.discard(spec.sign_in_id)
        if window is not None:
            done = window.told(done)
        if done.state is SignInState.FAILED:
            t.note("官方程序的输出", level="warn", output=run.output)
        return done

    def _is_cancelled(self, sign_in_id: uuid.UUID) -> bool:
        with self._lock:
            return sign_in_id in self._cancelled

    def _turn(self, name: str) -> "_Turn":
        with self._lock:
            return _Turn(self._turns.setdefault(name, threading.Lock()) if name else None)

    def paste(self, command: Command, reply: Reply) -> None:
        with self._lock:
            run = self._running.get(uuid.UUID(str(command.payload["sign_in_id"])))
        wrong = run.paste(str(command.payload["text"])) if run else reason("sign_in_not_waiting")
        told = wrong.model_dump() if wrong else None
        reply({"ok": wrong is None, "reason": told}, ok=wrong is None, reason=wrong)

    def cancel(self, command: Command, reply: Reply) -> None:
        sign_in_id = uuid.UUID(str(command.payload["sign_in_id"]))
        with self._lock:
            run = self._running.get(sign_in_id)
            if run is None:
                self._cancelled.add(sign_in_id)  # still waiting for its turn, or about to begin
        if run is not None:
            run.cancel()
        reply({"ok": True})


class _Turn:
    """One's turn at a fixed port. Without a name everyone has their turn at once."""

    def __init__(self, lock: threading.Lock | None) -> None:
        self._lock = lock
        self._held = lock is not None and lock.acquire(blocking=False)

    @property
    def locked_by_other(self) -> bool:
        return self._lock is not None and not self._held

    def wait(self, given_up: Callable[[], bool]) -> bool:
        """False: whoever waited does not want to any more. The one before may take a quarter of an hour."""
        while self._lock is not None and not self._held:
            if given_up():
                return False
            self._held = self._lock.acquire(timeout=0.2)
        return True

    def __enter__(self) -> "_Turn":
        return self

    def __exit__(self, *_error: object) -> None:
        if self._lock is not None and self._held:
            self._lock.release()
