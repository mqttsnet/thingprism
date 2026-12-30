"""One-click API gateway config switching for Codex (``~/.codex/config.toml`` + ``auth.json``)."""

import os
from pathlib import Path

import tomlkit
from tomlkit.exceptions import TOMLKitError

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, jsonc, tomlfile

from ..base import CliApiSwitch, Machine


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


API_SWITCH = CliApiSwitch(protocols=("responses", "chat"), apply=apply_api_config)
