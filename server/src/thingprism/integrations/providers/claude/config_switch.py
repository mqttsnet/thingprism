"""One-click API gateway config switching for Claude Code (``~/.claude/settings.json``)."""

from pathlib import Path

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, jsonc

from ..base import CliApiSwitch, Machine


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    """Atomically update only our gateway env entries in ``~/.claude/settings.json`` after a backup."""
    del protocol
    path = machine.home / ".claude" / "settings.json"

    def edit(text: str) -> str:
        out = jsonc.set_entry(text, ("env", "ANTHROPIC_BASE_URL"), base_url)
        out = jsonc.set_entry(out, ("env", "ANTHROPIC_AUTH_TOKEN"), api_key)
        if model:
            out = jsonc.set_entry(out, ("env", "ANTHROPIC_MODEL"), model)
        return out

    editing.change(path, edit, backups)
    return path


API_SWITCH = CliApiSwitch(protocols=("messages",), apply=apply_api_config)
