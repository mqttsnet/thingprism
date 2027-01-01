"""Stand-ins for the official programs, so every flow can be tested without a real account.

``FakeTools(folder)`` puts them on a path of their own. They write down how they were called
(arguments, folder, the names of all variables and the values of the harmless ones) and behave like
the real ones where it matters: they keep a sign-in and conversations in the directory they are
pointed at, wait on a port for the browser, take pasted codes, answer over their input and output,
start a helper of their own, and can be told to misbehave.
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
SECRET = "fake-secret-token"
"""The fake programs keep it where real ones keep tokens. Tests look for it everywhere else."""


class FakeTools:
    def __init__(self, folder: Path) -> None:
        self.bin = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._settings: dict[str, Any] = {}
        self.set()

    def install(self, *names: str) -> None:
        for name in names:
            script = HERE / f"{name}.py"
            if sys.platform == "win32":
                (self.bin / f"{name}.cmd").write_text(
                    f'@set "FAKE_TOOLS={self.bin}"\r\n@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8"
                )
                continue
            path = self.bin / name
            path.write_text(
                f"#!/bin/sh\nFAKE_TOOLS={_quoted(str(self.bin))}\nexport FAKE_TOOLS\n"
                f'exec {_quoted(sys.executable)} {_quoted(str(script))} "$@"\n'
            )
            path.chmod(0o755)

    def path(self, name: str) -> Path:
        return self.bin / (f"{name}.cmd" if sys.platform == "win32" else name)

    @property
    def asked(self) -> list[str]:
        """What Codex was asked over its input, by the names of the requests."""
        file = self.bin / "codex-asked"
        return file.read_text().split() if file.exists() else []

    @property
    def resets_used(self) -> list[str]:
        """The attempts OpenAI would have taken a reset for."""
        file = self.bin / "resets-used"
        return file.read_text().split() if file.exists() else []

    def set(self, **settings: Any) -> None:
        """Change how they behave; running ones notice too."""
        self._settings |= settings
        part = self.bin / "settings.part"
        part.write_text(json.dumps(self._settings))
        part.replace(self.bin / "settings.json")

    @property
    def calls(self) -> list[dict[str, Any]]:
        try:
            lines = (self.bin / "calls.jsonl").read_text().splitlines()
        except FileNotFoundError:
            return []
        return [json.loads(line) for line in lines]

    def wait_for_call(
        self, tool: str, timeout: float = 10.0, *, nth: int = 1, **match: Any
    ) -> dict[str, Any]:
        """The ``nth`` call of a tool, once it has come up."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            found = [
                c for c in self.calls if c["tool"] == tool and all(c.get(k) == v for k, v in match.items())
            ]
            if len(found) >= nth:
                return found[nth - 1]
            time.sleep(0.05)
        raise AssertionError(f"{tool} was not called {nth} times with {match}: {self.calls}")

    @property
    def started(self) -> list[dict[str, Any]]:
        """Only the calls that opened a conversation, not the questions asked on the way."""
        return [c for c in self.calls if c.get("mode") == "interactive"]


def _quoted(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    if sys.platform == "linux":  # a zombie of the test process is not alive
        try:
            return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0] != "Z"
        except OSError:
            return False
    return True
