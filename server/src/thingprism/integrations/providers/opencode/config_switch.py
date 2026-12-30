"""One-click API gateway config switching for OpenCode (``~/.config/opencode/opencode.json``)."""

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
    """Atomically write our ``provider.thingprism`` entry into OpenCode's config after a backup."""
    folder = machine.home / ".config" / "opencode"
    jsonc_path = folder / "opencode.jsonc"
    path = jsonc_path if jsonc_path.exists() else folder / "opencode.json"
    npm = "@ai-sdk/anthropic" if protocol == "messages" else "@ai-sdk/openai-compatible"

    def edit(text: str) -> str:
        out = jsonc.set_entry(text, ("provider", "thingprism", "npm"), npm)
        out = jsonc.set_entry(out, ("provider", "thingprism", "name"), "ThingPrism")
        out = jsonc.set_entry(out, ("provider", "thingprism", "options", "baseURL"), base_url)
        out = jsonc.set_entry(out, ("provider", "thingprism", "options", "apiKey"), api_key)
        if model:
            out = jsonc.set_entry(out, ("provider", "thingprism", "models", model), {"name": model})
            out = jsonc.set_entry(out, ("model",), f"thingprism/{model}")
        return out

    editing.change(path, edit, backups)
    return path


API_SWITCH = CliApiSwitch(protocols=("chat", "messages", "responses"), apply=apply_api_config)
