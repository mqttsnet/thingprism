"""What stood where a switch put ours, kept on this computer so that going back gives it back.

A switch of a tool to an API key replaces a few entries of the user's own settings: the service, the
model, sometimes a key of theirs. The backup of the whole file is for people; this is for the way back.
"""

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .files import read_json, write_json

FOLDER = "switched"


class Before:
    def __init__(self, backups: Path, tool: str) -> None:
        self._file = backups / FOLDER / f"{tool}.json"
        found = read_json(self._file)
        self._kept: dict[str, Any] = found if isinstance(found, dict) else {}

    @property
    def values(self) -> dict[str, Any]:
        """By name; what was not there is not in it."""
        values = self._kept.get("values")
        return values if isinstance(values, dict) else {}

    def covers(self, name: str, *, at_first: tuple[str, ...]) -> bool:
        """Whether an earlier switch has looked after this entry. One from before we changed it has not:
        what stands there is still the user's own. ``at_first``: what every switch has looked after."""
        names = self._kept.get("names")
        return name in (names if isinstance(names, list) else at_first)

    def ours(self, address: object) -> bool:
        """Whether this address stands there because of us, for tools whose settings cannot tell."""
        return isinstance(address, str) and address in (self._kept.get("ours") or [])

    def keep(self, values: Mapping[str, Any], names: Iterable[str] | None = None) -> None:
        """``names``: all entries that are changed, where later versions may change more of them."""
        self._kept = {"values": dict(values)} | ({"names": list(names)} if names is not None else {})

    def keep_on(self, values: Mapping[str, Any], names: Iterable[str]) -> None:
        """Switched again: what stood there first stays, and what is looked after only now comes to it."""
        self._kept |= {"values": dict(values), "names": list(names)}

    def point_to(self, address: str) -> None:
        """Written before the settings are, with the address they still have: whichever of the two is
        found there later is ours."""
        self._kept["ours"] = [*(self._kept.get("ours") or [])[-1:], address]
        self._file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_json(self._file, self._kept, mode=0o600)

    def forget(self) -> None:
        self._kept = {}
        self._file.unlink(missing_ok=True)
