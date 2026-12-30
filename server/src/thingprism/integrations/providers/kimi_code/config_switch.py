"""One-click API gateway config switching, inspection and revert for Kimi Code (``~/.kimi/config.toml``)."""

from pathlib import Path

import tomlkit
from tomlkit.exceptions import TOMLKitError

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, tomlfile

from ..base import CliActiveConfig, CliApiSwitch, Machine


def _path(machine: Machine) -> Path:
    return machine.home / ".kimi" / "config.toml"


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    """Atomically write our ``providers.thingprism`` entry into ``~/.kimi/config.toml`` after a backup."""
    path = _path(machine)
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


def inspect_api_config(machine: Machine) -> CliActiveConfig | None:
    """Read non-secret ``providers.thingprism`` endpoint/model from ``~/.kimi/config.toml``."""
    path = _path(machine)
    if not path.is_file():
        return None
    try:
        data = tomlfile.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    providers = data.get("providers")
    tp = providers.get("thingprism") if isinstance(providers, dict) else None
    if not isinstance(tp, dict):
        return None
    base_url = str(tp["base_url"]).strip() if tp.get("base_url") else None
    models = data.get("models")
    m = models.get("thingprism") if isinstance(models, dict) else None
    model = str(m["model"]).strip() if isinstance(m, dict) and m.get("model") else None
    return CliActiveConfig(base_url=base_url, model=model, managed=True, config_path=str(path))


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    """Remove our ``thingprism`` entries from ``~/.kimi/config.toml``."""
    path = _path(machine)
    if not path.is_file():
        return None

    def edit(text: str) -> str:
        out = tomlfile.remove_entry(text, "providers", "thingprism")
        out = tomlfile.remove_entry(out, "models", "thingprism")
        try:
            doc = tomlkit.parse(out) if out.strip() else tomlkit.document()
        except TOMLKitError as exc:
            raise tomlfile.NotToml(str(exc)) from None
        if doc.get("default_model") == "thingprism":
            del doc["default_model"]
        return tomlkit.dumps(doc)

    editing.change(path, edit, backups)
    return path


API_SWITCH = CliApiSwitch(
    protocols=("chat", "messages"),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
)
