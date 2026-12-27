"""Opening pages of accounts in the installed browser, and keeping an eye on them.

Every account has a profile directory and a browser process of its own, and a relay in this process as
its only way out. A page never outlives its relay by much: when ThingPrism stops, the relay is gone, the
pages reach nothing any more, and what is still open is ended at the next start.

Fail closed, in this order: a browser that may still be running from before, a relay that would let in
other programs, a proxy that cannot be used. In each case nothing opens and the reason is told.
"""

import contextlib
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from thingprism.core.schemas import Reason
from thingprism.integrations.environment import chromium
from thingprism.integrations.providers.base import Machine, ToolFailed
from thingprism.integrations.providers.common.files import read_json, write_json
from thingprism.integrations.proxies import Family, Relay, can_tell

from ..instances import opening
from ..instances import process as processes
from ..instances.process import Known, ProcessId
from ..instances.profiles import Profiles
from ..terminals.focus import bring_to_front
from . import browsers, desktop
from .reasons import reason
from .spec import PageSpec

START_SECONDS = 30.0
LOOK_SECONDS = 1.0
WINDOWLESS_LOOKS = 3
"""So many looks in a row without a window: the user has closed it. Between two pages there is a moment
without one."""
GRACE_SECONDS = 8.0
"""A browser writes down its cookies when it is asked to end."""

StartApp = Callable[[Sequence[str], Mapping[str, str] | None, Path], int | None]


def page_key(identity_id: uuid.UUID | str) -> str:
    """The name of an account's page data among the profiles. Never a login's: those end alike."""
    return f"page:{identity_id}"


def waits_on_this_computer(url: str) -> tuple[str, ...]:
    """``host:port`` where the official program waits for the page to come back: the ``redirect_uri`` of
    its own link. Only a loopback address with a port counts, and nothing else on this computer opens."""
    with contextlib.suppress(ValueError):
        for back in parse_qs(urlsplit(url).query).get("redirect_uri", ()):
            to = urlsplit(back)
            if to.scheme == "http" and to.port and to.hostname in ("localhost", "127.0.0.1", "::1"):
                name = f"[{to.hostname}]" if ":" in to.hostname else to.hostname
                return (f"{name}:{to.port}",)
    return ()


@dataclass(slots=True, kw_only=True)
class OpenPage:
    """A browser that shows pages of one account."""

    spec: PageSpec
    process: ProcessId
    relay: Relay | None
    reach: tuple[str, ...]
    ended: threading.Event = field(default_factory=threading.Event)
    why: Reason | None = None

    def takes(self, spec: PageSpec, reach: tuple[str, ...]) -> bool:
        """Whether the running browser can show this page as it is. Its switches are fixed."""
        same = ("settings", "timezone", "locale", "proxy")
        return set(reach) <= set(self.reach) and all(
            getattr(self.spec, name) == getattr(spec, name) for name in same
        )

    def wait(self, seconds: float | None = None) -> bool:
        """Until the browser has ended; ``why`` says why, when nobody closed it."""
        return self.ended.wait(seconds)


class Environments:
    def __init__(
        self,
        profiles: Profiles,
        machine: Callable[[], Machine],
        *,
        start: StartApp | None = None,
        has_window: Callable[[int], bool | None] = desktop.has_window,
        look_every: float = LOOK_SECONDS,
    ) -> None:
        self.profiles = profiles
        self.machine = machine
        self._start_app = start or opening.start_app
        self._has_window = has_window
        self._every = look_every
        self._lock = threading.Lock()
        self._turns: dict[uuid.UUID, threading.Lock] = {}
        self._open: dict[uuid.UUID, OpenPage] = {}

    # ------------------------------------------------------------ opening

    def open(self, spec: PageSpec) -> OpenPage:
        """Show the page, in the account's running browser if that fits. Raises ``ToolFailed``."""
        reach = waits_on_this_computer(spec.url)
        with self._turn(spec.identity_id):
            window = self._running(spec.identity_id)
            if window is not None and window.takes(spec, reach):
                self._run(spec, self._profile(spec), window.relay, window.reach)
                return window
            if window is not None:
                self._end(window)
            window = self._start(spec, reach)
            with self._lock:
                self._open[spec.identity_id] = window
            threading.Thread(target=self._watch, args=(window,), daemon=True).start()
            return window

    def _start(self, spec: PageSpec, reach: tuple[str, ...]) -> OpenPage:
        profile = self._profile(spec)
        self._end_leftover(profile)
        file = profile / "Default" / "Preferences"
        file.parent.mkdir(mode=0o700, exist_ok=True)
        before = read_json(file)
        write_json(file, chromium.preferences(before if isinstance(before, dict) else {}, spec.settings))
        family, relay = Family(), None
        if spec.proxy is not None:
            if not can_tell():
                raise ToolFailed(reason("relay_owner_unknown"))
            relay = Relay(spec.proxy.endpoint(), secret=False, family=family)
        try:
            self._run(spec, profile, relay, reach)
            process = processes.wait_for(lambda: self._find(profile), START_SECONDS, every=0.05)
            if process is None:
                raise ToolFailed(reason("browser_not_started"))
            with contextlib.suppress(LookupError):  # it is gone again: the watch will notice
                family.adopt(process.pid, process.started)
        except BaseException:
            if relay is not None:
                relay.close()
            raise
        return OpenPage(spec=spec, process=process, relay=relay, reach=reach)

    def _run(self, spec: PageSpec, profile: Path, relay: Relay | None, reach: tuple[str, ...]) -> None:
        machine = self.machine()
        browser = browsers.find(machine)
        if browser is None:
            raise ToolFailed(reason("browser_missing"))
        args = chromium.arguments(
            spec.url,
            profile,
            machine.system,
            spec.settings,
            locale=spec.locale,
            relay=relay.server if relay else None,
            reach=reach,
        )
        added = chromium.environment(machine.system, spec.timezone, spec.locale)
        if machine.system == "macos":
            # Through the system, so that the browser is a program of its own and asks for the microphone
            # in its own name. The system does not pass on our environment: only these are handed over.
            named = [word for name in sorted(added) for word in ("--env", f"{name}={added[name]}")]
            command = ["/usr/bin/open", "-n", "-a", str(browser.program), *named, "--args", *args]
            self._start_app(command, None, machine.home)
        else:
            self._start_app([str(browser.program), *args], {**machine.environ, **added}, machine.home)

    def _profile(self, spec: PageSpec) -> Path:
        return self.profiles.get("window", page_key(spec.identity_id), spec.provider)

    @staticmethod
    def _find(profile: Path) -> ProcessId | None:
        found = processes.find_by_argument(chromium.data_argument(profile))
        return min(found, key=lambda p: p.started) if found else None

    @staticmethod
    def _end_leftover(profile: Path) -> None:
        """A browser of an earlier run has a relay that is gone. Two on one profile would damage it."""
        found = processes.find_by_argument(chromium.data_argument(profile))
        if found is None:
            raise ToolFailed(reason("browser_unknown"))
        for each in found:
            if processes.stop(each, grace=GRACE_SECONDS) is not Known.GONE:
                raise ToolFailed(reason("browser_unknown"))

    # ------------------------------------------------------------ while it is open

    def _watch(self, window: OpenPage) -> None:
        without, started = 0, time.monotonic()
        seen = False
        while not window.ended.wait(self._every):
            if processes.state(window.process) is Known.GONE:
                break
            shows = self._has_window(window.process.pid)
            if shows is None:
                continue  # elsewhere the browser ends with its last window
            seen = seen or shows
            without = 0 if shows else without + 1
            if without >= WINDOWLESS_LOOKS and (seen or time.monotonic() - started > START_SECONDS):
                processes.stop(window.process, grace=GRACE_SECONDS)
                break
        self._forget(window)

    def _forget(self, window: OpenPage) -> None:
        with self._lock:
            if self._open.get(window.spec.identity_id) is window:
                del self._open[window.spec.identity_id]
        if window.relay is not None:
            window.relay.close()
        window.ended.set()

    def _end(self, window: OpenPage, why: Reason | None = None) -> None:
        window.why = why
        processes.stop(window.process, grace=GRACE_SECONDS)
        self._forget(window)

    def _running(self, identity_id: uuid.UUID) -> OpenPage | None:
        with self._lock:
            window = self._open.get(identity_id)
        gone = window is None or processes.state(window.process) is Known.GONE
        return None if gone else window

    @contextlib.contextmanager
    def _turn(self, identity_id: uuid.UUID) -> Iterator[None]:
        """One at a time per account: two starts at once would be two browsers on one profile."""
        with self._lock:
            turn = self._turns.setdefault(identity_id, threading.Lock())
        with turn:
            yield

    def is_open(self, identity_id: uuid.UUID) -> bool:
        return self._running(identity_id) is not None

    def focus(self, identity_id: uuid.UUID) -> None:
        window = self._running(identity_id)
        if window is None:
            raise ToolFailed(reason("environment_not_open"))
        if not bring_to_front(window.process.pid, self.machine().system):
            raise ToolFailed(reason("window_not_raised"))

    def close(self, identity_id: uuid.UUID) -> None:
        with self._turn(identity_id):
            window = self._running(identity_id)
            if window is not None:
                self._end(window)

    def hold(self, identity_id: uuid.UUID, text: str) -> None:
        """The proxy went down or comes out elsewhere: cut what is open, and answer with this text."""
        window = self._running(identity_id)
        if window is not None and window.relay is not None:
            window.relay.hold(text)

    def resume(self, identity_id: uuid.UUID) -> None:
        window = self._running(identity_id)
        if window is not None and window.relay is not None:
            window.relay.resume()

    # ------------------------------------------------------------ the end

    def forget(self, identity_id: uuid.UUID) -> None:
        """Delete what the pages of this account have stored here, their sign-ins included."""
        self.close(identity_id)
        with self._turn(identity_id):
            profile = self.profiles.find("window", page_key(identity_id))
            if profile is not None:
                self._end_leftover(profile)
                self.profiles.remove("window", page_key(identity_id))

    def end_leftovers(self) -> None:
        """At the start: browsers of the last run, whose relay ended with it."""
        for key, profile in self.profiles.all("window").items():
            if not key.startswith(page_key("")):
                continue
            identity_id = uuid.UUID(key.removeprefix(page_key("")))
            with self._turn(identity_id), contextlib.suppress(ToolFailed):
                if self._running(identity_id) is None:
                    self._end_leftover(profile)

    def stop(self) -> None:
        with self._lock:
            windows = list(self._open.values())
        for window in windows:
            self._end(window, reason("environment_ended"))
