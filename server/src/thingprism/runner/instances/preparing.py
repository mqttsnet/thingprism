"""Everything a tool needs before it is started: its program, the account's directory, its way out.

Preparing changes nothing a running window would notice, so a switch can prepare the new account
while the old window is still open, and find out first whether it will work.
"""

import contextlib
import shlex
import threading
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import get_args
from urllib.parse import urlsplit

from pydantic import BaseModel, ValidationError

from thingprism.core.redact import hiding
from thingprism.integrations.providers.base import (
    Homes,
    Identity,
    Machine,
    OpenMode,
    Provider,
    ShareGroup,
    ToolCall,
    ToolFailed,
)
from thingprism.integrations.providers.common import who
from thingprism.integrations.providers.common.links import Links, Note
from thingprism.integrations.providers.registry import Registry

from ..protocol import AccountSpec, LaunchSpec, ProxySpec, ServiceSpec, ToolSpec
from ..reasons import reason
from . import relays, tools
from .env import compose
from .profiles import Profiles, being_moved
from .relays import RelayId

InUse = Callable[[Path], bool]
"""Whether a window is open that works with this directory."""


@dataclass(slots=True, kw_only=True)
class Ready:
    """An account ready to be used with one tool."""

    provider: Provider
    machine: Machine
    homes: Homes
    program: Path
    env: dict[str, str] = field(repr=False)
    added: dict[str, str] = field(repr=False)
    """The variables that are not the user's own; what a desktop app on macOS is given."""
    relay: RelayId | None
    options: BaseModel | None
    account: AccountSpec
    asker: Path | None
    """The program that answers questions (who is signed in, what is left): the command line tool, also
    when a desktop app is started. None: this computer has only an app that cannot be asked."""
    notes: list[Note] = field(default_factory=list)

    def call(self, timeout: float = 45.0) -> ToolCall:
        return ToolCall(
            program=self.asker or self.program,
            tool=self.provider.descriptor.name,
            homes=self.homes,
            env=self.env,
            machine=self.machine,
            api_key=self.account.api_key,
            base_url=self.account.base_url,
            timeout=timeout,
        )

    def release(self) -> None:
        """Give up what was prepared but not used."""
        relays.stop(self.relay)
        self.relay = None


class Preparer:
    def __init__(self, profiles: Profiles, registry: Registry, machine: Callable[[], Machine]) -> None:
        self.profiles = profiles
        self.registry = registry
        self.machine = machine
        self._lock = threading.Lock()
        self._asking: Counter[Path] = Counter()

    def provider(self, provider_id: str) -> Provider:
        provider = self.registry.get(provider_id)
        if provider is None or provider.isolation is None:
            raise ToolFailed(reason("tool_unknown"))
        return provider

    def homes(self, spec: ToolSpec, *, share: bool = True) -> Homes:
        """Where the account's sign-in is. The directory is made when it is not there yet."""
        account = spec.account
        provider = self.provider(account.provider)
        isolation = provider.isolation
        assert isolation is not None  # noqa: S101 - provider() checked it
        original = isolation.original(self.machine())
        if service_of(spec) is not None:
            # Never where somebody is signed in: no sign-in can go to another service from here.
            own = self.profiles.get("key", provider.id, provider.id)
            groups = frozenset[ShareGroup](get_args(ShareGroup))
            return Homes(account=own, original=original, share=groups, one_way=True)
        if account.existing:
            return Homes(account=None, original=original)
        # Settings go with "shared at all"; the account chooses about the other groups one by one.
        chosen: set[ShareGroup] = {*account.share, "settings"}
        groups = frozenset(chosen) if share else frozenset[ShareGroup]()
        return Homes(
            account=self.profiles.get("account", str(account.id), provider.id),
            original=original,
            share=groups,
        )

    def ready(
        self, spec: ToolSpec, mode: OpenMode, *, share: bool, in_use: InUse, relay: bool = True
    ) -> Ready:
        """Raises ``ToolFailed`` with what is missing."""
        account = spec.account
        provider, machine = self.provider(account.provider), self.machine()
        isolation = provider.isolation
        assert isolation is not None  # noqa: S101
        if spec.proxy is not None and not provider.keeps_to_proxy:
            raise ToolFailed(reason("tool_ignores_proxy", tool=provider.descriptor.name))
        program = tools.locate(provider, mode, machine, spec.tool_paths.get(f"{provider.id}:{mode}"))
        homes, service = self.homes(spec, share=share), service_of(spec)
        if homes.account is not None and being_moved(homes.account):
            raise ToolFailed(reason("sign_in_moving"))
        notes: list[Note] = []
        if not in_use(homes.used):
            # Links are only touched while nobody works with the directory.
            if homes.account is not None:
                notes = Links(homes).apply(isolation.shared)
            isolation.prepare(homes, machine)
        # A desktop app's browser engine cannot sign in to the relay, so there it takes everyone.
        started, address = self._relay(spec.proxy, secret=mode is OpenMode.CLI) if relay else (None, None)
        zone = account.timezone if mode is OpenMode.DESKTOP or account.cli_timezone else None
        env = compose(
            provider,
            homes,
            machine,
            proxy_url=address,
            timezone=zone,
            locale=account.locale if mode is OpenMode.DESKTOP or account.cli_timezone else None,
            # It may be in the same network, where the proxy does not get to.
            direct=urlsplit(service.base_url).hostname if service and service.gateway else None,
        )
        added = {k: v for k, v in env.items() if machine.environ.get(k) != v}
        return Ready(
            provider=provider,
            machine=machine,
            homes=homes,
            program=program,
            env=env,
            added=added,
            relay=started,
            options=_options(provider, account),
            account=account,
            asker=tools.asker(provider, machine, program, mode),
            notes=notes,
        )

    def _relay(self, proxy: ProxySpec | None, *, secret: bool) -> tuple[RelayId | None, str | None]:
        if proxy is None:
            return None, None
        self.profiles.prepare()
        with hiding(proxy.password):
            return relays.start(proxy, self.profiles.run, secret=secret)

    @contextlib.contextmanager
    def calling(self, spec: ToolSpec, *, in_use: InUse, timeout: float = 45.0) -> Iterator[ToolCall]:
        """The official program, ready to be asked something about this account."""
        home = None if spec.account.existing else self.profiles.find("account", str(spec.account.id))
        with self._counted(home):
            ready = self.ready(spec, OpenMode.CLI, share=True, in_use=in_use)
            try:
                yield ready.call(timeout)
            finally:
                ready.release()

    @contextlib.contextmanager
    def _counted(self, home: Path | None) -> Iterator[None]:
        if home is None:
            yield
            return
        with self._lock:
            self._asking[home] += 1
        try:
            yield
        finally:
            with self._lock:
                self._asking[home] -= 1

    def is_asking(self, home: Path) -> bool:
        """Whether the official program is being asked about this account at this moment. It may renew the
        sign-in while it is at it."""
        with self._lock:
            return self._asking[home] > 0


def service_of(spec: ToolSpec) -> ServiceSpec | None:
    return spec.service if isinstance(spec, LaunchSpec) else None


def _options(provider: Provider, account: AccountSpec) -> BaseModel | None:
    if provider.options_model is None:
        return None
    try:
        return provider.options_model.model_validate(account.options)
    except ValidationError:
        return provider.options_model()  # settings of another version: the defaults


def check_identity(profiles: Profiles, homes: Homes, found: Identity | None, account: AccountSpec) -> None:
    """The one signed in must be the one who signed in here first. Raises ``ToolFailed``.

    Compared on this computer: the fingerprint noted at sign-in, which never leaves it."""
    if found is None:
        raise ToolFailed(reason("sign_in_missing"))
    wanted = account.email
    if homes.account is None:
        # The tool's own directory: anyone may have signed in there since, outside ThingPrism.
        if wanted and found.email and found.email.lower() != wanted.lower():
            raise ToolFailed(reason("wrong_account", found=found.email, wanted=wanted))
        if who.elsewhere(found.key, account.identity):
            raise ToolFailed(reason("wrong_workspace", found=found.email or "?"))
        return
    known = profiles.known_identity(homes.account)
    if known is None:
        profiles.remember_identity(homes.account, found)
    elif who.elsewhere(known.key, found.key):
        raise ToolFailed(reason("wrong_workspace", found=found.email or known.email or "?"))
    elif who.same(known.key, found.key):
        if who.fuller(found.key, known.key) != known.key:  # noted before Codex told the workspace
            profiles.remember_identity(homes.account, found)
    elif known.key != found.key:
        names = (found.email or "?", known.email or wanted or "?")
        raise ToolFailed(reason("wrong_account", found=names[0], wanted=names[1]))


def split_args(text: str, machine: Machine) -> tuple[str, ...]:
    """What the user typed under "start arguments", as words. They go to the program as a list."""
    windows = machine.system == "windows"  # where a backslash belongs to a path
    try:
        words = shlex.split(text, posix=not windows)
    except ValueError:
        raise ToolFailed(reason("args_unreadable")) from None
    return tuple(w[1:-1] if windows and len(w) > 1 and w[0] == w[-1] == '"' else w for w in words)
