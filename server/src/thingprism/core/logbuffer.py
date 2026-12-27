"""The latest warnings and errors, kept in memory for the diagnostics export (nothing is written)."""

import collections
import logging

from . import requestlog

CAPACITY = 500


class RecentLogs(logging.Handler):
    def __init__(self, capacity: int = CAPACITY) -> None:
        super().__init__(level=logging.WARNING)
        self._lines: collections.deque[str] = collections.deque(maxlen=capacity)
        self.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._lines.append(self.format(record))
        except Exception:
            self.handleError(record)

    def lines(self) -> list[str]:
        return list(self._lines)


recent = RecentLogs()


def install() -> None:
    """Attach the buffer once to the root logger and to uvicorn's, which does not propagate, and see to it
    that no address is written down with its secret."""
    requestlog.install()
    for logger in (logging.getLogger(), logging.getLogger("uvicorn.error")):
        if recent not in logger.handlers:
            logger.addHandler(recent)
