"""One-click API gateway config switching, inspection and revert for Codex."""

import os
from pathlib import Path

import tomlkit
from tomlkit.exceptions import TOMLKitError

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, jsonc, tomlfile

from ..base import CliActiveConfig, CliApiSwitch, Machine


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    """Atomically point Codex at a ThingPrism-managed API provider, backing up both files first."""
    codex_dir = machine.home / ".codex"
    auth_path = codex_dir / "auth.json"
    config_path = codex_dir / "config.toml"

    editing.change(auth_path, lambda text: jsonc.set_entry(text, ("OPENAI_API_KEY",), api_key), backups)
    if machine.system != "windows" and auth_path.exists():
        os.chmod(auth_path, 0o600)

    def edit_config(text: str) -> str:
        try:
            doc = tomlkit.parse(text) if text.strip() else tomlkit.document()
        except TOMLKitError as exc:
            raise tomlfile.NotToml(str(exc)) from None
        doc["model_provider"] = "thingprism"
        if model:
            doc["model"] = model
        return tomlfile.set_entry(
            tomlkit.dumps(doc),
            "model_providers",
            "thingprism",
            {
                "name": "ThingPrism",
                "base_url": base_url,
                "wire_api": "responses" if protocol == "responses" else "chat",
                "requires_openai_auth": True,
            },
        )

    editing.change(config_path, edit_config, backups)
    return config_path


def inspect_api_config(machine: Machine) -> CliActiveConfig | None:
    """Read non-secret endpoint/model fields from ``~/.codex/config.toml``."""
    config_path = machine.home / ".codex" / "config.toml"
    if not config_path.is_file():
        return None
    try:
        data = tomlfile.loads(config_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    provider_key = str(data.get("model_provider") or "").strip()
    providers = data.get("model_providers")
    entry = providers.get(provider_key) if isinstance(providers, dict) and provider_key else None
    base_url = str(entry["base_url"]).strip() if isinstance(entry, dict) and entry.get("base_url") else None
    model = str(data["model"]).strip() if data.get("model") else None
    managed = provider_key == "thingprism"
    if not base_url and not managed:
        return None
    return CliActiveConfig(base_url=base_url, model=model, managed=managed, config_path=str(config_path))


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    """Remove our ``thingprism`` model provider and API key override so Codex returns to default login."""
    codex_dir = machine.home / ".codex"
    auth_path = codex_dir / "auth.json"
    config_path = codex_dir / "config.toml"
    changed_path: Path | None = None

    if auth_path.is_file():
        editing.change(auth_path, lambda text: jsonc.remove_entry(text, ("OPENAI_API_KEY",)), backups)
        changed_path = auth_path

    if config_path.is_file():

        def edit_config(text: str) -> str:
            out = tomlfile.remove_entry(text, "model_providers", "thingprism")
            try:
                doc = tomlkit.parse(out) if out.strip() else tomlkit.document()
            except TOMLKitError as exc:
                raise tomlfile.NotToml(str(exc)) from None
            if doc.get("model_provider") == "thingprism":
                del doc["model_provider"]
            return tomlkit.dumps(doc)

        editing.change(config_path, edit_config, backups)
        changed_path = config_path

    return changed_path


API_SWITCH = CliApiSwitch(
    protocols=("responses", "chat"),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
)
