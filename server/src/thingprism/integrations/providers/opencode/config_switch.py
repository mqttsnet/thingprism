"""Adding an API key to the user's own OpenCode as a provider of ours, and taking it out again."""

from pathlib import Path
from typing import Any

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, jsonc

from ..base import CliActiveConfig, CliApiSwitch, Machine
from ..common.before import Before

OURS = "thingprism"
PACKAGES: dict[GatewayProtocol, str] = {
    "chat": "@ai-sdk/openai-compatible",
    "responses": "@ai-sdk/openai",
    "messages": "@ai-sdk/anthropic",
}


def entry(protocol: GatewayProtocol, base_url: str, api_key: str, model: str) -> dict[str, Any]:
    """Our provider, as OpenCode's settings describe one."""
    return {
        "npm": PACKAGES[protocol],
        "name": "ThingPrism",
        "options": {"baseURL": address(protocol, base_url), "apiKey": api_key},
        "models": {model: {"name": model}},
    }


def address(protocol: GatewayProtocol, base_url: str) -> str:
    """The package for Anthropic's format wants the version in the address, as the others do."""
    return f"{base_url.rstrip('/')}/v1" if protocol == "messages" else base_url


def _path(machine: Machine) -> Path:
    folder = machine.home / ".config" / "opencode"
    jsonc_path = folder / "opencode.jsonc"
    return jsonc_path if jsonc_path.exists() else folder / "opencode.json"


def _model(text: str) -> str | None:
    data = jsonc.loads(text) if text.strip() else {}
    model = data.get("model") if isinstance(data, dict) else None
    return model if isinstance(model, str) else None


def _is_ours(model: str | None) -> bool:
    return model is not None and model.startswith(f"{OURS}/")


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    assert model is not None  # noqa: S101 - ``needs_model``
    path, before = _path(machine), Before(backups, "opencode")
    ours = entry(protocol, base_url, api_key, model)

    def edit(text: str) -> str:
        chosen = _model(text)
        if not _is_ours(chosen):
            before.keep({"model": chosen} if chosen else {})
        before.point_to(address(protocol, base_url))
        return jsonc.set_entry(jsonc.set_entry(text, ("provider", OURS), ours), ("model",), f"{OURS}/{model}")

    editing.change(path, edit, backups)
    return path


def inspect_api_config(machine: Machine, backups: Path) -> CliActiveConfig | None:
    del backups
    path = _path(machine)
    try:
        text = path.read_text(encoding="utf-8-sig")
        data, model = jsonc.loads(text), _model(text)
    except (OSError, ValueError):
        return None
    ours: Any = data
    for name in ("provider", OURS):
        ours = ours.get(name) if isinstance(ours, dict) else None
    if not isinstance(ours, dict):
        return None
    options = ours.get("options")
    base_url = str(options["baseURL"]) if isinstance(options, dict) and options.get("baseURL") else None
    chosen = model.removeprefix(f"{OURS}/") if model is not None and _is_ours(model) else None
    return CliActiveConfig(base_url=base_url, model=chosen, managed=True, config_path=str(path))


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    path, before = _path(machine), Before(backups, "opencode")
    if not path.is_file():
        return None

    def edit(text: str) -> str:
        out = jsonc.remove_entry(text, ("provider", OURS))
        if not _is_ours(_model(text)):
            return out
        earlier = before.values.get("model")
        return jsonc.set_entry(out, ("model",), earlier) if earlier else jsonc.remove_entry(out, ("model",))

    changed = editing.change(path, edit, backups, leaving=True)
    before.forget()
    return path if changed else None


API_SWITCH = CliApiSwitch(
    protocols=("chat", "messages", "responses"),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
    needs_model=True,
    in_window=True,
)
