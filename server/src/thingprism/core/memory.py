"""How the server's memory is handed out.

glibc gives busy threads pools of their own (arenas) and keeps what is freed in each. With the threads of a
web server that is many half-empty pools: after twenty minutes of constant use the process held 400 MB and
still grew, with two of them it stayed at 210."""

import ctypes
import os
import sys

ARENAS = 2
_M_ARENA_MAX = -8  # malloc.h


def few_arenas() -> bool:
    """Before the first thread starts. ``False`` where there is no such thing (macOS, Windows, musl), or
    whoever runs the server has decided it with ``MALLOC_ARENA_MAX``."""
    if not sys.platform.startswith("linux") or "MALLOC_ARENA_MAX" in os.environ:
        return False
    try:
        return bool(ctypes.CDLL(None).mallopt(_M_ARENA_MAX, ARENAS))
    except (OSError, AttributeError):
        return False
