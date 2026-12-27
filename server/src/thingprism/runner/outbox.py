"""What the server has to be told, kept until it has been.

Answers and news wait in memory: after a restart they mean nothing any more, the server has given
up on them by then. Log lines are different: what happened while the computer was offline is just
what somebody wants to read later, so they also wait on the disk (redacted before they get here).
"""

import contextlib
import json
import os
import threading
from collections import deque
from pathlib import Path
from typing import Any

from .protocol import CommandResult, Happened, RunState

KEEP_LINES = 2000
PER_MESSAGE = 100


class Outbox:
    def __init__(self, file: Path | None = None) -> None:
        self._file = file
        self._changed = threading.Condition()
        self._answers: deque[CommandResult] = deque()
        self._runs: dict[str, RunState] = {}
        self._log: deque[dict[str, Any]] = deque(maxlen=KEEP_LINES)
        if file is not None:
            with contextlib.suppress(OSError):
                for line in file.read_text().splitlines()[-KEEP_LINES:]:
                    with contextlib.suppress(ValueError):
                        self._log.append(json.loads(line))

    def answer(self, result: CommandResult) -> None:
        with self._changed:
            self._answers.append(result)
            self._changed.notify_all()

    def runs(self, runs: list[RunState]) -> None:
        with self._changed:
            for run in runs:
                self._runs[str(run.run_id)] = run  # only the latest state of a window matters
            self._changed.notify_all()

    def log(self, line: dict[str, Any]) -> None:
        with self._changed:
            self._log.append(line)
            if self._file is not None:
                with contextlib.suppress(OSError):
                    fd = os.open(self._file, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                    with os.fdopen(fd, "a") as out:
                        out.write(json.dumps(line, ensure_ascii=False) + "\n")
            self._changed.notify_all()

    def wait(self, timeout: float) -> None:
        with self._changed:
            self._changed.wait_for(lambda: bool(self._answers or self._runs or self._log), timeout)

    def next_answer(self) -> CommandResult | None:
        with self._changed:
            return self._answers[0] if self._answers else None

    def answered(self, result: CommandResult) -> None:
        with self._changed:
            if self._answers and self._answers[0] is result:
                self._answers.popleft()

    def news(self) -> Happened | None:
        with self._changed:
            if not self._runs and not self._log:
                return None
            log = [self._log[i] for i in range(min(PER_MESSAGE, len(self._log)))]
            return Happened(runs=list(self._runs.values()), log=log)

    def told(self, news: Happened) -> None:
        with self._changed:
            for run in news.runs:
                if self._runs.get(str(run.run_id)) == run:
                    del self._runs[str(run.run_id)]
            for _ in news.log:
                self._log.popleft()
            if self._file is not None and news.log:
                with contextlib.suppress(OSError):
                    if self._log:
                        text = "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in self._log)
                        self._file.write_text(text)
                    else:
                        self._file.unlink(missing_ok=True)
