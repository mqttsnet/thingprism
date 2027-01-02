"""The window data of desktop apps: which one a window gets, and who is signed in in it.

A window has data of its own for every account, or uses the app's original one, which can be open
once only. Some apps keep their sign-in in there. Then a new space has to be signed in once in its
own window, and that is delicate: the sign-in returns through a link that the system hands to any
open window of the app. So such a space signs in alone: the user is asked to close the others, it
opens when they are gone, and until it is signed in no other window is opened. Afterwards who is
signed in is compared each time; when it is somebody else, the window is closed again.
"""

import time
import uuid
from collections.abc import Callable
from pathlib import Path

from thingprism.core.schemas import Reason
from thingprism.core.trace import Trace
from thingprism.integrations.providers.base import DesktopProgram, OpenMode, ToolFailed
from thingprism.integrations.providers.common import who
from thingprism.integrations.providers.registry import Registry

from ..protocol import LaunchSpec
from ..reasons import reason
from . import process as processes
from . import store
from .preparing import Ready
from .process import Known
from .profiles import Profiles, window_key
from .records import Record, Records
from .shellpath import expand

MAY_HOLD_A_SIGN_IN = (
    "*Cookies*",
    "Login Data*",
    "*.vscdb*",
    "Local State",
    "*.ldb",
    "Network",
    "config.json",
)
CLOSE_OTHERS_SECONDS = 600.0
TAKES_SECONDS = 20.0
"""An app writes into its window data as soon as it starts, if only a lock. After that long it will not."""

Say = Callable[[Reason], None]
"""Tells the user what is being waited for."""


def desktop_of(spec: LaunchSpec, ready: Ready) -> DesktopProgram | None:
    return ready.provider.desktop if spec.open_mode is OpenMode.DESKTOP else None


def touched(folder: Path | None) -> int:
    """When something was last added to this window data, or taken away."""
    try:
        return folder.stat().st_mtime_ns if folder is not None else 0
    except OSError:
        return 0


def took(folder: Path | None, before: int) -> bool:
    """Whether the app that was just started works with this window data. One that passes over it would show
    the original's sign-in in the window of another account."""
    deadline = time.monotonic() + TAKES_SECONDS
    while folder is not None and touched(folder) == before:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


class Spaces:
    def __init__(self, profiles: Profiles, records: Records, vendors: Registry) -> None:
        self._profiles = profiles
        self._records = records
        self._vendors = vendors

    # ------------------------------------------------------------ before opening

    def choose(self, spec: LaunchSpec, ready: Ready, t: Trace) -> Path | None:
        """The window data of a desktop start; None for the app's own, and for command line tools, which
        have only their account's directory."""
        desktop = desktop_of(spec, ready)
        if desktop is None:
            return None
        if spec.space == "original":
            for other in self._others(ready.provider.id, spec.instance_id):
                if other.original_space:
                    raise ToolFailed(reason("original_in_use", name=other.spec.name))
            if processes.find_by_program(ready.program):
                raise ToolFailed(reason("original_open", tool=ready.provider.descriptor.name))
            return None
        key = window_key(spec.instance_id, spec.account.id)
        fresh = self._profiles.find("window", key) is None
        folder = self._profiles.get("window", key, ready.provider.id)
        if spec.space == "copy" and fresh:
            t.step("copy", "复制设置，不带登录信息")
            source = self._copied(spec, ready, desktop)
            if source is not None:
                private = ready.provider.isolation.private if ready.provider.isolation else ()
                never = (*private, *MAY_HOLD_A_SIGN_IN)
                t.note("复制好了", copied=self._profiles.copy_space(source, folder, desktop.copyable, never))
        return folder

    def _copied(self, spec: LaunchSpec, ready: Ready, desktop: DesktopProgram) -> Path | None:
        if spec.copy_from:
            return self._profiles.find("window", spec.copy_from)
        place = desktop.default_data.get(ready.machine.system)
        if place and (package := store.package_of(ready.program)) is not None:
            place = store.own_data(package, place)
        return expand(place, ready.machine.home, ready.machine.environ) if place else None

    def _others(self, provider: str, instance_id: uuid.UUID) -> list[Record]:
        return [
            r
            for r in self._records.all()
            if r.provider == provider
            and r.open_mode is OpenMode.DESKTOP
            and r.instance_id != instance_id
            and processes.state(r.process) is not Known.GONE
        ]

    def make_room(
        self, spec: LaunchSpec, ready: Ready, folder: Path | None, t: Trace, say: Say | None
    ) -> bool:
        """Whether this window will sign in now. If it has to do so alone, wait until it is alone."""
        desktop = desktop_of(spec, ready)
        if desktop is None or not desktop.sign_in_in_window_data:
            return False
        tool = ready.provider.descriptor.name
        for other in self._others(ready.provider.id, spec.instance_id) if desktop.sign_in_alone else ():
            if other.signing_in:
                raise ToolFailed(reason("sign_in_going_on", name=other.spec.name, tool=tool))
        if folder is None or self._profiles.known_identity(folder) is not None:
            return False
        if desktop.sign_in_alone and processes.find_all_of(ready.program):
            t.step("alone", "请先退出其他窗口，登录才不会回到别的窗口")
            if say is not None:
                say(reason("close_for_sign_in", tool=tool))
            deadline = time.monotonic() + CLOSE_OTHERS_SECONDS
            while processes.find_all_of(ready.program):
                if time.monotonic() > deadline:
                    raise ToolFailed(reason("others_not_closed", tool=tool))
                time.sleep(1.0)
        return True

    # ------------------------------------------------------------ while it is open

    def look(self, record: Record) -> tuple[Record, Reason | None]:
        """Whether the right account is signed in in the window's data. A reason: it is another one."""
        provider = self._vendors.get(record.provider)
        desktop = provider.desktop if provider is not None else None
        if (
            record.open_mode is not OpenMode.DESKTOP
            or record.user_data is None
            or desktop is None
            or desktop.window_identity is None
            or (record.verified and not record.signing_in)
        ):
            return record, None
        folder = Path(record.user_data)
        found = desktop.window_identity(folder)
        if found is None:
            return record, None  # not signed in yet, or it cannot be told: not checked is what it shows
        known = self._profiles.known_identity(folder)
        if known is None:
            self._profiles.remember_identity(folder, found)
        elif known.key != found.key and not who.same(known.key, found.key):
            names = {"found": found.email or "?", "wanted": record.spec.account.email or "?"}
            return record, reason("wrong_account", **names)
        return record.model_copy(update={"verified": True, "signing_in": False}), None
