"""The screen and input of open browser sessions, held in this process's memory.

A runner pushes the page as JPEG frames a few times a second and receives the member's clicks and
keys in return; the member's browser polls the latest frame and posts input. Nothing here is
stored: a restart ends every session (see ``service.recover_sessions``). One API process serves
all sessions, which is how personal and small team installs run.
"""

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field

from thingprism.runner.protocol import FrameMeta, InputAction

MAX_PENDING = 200
WATCH_SECONDS = 6.0
"""A viewer that polled within this time counts as watching."""


@dataclass
class _State:
    frame: bytes | None = None
    seq: int = 0
    meta: FrameMeta = field(default_factory=FrameMeta)
    pushed_at: float = 0.0
    viewed_at: float = 0.0
    actions: deque[InputAction] = field(default_factory=lambda: deque(maxlen=MAX_PENDING))
    closed: bool = False


class SessionHub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[uuid.UUID, _State] = {}

    def _state(self, session_id: uuid.UUID) -> _State:
        state = self._sessions.get(session_id)
        if state is None:
            state = self._sessions[session_id] = _State(viewed_at=time.monotonic())
        return state

    def push_frame(
        self, session_id: uuid.UUID, jpeg: bytes, meta: FrameMeta
    ) -> tuple[list[InputAction], bool, bool]:
        """Store a frame; return the input waiting for the page, whether the session was closed and
        whether anyone is watching."""
        with self._lock:
            state = self._state(session_id)
            if jpeg:
                state.frame = jpeg
                state.seq += 1
            state.meta = meta
            state.pushed_at = time.monotonic()
            actions = list(state.actions)
            state.actions.clear()
            watching = time.monotonic() - state.viewed_at < WATCH_SECONDS
            return actions, state.closed, watching

    def frame(self, session_id: uuid.UUID) -> tuple[bytes | None, int, FrameMeta]:
        with self._lock:
            state = self._state(session_id)
            state.viewed_at = time.monotonic()
            return state.frame, state.seq, state.meta

    def add_input(self, session_id: uuid.UUID, actions: list[InputAction]) -> None:
        with self._lock:
            state = self._state(session_id)
            state.viewed_at = time.monotonic()
            state.actions.extend(actions)

    def close(self, session_id: uuid.UUID) -> None:
        """Ask the runner to close the page; the state goes once the runner has seen it."""
        with self._lock:
            self._state(session_id).closed = True

    def forget(self, session_id: uuid.UUID) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def is_closed(self, session_id: uuid.UUID) -> bool:
        with self._lock:
            state = self._sessions.get(session_id)
            return bool(state and state.closed)
