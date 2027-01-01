"""Files a tool has compressed with Zstandard, because nobody had opened them for a while: ``name.zst`` in the
place of ``name``. Only read, a little at a time and never more than a limit: a small file can hold
anything."""

import contextlib
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

import zstandard

SUFFIX = ".zst"
LARGEST = 1024 * 1024 * 1024
"""More than this comes out of no file a tool has written for itself."""
WINDOW = 128 * 1024 * 1024
"""The most memory a file may ask for to be read. Tools ask for a few megabytes."""
CHUNK = 1024 * 1024


class Unreadable(OSError):
    """It is damaged, or cut off."""


class TooLarge(Unreadable):
    """More comes out of it than anybody wants."""


def is_packed(path: Path) -> bool:
    return path.suffix == SUFFIX


def plain(path: Path) -> Path:
    """The place the file had before, and has again when the tool goes on with it."""
    return path.with_name(path.name.removesuffix(SUFFIX))


def size_inside(path: Path) -> int | None:
    """How much comes out of it, as it says itself, without unpacking it. ``None``: it does not say."""
    try:
        with path.open("rb") as handle:
            size = zstandard.frame_content_size(handle.read(64))
    except (OSError, zstandard.ZstdError):
        return None
    return size if size >= 0 else None


class Reader:
    """Reads on from the start. There is no going back."""

    def __init__(self, handle: BinaryIO, most: int) -> None:
        unpacking = zstandard.ZstdDecompressor(max_window_size=WINDOW)
        self._stream = unpacking.stream_reader(handle, read_across_frames=True)
        self._left = most

    def read(self, size: int) -> bytes:
        """Empty at the end. Less than asked for is not the end."""
        try:
            found = self._stream.read(size)
        except zstandard.ZstdError as exc:
            raise Unreadable(str(exc)) from exc
        self._left -= len(found)
        if self._left < 0:
            raise TooLarge("too much comes out of it")
        return found


@contextlib.contextmanager
def opened(path: Path, most: int = LARGEST) -> Iterator[Reader]:
    with path.open("rb") as handle:
        yield Reader(handle, most)


def chunks(path: Path, most: int = LARGEST) -> Iterator[bytes]:
    """All that is in a file, packed or not."""
    if not is_packed(path):
        with path.open("rb") as handle:
            while chunk := handle.read(CHUNK):
                most -= len(chunk)
                if most < 0:
                    raise TooLarge("too much is in it")
                yield chunk
        return
    with opened(path, most) as reader:
        while chunk := reader.read(CHUNK):
            yield chunk
