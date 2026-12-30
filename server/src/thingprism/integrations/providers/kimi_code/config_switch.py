"""One-click API gateway config switching for Kimi Code (``~/.kimi/config.toml``)."""

from pathlib import Path

import tomlkit
from tomlkit.exceptions import TOMLKitError

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, tomlfile

from ..base import CliApiSwitch, Machine


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    """Atomically write our ``providers.thingprism`` entry into ``~/.kimi/config.toml`` after a backup."""
    path = machine.home / ".kimi" / "config.toml"
    provider_type = "anthropic" if protocol == "messages" else "openai_legacy"

    def edit(text: str) -> str:
        out = tomlfile.set_entry(
            text,
            "providers",
            "thingprism",
            {"type": provider_type, "base_url": base_url, "api_key": api_key},
        )
        if model:
            out = tomlfile.set_entry(
                out,
                "models",
                "thingprism",
                {"provider": "thingprism", "model": model, "max_context_size": 200000},
            )
            try:
                doc = tomlkit.parse(out)
            except TOMLKitError as exc:
                raise tomlfile.NotToml(str(exc)) from None
            doc["default_model"] = "thingprism"
            out = tomlkit.dumps(doc)
        return out

    editing.change(path, edit, backups)
    return path


API_SWITCH = CliApiSwitch(protocols=("chat", "messages"), apply=apply_api_config)
