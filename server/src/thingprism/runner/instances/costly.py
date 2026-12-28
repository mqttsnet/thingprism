"""Versions of tools where asking for the quota turned out to use some of it.

A way that is not documented can change with an update. When the tool's own answer says that a model was
asked, that way is not taken again with this version on this computer: written down here, so it is known after
a restart as well.
"""

import json
from pathlib import Path

from thingprism.integrations.providers.base import ToolCall
from thingprism.integrations.providers.common.files import read_json, write_atomic

from .tools import version_output


class CostlyReadings:
    def __init__(self, folder: Path) -> None:
        self._file = folder / "costly-readings.json"

    def known(self, provider: str, call: ToolCall) -> bool:
        return self._version(call) in self._all().get(provider, [])

    def note(self, provider: str, call: ToolCall) -> None:
        versions = self._all()
        versions[provider] = sorted({*versions.get(provider, []), self._version(call)})
        write_atomic(self._file, json.dumps(versions).encode(), mode=0o600)

    def _all(self) -> dict[str, list[str]]:
        found = read_json(self._file)
        return found if isinstance(found, dict) else {}

    @staticmethod
    def _version(call: ToolCall) -> str:
        """One that does not tell its version counts as one version of its own."""
        said = version_output(call.program, ["--version"], call.env) or ""
        return " ".join(said.split())[:80]
