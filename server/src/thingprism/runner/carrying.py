"""Taking a conversation to another computer: the conversation, never the code it is about.

Four steps, asked for by the server one after the other:

1. ``expect`` on the computer it goes to: is there room for it? It answers with a key for this one time.
2. ``pack`` on the computer it comes from: its own files, sealed with that key (``sealing``).
3. ``place`` on the first one: opened and written, where the tool itself looks for it.
4. ``away`` on the second one: set aside, not deleted, so that no conversation goes on in two places.

Until the last step nothing has changed where it came from. Whatever goes wrong before, it is still there.
"""

import base64
import io
import logging
import threading
import uuid
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO

from thingprism.integrations.providers.base import Carried, Provider, ToolFailed
from thingprism.integrations.providers.common import packed

from .instances.supervisor import Supervisor
from .instances.temporary import expanded
from .protocol import Command
from .reasons import reason
from .sealing import NotForUs, Offers, seal

log = logging.getLogger("thingprism.runner")
LARGEST = 256 * 1024 * 1024
"""All files of one conversation, before packing."""
LARGEST_PACKED = 48 * 1024 * 1024
MOST_FILES = 5000
Reply = Callable[..., None]


class Carrying:
    def __init__(self, supervisor: Supervisor) -> None:
        self._supervisor = supervisor
        self._preparer = supervisor.preparer
        self._offers = Offers()
        self._writing = threading.Lock()
        self._called_off: set[uuid.UUID] = set()

    # ------------------------------------------------------------ where it goes to

    def expect(self, command: Command, reply: Reply) -> None:
        provider, carried, conversation = self._about(command)
        folder = expanded(str(command.payload["working_dir"]), self._preparer.machine().home)
        if not folder.is_dir():
            raise ToolFailed(reason("working_dir_missing"))
        if any(carried.find(home, conversation) for home in self._homes(provider)):
            raise ToolFailed(reason("conversation_there"))
        key = self._offers.offer(uuid.UUID(str(command.payload["number"])))
        reply({"public_key": base64.b64encode(key).decode(), "working_dir": str(folder)})

    def place(self, command: Command, reply: Reply) -> None:
        provider, carried, conversation = self._about(command)
        number = uuid.UUID(str(command.payload["number"]))
        try:
            sent = self._offers.open(
                number, base64.b64decode(str(command.payload["sealed"])), _purpose(provider, conversation)
            )
            files = _unpacked(sent)
        except (NotForUs, ValueError, zipfile.BadZipFile) as exc:
            raise ToolFailed(reason("conversation_not_opened")) from exc
        original = self._homes(provider)[0]
        with self._writing:
            if number in self._called_off:
                raise ToolFailed(reason("conversation_not_opened"))
            carried.place(original, conversation, files, Path(str(command.payload["working_dir"])))
        reply({"ok": True})

    # ------------------------------------------------------------ where it comes from

    def pack(self, command: Command, reply: Reply) -> None:
        provider, carried, conversation = self._about(command)
        home = self._where(provider, carried, conversation)
        bundle = _packed(carried.find(home, conversation))
        key = base64.b64decode(str(command.payload["public_key"]))
        # Asked after reading as well: a window that was opened meanwhile would go on writing.
        self._nobody_has(conversation)
        try:
            sealed = seal(key, bundle, _purpose(provider, conversation))
        except NotForUs as exc:
            raise ToolFailed(reason("conversation_not_opened")) from exc
        reply({"sealed": base64.b64encode(sealed).decode()})

    def away(self, command: Command, reply: Reply) -> None:
        """With a ``number``: what comes under it is not wanted any more, also when it is still on its way."""
        provider, carried, conversation = self._about(command)
        with self._writing:
            if number := command.payload.get("number"):
                self._called_off.add(uuid.UUID(str(number)))
            for home in self._homes(provider):
                if carried.find(home, conversation):
                    self._nobody_has(conversation)
                    _put_away(carried, home, conversation)
        reply({"ok": True, "provider": provider.id, "conversation": conversation})

    # ------------------------------------------------------------ what both need

    def _about(self, command: Command) -> tuple[Provider, Carried, str]:
        provider = self._preparer.provider(str(command.payload["provider"]))
        carried = provider.carried
        if carried is None:
            raise ToolFailed(reason("conversation_stays", tool=provider.descriptor.name))
        return provider, carried, str(command.payload["conversation"])

    def _homes(self, provider: Provider) -> list[Path]:
        """The tool's own directory first: accounts that share their history all have it there."""
        assert provider.isolation is not None  # noqa: S101 - ``provider()`` checks it
        own = [
            path for path in self._supervisor.profiles.of_provider("account", provider.id) if path.is_dir()
        ]
        return [provider.isolation.original(self._preparer.machine()), *own]

    def _where(self, provider: Provider, carried: Carried, conversation: str) -> Path:
        self._nobody_has(conversation)
        for home in self._homes(provider):
            if carried.find(home, conversation):
                return home
        raise ToolFailed(reason("conversation_gone"))

    def _nobody_has(self, conversation: str) -> None:
        if self._supervisor.has_open(conversation):
            raise ToolFailed(reason("conversation_open"))


def _put_away(carried: Carried, home: Path, conversation: str) -> None:
    """What counts is whether the tool still finds it: a no makes the other computer put its own away."""
    try:
        carried.put_away(home, conversation)
    except OSError:
        if carried.find(home, conversation):
            raise
        log.exception("something of a conversation was not set aside, and the tool finds it no more")


def _purpose(provider: Provider, conversation: str) -> str:
    return f"conversation:{provider.id}:{conversation}"


def _packed(files: dict[str, Path]) -> bytes:
    out, total = io.BytesIO(), 0
    if len(files) > MOST_FILES:
        raise ToolFailed(reason("conversation_too_large"))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, path in files.items():
            if packed.is_packed(path):  # under its plain name: as it was before the tool compressed it
                total += _unpack_into(archive, name, path, LARGEST - total)
                continue
            total += path.stat().st_size
            if total > LARGEST:
                raise ToolFailed(reason("conversation_too_large"))
            archive.write(path, name)
    if out.tell() > LARGEST_PACKED:
        raise ToolFailed(reason("conversation_too_large"))
    return out.getvalue()


def _unpack_into(archive: zipfile.ZipFile, name: str, path: Path, most: int) -> int:
    written = 0
    try:
        with archive.open(name, "w") as out:
            for chunk in packed.chunks(path, most):
                written += out.write(chunk)
    except packed.TooLarge as exc:
        raise ToolFailed(reason("conversation_too_large")) from exc
    except packed.Unreadable as exc:
        raise ToolFailed(reason("conversation_damaged")) from exc
    return written


def _unpacked(sent: bytes) -> dict[str, bytes]:
    """It comes from another computer: its sizes and names are not believed."""
    files: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(sent)) as archive:
        entries = archive.infolist()
        if len(entries) > MOST_FILES or sum(entry.file_size for entry in entries) > LARGEST:
            raise ValueError("too large")
        for entry in entries:
            if entry.is_dir() or not _plain(entry.filename):
                raise ValueError("a name that leads elsewhere")
            try:
                with archive.open(entry) as handle:
                    content = b"".join(_chunks(handle, entry.file_size))
            except (RuntimeError, NotImplementedError) as exc:
                raise ValueError("locked, or packed in a way we do not know") from exc
            files[entry.filename] = content
    return files


def _chunks(handle: IO[bytes], expected: int) -> Iterator[bytes]:
    left = expected
    while chunk := handle.read(1 << 20):
        left -= len(chunk)
        if left < 0:
            raise ValueError("larger than it says")
        yield chunk


def _plain(name: str) -> bool:
    parts = name.split("/")
    odd = "\\" in name or ":" in name or "\x00" in name
    return not odd and all(part not in ("", ".", "..") for part in parts)
