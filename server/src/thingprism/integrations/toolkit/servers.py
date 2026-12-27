"""An MCP server independent of the tool whose file it stands in."""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Literal
from urllib.parse import urlsplit

from thingprism.core.redact import redact

Transport = Literal["stdio", "http", "sse"]

NAME = re.compile(r"[A-Za-z0-9._@/-]{1,80}")


@dataclass(frozen=True, slots=True, kw_only=True)
class Server:
    transport: Transport
    command: str = ""
    args: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=dict, repr=False)
    cwd: str = ""
    url: str = ""
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)
    extra: Mapping[str, Any] = field(default_factory=dict, repr=False)
    """What only the tool it was read from knows, such as time limits. It stays with that tool."""

    @property
    def problem(self) -> str | None:
        """Why it cannot work, as a code; ``None`` when it is complete."""
        if self.transport == "stdio":
            return None if self.command else "toolkit_no_command"
        parts = urlsplit(self.url)
        return None if parts.scheme in ("http", "https") and parts.hostname else "toolkit_bad_address"

    def same_as(self, other: "Server") -> bool:
        """Whether both start or reach the same thing in the same way."""
        return self._core() == other._core()

    def _core(self) -> tuple[Any, ...]:
        # A trailing slash and the two names of the HTTP transport make no difference.
        kind = "stdio" if self.transport == "stdio" else "remote"
        return (
            kind,
            self.command,
            self.args,
            dict(self.env),
            self.cwd,
            self.url.rstrip("/"),
            {name.lower(): value for name, value in self.headers.items()},
        )

    @property
    def secrets(self) -> dict[str, str]:
        """Every value that may be a secret, by where it stands (``env.TOKEN``)."""
        found = {f"env.{name}": value for name, value in self.env.items()}
        return found | {f"headers.{name}": value for name, value in self.headers.items()}

    def without_secrets(self) -> dict[str, Any]:
        """For the server, the page and the log: how it is started or reached, and the names of what is
        kept back. Keys inside the command line or the address, and the name of the home directory, are
        taken out as well."""
        return {
            "transport": self.transport,
            "command": redact(self.command),
            "args": [redact(arg) for arg in self.args],
            "cwd": redact(self.cwd),
            "url": redact(self.url),
            "secrets": sorted(self.secrets),
        }

    @property
    def digest(self) -> str:
        """A fingerprint that does not depend on secret values, since those could be guessed from it."""
        shown = json.dumps(self.without_secrets(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(shown.encode()).hexdigest()

    def as_dict(self) -> dict[str, Any]:
        """Complete, with secrets: only for the sealed store and the way to the user's computer."""
        return {
            "transport": self.transport,
            "command": self.command,
            "args": list(self.args),
            "env": dict(self.env),
            "cwd": self.cwd,
            "url": self.url,
            "headers": dict(self.headers),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Server":
        return cls(
            transport=data["transport"],
            command=data.get("command") or "",
            args=tuple(data.get("args") or ()),
            env=dict(data.get("env") or {}),
            cwd=data.get("cwd") or "",
            url=data.get("url") or "",
            headers=dict(data.get("headers") or {}),
        )

    def plain(self) -> "Server":
        """Without what belongs to one tool, for taking it to another."""
        return replace(self, extra={})
