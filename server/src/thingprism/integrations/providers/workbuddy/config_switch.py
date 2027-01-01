"""Adding a model behind an API key to WorkBuddy's and CodeBuddy's own list, and taking it out again.

The form of ``models.json`` is that of the documentation (codebuddy.ai/docs/cli/models): the address is
the whole path, and the model is then chosen in the program's list.
"""

from pathlib import Path
from typing import Any

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, jsonc

from ..base import CliActiveConfig, CliApiSwitch, Machine

OURS = "ThingPrism"
ENDPOINT = "/chat/completions"


def _path(machine: Machine) -> Path:
    work, code = (machine.home / name / "models.json" for name in (".workbuddy", ".codebuddy"))
    return work if work.parent.exists() or not code.parent.exists() else code


def _whole(text: str) -> dict[str, Any]:
    whole = jsonc.loads(text) if text.strip() else {}
    if not isinstance(whole, dict):
        raise jsonc.NotJson("models.json is not an object")
    return whole


def _list(whole: dict[str, Any], name: str) -> list[Any]:
    found = whole.get(name)
    return found if isinstance(found, list) else []


def _is_ours(model: Any) -> bool:
    return isinstance(model, dict) and model.get("vendor") == OURS


def _without_ours(text: str) -> str:
    """Our model, and its name in the list of those that are shown, if the user keeps one."""
    whole = _whole(text)
    models = _list(whole, "models")
    gone = {m.get("id") for m in models if _is_ours(m)}
    if not gone:
        return text
    kept = [m for m in models if not _is_ours(m)]
    text = jsonc.set_entry(text, ("models",), kept) if kept else jsonc.remove_entry(text, ("models",))
    shown = _list(whole, "availableModels")
    if gone & {name for name in shown if isinstance(name, str)}:
        text = jsonc.set_entry(text, ("availableModels",), [name for name in shown if name not in gone])
    return text


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    del protocol
    assert model is not None  # noqa: S101 - ``needs_model``
    path = _path(machine)
    entry = {
        "id": model,
        "name": f"{model} · {OURS}",
        "vendor": OURS,
        "url": base_url.rstrip("/") + ENDPOINT,
        "apiKey": api_key,
        "supportsToolCall": True,
    }

    def edit(text: str) -> str:
        text = _without_ours(text)
        whole = _whole(text)
        text = jsonc.set_entry(text, ("models",), [entry, *_list(whole, "models")])
        shown = _list(whole, "availableModels")
        return jsonc.set_entry(text, ("availableModels",), [*shown, model]) if shown else text

    editing.change(path, edit, backups)
    return path


def inspect_api_config(machine: Machine, backups: Path) -> CliActiveConfig | None:
    del backups
    path = _path(machine)
    try:
        models = _list(_whole(path.read_text(encoding="utf-8-sig")), "models")
    except (OSError, ValueError):
        return None
    entry = next((m for m in models if _is_ours(m)), None)
    if entry is None:
        return None
    return CliActiveConfig(
        base_url=str(entry.get("url") or "").removesuffix(ENDPOINT) or None,
        model=str(entry.get("id") or "") or None,
        managed=True,
        config_path=str(path),
    )


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    path = _path(machine)
    if not path.is_file():
        return None
    return path if editing.change(path, _without_ours, backups, leaving=True) else None


API_SWITCH = CliApiSwitch(
    protocols=("chat",),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
    needs_model=True,
)
