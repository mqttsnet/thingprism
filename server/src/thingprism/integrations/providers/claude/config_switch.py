"""One-click API gateway config switching, inspection and revert for Claude Code."""

from pathlib import Path

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, jsonc

from ..base import CliActiveConfig, CliApiSwitch, Machine


def _path(machine: Machine) -> Path:
    return machine.home / ".claude" / "settings.json"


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
    path = _path(machine)

    def edit(text: str) -> str:
        out = jsonc.set_entry(text, ("env", "ANTHROPIC_BASE_URL"), base_url)
        out = jsonc.set_entry(out, ("env", "ANTHROPIC_AUTH_TOKEN"), api_key)
        if model:
            out = jsonc.set_entry(out, ("env", "ANTHROPIC_MODEL"), model)
        return out

    editing.change(path, edit, backups)
    return path


def inspect_api_config(machine: Machine) -> CliActiveConfig | None:
    """Read non-secret endpoint/model fields from ``~/.claude/settings.json``."""
    path = _path(machine)
    if not path.is_file():
        return None
    try:
        data = jsonc.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    env = data.get("env") if isinstance(data, dict) else None
    if not isinstance(env, dict):
        return None
    base_url = str(env["ANTHROPIC_BASE_URL"]).strip() if env.get("ANTHROPIC_BASE_URL") else None
    model = str(env["ANTHROPIC_MODEL"]).strip() if env.get("ANTHROPIC_MODEL") else None
    if not base_url and not model:
        return None
    return CliActiveConfig(
        base_url=base_url,
        model=model,
        managed=bool(base_url),
        config_path=str(path),
    )


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    """Remove ThingPrism gateway env entries so Claude Code returns to its default sign-in."""
    path = _path(machine)
    if not path.is_file():
        return None

    def edit(text: str) -> str:
        out = jsonc.remove_entry(text, ("env", "ANTHROPIC_BASE_URL"))
        out = jsonc.remove_entry(out, ("env", "ANTHROPIC_AUTH_TOKEN"))
        return jsonc.remove_entry(out, ("env", "ANTHROPIC_MODEL"))

    editing.change(path, edit, backups)
    return path


API_SWITCH = CliApiSwitch(
    protocols=("messages",),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
)
