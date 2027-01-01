"""What happened, step by step: one action is one trace.

::

    with trace("instance.start", "启动「商城后端」", workspace_id=ws, refs={"instance_id": id}) as t:
        t.step("proxy", "检查代理")
        ...
        t.step("launch", "打开窗口")
        ...

Each ``step`` closes the one before it. An exception closes the open step and the action as failed, with
its reason, and what helps (``register_hints``); it is then raised as before. Everything done
inside the block, in this thread or task, belongs to the same trace: ``current_trace_id()`` is what
goes along to a device or a file.

An action that goes on after the request (a sign-in waiting for a person) is started with
``lasting=True`` and continued later with the same ``trace_id``; whoever sees it end says so with
``event(..., state="ok")`` or ``state="failed"``.

Events are redacted here, once, before anything else sees them. Where they go is not decided here: the
server keeps them in its database (``modules.logs``), a runner sends them to its server. Without a
receiver they are only written to the technical log.
"""

import logging
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, cast, get_args

from pydantic import AwareDatetime, BaseModel, Field

from .errors import AppError
from .redact import redact, redact_data
from .schemas import Reason

log = logging.getLogger("thingprism.trace")

LogLevel = Literal["info", "warn", "error"]
LogArea = Literal[
    "account",
    "sign_in",
    "pool",
    "instance",
    "proxy",
    "gateway",
    "toolkit",
    "device",
    "web",
    "system",
]
LogState = Literal["started", "ok", "failed"]
_LEVELS = {"info": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}

Refs = Mapping[str, uuid.UUID | str | None]


class LogEvent(BaseModel):
    """One thing that happened. The same shape from the server, a runner and the desktop shell."""

    at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    trace_id: str = Field(default="", max_length=32)
    workspace_id: uuid.UUID | None = None
    """``None`` for what concerns the whole server."""
    level: LogLevel = "info"
    area: LogArea
    code: str = Field(max_length=64)
    """What this is about: ``instance.start``. The client translates it (with the step) and ``params``."""
    text: str = Field(max_length=300)
    """The same as one Chinese sentence."""
    params: dict[str, str | int] = Field(default_factory=dict)
    step: str | None = Field(default=None, max_length=48)
    state: LogState | None = None
    reason: Reason | None = None
    """Why it failed, or why it happened."""
    duration_ms: int | None = None
    refs: dict[str, str] = Field(default_factory=dict)
    """``account_id``, ``pool_id``, ``instance_id``, ``proxy_id``, ``device_id``, ``app_id``."""
    detail: dict[str, Any] = Field(default_factory=dict)
    hint: Reason | None = None
    action: str | None = Field(default=None, max_length=32)
    """The button that helps: ``relogin``, ``change_proxy``, ``locate_tool``, ``open_settings`` …"""


# ---------------------------------------------------------------- where events go

Receiver = Callable[[LogEvent], None]
_receiver: Receiver | None = None


def set_receiver(receiver: Receiver | None) -> None:
    """Who keeps the events of this process. It is called on the thread of the action, inside its
    transaction, so it must only queue them."""
    global _receiver
    _receiver = receiver


def deliver(ev: LogEvent) -> None:
    """Redact an event and hand it over: one of our own, or one a runner or the desktop shell sent."""
    ev = ev.model_copy(
        update={
            "text": redact(ev.text)[:300],
            "params": redact_data(ev.params),
            "detail": redact_data(ev.detail),
            "trace_id": ev.trace_id or new_trace_id(),
        }
    )
    log.log(
        _LEVELS[ev.level],
        "%s%s %s%s",
        ev.code,
        f"/{ev.step}" if ev.step else "",
        ev.text,
        f" ({ev.reason.code}: {ev.reason.text})" if ev.reason else "",
        extra={"trace_id": ev.trace_id},
    )
    if _receiver is None:
        return
    try:
        _receiver(ev)
    except Exception:  # a full disk or a closed database must not stop the action itself
        log.exception("could not keep a log event")


# ---------------------------------------------------------------- what helps


@dataclass(frozen=True, slots=True)
class Hint:
    text: str
    action: str | None = None


_hints: dict[str, Hint] = {}
HINT = "hint/"
"""A hint has a code of its own: under the failure's code the client would say the failure once more."""


def register_hints(hints: Mapping[str, tuple[str, str | None]]) -> None:
    """``{"proxy_down": ("换一个代理，或者等它恢复", "change_proxy")}``: what to tell someone whose action
    failed with this code. A module registers the codes it raises when it is imported."""
    for code, (text, action) in hints.items():
        _hints[code] = Hint(text, action)


def registered_hints() -> dict[str, str]:
    """Code -> what to tell the user, for ``contracts/reasons.json``."""
    return {f"{HINT}{code}": hint.text for code, hint in sorted(_hints.items())}


def hint_for(code: str) -> Hint | None:
    return _hints.get(code)


def help_with(why: Reason | None) -> Reason | None:
    """What helps, to be shown beside the reason itself."""
    hint = _hints.get(why.code) if why is not None else None
    return Reason(code=f"{HINT}{why.code}", text=hint.text) if why is not None and hint is not None else None


# ---------------------------------------------------------------- the current action


@dataclass(slots=True)
class _Current:
    trace_id: str
    workspace_id: uuid.UUID | None
    area: LogArea
    refs: dict[str, str]


_current: ContextVar[_Current | None] = ContextVar("thingprism_trace", default=None)


def new_trace_id() -> str:
    return uuid.uuid4().hex


def current_trace_id() -> str | None:
    current = _current.get()
    return current.trace_id if current else None


def event(
    code: str,
    text: str,
    *,
    area: LogArea | None = None,
    level: LogLevel = "info",
    workspace_id: uuid.UUID | None = None,
    refs: Refs | None = None,
    detail: Mapping[str, Any] | None = None,
    step: str | None = None,
    state: LogState | None = None,
    duration_ms: int | None = None,
    params: Mapping[str, str | int] | None = None,
    reason: Reason | None = None,
    hint: Reason | None = None,
    action: str | None = None,
    trace_id: str | None = None,
) -> str:
    """Record one thing. Inside a trace it belongs to it, and takes its workspace, area and refs unless
    they are given. Returns the trace ID."""
    current = _current.get()
    known = hint_for(reason.code if reason is not None else code)
    if hint is None and known is not None:
        hint = Reason(code=f"{HINT}{reason.code if reason else code}"[:48], text=known.text)
        action = action or known.action
    ev = LogEvent(
        trace_id=trace_id or (current.trace_id if current else new_trace_id()),
        workspace_id=workspace_id or (current.workspace_id if current else None),
        level=level,
        area=area or (current.area if current else _area(code)),
        code=code[:64],
        text=text[:300],
        params=dict(params or {}),
        step=step,
        state=state,
        reason=reason,
        duration_ms=duration_ms,
        refs={**(current.refs if current else {}), **_refs(refs)},
        detail=dict(detail or {}),
        hint=hint,
        action=action,
    )
    deliver(ev)
    return ev.trace_id


class Trace:
    """An action going on. Made by ``trace``."""

    def __init__(
        self, name: str, text: str, params: Mapping[str, str | int] | None, current: _Current
    ) -> None:
        self.name = name
        self.text = text
        self.params = dict(params or {})
        self._current = current
        self._started = time.monotonic()
        self._step: tuple[str, str, float] | None = None

    @property
    def id(self) -> str:
        return self._current.trace_id

    def step(self, name: str, text: str, **detail: Any) -> None:
        """The next step begins, which also means the one before it went well."""
        self._close_step()
        self._step = (name, text, time.monotonic())
        event(self.name, text, step=name, state="started", detail=detail)

    def failed(self, why: Reason, **detail: Any) -> None:
        """The open step went wrong, but there is no exception: the action itself says how it ends."""
        if self._step is None:
            return
        name, text, started = self._step
        self._step = None
        event(
            self.name,
            text,
            step=name,
            level="error",
            state="failed",
            reason=why,
            duration_ms=_ms(started),
            detail=detail,
        )

    def note(self, text: str, *, level: LogLevel = "info", **detail: Any) -> None:
        """Something worth knowing that is not a step."""
        event(self.name, text, level=level, step=self._step[0] if self._step else None, detail=detail)

    def refer(self, **refs: uuid.UUID | str | None) -> None:
        """What the action turned out to be about: the account just created, the device chosen."""
        self._current.refs.update(_refs(refs))

    def _close_step(self) -> None:
        if self._step is not None:
            name, text, started = self._step
            self._step = None
            event(self.name, text, step=name, state="ok", duration_ms=_ms(started))

    def _finish(self) -> None:
        self._close_step()
        event(self.name, self.text, params=self.params, state="ok", duration_ms=_ms(self._started))

    def _fail(self, exc: Exception) -> None:
        why, detail = describe(exc)
        self.failed(why, **detail)
        event(
            self.name,
            self.text,
            params=self.params,
            level="error",
            state="failed",
            reason=why,
            duration_ms=_ms(self._started),
            detail=detail,
        )


@contextmanager
def trace(
    name: str,
    text: str,
    *,
    area: LogArea | None = None,
    workspace_id: uuid.UUID | None = None,
    refs: Refs | None = None,
    params: Mapping[str, str | int] | None = None,
    trace_id: str | None = None,
    lasting: bool = False,
) -> Iterator[Trace]:
    """An action. ``name`` is ``<area>.<verb>``; ``text`` names it for the user. Inside another trace it
    becomes a part of that one. See the module's docstring."""
    outer = _current.get()
    current = _Current(
        trace_id=trace_id or (outer.trace_id if outer else new_trace_id()),
        workspace_id=workspace_id or (outer.workspace_id if outer else None),
        area=area or _area(name),
        refs={**(outer.refs if outer else {}), **_refs(refs)},
    )
    token = _current.set(current)
    action = Trace(name, text, params, current)
    try:
        event(name, text, params=params, state="started")
        try:
            yield action
        except Exception as exc:
            action._fail(exc)
            if isinstance(exc, AppError):
                exc.trace_id = action.id
            raise
        if lasting:
            action._close_step()
        else:
            action._finish()
    finally:
        _current.reset(token)


def describe(exc: Exception) -> tuple[Reason, dict[str, Any]]:
    """An error as a reason for the user, and details. Only our own errors speak to the user; of any
    other the type and message go into the details, and the traceback into the technical log."""
    known = getattr(exc, "reason", None)
    if isinstance(known, Reason):
        return known, {}
    if isinstance(exc, AppError):
        why = Reason(code=exc.code[:48], text=exc.message[:300], params=exc.params)
        return why, {"details": exc.details} if exc.details else {}
    log.error("unexpected error", exc_info=exc, extra={"trace_id": current_trace_id()})
    return (
        Reason(code="unexpected_error", text="出现了意外错误"),
        {"type": type(exc).__name__, "message": str(exc)[:300]},
    )


_AREAS = frozenset(get_args(LogArea))


def _area(name: str) -> LogArea:
    prefix = name.partition(".")[0]
    return cast(LogArea, prefix) if prefix in _AREAS else "system"


def _refs(refs: Refs | None) -> dict[str, str]:
    return {k: str(v) for k, v in (refs or {}).items() if v is not None}


def _ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


register_hints(
    {
        "unexpected_error": ("再试一次；还不行就在日志页导出，发给维护者", "export_logs"),
        "upstream_error": ("过一会儿再试", None),
        "too_many_requests": ("过一会儿再试", None),
    }
)
