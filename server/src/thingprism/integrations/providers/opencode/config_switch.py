"""One-click API gateway config switching, inspection and revert for OpenCode."""

from pathlib import Path

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, jsonc

from ..base import CliActiveConfig, CliApiSwitch, Machine


def _path(machine: Machine) -> Path:
    folder = machine.home / ".config" / "opencode"
    jsonc_path = folder / "opencode.jsonc"
    return jsonc_path if jsonc_path.exists() else folder / "opencode.json"


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    """Atomically write our ``provider.thingprism`` entry into OpenCode's config after a backup."""
    path = _path(machine)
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


def inspect_api_config(machine: Machine) -> CliActiveConfig | None:
    """Read non-secret ``provider.thingprism`` endpoint/model from OpenCode config."""
    path = _path(machine)
    if not path.is_file():
        return None
    try:
        data = jsonc.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    providers = data.get("provider")
    tp = providers.get("thingprism") if isinstance(providers, dict) else None
    if not isinstance(tp, dict):
        return None
    raw_opts = tp.get("options")
    opts = raw_opts if isinstance(raw_opts, dict) else {}
    base_url = str(opts["baseURL"]).strip() if opts.get("baseURL") else None
    raw_model = str(data.get("model") or "").strip()
    model = raw_model.removeprefix("thingprism/") if raw_model.startswith("thingprism/") else None
    return CliActiveConfig(base_url=base_url, model=model, managed=True, config_path=str(path))


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    """Remove our ``provider.thingprism`` entry from OpenCode config."""
    path = _path(machine)
    if not path.is_file():
        return None

    def edit(text: str) -> str:
        data = jsonc.loads(text) if text.strip() else {}
        out = jsonc.remove_entry(text, ("provider", "thingprism"))
        if isinstance(data, dict) and str(data.get("model") or "").startswith("thingprism/"):
            out = jsonc.remove_entry(out, ("model",))
        return out

    editing.change(path, edit, backups)
    return path


API_SWITCH = CliApiSwitch(
    protocols=("chat", "messages", "responses"),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
)
