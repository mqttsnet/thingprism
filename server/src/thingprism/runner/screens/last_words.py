"""What a program said when it ended right at its start in our own terminal. Nobody has seen it, and more
often than not it says why. It is kept for whoever looks at the window next: in memory, for a while, and
written nowhere."""

import asyncio
import contextlib
import re
import time
import uuid
from pathlib import Path

from thingprism.core.redact import redact

from . import wire
from .known import ScreenId, connect, find

KEPT_SECONDS = 600.0
MOST_LINES = 40
OURS = "[ThingPrism] "
_COMMANDS = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")


class LastWords:
    def __init__(self) -> None:
        self._kept: dict[uuid.UUID, tuple[float, str]] = {}

    def take(self, instance_id: uuid.UUID, run_folder: Path, run_id: str) -> None:
        """From the screen of this run, before that is closed."""
        screen = find(run_folder, run_id)
        if screen is not None and (text := _read(screen)):
            self._kept[instance_id] = (time.monotonic(), text)

    def of(self, instance_id: uuid.UUID) -> str | None:
        for number, (since, _text) in list(self._kept.items()):
            if time.monotonic() - since > KEPT_SECONDS:
                self._kept.pop(number, None)
        found = self._kept.get(instance_id)
        return found[1] if found is not None else None

    def forget(self, instance_id: uuid.UUID) -> None:
        self._kept.pop(instance_id, None)


def _read(screen: ScreenId) -> str:
    async def look() -> bytes:
        shown = bytearray()
        async with connect(screen) as viewer:
            with contextlib.suppress(TimeoutError):  # it may wait for somebody to press Enter
                async with asyncio.timeout(1):
                    async for kind, content in viewer.frames():
                        shown += content if kind == wire.OUTPUT else b""
                        if kind == wire.ENDED:
                            break
        return bytes(shown)

    shown = b""
    with contextlib.suppress(OSError):
        shown = asyncio.run(look())
    text = _COMMANDS.sub("", shown.decode("utf-8", "replace")).replace("\r", "")
    lines = [line.rstrip() for line in text.split("\n") if line.strip()]
    # What our own script says there is for somebody in front of that terminal.
    return redact("\n".join([line for line in lines if not line.startswith(OURS)][-MOST_LINES:]))
