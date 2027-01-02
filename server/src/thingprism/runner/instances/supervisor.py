"""Starting, switching, watching and ending the windows of official tools on this computer.

What must never happen, and what prevents it:

- **Two windows from two clicks**: one action per window at a time (a lock, not a queue), held until
  the tool's process has been seen.
- **The wrong account**: who is signed in is asked of the official program before every start.
- **Two windows on one conversation**: messages would be lost, so the second is refused.
- **Losing a window while switching**: the new account is prepared and checked while the old window
  is still open; when it then does not open, the old one is opened again.
- **Ending something that is not ours**: only processes with a known number *and* start time are
  ended. When the system does not say, the answer is "unknown" and nothing is touched.
"""

import contextlib
import logging
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason
from thingprism.core.trace import Trace, current_trace_id, event, trace
from thingprism.integrations.providers.base import (
    Activity,
    Doing,
    Homes,
    LaunchRequest,
    OpenMode,
    Provider,
    Service,
    ToolFailed,
)

from ..protocol import LaunchSpec, RunState, SwitchSpec, ToolSpec
from ..reasons import reason
from ..screens import known as screens
from ..screens.last_words import LastWords
from ..terminals import Run
from . import opening, relays, scripts, spaces
from . import process as processes
from .locks import Busy, held
from .opening import StartApp, Window
from .preparing import Preparer, Ready, check_identity, split_args
from .process import Known, ProcessId
from .records import Record, Records, without_secrets
from .spaces import Say, Spaces, desktop_of
from .temporary import TemporaryFolders, expanded
from .tools import name_of, version_of

log = logging.getLogger("thingprism.runner")
STEP_POLL_SECONDS = 0.5
LOOK_SECONDS = 20.0
"""Longer than one look can take: it may have to close a window where somebody else has signed in."""
STOP_SECONDS = 10.0
CLOSE_ALL_SECONDS = 60.0
TIDY_SECONDS = 600.0
SURE_SECONDS = 5.0
"""How long a tool has to stay open after a switch before the old account is given up. Some look up the
sign-in on the network first and end only then."""


@dataclass(frozen=True, slots=True)
class Switched:
    record: Record
    account_changed: bool
    reason: Reason | None = None
    """Why the window runs with its old account again."""


class Supervisor:
    def __init__(
        self,
        preparer: Preparer,
        *,
        open_terminal: Run | None = None,
        start_app: StartApp | None = None,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        self.preparer = preparer
        self.profiles = preparer.profiles
        self.profiles.prepare()
        self.run_folder = self.profiles.run
        self.records = Records(self.run_folder)
        self.last_words = LastWords()
        self._tidied = time.monotonic()
        self.spaces = Spaces(self.profiles, self.records, preparer.registry)
        self.temporary = TemporaryFolders(self.profiles, self.works_in)
        self._open_terminal = open_terminal
        self._start_app = start_app
        self._now = now

    # ------------------------------------------------------------ actions

    def start(self, spec: LaunchSpec, say: Say | None = None) -> Record:
        """Open a window. Raises ``ToolFailed``; then nothing of the attempt is left. ``say`` is told when
        the user has to do something first."""
        with self._acting(spec.instance_id), _trace("window.open", spec) as t:
            self.tidy()
            t.step("check", "看看这个窗口是不是已经开着")
            self._not_open(spec.instance_id)
            spec = self._placed(spec)
            ready = self._prepare(spec, t)
            try:
                return self._open(spec, ready, t, say)
            finally:
                ready.release()  # nothing left to give up when the window has taken it over

    def stop(self, instance_id: uuid.UUID, *, grace: float = STOP_SECONDS) -> RunState:
        with self._acting(instance_id):
            record = self.records.get(instance_id)
            if record is None:
                raise ToolFailed(reason("window_not_found"))
            with _trace("window.close", record.spec) as t:
                t.step("stop", "让程序保存并退出")
                return self._stop(record, grace)

    def switch(self, spec: SwitchSpec) -> Switched:
        """Go on with another account. Raises ``ToolFailed`` when the window was left as it was, or
        when it is gone and could not be opened again (``switch_lost``)."""
        with self._acting(spec.to.instance_id), _trace("window.switch", spec.to) as t:
            record = self.running(spec.to.instance_id)
            spec = spec.model_copy(update={"to": self._placed(spec.to), "back": self._placed(spec.back)})
            ready = self._prepare(spec.to, t)
            try:
                conversation = self._conversation_to_keep(record, ready, spec, t)
                t.step("wait", "等当前这一步做完")
                self._wait_for_step(record, spec.wait_seconds)
                if spec.keep_conversation:
                    # It may have become known, or another one, while waiting.
                    conversation = self._doing(record).conversation_id or conversation
                t.step("stop_old", "关闭原来的窗口")
                ended = self._stop(record, STOP_SECONDS)
                if ended.state != "ended":
                    raise ToolFailed(ended.reason or reason("window_not_closed"))
                try:
                    to = spec.to.model_copy(update={"resume": conversation})
                    return Switched(self._open(to, ready, t, settle=SURE_SECONDS), account_changed=True)
                except ToolFailed as exc:
                    ready.release()
                    t.note("新账号没有打开，用原来的账号重新打开", level="warn", code=exc.reason.code)
                    return self._back(spec, conversation or record.conversation_id, exc.reason, t)
            finally:
                ready.release()

    def keep_folder(self, instance_id: uuid.UUID, target: str) -> Path:
        """Move a temporary window's folder. A window that is open there goes on working in it."""
        with self._acting(instance_id):
            kept = self.temporary.keep(instance_id, target, self.preparer.machine().home)
            record = self.records.get(instance_id)
            if record is not None:
                place = {"working_dir": str(kept)}
                spec = record.spec.model_copy(update={**place, "temporary": False})
                self.records.put(record.model_copy(update={**place, "spec": spec}))
            return kept

    def forget_folder(self, instance_id: uuid.UUID) -> bool:
        with self._acting(instance_id):
            return self.temporary.remove(instance_id)

    def _placed(self, spec: LaunchSpec) -> LaunchSpec:
        """With the folder as this computer writes it. The server is told and keeps that."""
        if spec.temporary:
            folder = self.temporary.get(spec.instance_id, spec.account.provider)
        else:
            folder = expanded(spec.working_dir, self.preparer.machine().home)
        return spec.model_copy(update={"working_dir": str(folder)})

    def _back(self, spec: SwitchSpec, conversation: str | None, why: Reason, t: Trace) -> Switched:
        back = spec.back.model_copy(update={"resume": conversation, "run_id": uuid.uuid4()})
        ready: Ready | None = None
        try:
            ready = self._prepare(back, t)
            return Switched(self._open(back, ready, t), account_changed=False, reason=why)
        except ToolFailed as exc:
            event(exc.reason.code, exc.reason.text, params=exc.reason.params, level="error")
            raise ToolFailed(reason("switch_lost")) from exc
        finally:
            if ready is not None:
                ready.release()

    # ------------------------------------------------------------ looking

    def look(self) -> list[RunState]:
        """What changed since the last time: windows that were closed, conversations, activity."""
        if time.monotonic() - self._tidied > TIDY_SECONDS:
            self._tidied = time.monotonic()
            self.tidy()
        changes: list[RunState] = []
        for record in self.records.all():
            try:
                with held(self.run_folder, _look_lock(record.instance_id)):
                    change = self._look_at(record)
            except Busy:
                continue  # being started, switched or stopped: that action reports itself
            if change is not None:
                changes.append(change)
        return changes

    def _look_at(self, record: Record) -> RunState | None:
        known = processes.state(record.process)
        if known is Known.UNKNOWN:
            return record.state("unknown", reason=reason("window_unknown"))
        if known is Known.GONE:
            return self._ended(record)
        checked, wrong = self.spaces.look(record)
        if wrong is not None:
            self._stop(record, STOP_SECONDS)
            return record.state("ended", ended_at=self._now(), reason=wrong)
        doing = self._doing(record)
        lost = record.relay is not None and processes.state(record.relay.process) is Known.GONE
        fresh = checked.model_copy(
            update={
                "conversation_id": doing.conversation_id or record.conversation_id,
                "activity": doing.activity,
                "relay": None if lost else record.relay,
            }
        )
        if fresh == record:
            return None
        self.records.put(fresh)
        return fresh.state(reason=reason("relay_ended") if lost else None)

    def busiest(self) -> Activity:
        """What the busiest window is doing, as of the last ``look``: working, asking the user, or neither.
        A tool that does not tell counts as neither."""
        found = {
            record.activity
            for record in self.records.all()
            if record.activity in (Activity.BUSY, Activity.WAITING)
            and processes.state(record.process) is Known.RUNNING
        }
        return next((a for a in (Activity.BUSY, Activity.WAITING) if a in found), Activity.IDLE)

    def all(self) -> list[RunState]:
        """Every window, for the greeting after a restart. Not being sure ends nothing."""
        states: list[RunState] = []
        for record in self.records.all():
            known = processes.state(record.process)
            if known is Known.GONE:
                states.append(self._ended(record))
            else:
                states.append(record.state("running" if known is Known.RUNNING else "unknown"))
        return states

    def running(self, instance_id: uuid.UUID) -> Record:
        record = self.records.get(instance_id)
        if record is None or processes.state(record.process) is Known.GONE:
            raise ToolFailed(reason("window_not_found"))
        return record

    def verify(self, spec: LaunchSpec) -> RunState:
        """Ask once more who is signed in where this window works."""
        record = self.running(spec.instance_id)
        isolation = self.preparer.provider(record.provider).isolation
        assert isolation is not None  # noqa: S101 - provider() checks it
        with self.preparer.calling(spec, in_use=self.in_use) as call:
            check_identity(self.profiles, call.homes, isolation.identity(call), spec.account)
        fresh = record.model_copy(update={"verified": True})
        self.records.put(fresh)
        return fresh.state()

    def in_use(self, home: Path) -> bool:
        """Whether a window works with this directory, or may."""
        return any(self._maybe_open(r) for r in self.records.all() if r.home == str(home))

    def tidy(self, *, older_than: float = 60.0) -> None:
        """What starts that never came about have left behind (``scripts.tidy``)."""
        scripts.tidy(self.run_folder, {str(r.run_id) for r in self.records.all()}, older_than=older_than)

    def has_open(self, conversation: str) -> bool:
        """Whether a window goes on with this conversation, or may."""
        return any(self._maybe_open(r) for r in self.records.all() if r.conversation_id == conversation)

    def works_in(self, folder: Path) -> bool:
        """Whether a window is open in this folder or below it, or may be."""
        return any(
            self._maybe_open(r) for r in self.records.all() if Path(r.working_dir).is_relative_to(folder)
        )

    def close_all_of(self, home: Path) -> None:
        """Every window that works with this directory. One that is being opened right now is waited for."""
        deadline = time.monotonic() + CLOSE_ALL_SECONDS
        while time.monotonic() < deadline:
            there = [r for r in self.records.all() if r.home == str(home) and self._maybe_open(r)]
            if not there:
                return
            for record in there:
                with contextlib.suppress(ToolFailed):  # busy, or gone meanwhile: looked at once more
                    self.stop(record.instance_id)
            time.sleep(STEP_POLL_SECONDS)

    @staticmethod
    def _maybe_open(record: Record) -> bool:
        return processes.state(record.process) is not Known.GONE

    # ------------------------------------------------------------ preparing

    @contextlib.contextmanager
    def _acting(self, instance_id: uuid.UUID) -> Iterator[None]:
        try:
            # The second lock is the background look's. It is over in a moment, and the user did not start
            # it: being told "busy" because of it would make no sense to them.
            with (
                held(self.run_folder, _action_lock(instance_id)),
                held(self.run_folder, _look_lock(instance_id), wait=LOOK_SECONDS),
            ):
                yield
        except Busy:
            raise ToolFailed(reason("window_busy")) from None

    def _not_open(self, instance_id: uuid.UUID) -> None:
        record = self.records.get(instance_id)
        if record is None:
            return
        known = processes.state(record.process)
        if known is not Known.GONE:
            raise ToolFailed(reason("window_already_open" if known is Known.RUNNING else "window_unknown"))
        self._ended(record)

    def _prepare(self, spec: LaunchSpec, t: Trace) -> Ready:
        t.step("prepare", "找到程序，准备账号的文件夹和代理", open_mode=spec.open_mode, space=spec.space)
        provider = self.preparer.provider(spec.account.provider)
        if spec.open_mode not in provider.opens_on(self.preparer.machine().system):
            desktop = provider.desktop if spec.open_mode is OpenMode.DESKTOP else None
            if desktop is not None and desktop.unproven:
                raise ToolFailed(reason(desktop.unproven))
            raise ToolFailed(reason("mode_not_supported", tool=provider.descriptor.name))
        if spec.service is not None and not _takes(provider, spec):
            raise ToolFailed(reason("tool_switch_unsupported", tool=provider.descriptor.name))
        if not Path(spec.working_dir).is_dir():
            raise ToolFailed(reason("working_dir_missing"))
        split_args(spec.args, self.preparer.machine())
        self._same_share(spec)
        ready = self.preparer.ready(spec, spec.open_mode, share=spec.share, in_use=self.in_use)
        try:
            links = [f"{note.name}: {note.what}" for note in ready.notes]
            t.note("准备好了", program=str(ready.program), proxy=ready.relay is not None, links=links)
            if ready.relay is not None and spec.open_mode is OpenMode.DESKTOP:
                t.note("这个窗口开着时，本机其他程序也能使用它的代理", level="warn")
            if self._can_check(spec, ready):
                t.step("identity", "核对登录的是不是这个账号")
                isolation = ready.provider.isolation
                assert isolation is not None  # noqa: S101 - provider() checks it
                check_identity(self.profiles, ready.homes, isolation.identity(ready.call()), spec.account)
        except BaseException:
            ready.release()
            raise
        return ready

    @staticmethod
    def _can_check(spec: LaunchSpec, ready: Ready) -> bool:
        """An API key is the account, there is no sign-in to compare. An app that keeps the sign-in in
        its window data can only be looked at after it has opened."""
        desktop = desktop_of(spec, ready)
        return (
            ready.provider.tells_identity
            and not spec.account.api_key
            and spec.service is None
            and not (desktop and desktop.sign_in_in_window_data)
            and bool(ready.asker)
        )

    def _same_share(self, spec: ToolSpec) -> None:
        assert isinstance(spec, LaunchSpec)  # noqa: S101
        homes = self.preparer.homes(spec, share=spec.share)
        if homes.account is None:
            return
        for other in self.records.all():
            if other.home != str(homes.account) or other.instance_id == spec.instance_id:
                continue
            if self._maybe_open(other) and sorted(other.share) != sorted(homes.share):
                raise ToolFailed(reason("share_differs"))

    # ------------------------------------------------------------ opening

    def _open(
        self, spec: LaunchSpec, ready: Ready, t: Trace, say: Say | None = None, *, settle: float | None = None
    ) -> Record:
        """Start the program and wait until it has opened."""
        if spec.resume:
            self._nobody_has(spec.resume, spec.instance_id)
        user_data = self.spaces.choose(spec, ready, t)
        signing_in = self.spaces.make_room(spec, ready, user_data, t, say)
        launch = ready.provider.launch
        assert launch is not None  # noqa: S101 - it has open modes
        plan = launch.plan(
            LaunchRequest(
                mode=spec.open_mode,
                program=ready.program,
                homes=ready.homes,
                machine=ready.machine,
                working_dir=Path(spec.working_dir),
                env=ready.env,
                user_data=user_data,
                resume=spec.resume,
                args=split_args(spec.args, ready.machine),
                proxy=ready.relay.server if ready.relay else None,
                locale=spec.account.locale,
                timezone=spec.account.timezone,
                options=ready.options,
                api_key=spec.account.api_key,
                base_url=spec.account.base_url,
                service=_service(spec),
                version=lambda: _version(ready),
                own_file=(
                    scripts.Files.of(self.run_folder, str(spec.run_id), ready.machine.system).own
                    if spec.open_mode is OpenMode.CLI
                    else None
                ),
            )
        )
        window = Window(
            run_id=str(spec.run_id),
            title=spec.name,
            program=ready.program,
            args=plan.args,
            env={**ready.env, **plan.env},
            working_dir=Path(spec.working_dir),
            own_file=plan.own_file,
        )
        t.step("launch", "打开窗口，等程序出现", terminal=spec.terminal, resume=bool(spec.resume))
        self.last_words.forget(spec.instance_id)
        since = self._now()
        process = self._run(spec, ready, window, user_data, settle)
        record = Record(
            instance_id=spec.instance_id,
            run_id=spec.run_id,
            account_id=spec.account.id,
            provider=ready.provider.id,
            open_mode=spec.open_mode,
            program=str(ready.program),
            home=str(ready.homes.used),
            managed=ready.homes.account is not None,
            share=sorted(ready.homes.share),
            user_data=str(user_data) if user_data else None,
            original_space=spec.open_mode is OpenMode.DESKTOP and user_data is None,
            working_dir=spec.working_dir,
            process=process,
            relay=ready.relay,
            screen=screens.find(self.run_folder, spec.run_id) is not None,
            started_at=since,
            resumed=spec.resume,
            conversation_id=spec.resume,
            verified=self._can_check(spec, ready),
            signing_in=signing_in,
            trace_id=current_trace_id(),
            spec=without_secrets(spec),
        )
        ready.relay = None  # the window's from now on
        self.records.put(record)
        t.note("程序已经出现", pid=process.pid)
        return record

    def _run(
        self, spec: LaunchSpec, ready: Ready, window: Window, user_data: Path | None, settle: float | None
    ) -> ProcessId:
        desktop = desktop_of(spec, ready)
        if desktop is None:
            return opening.in_terminal(
                window,
                self.run_folder,
                ready.machine,
                spec.terminal,
                self._open_terminal,
                settle=settle,
                ended_at_once=lambda: self.last_words.take(spec.instance_id, self.run_folder, window.run_id),
            )
        argument = desktop.user_data_flag.format(path=user_data) if user_data else None
        added = {k: v for k, v in window.env.items() if ready.machine.environ.get(k) != v}
        before = spaces.touched(user_data)
        process = opening.app(
            window,
            ready.machine,
            added,
            argument,
            self._start_app,
            settle=settle,
            store_app=desktop.windows_store,
            folder=self.run_folder,
        )
        if desktop.sign_in_in_window_data and not spaces.took(user_data, before):
            processes.stop(process, grace=STOP_SECONDS)
            raise ToolFailed(reason("desktop_data_ignored", tool=name_of(ready.provider, spec.open_mode)))
        return process

    def _nobody_has(self, conversation: str, instance_id: uuid.UUID) -> None:
        for other in self.records.all():
            same = other.instance_id != instance_id and other.conversation_id == conversation
            if same and self._maybe_open(other):
                raise ToolFailed(reason("conversation_open"))

    # ------------------------------------------------------------ switching

    def _conversation_to_keep(self, record: Record, ready: Ready, spec: SwitchSpec, t: Trace) -> str | None:
        if not spec.keep_conversation:
            return None
        isolation = ready.provider.isolation
        if isolation is None or not any(s.group == "history" for s in isolation.shared):
            raise ToolFailed(reason("conversation_not_shared"))  # this tool keeps them apart
        shared = (record.share if record.managed else ["history"], ready.homes)
        if "history" not in shared[0] or (ready.homes.account and "history" not in ready.homes.share):
            raise ToolFailed(reason("conversation_not_shared"))
        found = self._doing(record).conversation_id or record.conversation_id
        if found is None:
            raise ToolFailed(reason("conversation_unknown"))
        t.note("会接着这个对话", conversation=found)
        return found

    def _wait_for_step(self, record: Record, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while processes.state(record.process) is Known.RUNNING:
            if self._doing(record).activity is not Activity.BUSY:
                return
            if time.monotonic() > deadline:
                raise ToolFailed(reason("step_not_finished"))
            time.sleep(STEP_POLL_SECONDS)

    def _doing(self, record: Record) -> Doing:
        provider = self.preparer.registry.get(record.provider)
        if provider is None or provider.conversations is None or provider.isolation is None:
            return Doing()
        homes = Homes(
            account=Path(record.home) if record.managed else None,
            original=provider.isolation.original(self.preparer.machine()),
        )
        try:
            return provider.conversations.current(
                homes,
                pid=record.process.pid,
                working_dir=Path(record.working_dir),
                since=record.started_at,
                resumed=record.resumed,
            )
        except Exception:
            log.exception("could not look at the conversation of %s", record.instance_id)
            return Doing()

    # ------------------------------------------------------------ the end

    def _stop(self, record: Record, grace: float) -> RunState:
        known = processes.stop(record.process, grace=grace)
        if known is Known.UNKNOWN:
            return record.state("unknown", reason=reason("window_unknown"))
        if known is Known.RUNNING:
            return record.state(reason=reason("window_not_closed"))
        return self._ended(record, asked=True)

    def _ended(self, record: Record, *, asked: bool = False) -> RunState:
        """Clean up after a window that is gone, and say how it ended."""
        relays.stop(record.relay)
        code = None
        if record.open_mode is OpenMode.CLI:
            time.sleep(0.1)  # its script notes the code right after it ended
            code = opening.cleanup(self.run_folder, str(record.run_id), self.preparer.machine())
        number = int(code) if code is not None and code.lstrip("-").isdigit() else None
        self.records.drop(record)
        # 128 and more: ended by a signal, that is from outside and not by an error of its own.
        failed = number is not None and not asked and 0 < number < 128
        return record.state(
            "ended",
            ended_at=self._now(),
            exit_code=number,
            activity=Activity.UNKNOWN,
            reason=reason("window_failed", exit_code=number or 0) if failed else reason("window_closed"),
        )


def _action_lock(instance_id: uuid.UUID) -> str:
    return f"instance:{instance_id}"


def _look_lock(instance_id: uuid.UUID) -> str:
    """Held while the window is looked at, and by every action, so that neither sees half of the other."""
    return f"look:{instance_id}"


def _trace(name: str, spec: LaunchSpec) -> AbstractContextManager[Trace]:
    refs = {"instance_id": spec.instance_id, "account_id": spec.account.id}
    return trace(name, reason(name).text, area="instance", refs=refs)


def _takes(provider: Provider, spec: LaunchSpec) -> bool:
    switcher = provider.cli.api_switch if provider.cli is not None else None
    return (
        switcher is not None
        and switcher.in_window
        and spec.open_mode is OpenMode.CLI
        and spec.service is not None
        and spec.service.protocol in switcher.protocols
        and bool(spec.service.base_url)
    )


def _service(spec: LaunchSpec) -> Service | None:
    if spec.service is None:
        return None
    return Service(**spec.service.model_dump(exclude={"gateway"}))


def _version(ready: Ready) -> tuple[int, ...]:
    cli = ready.provider.cli
    return version_of(ready.program, cli.version_args, ready.env) if cli is not None else ()
