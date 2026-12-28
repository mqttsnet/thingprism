"""One background thread with an event loop, shared by every relay and check of this process.

The rest of the program is synchronous. Relays copy bytes for many connections at once, and an HTTPS
proxy needs reading and writing on the same TLS connection at the same time, which blocking sockets
in Python cannot do safely; an event loop does both with one thread.
"""

import asyncio
import threading
from collections.abc import Coroutine
from typing import Any

_lock = threading.Lock()
_loop: asyncio.AbstractEventLoop | None = None


def loop() -> asyncio.AbstractEventLoop:
    global _loop
    with _lock:
        if _loop is None or _loop.is_closed():
            _loop = asyncio.new_event_loop()
            threading.Thread(target=_loop.run_forever, name="proxy-loop", daemon=True).start()
        return _loop


def run[T](work: Coroutine[Any, Any, T], seconds: float | None = None) -> T:
    """Run ``work`` on the shared loop and wait for its result. Not to be called from the loop."""
    future = asyncio.run_coroutine_threadsafe(work, loop())
    try:
        return future.result(seconds)
    except TimeoutError:
        future.cancel()
        raise
