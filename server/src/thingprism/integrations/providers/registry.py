"""Finds the vendors: every package in this folder that exports ``PROVIDER``.

There is no list to keep. A vendor that fails to load is reported in ``problems()`` and left out;
all others keep working, because one vendor's mistake must not take the product down.
"""

import importlib
import logging
import pkgutil
import threading
from collections.abc import Iterable
from pathlib import Path

from .base import Provider, ProviderKind

log = logging.getLogger("thingprism.providers")
PACKAGE = "thingprism.integrations.providers"
NOT_A_VENDOR = frozenset({"common"})


class Registry:
    def __init__(self, folder: Path | None = None, package: str = PACKAGE) -> None:
        self._folder = folder or Path(__file__).parent
        self._package = package
        self._lock = threading.Lock()
        self._found: dict[str, Provider] | None = None
        self._problems: dict[str, str] = {}
        self._custom: dict[str, Provider] = {}

    def vendor_ids(self) -> list[str]:
        """The folders that claim to be a vendor, loaded or not."""
        return sorted(
            m.name
            for m in pkgutil.iter_modules([str(self._folder)])
            if m.ispkg and m.name not in NOT_A_VENDOR and not m.name.startswith("_")
        )

    def _load(self) -> dict[str, Provider]:
        with self._lock:
            if self._found is not None:
                return self._found
            found: list[Provider] = []
            for name in self.vendor_ids():
                try:
                    provider = importlib.import_module(f"{self._package}.{name}").PROVIDER
                    if not isinstance(provider, Provider):
                        raise TypeError("PROVIDER is not a Provider")
                    if provider.id != name:
                        raise ValueError(f"the folder is {name}, the provider calls itself {provider.id}")
                    provider.describe()
                except Exception as exc:
                    log.exception("vendor %s could not be loaded", name)
                    self._problems[name] = f"{type(exc).__name__}: {exc}"[:300]
                else:
                    found.append(provider)
            found.sort(key=lambda p: (p.descriptor.order, p.descriptor.name))
            self._found = {p.id: p for p in found}
            return self._found

    def all(self, kinds: Iterable[ProviderKind] | None = None) -> list[Provider]:
        providers = list(self._load().values())
        if kinds is None:
            return providers
        wanted = set(kinds)
        return [p for p in providers if p.descriptor.kind in wanted]

    def get(self, provider_id: str) -> Provider | None:
        return self._load().get(provider_id) or self._custom.get(provider_id)

    def add_custom(self, provider: Provider) -> None:
        """A tool the user added by a command (``common/custom_tool.py``). ``get`` finds it, ``all`` does not
        list it: it belongs to one computer, and who asks for it has to be allowed to use that."""
        if not provider.id.startswith("custom:"):
            raise ValueError(f"{provider.id} is not the id of a custom tool")
        self._custom[provider.id] = provider

    def forget_custom(self, provider_id: str) -> None:
        self._custom.pop(provider_id, None)

    def problems(self) -> dict[str, str]:
        """Vendor id -> why it is missing. For the diagnostics page."""
        self._load()
        return dict(self._problems)


registry = Registry()
"""The vendors of this build."""
