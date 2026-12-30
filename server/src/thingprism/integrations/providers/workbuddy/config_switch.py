"""One-click API gateway config switching, inspection and revert for WorkBuddy / CodeBuddy."""

from pathlib import Path
from typing import Any

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, jsonc

from ..base import CliActiveConfig, CliApiSwitch, Machine

ENTRY_ID = "thingprism"


def _path(machine: Machine) -> Path:
    wb = machine.home / ".workbuddy" / "models.json"
    cb = machine.home / ".codebuddy" / "models.json"
    if wb.exists() or not cb.exists():
        return wb
    return cb


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    """Atomically upsert only our ``thingprism`` entry inside ``models.json`` after a backup."""
    path = _path(machine)
    provider = "anthropic" if protocol == "messages" else "openai"
    entry: dict[str, Any] = {
        "id": ENTRY_ID,
        "name": "ThingPrism",
        "provider": provider,
        "api_base": base_url,
        "api_key": api_key,
        "model": model or "default",
    }

    def edit(text: str) -> str:
        whole = jsonc.loads(text) if text.strip() else {}
        if not isinstance(whole, dict):
            raise jsonc.NotJson("models.json root is not an object")
        existing = whole.get("models")
        models = (
            [m for m in existing if isinstance(m, dict) and m.get("id") != ENTRY_ID]
            if isinstance(existing, list)
            else []
        )
        models.insert(0, entry)
        return jsonc.set_entry(text, ("models",), models)

    editing.change(path, edit, backups)
    return path


def inspect_api_config(machine: Machine) -> CliActiveConfig | None:
    """Read non-secret endpoint/model info for our managed entry in ``models.json``."""
    path = _path(machine)
    if not path.is_file():
        return None
    try:
        data = jsonc.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    models = data.get("models") if isinstance(data, dict) else None
    if not isinstance(models, list):
        return None
    entry = next((m for m in models if isinstance(m, dict) and m.get("id") == ENTRY_ID), None)
    if entry is None:
        return None
    base_url = str(entry["api_base"]).strip() if entry.get("api_base") else None
    raw_model = str(entry.get("model") or "").strip()
    model = raw_model if raw_model and raw_model != "default" else None
    return CliActiveConfig(base_url=base_url, model=model, managed=True, config_path=str(path))


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    """Remove only our ``thingprism`` entry from ``models.json``, leaving user models untouched."""
    path = _path(machine)
    if not path.is_file():
        return None

    def edit(text: str) -> str:
        whole = jsonc.loads(text) if text.strip() else {}
        if not isinstance(whole, dict) or not isinstance(whole.get("models"), list):
            return text
        kept = [m for m in whole["models"] if not (isinstance(m, dict) and m.get("id") == ENTRY_ID)]
        if len(kept) == len(whole["models"]):
            return text
        return jsonc.set_entry(text, ("models",), kept)

    editing.change(path, edit, backups)
    return path


API_SWITCH = CliApiSwitch(
    protocols=("chat", "messages"),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
)
