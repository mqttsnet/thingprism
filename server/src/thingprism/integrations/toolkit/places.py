"""Our own folder in the user's home directory, and other programs' folders that we recognise."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Places:
    home: Path

    @property
    def own(self) -> Path:
        return self.home / ".thingprism"

    @property
    def skills(self) -> Path:
        """Every skill installed or switched off here. The tools' folders hold links to it."""
        return self.own / "skills"

    @property
    def parked(self) -> Path:
        """MCP servers that are switched off in tools without a switch of their own, exactly as they
        stood there. Holds keys, so only the user may read it."""
        return self.own / "mcp.json"

    @property
    def backups(self) -> Path:
        return self.own / "backups"

    @property
    def cc_switch_skills(self) -> Path:
        return self.home / ".cc-switch" / "skills"

    @property
    def shared_skills(self) -> Path:
        return self.home / ".agents" / "skills"
