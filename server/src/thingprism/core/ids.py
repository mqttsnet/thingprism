"""Time-ordered identifiers (UUIDv7, RFC 9562).

IDs made by one process always increase, even within a millisecond: the bits after the timestamp
start as a random 42-bit counter each millisecond and count up from there (RFC 9562 §6.2, method 1,
as Python 3.14's ``uuid.uuid7`` does). Lists and cursors that order by ID, such as the inbox and
the notification pulse, rely on this. Switch to the stdlib version when the runtime moves to 3.14.
"""

import os
import threading
import time
import uuid
from datetime import UTC, datetime

_COUNTER_BITS = 42
_lock = threading.Lock()
_last_ms = -1
_counter = 0


def made_at(number: uuid.UUID) -> datetime:
    """When an id of ``uuid7`` was made: its first 48 bits are the milliseconds."""
    return datetime.fromtimestamp((number.int >> 80) / 1000, UTC)


def uuid7() -> uuid.UUID:
    global _last_ms, _counter
    with _lock:
        unix_ms = time.time_ns() // 1_000_000
        if unix_ms > _last_ms:
            # Start low enough that a busy millisecond does not run out.
            _counter = int.from_bytes(os.urandom(6), "big") & ((1 << (_COUNTER_BITS - 1)) - 1)
            _last_ms = unix_ms
        else:
            # Same millisecond, or the clock went back: keep counting from the last ID.
            _counter += 1
            if _counter >> _COUNTER_BITS:
                _last_ms += 1
                _counter = 0
        unix_ms, counter = _last_ms, _counter
    tail = int.from_bytes(os.urandom(4), "big")
    rand_a = counter >> 30
    rand_b = (counter & ((1 << 30) - 1)) << 32 | tail
    value = (unix_ms & ((1 << 48) - 1)) << 80 | 0x7 << 76 | rand_a << 64 | 0b10 << 62 | rand_b
    return uuid.UUID(int=value)
